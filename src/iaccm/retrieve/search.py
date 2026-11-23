"""Hybrid candidate retrieval: structured filter + (TODO) vector similarity + archetype funnel.

HARD RULE (CLAUDE.md rule 2): never prune a ware on a lossy signal. ``candidates_for_part``
returns the FULL set for a part-type across all wares; ranking may reorder, never drop, before
the model has compared them.

Breadth is bounded ONLY by a directly-observable part-type (``by_part``) — never by an inferred
family/ware. Ware, cross-reference, and archetype are **ordering boosts**, never membership
filters: a model triage of "this is terra sigillata" must never remove a candidate before the
model has compared it (that is the founding bug in a scaling costume). ``verify_breadth`` guards it.
"""

from __future__ import annotations

import re

from ..catalog.models import Candidate, FormRecord, PartType
from ..catalog.store import CatalogStore

# Boost weights (relative ordering only — never a threshold that drops anything).
_W_ARCHETYPE = 1.0  # per shared gross-shape archetype
_W_CROSS_REF = 2.0  # per shared cross-reference the conversation named (e.g. "Drag. 29")
_W_WARE = 3.0  # the conversation named this exact ware/family


def _norm(s: str) -> str:
    """Lowercase, punctuation→space, collapse — so 'Drag-29' and 'Drag. 29' compare equal. Keay
    references are also put in one canonical form (see ``_canon_keay``)."""
    return _canon_keay(re.sub(r"[^a-z0-9]+", " ", s.lower()).strip())


_ROMAN = re.compile(r"m{0,4}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})")
_ROMAN_VAL = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
_KEAY_MAX = 120  # Keay 1984 runs to the XC-range; a larger "numeral" is prose, not a type
_KEAY_STOP = frozenset({"in", "is", "it", "if", "le", "la", "lo", "li", "di", "de", "da", "ci"})
_KEAY = re.compile(r"\bkeay(?: \d{4})?(?: type)? ([a-z0-9]+)(?: ([a-z]))?\b")


def _roman(tok: str) -> int | None:
    if not tok or not _ROMAN.fullmatch(tok):
        return None
    vals = [_ROMAN_VAL[c] for c in tok]
    return sum(-v if i + 1 < len(vals) and v < vals[i + 1] else v for i, v in enumerate(vals))


def _canon_keay(t: str) -> str:
    """'keay xxvb' / 'keay xxv b' (from 'XXV.B') / 'keay 1984 type xxv b' / 'keay 25b' → 'keay 25b'.

    Keay types are cited in Roman (XXV) and Arabic (25) numerals, with the variant letter fused
    ('XXVB'), dotted ('XXV.B') or spaced. A fused letter is split off by taking the LONGEST valid
    numeral (so 'xxvib' = XXVI + B; a bare 'xxvi' stays Type 26 — write 'XXV.I' for variant I).
    Only touches text after the word 'keay'; anything unparsable is left as it was."""

    def sub(m: re.Match[str]) -> str:
        tok, letter = m.group(1), m.group(2) or ""
        num: int | None = None
        if tok.isdigit():
            num = int(tok)
        elif (d := re.fullmatch(r"(\d+)([a-z])", tok)) and not letter:
            num, letter = int(d.group(1)), d.group(2)
        elif (r := _roman(tok)) is not None:
            num = r
        elif not letter and (r := _roman(tok[:-1])) is not None:
            num, letter = r, tok[-1]
        if not num or tok in _KEAY_STOP or (not tok.isdigit() and num > _KEAY_MAX):
            return m.group(0)
        return f"keay {num}{letter}"

    return _KEAY.sub(sub, t)


def _matchable(term: str) -> bool:
    """A boost term safe to substring-match: ≥3 chars with a letter. Excludes bare numbers like
    a cross-ref of just '9' (which would spuriously match inside 'Drag 29')."""
    return len(term) >= 3 and any(c.isalpha() for c in term)


_STOP = frozenset(
    "with from that this have been into than their there which some very pretty quite visible "
    "image photo profile sherd fragment shows seen".split()
)


def _terms(text: str) -> set[str]:
    """Content-word stems (first 5 letters of words ≥4 long) — enough that 'thickened' meets
    'thickening'. A tie-break signal only, never a filter."""
    return {
        w[:5] for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 4 and w not in _STOP
    }


def _interleave_bands(scored: list[tuple[float, int, Candidate]]) -> list[Candidate]:
    """Within each (score, lexical) band, round-robin across wares (each ware keeping its own
    order), so the visible cap reaches into every ware that ties rather than one ware's run."""
    out: list[Candidate] = []
    i = 0
    while i < len(scored):
        key = scored[i][:2]
        j = i
        by_ware: dict[str, list[Candidate]] = {}
        while j < len(scored) and scored[j][:2] == key:
            c = scored[j][2]
            by_ware.setdefault(c.form.ware, []).append(c)
            j += 1
        queues = list(by_ware.values())
        while queues:
            out.extend(q.pop(0) for q in queues)
            queues = [q for q in queues if q]
        i = j
    return out


class Retriever:
    def __init__(self, catalog: CatalogStore | None = None) -> None:
        self.catalog = catalog or CatalogStore()

    def candidates_for_part(
        self,
        part: PartType,
        archetype_ids: list[str] | None = None,
        prefer_wares: list[str] | None = None,
        cross_ref_terms: list[str] | None = None,
        query_text: str = "",
    ) -> list[Candidate]:
        """Full candidate set for a part-type across all wares, ordered by the boost signals."""
        return self._rank(
            self.catalog.by_part(part), archetype_ids, prefer_wares, cross_ref_terms, query_text
        )

    def candidates_for_parts(
        self,
        parts: list[PartType],
        archetype_ids: list[str] | None = None,
        prefer_wares: list[str] | None = None,
        cross_ref_terms: list[str] | None = None,
        query_text: str = "",
    ) -> list[Candidate]:
        """Full candidate set for a UNION of observed part-types, deduped by id, ordered by boosts.

        A sherd may show more than one diagnostic part (e.g. rim + wall); breadth is bounded only by
        those observed parts (rule 2), never by an inferred ware. The forms are unioned FIRST, then
        ranked in a single pass — ranking the union (not merging per-part rankings) keeps a shared
        form's score correct and the ordering total."""
        seen: dict[str, FormRecord] = {}
        for p in parts:
            for f in self.catalog.by_part(p):
                seen.setdefault(f.id, f)
        return self._rank(
            list(seen.values()), archetype_ids, prefer_wares, cross_ref_terms, query_text
        )

    def all_candidates(
        self,
        archetype_ids: list[str] | None = None,
        prefer_wares: list[str] | None = None,
        cross_ref_terms: list[str] | None = None,
        query_text: str = "",
    ) -> list[Candidate]:
        """The full catalog as a breadth set, ordered by the boost signals. Used when the part-type
        is not yet known — the model still compares within the whole set, never recalling a form."""
        return self._rank(
            list(self.catalog), archetype_ids, prefer_wares, cross_ref_terms, query_text
        )

    def boost_terms(self, text: str) -> tuple[list[str], list[str]]:
        """Find which catalogue wares and cross-references the conversation actually mentions, so
        we can lift them in the ordering. Grounded in the catalogue's own vocabulary (not brittle
        regex), so it extends automatically as typologies are added. Returns ``(wares, xrefs)``.
        """
        t = _norm(text)
        if not t:
            return [], []
        # Match on WHOLE tokens: pad both sides so "hayes 5" cannot match inside "hayes 59" (a
        # prefix hit would hand a boost — and a drawing slot — to an unrelated form).
        t = f" {t} "
        wares: set[str] = set()
        xrefs: set[str] = set()
        for f in self.catalog:
            nw = _norm(f.ware)
            # Also match the ware name minus a generic trailing "ware" (most Hayes wares carry it,
            # e.g. "African Red Slip Ware"), so a triage/family read of "African Red Slip" still
            # lifts it. Ordering-only, so a loose match merely nudges rank — never filters (rule 2).
            core = nw[:-5] if nw.endswith(" ware") else nw
            if _matchable(core) and f" {core} " in t:
                wares.add(f.ware)
            for x in f.cross_refs:
                nx = _norm(x)
                if _matchable(nx) and f" {nx} " in t:
                    xrefs.add(x)
        return sorted(wares), sorted(xrefs)

    def _rank(
        self,
        forms: list[FormRecord],
        archetype_ids: list[str] | None,
        prefer_wares: list[str] | None = None,
        cross_ref_terms: list[str] | None = None,
        query_text: str = "",
    ) -> list[Candidate]:
        """Order by gross-shape + ware/cross-ref overlap; ordering only — never drops a form.

        Ties are common (hundreds of forms share one archetype), and catalogue order is not a
        signal: it decided whether a form made the visible cap. Within a score band, forms are
        ordered by how many of the archaeologist's own descriptive words their description shares
        (``query_text`` — pass the user's words, not the model's hypothesis), then interleaved
        across wares so no single ware fills the band's top. Still ordering only."""
        wanted = set(archetype_ids or [])
        pref = {_norm(w) for w in (prefer_wares or [])}
        xref = {_norm(x) for x in (cross_ref_terms or [])}
        q = _terms(query_text)
        scored: list[tuple[float, int, Candidate]] = []
        for f in forms:
            arch_hits = wanted & set(f.archetype_ids)
            ware_hit = _norm(f.ware) in pref if pref else False
            xref_hits = [x for x in f.cross_refs if _norm(x) in xref] if xref else []
            score = (
                _W_ARCHETYPE * len(arch_hits)
                + _W_WARE * (1 if ware_hit else 0)
                + _W_CROSS_REF * len(xref_hits)
            )
            reasons = []
            if ware_hit:
                reasons.append(f"ware «{f.ware}»")
            if xref_hits:
                reasons.append("xref " + ", ".join(xref_hits))
            if arch_hits:
                reasons.append("shape " + ", ".join(sorted(arch_hits)))
            lex = len(q & _terms(f.description)) if q else 0
            if lex:
                reasons.append(f"{lex} shared description term(s)")
            cand = Candidate(form=f, score=score, why="; ".join(reasons) or "in candidate set")
            scored.append((score, lex, cand))
        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)  # stable: catalogue order last
        return _interleave_bands(scored)

    def verify_breadth(self, candidates: list[Candidate], part: PartType) -> bool:
        """Guard: the candidate set must equal the full catalog set for this part-type."""
        full = {f.id for f in self.catalog.by_part(part)}
        seen = {c.form.id for c in candidates}
        return full.issubset(seen)
