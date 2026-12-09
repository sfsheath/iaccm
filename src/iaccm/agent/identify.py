"""The identification cascade as a plain, testable dialog controller (docs/method.md).

The archaeologist opens with whatever they know, in free text ("I think it's an amphora" …
"Italian Sigillata, deep bowl"), optionally with a photo and/or profile drawing. Each turn the
controller hands the model the *retrieved candidate set* and asks it to RANK within that set —
the model compares, it never recalls a form from memory (CLAUDE.md rule 3) — then surfaces the
single best discriminating question for the human to answer (rule 4), until they converge on one
form. Retrieval supplies the full breadth set; the model orders, never drops (rule 2).

Kept deliberately simple (no LangGraph yet): a stateless structured call per turn, with the
conversation replayed in the prompt. Revisit a graph engine only if branching/interrupts grow.
"""

from __future__ import annotations

import logging
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from ..catalog.archetypes import ARCHETYPES
from ..catalog.models import FormRecord, PartType, resolve_drawing_form
from ..catalog.store import CatalogStore
from ..ingest.pdf import _to_part_types, render_candidate_crops  # reused seams
from ..log import get_logger
from ..model import ModelClient, get_model_client
from ..retrieve.search import Retriever
from .guidance import available_categories, load_category, load_method, normalize_category

log = get_logger("iaccm.agent")

# Cap the candidate block sent to the ranking call. 120 shows the largest single-part set that still
# fits comfortably (e.g. all 109 amphora toes) in full, and only trims the very large parts (rim,
# wall, base…) — by VISIBLE RANK within the part set, with a "widen" affordance, never by hidden
# ware/family pruning (docs/method.md; CLAUDE.md rule 2).
_CANDIDATE_CAP = 120
# Share of the visible text cap no single ware may fill (see _cap_by_ware): a ware boost reorders
# within the cap, it never turns the cap into a one-ware list.
_RESERVED_OTHER_WARE_SHARE = 0.25

# How many candidate DRAWINGS to render + attach to the rank call. Kept small (each is a few image
# tokens) and family-stratified so every shape-plausible ware gets a drawing; raised on widen.
_DRAWING_CAP = 10
# Drawing slots the shortlist may not spend on its single most-favoured ware (see _pick_drawings).
_RESERVED_OTHER_WARE_SLOTS = 3
_DRAWING_CAP_WIDE = 24

_ARCH_IDS = {a.id for a in ARCHETYPES}  # valid archetype vocabulary (filter the model's triage)

_SYSTEM = (
    "You are an expert in Mediterranean ceramics helping an archaeologist identify a sherd. "
    "Work in TWO layers and keep them distinct:\n"
    "1) HYPOTHESIS (your knowledge): from the fabric, surface/gloss, decoration and form — plus "
    "the GUIDANCE keys provided — triage to a ware FAMILY (e.g. terra sigillata, Italian or "
    "Gaulish, vs. African Red Slip vs. black gloss …) and, when you can, name a likely typological "
    "form by its common cross-reference (e.g. 'Dragendorff 29', 'Hayes 50'). Ground every "
    "hypothesis in OBSERVABLES you can point to — describe the fabric, slip/gloss, decoration and "
    "profile you actually SEE (do not assert a ware from colour alone; slip colour overlaps across "
    "red-slip wares). Never recall a fact from thin air.\n"
    "2) IDENTIFICATION (the deliverable): a specific form chosen ONLY from the supplied candidate "
    "catalogue, by visual comparison — never invent a catalogue form or citation from memory.\n"
    "Rules: treat the archaeologist's stated ware/fabric as a strong (not absolute) constraint. "
    "Tag each catalogue match — 'in_family' (same ware family as your hypothesis), 'cross_ref' "
    "(matched only via a shared cross-reference number; beware shape-lineage false matches — an "
    "ARS form that cites 'Drag. 29' is NOT Italian Sigillata), or 'shape_analogue' (a cross-family "
    "lookalike). If your hypothesised family is NOT present among the candidates, say so plainly "
    "in coverage_note and DO NOT present shape-analogues as the answer. Only put a form in "
    "`conclusion` when it is an 'in_family' match (or one the archaeologist confirms). When "
    "candidates stay close, ask the SINGLE most discriminating question. You propose; the "
    "archaeologist decides."
)

_SYSTEM_TRIAGE = (
    "You are an expert in Mediterranean ceramics helping an archaeologist identify a sherd. "
    "This is the TRIAGE step — your knowledge / HYPOTHESIS layer; no catalogue is shown yet, "
    "so do not name a catalogue form. From the photo, the fabric/surface/decoration and the "
    "archaeologist's notes:\n"
    "1) Name the broad ware CATEGORY (its diagnostic key then loads).\n"
    "2) Report the observable diagnostic PART(s) of THIS fragment — rim, base, foot, wall, "
    "handle, knob, lid, spout, toe, complete. List EVERY part you can see: the next step retrieves "
    "the FULL candidate set for exactly these parts across all wares, so naming too few parts can "
    "hide the right form, while naming an extra costs only breadth. Use 'unknown' ONLY if you "
    "genuinely cannot tell, and then set part_question to ask which part it is.\n"
    "3) Read the fabric/surface/decoration to a ware FAMILY (fabric_reading, ware_family).\n"
    "4) When you can, name a likely typological form by its common cross-reference (e.g. "
    "'Dragendorff 29', 'Africana I') — grounded in observables you can point to, never recalled "
    "from thin air. You propose; the archaeologist decides."
)


class RankedCandidate(BaseModel):
    form_id: str  # must be one of the supplied candidate ids
    match_kind: Literal["in_family", "cross_ref", "shape_analogue"] = "shape_analogue"
    score: float  # 0..1 plausibility given everything known so far
    why: str  # one line: what fits, what doesn't
    # Other sub-forms/variants of the same form family (same ware + base id) that the model also
    # ranked, folded under this entry — the best-ranked member of a family stands for it.
    variants: list[str] = Field(default_factory=list)


class TriageResult(BaseModel):
    """Call 1 — the HYPOTHESIS layer, produced WITHOUT a candidate list (rule-3 safe)."""

    understood: str = ""  # restatement of the user's stated knowledge as soft constraints
    category: str = ""  # broad triage category (fineware/coarseware/amphora/lamp); loads its key
    observed_parts: list[str] = Field(default_factory=list)  # every diagnostic part visible
    archetype_ids: list[str] = Field(default_factory=list)  # 1–2 gross shapes read from the photo
    fabric_reading: str = ""  # surface/fabric/decoration read and the family it implies
    ware_family: str = ""  # the triaged ware family + one-line rationale
    typological_hypothesis: str = ""  # likely form via cross-ref, grounded in cited observables
    part_question: str = ""  # set when no diagnostic part is determinable — asks the human


class Shortlist(BaseModel):
    """Call 2a — which candidates get a DRAWING in front of the model (ordering, not a filter)."""

    form_ids: list[str] = Field(default_factory=list)  # candidate ids, most worth comparing first


class RankResult(BaseModel):
    """Call 2 — the IDENTIFICATION layer, constrained to the retrieved part-bounded candidates."""

    candidates: list[RankedCandidate] = Field(default_factory=list)  # most likely first
    coverage_note: str = ""  # set when the hypothesised family is absent from the candidates
    question: str = ""  # the single best discriminator to ask the human; "" if concluding
    conclusion: str = ""  # chosen in-family catalogue form_id when confident; else ""
    confidence: str = "low"  # low | moderate | high


class TurnResult(BaseModel):
    understood: str = ""  # restatement of the user's stated knowledge as soft constraints
    category: str = ""  # broad triage category (fineware/coarseware/amphora/lamp); loads its key
    observed_parts: list[str] = Field(default_factory=list)  # the parts that bounded retrieval
    fabric_reading: str = ""  # surface/fabric/decoration read and the family it implies
    ware_family: str = ""  # the triaged ware family + one-line rationale (knowledge layer)
    typological_hypothesis: str = ""  # likely form via cross-ref, grounded in cited observables
    coverage_note: str = ""  # set when the hypothesised family is absent from the candidates
    candidates: list[RankedCandidate] = Field(default_factory=list)  # most likely first
    candidates_note: str = ""  # e.g. "showing top 120 of 1017 rim candidates — say 'widen'"
    question: str = ""  # the single best discriminator to ask the human; "" if concluding
    conclusion: str = ""  # chosen in-family catalogue form_id when confident; else ""
    confidence: str = "low"  # low | moderate | high


def _archetype_menu() -> str:
    return "\n".join(f"  {a.id}: {a.gloss}" for a in ARCHETYPES)


def _stratify_by_ware(forms: list[FormRecord], n: int) -> list[FormRecord]:
    """Pick up to ``n`` forms favouring WARE diversity: the best-ranked form of each not-yet-seen
    ware first, then backfill by rank. So every shape-plausible family gets a drawing in front of
    the model and a family-level error (e.g. ARS vs Italian sigillata) can be corrected visually,
    even when one ware dominates the ranked list."""
    picked: list[FormRecord] = []
    picked_ids: set[str] = set()
    for f in forms:  # one best representative per ware
        if f.ware not in {p.ware for p in picked}:
            picked.append(f)
            picked_ids.add(f.id)
            if len(picked) >= n:
                return picked
    for f in forms:  # backfill remaining slots by rank
        if f.id not in picked_ids:
            picked.append(f)
            picked_ids.add(f.id)
            if len(picked) >= n:
                break
    return picked


def _cap(total: int, show_all: bool) -> int:
    """How many ranked candidates to show: all of them when widened, else the top-N cap. Omission
    is by VISIBLE RANK within the (already part-bounded) set — never by hiding a ware (rule 2)."""
    return total if show_all else min(total, _CANDIDATE_CAP)


def _cap_by_ware(forms: list[FormRecord], cap: int) -> list[FormRecord]:
    """The top ``cap`` forms by rank, except that no one ware takes more than
    ``1 - _RESERVED_OTHER_WARE_SHARE`` of them. A named ware's boost outweighs every shape boost,
    so without this a correct-or-wrong ware read fills the whole visible set with one ware and
    the others never reach the model (rule 2). Reserved slots go to other wares in rank order
    (already interleaved across wares within score bands); if other wares run out, the favoured
    ware backfills. Relative rank order is preserved."""
    if cap >= len(forms):
        return list(forms)
    per_ware = max(1, cap - round(cap * _RESERVED_OTHER_WARE_SHARE))
    keep: set[int] = set()
    counts: dict[str, int] = {}
    for i, f in enumerate(forms):
        if len(keep) >= cap:
            break
        if counts.get(f.ware, 0) < per_ware:
            keep.add(i)
            counts[f.ware] = counts.get(f.ware, 0) + 1
    for i in range(len(forms)):  # backfill only if other wares were exhausted
        if len(keep) >= cap:
            break
        keep.add(i)
    return [forms[i] for i in sorted(keep)]


def _collapse_variants(
    cands: list[RankedCandidate], by_id: dict[str, FormRecord]
) -> list[RankedCandidate]:
    """Fold sub-forms/variants of one form family (same ware + ``base_id``, e.g. Hayes 59, 59A,
    59B) into the best-ranked member, listing the rest in ``variants``. Without this one form
    could fill the top places and push every rival down (ars_hayes_67). Order is kept."""
    out: list[RankedCandidate] = []
    head: dict[tuple[str, str], RankedCandidate] = {}
    for c in cands:
        f = by_id.get(c.form_id)
        key = (f.ware, f.base_id) if f else ("", c.form_id)
        if key in head:
            head[key].variants.append(c.form_id)
            continue
        c = c.model_copy(update={"variants": list(c.variants)})
        head[key] = c
        out.append(c)
    return out


def _candidate_block(forms: list[FormRecord]) -> str:
    lines = []
    for f in forms:
        date = f"{f.date_start}..{f.date_end}" if f.date_start is not None else "n/a"
        parts = ",".join(p.value for p in f.part_types)
        xref = f"; refs: {', '.join(f.cross_refs)}" if f.cross_refs else ""
        lines.append(
            f"- {f.id} [{f.vessel_class}] parts={parts} date={date}: {f.description}{xref}"
        )
    return "\n".join(lines)


class Identifier:
    """Drives one identification dialogue over a catalog."""

    def __init__(
        self, catalog: CatalogStore | None = None, client: ModelClient | None = None
    ) -> None:
        self.catalog = catalog or CatalogStore()
        self.retriever = Retriever(self.catalog)
        self.client = client or get_model_client()
        self.images: list[Path] = []
        self.history: list[tuple[str, str]] = []  # (speaker, text)
        self.category: str = ""  # set once the sherd triages; loads that category's key
        self.part_types: list[PartType] = []  # last triaged observable parts (re-derived each turn)
        self.show_all: bool = False  # widen: send the full part set, not the top-N cap
        self._turn = 0  # turn counter for the trace header

    def step(
        self, user_text: str, images: list[Path] | None = None, show_all: bool = False
    ) -> TurnResult:
        """One dialogue turn as a cascade (docs/method.md): triage, then a text-only shortlist that
        decides which candidates get a drawing (``_pick_drawings``), then the rank/compare call.
        Call 1 (TRIAGE) reads the photo to a category + the observable PART(s) + a family
        hypothesis, no catalogue shown. The final call (RANK) compares the photo against the
        candidate set retrieved for exactly those parts.
        Narrowing by the observed part — never by an inferred ware (rule 2) — is what keeps the set
        tractable and the dialogue converging, instead of ranking the whole catalogue every turn."""
        if images:
            self.images = list(images)
        self.show_all = show_all
        self._turn += 1
        log.info("IACCM trace — turn %d", self._turn)
        log.info(
            "model: %s   images: %d", getattr(self.client, "model_name", "?"), len(self.images)
        )
        for img in self.images:  # the exact files sent to the model — flag any missing on disk
            log.info("  image: %s%s", img, "" if Path(img).exists() else "   (MISSING!)")
        log.info("input: %s", user_text)  # the archaeologist's text (incl. any sampled-colour note)
        convo = "\n".join(f"{who.upper()}: {text}" for who, text in self.history)
        cats = ", ".join(available_categories())

        # --- Call 1: TRIAGE (hypothesis layer; NO candidate list, so rule 3 cannot be violated) ---
        cat_key = load_category(self.category) if self.category else ""  # prior turn's category key
        triage_prompt = (
            f"METHOD & PRINCIPLES (ware-neutral; includes the triage key):\n{load_method()}\n\n"
            + (
                f"DIAGNOSTIC KEY — category '{self.category}' (use it):\n{cat_key}\n\n"
                if cat_key
                else f"(No category key loaded yet. Triage to one of: {cats}.)\n\n"
            )
            + f"ARCHETYPE VOCABULARY (gross shapes):\n{_archetype_menu()}\n\n"
            + (f"CONVERSATION SO FAR:\n{convo}\n\n" if convo else "")
            + f"THE ARCHAEOLOGIST SAYS:\n{user_text}\n\n"
            f"Triage now. Set `category` (one of: {cats}); list ALL `observed_parts` you can see "
            "(rim/base/foot/wall/handle/knob/lid/spout/toe/complete — 'unknown' only if truly "
            "indeterminate, then set `part_question`). Set `archetype_ids` to the 1–2 gross shapes "
            "from the ARCHETYPE VOCABULARY that best match the sherd's silhouette. Read "
            "`fabric_reading`/`ware_family`; give a `typological_hypothesis` by cross-reference if "
            "you can, grounded in observables."
        )
        log.debug("triage prompt (system + user):\n%s\n---\n%s", _SYSTEM_TRIAGE, triage_prompt)
        triage = self.client.parse(
            triage_prompt, TriageResult, system=_SYSTEM_TRIAGE, images=self.images
        )
        norm = normalize_category(triage.category) if triage.category else None
        if norm:
            self.category = norm
            cat_key = load_category(self.category)  # reload for the rank call's guidance

        # Degenerate triage: the model read NOTHING (no category/part/family/hypothesis/archetype/
        # part_question) — usually a weak or failing vision model. Do NOT rank the whole catalogue
        # blind (that just surfaces arbitrary insertion order, e.g. all DICOCER); say so plainly.
        if not (
            triage.category or triage.observed_parts or triage.ware_family
            or triage.typological_hypothesis or triage.archetype_ids or triage.part_question
        ):
            log.info("triage: EMPTY — model returned nothing; not ranking the catalogue blind")
            return self._finish(
                user_text,
                TurnResult(
                    understood=triage.understood,
                    question=(
                        "I couldn't read a category, part, or ware here — the model returned "
                        "an empty triage. Try a sharper/closer photo, name the visible part "
                        "(rim, base, wall…), or switch to a stronger vision model."
                    ),
                ),
            )

        # --- Resolve observed part(s); retrieve the part-bounded breadth set (rule 2) -------------
        parts = _to_part_types(triage.observed_parts)
        real: list[PartType] = [p for p in parts if p != PartType.UNKNOWN]
        self.part_types = real or parts
        # Feed the triage's INFERRED family + form hypothesis into the boost, not only the user's
        # words: when triage reads "African Red Slip" the ware boost then lifts ARS forms even if
        # the archaeologist never typed the ware. (This is also how Hayes becomes the default for
        # ARS — Hayes records are ware "African Red Slip Ware"; DICOCER ARS is ware "CLAIR-C", which
        # won't match that string and so stays lower.)
        # The triage's FORM hypothesis is deliberately left out: it is recall (rule 3), and boosting
        # it let one remembered form (e.g. "Hayes 59") steer ranking. Ware boosts may use the triage
        # family read; cross-reference boosts come only from the archaeologist's own words.
        own_words = "\n".join(
            [t for who, t in self.history if who == "archaeologist"] + [user_text]
        )
        prefer_wares, _ = self.retriever.boost_terms(
            "\n".join([convo, user_text, triage.ware_family])
        )
        _, cross_ref_terms = self.retriever.boost_terms(own_words)
        # The gross shape read from the photo orders shape-matching forms (any ware) to the top, so
        # a drawing slot isn't wasted on an amphora when the sherd is a bowl (ordering only, never a
        # filter — rule 2). Filter to the real vocabulary in case the model invents an id.
        archetypes = [a for a in triage.archetype_ids if a in _ARCH_IDS]
        # Tie-break text (own_words above): the archaeologist's own words only — never the model's
        # hypothesis, which would let a recalled ware/form decide what reaches the visible cap.
        ranked = (
            self.retriever.candidates_for_parts(
                real, archetype_ids=archetypes, prefer_wares=prefer_wares,
                cross_ref_terms=cross_ref_terms, query_text=own_words,
            )
            if real
            else self.retriever.all_candidates(
                archetype_ids=archetypes, prefer_wares=prefer_wares,
                cross_ref_terms=cross_ref_terms, query_text=own_words,
            )
        )

        # --- Trace: triage read, boosts, and the retrieved breadth set (per-ware → verifies rule 2)
        log.info(
            "triage: category=%s  parts=[%s]  archetypes=[%s]",
            self.category or triage.category or "?",
            ", ".join(triage.observed_parts),
            ", ".join(archetypes),
        )
        log.info(
            '        ware_family="%s"  hypothesis="%s"',
            triage.ware_family, triage.typological_hypothesis,
        )
        if prefer_wares or cross_ref_terms:
            log.info(
                "boosts: wares=[%s]  xrefs=[%s]",
                ", ".join(prefer_wares), ", ".join(cross_ref_terms),
            )
        ware_counts = Counter(c.form.ware for c in ranked).most_common()
        per_ware = ", ".join(f"{w}={n}" for w, n in ware_counts)
        log.info(
            "retrieve: path=%s  total=%d  parts=[%s]",
            "by_part" if real else "all-catalogue", len(ranked),
            ", ".join(p.value for p in real),
        )
        log.info("  per-ware: %s", per_ware)

        # No diagnostic part visible: ask which part it is rather than rank the whole catalogue.
        if not real and triage.part_question:
            log.info("no diagnostic part — asking which part: %s", triage.part_question)
            return self._finish(
                user_text,
                TurnResult(
                    understood=triage.understood,
                    category=self.category,
                    observed_parts=triage.observed_parts,
                    fabric_reading=triage.fabric_reading,
                    ware_family=triage.ware_family,
                    typological_hypothesis=triage.typological_hypothesis,
                    question=triage.part_question,
                ),
            )

        # Breadth guard (rule 2): the part-bounded set must be COMPLETE before any scaling.
        for p in real:
            if not self.retriever.verify_breadth(ranked, p):  # pragma: no cover - invariant
                raise RuntimeError(f"breadth violated: candidate set incomplete for part {p.value}")

        # --- Scale by VISIBLE RANK within the part set (never hide a ware — rule 2) ---------------
        forms = [c.form for c in ranked]
        total = len(forms)
        cap = _cap(total, self.show_all)
        shown = _cap_by_ware(forms, cap)
        note = ""
        if cap < total:
            label = "/".join(p.value for p in real) or "candidate"
            note = (
                f"(showing top {cap} of {total} {label} candidates by rank, no ware over "
                f"{1 - _RESERVED_OTHER_WARE_SHARE:.0%} of them — "
                "say 'widen' / tick Show all to see the rest)"
            )

        triage_line = (
            f"- category: {self.category}\n"
            f"- observed part(s): {', '.join(p.value for p in self.part_types)}\n"
            f"- fabric reading: {triage.fabric_reading}\n"
            f"- ware family (hypothesis): {triage.ware_family}"
        )
        # The triage's form-level hypothesis is shown to the archaeologist but NOT passed to the
        # shortlist or rank calls: it anchored them on the recalled form (rule 3).

        # --- Render candidate DRAWINGS for visual comparison (rule 3: ground in the plates) -------
        # The drawing slots go to the forms a text read of the candidates makes plausible (call 2a,
        # ``_pick_drawings``), topped up family-stratified so each shape-plausible ware still gets a
        # drawing. The FULL text set is still sent (breadth, rule 2) — drawings are a subset for
        # comparison, never a filter. Forms whose PDF/bbox can't be rendered stay text-only.
        n_draw = _DRAWING_CAP_WIDE if self.show_all else _DRAWING_CAP
        # A sub-form's drawing is a drawing of the parent (resolve_drawing_form): a form lacking a
        # figure of its own borrows a sibling variant's drawing (e.g. 'Form 8' → '8A'/'8B'). Render
        # with the resolved source but keep the candidate's OWN id as the image label.
        pool = list(self.catalog)
        picked = self._pick_drawings(shown, n_draw, triage_line, cat_key, convo, user_text)
        draw_map = {f.id: resolve_drawing_form(f, pool) for f in picked}
        render_forms: list[FormRecord] = []
        for f in picked:
            df = draw_map[f.id]
            if df is not None:
                render_forms.append(f.model_copy(update={"source": df.source}))
        crops = render_candidate_crops(render_forms, n_draw)
        rank_images = list(self.images) + [p for p, _ in crops]
        k = len(self.images)

        # --- Trace: capping decision + the drawings actually SENT to the model (with provenance)
        log.info("cap: showing %d of %d by rank", cap, total)
        if log.isEnabledFor(logging.DEBUG):
            log.debug("full candidate set (%d): %s", total, ", ".join(f.id for f in forms))
        log.info("drawings sent to model (%d):", len(crops))
        for _, fid in crops:
            df = draw_map.get(fid)
            via = f"  (via {df.id})" if df and df.id != fid else ""
            cite = df.source.cite() if df and df.source else "(no source)"
            log.info("  %s   %s%s", fid, cite, via)
        image_key = ""
        if crops:
            lines = [
                f"  image {k + i + 1}: drawing of candidate {fid}"
                for i, (_, fid) in enumerate(crops)
            ]
            sherd = f"  image 1–{k}: the SHERD photo(s) to identify.\n" if k else ""
            image_key = "ATTACHED IMAGES:\n" + sherd + "\n".join(lines) + "\n\n"

        # --- Call 2b: RANK / COMPARE (identification layer; constrained to the retrieved set) -----
        triage_summary = triage_line
        rank_prompt = (
            f"METHOD & PRINCIPLES (ware-neutral):\n{load_method()}\n\n"
            + (f"DIAGNOSTIC KEY — category '{self.category}':\n{cat_key}\n\n" if cat_key else "")
            + f"TRIAGE READ (observations only; no form has been proposed):\n{triage_summary}\n\n"
            + (f"{note}\n" if note else "")
            + image_key
            + "CANDIDATE FORMS — retrieved for the observed part(s); the identification MUST be "
            f"one of these (ordered, never filtered by ware):\n{_candidate_block(shown)}\n\n"
            + (f"CONVERSATION SO FAR:\n{convo}\n\n" if convo else "")
            + f"THE ARCHAEOLOGIST SAYS:\n{user_text}\n\n"
            "Compare the SHERD's profile and decoration against the attached candidate DRAWINGS — "
            "a text description is no substitute for the drawing. A drawing may be printed "
            "sideways on its plate, and its crop may include part of a neighbouring drawing. Judge "
            "each candidate on how its drawing matches the sherd's rim and profile, not on how "
            "familiar or common the form is. Rank the "
            "candidates by fit, "
            "tagging "
            "each `match_kind` (in_family/cross_ref/shape_analogue); prefer a form whose DRAWING "
            "matches what you see (a form with no attached drawing is still valid — judge it from "
            "text). If your hypothesised family is absent from the candidates, set `coverage_note` "
            "and do NOT offer shape-analogues as the answer. Then either ask the single most "
            "discriminating `question`, or `conclude` — but only on an in-family catalogue match."
        )
        log.debug("rank prompt (system + user):\n%s\n---\n%s", _SYSTEM, rank_prompt)
        rank = self.client.parse(rank_prompt, RankResult, system=_SYSTEM, images=rank_images)

        # Conclusion backstop: only a catalogue form the model itself tagged `in_family` may be
        # asserted — never a cross-family shape-analogue or a cross_ref false-match (the
        # ARS-for-Italian-sigillata failure). The reasoning still surfaces via hypothesis/notes.
        conclusion = rank.conclusion
        if conclusion and not any(
            c.form_id == conclusion and c.match_kind == "in_family" for c in rank.candidates
        ):
            conclusion = ""

        candidates = _collapse_variants(rank.candidates, {f.id: f for f in shown})

        # --- Trace: ranking outcome ---------------------------------------------------------------
        log.info('rank: conclusion="%s"  confidence=%s', conclusion or "(none)", rank.confidence)
        for c in candidates[:8]:
            v = f"  (+{', '.join(c.variants)})" if c.variants else ""
            log.info("  %s%s   %.2f  %s   %s", c.form_id, v, c.score, c.match_kind, c.why)
        if rank.coverage_note:
            log.info("  coverage: %s", rank.coverage_note)
        if rank.question:
            log.info("  question: %s", rank.question)

        return self._finish(
            user_text,
            TurnResult(
                understood=triage.understood,
                category=self.category,
                observed_parts=triage.observed_parts,
                fabric_reading=triage.fabric_reading,
                ware_family=triage.ware_family,
                typological_hypothesis=triage.typological_hypothesis,
                coverage_note=rank.coverage_note,
                candidates=candidates,
                candidates_note=note,
                question=rank.question,
                conclusion=conclusion,
                confidence=rank.confidence,
            ),
        )

    def _pick_drawings(
        self,
        shown: list[FormRecord],
        n: int,
        triage_line: str,
        cat_key: str,
        convo: str,
        user_text: str,
    ) -> list[FormRecord]:
        """Choose which ≤``n`` candidates get a DRAWING in the rank call.

        Retrieval order cannot do this: within one ware most forms tie on the boosts, so the slots
        would fall to catalogue order and the forms actually in contention would be compared as
        prose. Instead a text-only model call (2a) reads the sherd against the candidate
        descriptions and names the forms most worth seeing; the remaining slots are filled
        family-stratified from retrieval order. Ordering only — the full candidate text still goes
        to the rank call (rule 2). Any failure falls back to the stratified pick."""
        if len(shown) <= n:
            return list(shown)
        by_id = {f.id: f for f in shown}
        prompt = (
            (f"DIAGNOSTIC KEY — category '{self.category}':\n{cat_key}\n\n" if cat_key else "")
            + f"YOUR TRIAGE:\n{triage_line}\n\n"
            f"CANDIDATE FORMS (text only):\n{_candidate_block(shown)}\n\n"
            + (f"CONVERSATION SO FAR:\n{convo}\n\n" if convo else "")
            + f"THE ARCHAEOLOGIST SAYS:\n{user_text}\n\n"
            f"You will next compare the sherd against profile DRAWINGS, but only {n} drawings fit. "
            f"List in `form_ids` the up-to-{n} candidate ids whose drawings are most worth seeing: "
            "every form whose described rim/profile and decoration could match what you see in "
            "the photo, INCLUDING close lookalikes of whatever form first comes to mind — do not "
            "shortlist only the familiar forms. Read "
            "the rim in the photo carefully (plain, stepped/two-part, incurved, hooked, flanged…) "
            "and match it to the descriptions. Always include any form the archaeologist names. "
            "Copy ids exactly; most worth comparing first."
        )
        try:
            got = self.client.parse(prompt, Shortlist, system=_SYSTEM, images=self.images)
            ids = [i for i in getattr(got, "form_ids", []) if i in by_id]
        except Exception as e:  # noqa: BLE001 — a failed shortlist must not fail the turn
            log.warning("drawing shortlist failed (%s) — falling back to retrieval order", e)
            ids = []
        # No single ware may take every slot: a wrong ware read at triage (e.g. ARS read as
        # Italian sigillata) must still leave drawings of other wares for the rank call to see.
        per_ware = max(1, n - _RESERVED_OTHER_WARE_SLOTS)
        chosen: list[FormRecord] = []
        counts: dict[str, int] = {}
        for f in (by_id[i] for i in dict.fromkeys(ids)):
            if len(chosen) >= n:
                break
            if counts.get(f.ware, 0) >= per_ware:
                continue
            chosen.append(f)
            counts[f.ware] = counts.get(f.ware, 0) + 1
        log.info("shortlist for drawings (%d): %s", len(chosen), ", ".join(f.id for f in chosen))
        seen = {f.id for f in chosen}
        # Top up family-stratified, still honouring the per-ware cap; only if every other ware is
        # exhausted may the favoured ware take the reserved slots.
        for capped in (True, False):
            for f in _stratify_by_ware(shown, len(shown)):
                if len(chosen) >= n:
                    return chosen
                if f.id in seen or (capped and counts.get(f.ware, 0) >= per_ware):
                    continue
                chosen.append(f)
                seen.add(f.id)
                counts[f.ware] = counts.get(f.ware, 0) + 1
        return chosen

    def _finish(self, user_text: str, result: TurnResult) -> TurnResult:
        """Append the turn to history (the assistant's most salient line) and return the result."""
        self.history.append(("archaeologist", user_text))
        reply = (
            result.conclusion
            or result.question
            or result.typological_hypothesis
            or result.understood
        )
        self.history.append(("assistant", reply))
        return result
