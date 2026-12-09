"""The browser's in-memory index: records by source, ware and family; cross-references resolved to
records; search with filters. Pure and headless (no HTTP, no PDFs), so it is testable offline."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel

from ..catalog.corrections import CorrectionsFile, load_corrections
from ..catalog.models import FormRecord, form_base_id
from ..catalog.store import CatalogStore
from ..ingest.profiles import PROFILES, Rights, SourceProfile
from ..report import natural_key
from ..retrieve.search import _norm, _roman
from ..shape.models import Profile
from ..shape.store import load_shapes

UNKNOWN_SOURCE = "unknown"

# Words that carry no identity in a printed citation ("Hayes 1972, forme 57" = "Hayes 57").
_FILLER = frozenset(
    "form forme formes forma forms type types tipo typ class classe variant variante var no n"
    .split()
)
# Authors who numbered both fine-ware forms and amphora types: from a record that is not a
# transport amphora, 'Lamboglia 2' is a form of his sigillata chiara numbering (1941, 1958,
# 1963), not his amphora type 2 (1955).
_TWO_NUMBERINGS = frozenset({"lamboglia"})
_YEARS = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")
_YEAR = re.compile(r"^(1[89]|20)\d\d$")
# A trailing variant letter as its own token: "Keay XXV B" → family "Keay XXV".
_VARIANT_TOKEN = re.compile(r" [A-Za-z](\.\d+)?$")


# An author's name and its usual abbreviation are one key: the same author's numbering, not a
# concordance between typologies ('Goudineau 7' = 'Goud. 7'). 'Dr.' is left alone: also Dressel.
_AUTHOR = {"goudineau": "goud", "dragendorff": "drag", "ritterling": "ritt",
           "neiderbieber": "niederbieber"}  # Keay XII prints "Neiderbieber 77"
# Typologies numbered in Roman numerals that are also cited in Arabic ('Pucci 6' = 'Pucci VI',
# 'Kapitän 2' = 'Kapitän II').
_ROMAN_AFTER = frozenset({"pucci", "kapitan"})


# 'Pucci 6,2-3' / 'Pucci 10,3-8.10': a form and a list of its numbered varieties (Atlante II).
_VARIETIES = re.compile(r"(?i)^\s*(pucci\s+[0-9ivxl]+)\s*,\s*(\d+(?:\s*[-–.]\s*\d+)*)\s*$")


def _expand(spec: str) -> list[int]:
    """'3-8.10' → [3, 4, 5, 6, 7, 8, 10]."""
    out: list[int] = []
    for part in re.split(r"\s*\.\s*", spec.strip()):
        a, _, b = part.partition("-") if "-" in part else part.partition("–")
        lo, hi = int(a), int(b or a)
        out.extend(range(lo, min(hi, lo + 40) + 1))
    return out


# Typologies whose ranges name every form in between: 'Dressel 2-4' and 'Dressel 2/4' are Dressel
# 2, 3 and 4. (Elsewhere a slash joins two forms of its own: Hayes 14/17 is a record.)
_RANGE_NAMES = frozenset({"dressel"})
_RANGE = re.compile(r"^\s*([A-Za-z]+)\s*(\d+)\s*[-/–]\s*(\d+)\s*$")
# Typologies whose slash names two forms, not a range: 'Dragendorff 15/17', 'Drag. 18/31' (a vessel
# between the two forms) link to both forms, not to the forms in between.
_PAIR_NAMES = frozenset({"dragendorff", "drag"})
_PAIR = re.compile(r"^\s*([A-Za-z]+)\.?\s*(\d+)\s*/\s*(\d+)\s*$")
# A sub-type letter on a number the typology itself does not letter: 'Dressel 1A' (Lamboglia's
# subdivision) is a kind of Dressel 1.
_LETTERED = re.compile(r"^\s*([A-Za-z]+)\.?\s*(\d+)\s*[A-Za-z]{1,2}\s*$")
# 'Dragendorff 46B', 'Drag. 17 A': later sub-types of a form Dragendorff did not letter.
_LETTERED_NAMES = _RANGE_NAMES | _PAIR_NAMES
# Amphora records named after a Dressel form ('Amphore italique Dressel 2-4', DICOCER 'A-ITA
# Dr1A', 'A-GAUL Dr7-13') link to it as if they cited it.
_DRESSEL_IN_ID = re.compile(r"\b(?:Dressel|Dr\.?)\s?(\d+[A-Z]?(?:\s?[-/]\s?\d+[A-Z]?)?)(?![\w])")
# ... and after a Kapitän type ('Amphore orientale Kapitän 2', DICOCER 'A-ORI Kap2').
_KAPITAN_IN_ID = re.compile(r"\bKap(?:it[äa]n)?\s?(II|I|[12])(?![\w])")


# Marabini Moevs 1973 (Cosa thin-walled pottery) is cited by form ('Marabini XV', 'MARABINI 1973,
# forma IX', 'Marabini 1973, 36', 'Marabini V/VI', 'formes XXXIX à XLI') and by catalogue number
# ('Marabini 1973, tav. 8, n. 86'); a number is resolved to its form(s) through the source's
# evidence/catalogue.yaml. Another year ('Marabini Moevs 1980') is another book: no link.
_MARABINI = re.compile(r"(?i)\bmarabini\b")
_MARABINI_NO = re.compile(r"(?i)\bn(?:o|r)?\.?\s*(\d+)")
_MARABINI_NUM = re.compile(r"(?i)\b([ivxl]+|\d{1,2})\b(?:\s*(?:-|–|à|a|to)\s*\b([ivxl]+|\d{1,2})\b)?")
MARABINI_MAX = 75


def _arabic_to_roman(n: int) -> str:
    out = ""
    for v, r in ((50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + r, n - v
    return out


def marabini_forms(text: str, catalogue: Mapping[int, list[str]]) -> list[str] | None:
    """Record ids ('Marabini XV') a Marabini Moevs 1973 citation names; None if the text is not a
    Marabini citation; [] if it is but names no form (a page, another year)."""
    if not _MARABINI.search(text):
        return None
    years = re.findall(r"\b(1[89]\d\d|20\d\d)\b", text)
    if years and "1973" not in years:
        return []
    body = re.sub(r"\b(1973|73)\b", " ", _fold(text))
    if m := _MARABINI_NO.search(body):  # catalogue number
        return [f"Marabini {f}" for f in catalogue.get(int(m.group(1)), [])]
    if re.search(r"(?i)\bp\.\s*\d", body):  # a page
        return []
    body = re.sub(r"(?i)\b(?:tav|pls?|fig)\.?\s*\d+", " ", body)
    body = re.sub(r"(?i)\b(marabini|moevs|formes?|forma|form|et|and)\b", " ", body)
    out: list[str] = []
    for m in _MARABINI_NUM.finditer(body):
        a = [_roman(m.group(i).lower()) if not m.group(i).isdigit() else int(m.group(i))
             for i in (1, 2) if m.group(i)]
        if not a or not all(a):
            continue
        lo, hi = a[0], a[-1]
        for n in range(lo, hi + 1) if 0 <= hi - lo <= 10 else [lo]:
            if 1 <= n <= MARABINI_MAX and (f := f"Marabini {_arabic_to_roman(n)}") not in out:
                out.append(f)
    return out


def load_productions() -> list[tuple[str, list[str]]]:
    """sources/ware-productions.yaml: production → the ware names (and 'X*' patterns) it covers."""
    from ..config import get_settings
    path = get_settings().root / "sources" / "ware-productions.yaml"
    if not path.exists():
        return []
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [(str(k), [str(w) for w in v or []]) for k, v in data.items()]


def production_of(ware: str, productions: list[tuple[str, list[str]]]) -> str:
    """The production a ware belongs to; a ware not listed is its own."""
    for name, members in productions:
        for m in members:
            if ware == m or (m.endswith("*") and ware.startswith(m[:-1])):
                return name
    return ware


def _load_marabini_catalogue() -> dict[int, list[str]]:
    from ..config import get_settings
    path = get_settings().root / "sources" / "marabini-1973" / "evidence" / "catalogue.yaml"
    if not path.exists():
        return {}
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {int(e["no"]): list(e.get("forms") or []) for e in data.get("catalogue", [])}


def _fold(text: str) -> str:
    """Accents off, so 'Mezquíriz' and 'Çandarlı' keep their letters through ``_norm``."""
    text = text.replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def ref_key(text: str) -> str:
    """Canonical key for a printed reference or a record name: accents folded, ``_norm``
    (punctuation, Keay numerals), then drop years and filler words, one spelling per author
    ('Goudineau' → 'goud'), Arabic numbers for Pucci, and fuse a variant letter onto its number —
    'Hayes 1972, forme 71A', 'Hayes 71 A' and 'hayes 71a' all become 'hayes 71a'."""
    toks = [t for t in _norm(_fold(text)).split() if t not in _FILLER and not _YEAR.match(t)]
    toks = [_AUTHOR.get(t, t) for t in toks]
    for i in range(1, len(toks)):
        if toks[i - 1] in _ROMAN_AFTER and (n := _roman(toks[i])):
            toks[i] = str(n)
    out = " ".join(toks)
    return re.sub(r"(\d) ([a-z])\b", r"\1\2", out)


def family_key(rec_id: str) -> str:
    """The type a variant belongs to: sub-form suffix stripped ('Form 8A' → 'Form 8',
    'CLAIR-C 42.1' → 'CLAIR-C 42') and a spaced variant letter too ('Keay XXV B' → 'Keay XXV')."""
    base = form_base_id(rec_id)
    if base != rec_id:
        return base
    stripped = _VARIANT_TOKEN.sub("", base)
    # only a letter after a number is a variant: 'Marabini V' and 'Marabini X' are forms
    has_number = any(c.isdigit() for c in stripped) or any(
        _roman(t.lower()) for t in stripped.split()[1:])
    return stripped if has_number else base


def designation(rec: FormRecord) -> str | None:
    """The id without its ware prefix ('African Red Slip Ware Form 50B' → 'Form 50B'), or None
    when the id does not start with the ware (Keay)."""
    if rec.ware and rec.id.startswith(rec.ware + " "):
        return rec.id[len(rec.ware) + 1 :]
    return None


@dataclass
class SourceInfo:
    slug: str
    title: str
    kind: str | None = None
    citation: str | None = None
    pdf: str | None = None
    cite_as: list[str] = field(default_factory=list)
    refs_elsewhere: list[str] = field(default_factory=list)
    cited_years: list[int] = field(default_factory=list)
    corrections: CorrectionsFile | None = None
    rights: Rights = field(default_factory=Rights)
    records: list[FormRecord] = field(default_factory=list)


Match = Literal["exact", "partial", "family", "none"]


@dataclass
class RefLink:
    text: str  # the reference as printed
    targets: list[FormRecord]
    match: Match  # exact; a shorter prefix ('Hayes 48 A et B' → 48A); only a type's variants; none


class Query(BaseModel):
    q: str = ""
    source: str = ""
    ware: str = ""
    vessel_class: str = ""
    part: str = ""
    origin: str = ""
    archetype: str = ""
    date_from: int | None = None
    date_to: int | None = None
    corrected: bool = False
    undated: bool = False

    def is_empty(self) -> bool:
        return self == Query()


class BrowseIndex:
    def __init__(
        self,
        records: Iterable[FormRecord],
        profiles: Mapping[str, SourceProfile],
        corrections: Mapping[str, CorrectionsFile | None] | None = None,
        shapes: Mapping[str, Profile] | None = None,
        productions: list[tuple[str, list[str]]] | None = None,
    ) -> None:
        corrections = corrections or {}
        by_title = {p.short_title: p for p in profiles.values()}
        self.sources: dict[str, SourceInfo] = {}
        for p in sorted(profiles.values(), key=lambda p: p.short_title):
            self.sources[p.slug] = SourceInfo(
                slug=p.slug, title=p.short_title, kind=p.kind, citation=p.citation, pdf=p.pdf,
                cite_as=list(p.cite_as), refs_elsewhere=list(p.refs_elsewhere),
                cited_years=list(p.cited_years),
                corrections=corrections.get(p.slug), rights=p.rights,
            )
        self._slug: dict[str, str] = {}
        for r in records:
            title = r.source.short_title if r.source else ""
            prof = by_title.get(title)
            slug = prof.slug if prof else UNKNOWN_SOURCE
            if slug not in self.sources:
                self.sources[slug] = SourceInfo(slug=slug, title=title or "(no source)")
            self.sources[slug].records.append(r)
            self._slug[r.id] = slug
        for s in self.sources.values():
            s.records.sort(key=lambda r: natural_key(r.id))
        self.sources = {k: v for k, v in self.sources.items() if v.records or k in profiles}
        self.records: list[FormRecord] = [r for s in self.sources.values() for r in s.records]
        self.by_id: dict[str, FormRecord] = {r.id: r for r in self.records}
        self._pos = {r.id: i for i, r in enumerate(self.records)}
        # automatically generated 3D shapes (iaccm shapes), keyed by record id
        self.shapes: dict[str, Profile] = {
            k: v for k, v in (shapes or {}).items() if k in self.by_id
        }

        self.wares: dict[str, list[FormRecord]] = defaultdict(list)
        self._families: dict[tuple[str, str, str], list[FormRecord]] = defaultdict(list)
        for r in self.records:
            self.wares[r.ware].append(r)
            self._families[(self._slug[r.id], r.ware, family_key(r.id))].append(r)
        self.wares = dict(sorted(self.wares.items(), key=lambda kv: kv[0].lower()))

        # name keys → records, and type keys → records (for a family-level fallback)
        self._exact: dict[str, list[FormRecord]] = defaultdict(list)
        self._family: dict[str, list[FormRecord]] = defaultdict(list)
        for r in self.records:
            for k in self._keys(r.id, r):
                if r not in self._exact[k]:
                    self._exact[k].append(r)
            for k in self._keys(family_key(r.id), r):
                if r not in self._family[k]:
                    self._family[k].append(r)
        self._productions = load_productions() if productions is None else productions
        self._marabini_cat = _load_marabini_catalogue() if any(
            i.startswith("Marabini ") for i in self.by_id) else {}
        self._cited_by: dict[str, list[tuple[FormRecord, str]]] = defaultdict(list)
        self._links: dict[str, list[RefLink]] = {}
        for r in self.records:
            links = [self.resolve(c, exclude=r) for c in r.cross_refs]
            for c in self.implied_refs(r):  # named after a form: shown as such, not as printed
                link = self.resolve(c, exclude=r)
                links.append(RefLink(f"{c} (by its name)", link.targets, link.match))
            self._links[r.id] = links
            for link in links:
                for t in link.targets:
                    self._cited_by[t.id].append((r, link.text))

    @classmethod
    def load(cls, store: CatalogStore | None = None) -> BrowseIndex:
        return cls(
            store or CatalogStore(), PROFILES, {slug: load_corrections(slug) for slug in PROFILES},
            load_shapes(),
        )

    # --- names -------------------------------------------------------------------------------

    def _keys(self, name: str, rec: FormRecord) -> set[str]:
        """Every key a printed reference could use for ``name`` (a record id or its type): the
        name itself, the name without its ware ('Dressel 1A', 'Conspectus 3.1'), and the source's
        citation forms ('Hayes 50B' for 'African Red Slip Ware Form 50B')."""
        keys = {ref_key(name)}
        if rec.ware and name.startswith(rec.ware + " "):
            rest = name[len(rec.ware) + 1 :]
            rk = ref_key(rest)
            if re.match(r"[a-z]{3,}", rk):  # 'Dressel 1A' yes; a bare '17B' is too generic
                keys.add(rk)
            src = self.sources.get(self._slug.get(rec.id, ""))
            for prefix in src.cite_as if src else []:
                keys.add(ref_key(f"{prefix} {rest}"))
        return {k for k in keys if k}

    def resolve(self, text: str, exclude: FormRecord | None = None) -> RefLink:
        """Resolve a printed reference (``_resolve_all``), then, for a citing record, narrow a
        reference that names forms of several productions: the citing record's own production
        if any target is of it ('Hayes 34' on CLAIR-A → ARS Hayes 34, not ESA/ESB Hayes 34);
        else the forms of the source that the reference names by its citation ('Hayes')."""
        link = self._resolve_all(text, exclude)
        head = (ref_key(text).split() or [""])[0]
        if (link.targets and (years := set(_YEARS.findall(text)))
                and any(head == ref_key(c) for src in self.sources.values() for c in src.cite_as)):
            # 'Hayes 1983 type 2' (Knossos) is neither Hayes 1972 nor the Atlante's (1985) ESA
            # Hayes forms: when IACCM holds a publication by the author a reference names, a
            # reference with a year keeps only forms from sources of that year. ('Goudineau
            # 1968, 1' still reaches the Atlante's TSNI Goud. 1: no Goudineau source is held.)
            kept = [t for t in link.targets if years & self._years(t)]
            link = RefLink(link.text, kept, link.match if kept else "none")
        if exclude is not None and link.targets:
            src = self.sources.get(self._slug.get(exclude.id, ""))
            if src and any(ref_key(n) == head for n in src.refs_elsewhere):
                return RefLink(link.text, [], "none")
        prod = lambda r: production_of(r.ware, self._productions)  # noqa: E731
        if (exclude is not None and link.targets and head in _TWO_NUMBERINGS
                and not self._amphora(exclude)):
            # 'Lamboglia 2' on a sigillata chiara record is Lamboglia's chiara form 2, never the
            # amphora Lamboglia 2
            kept = [t for t in link.targets if not self._amphora(t)]
            link = RefLink(link.text, kept, link.match if kept else "none")
        if exclude is None or len(link.targets) < 2:
            return link
        if len({prod(t) for t in link.targets}) < 2:
            return link
        own = [t for t in link.targets if prod(t) == prod(exclude)]
        if not own:
            head = (ref_key(text).split() or [""])[0]
            own = [t for t in link.targets
                   if head and any(ref_key(c) == head
                                   for c in self.sources[self._slug[t.id]].cite_as)]
        return RefLink(link.text, own, link.match) if own else link

    def _amphora(self, rec: FormRecord) -> bool:
        """A transport amphora (by its ware; a fine-ware 'amphora' such as CLAIR-B 88 is not)."""
        return production_of(rec.ware, self._productions) == "Amphorae"

    def _years(self, rec: FormRecord) -> set[str]:
        """Years of the source a record comes from: its slug's and every year in its citation."""
        slug = self._slug.get(rec.id, "")
        src = self.sources.get(slug)
        return set(_YEARS.findall(slug.replace("-", " "))) | (set(
            _YEARS.findall(src.citation or "")) | {str(y) for y in src.cited_years} if src else set())

    def _resolve_all(self, text: str, exclude: FormRecord | None = None) -> RefLink:
        """Resolve one printed reference to records: the whole key, else its longest leading
        part that still names a number ('Hayes 48 A et B' → Hayes 48A), else the type it names
        (its family). A bare in-book reference ('Form 73B' on a Hayes ARS record) is also tried
        under the citing record's ware."""
        if m := _VARIETIES.match(_fold(text)):  # 'Pucci 10,3-8.10': each variety named
            found: list[FormRecord] = []
            for v in _expand(m.group(2)):
                for r in self._exact.get(ref_key(f"{m.group(1)} {v}"), []):
                    if r is not exclude and r not in found:
                        found.append(r)
            if found:
                return RefLink(text, sorted(found, key=lambda r: natural_key(r.id)), "exact")
        forms = marabini_forms(text, self._marabini_cat)
        if forms is not None:
            found = [self.by_id[f] for f in forms if f in self.by_id and self.by_id[f] is not exclude]
            return RefLink(text, found, "exact" if found else "none")
        link = self._resolve(ref_key(text).split(), exclude)
        if link.match == "none" and exclude is not None and exclude.ware:
            link = self._resolve(ref_key(f"{exclude.ware} {text}").split(), exclude)
        folded = _fold(text)
        m = _RANGE.match(folded)
        if m and m.group(1).lower() in _RANGE_NAMES:  # 'Dressel 2-4': each form in the range
            a, b = int(m.group(2)), int(m.group(3))
            found = list(link.targets)
            for n in range(a, b + 1) if 0 < b - a <= 10 else []:
                found += [r for r in self._exact.get(ref_key(f"{m.group(1)} {n}"), [])
                          if r is not exclude and r not in found]
            if len(found) > len(link.targets):
                found.sort(key=lambda r: natural_key(r.id))
                return RefLink(text, found, "exact")
        m = _PAIR.match(folded)
        if m and m.group(1).lower() in _PAIR_NAMES:  # 'Drag. 18/31': forms 18 and 31
            found = list(link.targets)
            for num in (m.group(2), m.group(3)):
                found += [r for r in self._exact.get(ref_key(f"{m.group(1)} {num}"), [])
                          if r is not exclude and r not in found]
            if len(found) > len(link.targets):
                found.sort(key=lambda r: natural_key(r.id))
                return RefLink(text, found, "exact")
        m = _LETTERED.match(folded)
        if m and m.group(1).lower() in _LETTERED_NAMES:  # 'Dressel 1A': also Dressel's own form 1
            base = [r for r in self._exact.get(ref_key(f"{m.group(1)} {m.group(2)}"), [])
                    if r is not exclude and r not in link.targets]
            if base:
                found = sorted([*link.targets, *base], key=lambda r: natural_key(r.id))
                return RefLink(text, found, link.match if link.targets else "partial")
        return RefLink(text, link.targets, link.match)

    def implied_refs(self, rec: FormRecord) -> list[str]:
        """References a record makes by its own name: an amphora record named after a Dressel
        form ('A-ITA Dr1A' → 'Dressel 1A') or a Kapitän type ('Amphore orientale Kapitän 2'),
        unless it already cites it."""
        if not rec.vessel_class.startswith("amphora"):
            return []
        cited = {ref_key(c) for c in rec.cross_refs}
        named = []
        if not rec.id.startswith("Dressel "):
            named += ["Dressel " + re.sub(r"\s+", "", m.group(1))
                      for m in _DRESSEL_IN_ID.finditer(rec.id)]
        if not rec.id.startswith("Kapitän "):
            named += ["Kapitän " + m.group(1) for m in _KAPITAN_IN_ID.finditer(rec.id)]
        out: list[str] = []
        for ref in named:
            if ref_key(ref) not in cited and ref not in out:
                out.append(ref)
        return out

    def _resolve(self, toks: list[str], exclude: FormRecord | None) -> RefLink:
        def hits(table: Mapping[str, list[FormRecord]], n: int) -> list[FormRecord]:
            if n < len(toks) and not any(c.isdigit() for c in " ".join(toks[:n])):
                return []  # a shortened key must keep the number ('stamp m' is not a match)
            return [r for r in table.get(" ".join(toks[:n]), []) if r is not exclude]

        # At each length, a record named exactly AND the variants of a type of that name: 'Hayes 3'
        # is LRC/CRS/TRS Form 3 and also ARS 3A-3C (Hayes numbers per ware; breadth, rule 2).
        for n in range(len(toks), 1, -1):
            exact = hits(self._exact, n)
            # a shortened key names only what it names: 'Keay XXV Variant Z3' → Keay XXV itself,
            # not every XXV variant; the whole type stands in only when nothing has that name
            fam = hits(self._family, n) if n == len(toks) or not exact else []
            if exact or fam:
                found = exact + [r for r in fam if r not in exact]
                found.sort(key=lambda r: natural_key(r.id))
                kind: Match = "family" if not exact else "exact" if n == len(toks) else "partial"
                return RefLink("", found, kind)
        return RefLink("", [], "none")

    # --- navigation --------------------------------------------------------------------------

    def rights_of(self, rec: FormRecord) -> Rights:
        """The page-sharing rights of the source a record comes from (profile.yaml)."""
        s = self.sources.get(self._slug.get(rec.id, ""))
        return s.rights if s else Rights()

    def slug_of(self, rec: FormRecord) -> str:
        return self._slug[rec.id]

    def family(self, rec: FormRecord) -> tuple[str, list[FormRecord]]:
        key = family_key(rec.id)
        return key, self._families[(self.slug_of(rec), rec.ware, key)]

    def families(self, recs: list[FormRecord]) -> list[tuple[str, list[FormRecord]]]:
        """Group (already ordered) records into their types, keeping first-seen order."""
        out: dict[str, list[FormRecord]] = {}
        for r in recs:
            out.setdefault(f"{r.ware}\x00{family_key(r.id)}", []).append(r)
        return [(k.split("\x00", 1)[1], v) for k, v in out.items()]

    def links(self, rec: FormRecord) -> list[RefLink]:
        return self._links.get(rec.id, [])

    def cited_by(self, rec: FormRecord) -> list[tuple[FormRecord, str]]:
        return self._cited_by.get(rec.id, [])

    def neighbours(self, rec: FormRecord) -> tuple[FormRecord | None, FormRecord | None]:
        """Previous and next record in the same source, in type order."""
        i = self._pos[rec.id]
        slug = self.slug_of(rec)
        prev = self.records[i - 1] if i > 0 and self.slug_of(self.records[i - 1]) == slug else None
        nxt = (
            self.records[i + 1]
            if i + 1 < len(self.records) and self.slug_of(self.records[i + 1]) == slug
            else None
        )
        return prev, nxt

    # --- search ------------------------------------------------------------------------------

    def values(self, attr: str) -> list[str]:
        """Distinct non-empty values of a record attribute, for filter menus."""
        vals: set[str] = set()
        for r in self.records:
            v = getattr(r, attr)
            if isinstance(v, list):
                vals.update(str(getattr(x, "value", x)) for x in v)
            elif v:
                vals.add(str(v))
        return sorted(vals, key=str.lower)

    def search(self, q: Query) -> list[FormRecord]:
        """Records matching every filter. Free text matches all its words anywhere in a record
        (id, ware, shape, description, attributes, origin, contents, cross-references); a text
        that resolves as a reference ('Hayes 50B', 'Keay 25B') puts those records first."""
        words = [w for w in re.split(r"\s+", q.q.lower().strip()) if w]
        first: list[FormRecord] = []
        if q.q.strip():
            link = self.resolve(q.q)
            if link.match in ("exact", "partial"):
                first = link.targets
        out = [r for r in self.records if self._filters(r, q) and self._text(r, words)]
        if first:
            keep = {r.id for r in out} | {r.id for r in first if self._filters(r, q)}
            lead = [r for r in first if r.id in keep]
            seen = {r.id for r in lead}
            out = lead + [r for r in self.records if r.id in keep and r.id not in seen]
        return out

    def _filters(self, r: FormRecord, q: Query) -> bool:
        if q.source and self.slug_of(r) != q.source:
            return False
        if q.ware and r.ware != q.ware:
            return False
        if q.vessel_class and r.vessel_class != q.vessel_class:
            return False
        if q.part and q.part not in {p.value for p in r.part_types}:
            return False
        if q.origin and q.origin.lower() not in (r.origin or "").lower():
            return False
        if q.archetype and q.archetype not in r.archetype_ids:
            return False
        if q.corrected and not r.corrections:
            return False
        dated = r.date_start is not None or r.date_end is not None
        if q.undated and dated:
            return False
        if q.date_from is not None or q.date_to is not None:
            if not dated:
                return False
            start = r.date_start if r.date_start is not None else r.date_end
            end = r.date_end if r.date_end is not None else r.date_start
            assert start is not None and end is not None
            if q.date_to is not None and start > q.date_to:
                return False
            if q.date_from is not None and end < q.date_from:
                return False
        return True

    @staticmethod
    def _text(r: FormRecord, words: list[str]) -> bool:
        if not words:
            return True
        hay = " ".join(
            [r.id, r.ware, r.vessel_class, r.description, r.origin or "", r.contents or "",
             *r.cross_refs, *(f"{k} {v}" for k, v in r.attributes.items())]
        ).lower()
        return all(w in hay for w in words)
