"""Deterministic per-book clean-up applied to every extracted record (``SourceProfile.rules``).

The model reports what is printed; facts that follow mechanically from it are fixed in code, where
they are exact and testable, instead of in the prompt (where a model drifts: 'Keay IA' on one page,
'Keay I A' on the next; Mauretania judged 'non-African'). Pilot runs show which rules a book needs;
record them in its dossier (docs/sources/<slug>.md).
"""

from __future__ import annotations

import re
from collections.abc import Callable

from ..catalog.models import FormRecord

_ROMAN = re.compile(r"M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})")


def _split_roman(tok: str) -> tuple[str, str] | None:
    """Longest valid Roman-numeral prefix of ``tok`` and the rest ('XIIIC' → 'XIII', 'C')."""
    for n in range(len(tok), 0, -1):
        if _ROMAN.fullmatch(tok[:n]):
            return tok[:n], tok[n:]
    return None


def keay_form_id(form_id: str) -> str:
    """Canonical Keay id: 'Keay <Roman>[ bis][ <letter>[.<n>]][ sim.|misc.|var. <n>]'.

    'Keay IA' / 'TYPE IA' / 'Keay I Variant A' → 'Keay I A'; 'XXIIIBis' → 'Keay XXIII bis';
    'LIV/Bis Var. A' → 'Keay LIV bis A'; 'XXV Z/1' → 'Keay XXV Z.1'; 'III A Sim.' / 'III Similar
    to IIIA' → 'Keay III A sim.'; 'XXV Var. 2' → 'Keay XXV var. 2'. Anything else (e.g.
    'Keay III/V', 'Keay Dressel 7-11') is left as printed for review."""
    s = re.sub(r"(?i)^\s*(keay\s+)?(type\s+)?", "", form_id).strip()
    m = re.match(r"([IVXLCDM]+)(.*)$", s)
    split = _split_roman(m.group(1)) if m else None
    if not m or split is None:
        return form_id.strip()
    num, rest = split[0], (split[1] + m.group(2)).strip()

    bis = bool(re.match(r"(?i)/?\s*bis\b", rest))
    rest = re.sub(r"(?i)^/?\s*bis\b", "", rest).strip()
    sim = bool(re.search(r"(?i)\bsim(ilar)?\b\.?", rest))
    if sim:
        to = re.search(r"(?i)similar to\s+[IVXLC]+\s*([A-Z])\b", rest)
        rest = re.sub(r"(?i)\s*\bsim(ilar)?\b\.?(\s*to\s+[IVXLC]+\s*[A-Z]?)?", "", rest).strip()
        if to and not rest:
            rest = to.group(1)
    misc = bool(re.fullmatch(r"(?i)misc\.?", rest))
    if misc:
        rest = ""
    numvar = re.fullmatch(r"(?i)var(?:iant)?\.?\s*(\d+)", rest)
    rest = re.sub(r"(?i)\bvar(?:iant)?\.?\s+(?=[A-Z]\b)", "", rest).strip()
    rest = re.sub(r"([A-Za-z])/(\d)", r"\1.\2", rest)

    out = f"Keay {num}" + (" bis" if bis else "")
    if numvar:
        return f"{out} var. {numvar.group(1)}"
    if rest:
        letter = re.fullmatch(r"([A-Za-z])((?:\.\d+)*)", rest)
        if not letter:
            return form_id.strip()
        out += f" {letter.group(1).upper()}{letter.group(2)}"
    return out + (" sim." if sim else "") + (" misc." if misc else "")


# Origin → DICOCER amphora ware code. First match wins; order matters (specific before general).
_ORIGIN_WARE: list[tuple[str, str]] = [
    (r"baetic|southern spain|andalu|guadalquivir|cadiz|cádiz", "A-BET"),
    (r"lusitan|portugal", "A-LUS"),
    # Keay's finds are Catalan: "local" production means the Tarraconensis
    (r"tarracon|catalu|catalon|\blocal\b", "A-TAR"),
    (r"\bgaul|gallia|narbonens", "A-GAUL"),
    (r"ital|sicil|calabri|campani|apulia", "A-ITI"),
    (r"east|aegean|\bkos\b|rhod|samos|asia minor|cilicia|cyprus|levant|palestin|syria|gaza"
     r"|egypt|byzanti|\bgreek|greece", "A-ORI"),
    (r"africa|mauretan|tripolitan|byzacen|zeugitan|numid|tunis|algeri|libya|morocc|carthag"
     r"|nabeul|neapolis|sahel|hadrumet|sullect|leptis|salakta|thaenae|caesarea", "A-AFR"),
]


def amphora_ware_from_origin(origin: str | None, default: str) -> str:
    if not origin:
        return default
    o = origin.lower()
    if re.search(r"not known|unknown|not certain|uncertain", o):
        return default
    for pat, ware in _ORIGIN_WARE:
        if re.search(pat, o):
            return ware
    return "A-ROM"


# Another typology's name printed after the Keay type ('Keay VI Africana IIC'): the Keay type is
# the identity; the other name is an equivalence and belongs in cross_refs (concordance, not id).
_OTHER_TYPOLOGY = re.compile(
    r"(?i)^(Keay [IVXLCDM]+(?: bis)?(?: [A-Z](?:\.\d+)*)?)\s+"
    r"((?:Africana|Africano|Dressel|Beltr[aá]n|Almagro|Ostia|Lamboglia|Pascual|Tripolitana)\b.*)$"
)


def _keay(rec: FormRecord) -> FormRecord:
    rid, refs = keay_form_id(rec.id), list(rec.cross_refs)
    m = _OTHER_TYPOLOGY.match(rid)
    if m:
        rid = keay_form_id(m.group(1))
        if m.group(2) not in refs:
            refs.append(m.group(2))
    return rec.model_copy(update={
        "id": rid,
        "ware": amphora_ware_from_origin(rec.origin, "A-AFR"),
        "cross_refs": refs,
    })


def _keay_inherit(recs: list[FormRecord]) -> list[FormRecord]:
    """A variant whose own pages state no origin ('Keay XIII C', drawn only on an overview plate)
    takes the ware of its type ('Keay XIII', Baetica in the summary table)."""
    by_id = {r.id: r for r in recs}
    out = []
    for r in recs:
        m = re.match(r"(Keay [IVXLCDM]+)( bis)?\b", r.id)
        # nearest parent first: 'Keay LIV bis A' → 'Keay LIV bis', else 'Keay LIV'
        base = None
        if m:
            base = by_id.get(m.group(0)) if m.group(2) and m.group(0) != r.id else None
            base = base or by_id.get(m.group(1))
        if r.origin is None and base is not None and base is not r and base.origin:
            r = r.model_copy(update={"ware": base.ware})
        out.append(r)
    return out


HAYES_PRINTED_OFFSET = 26  # PDF page − 26 = printed page (checked at printed 14, 112, 210, 324)

# 'Form 12.1' / 'Form 171.51': a specimen (catalogue "no. 1") read as a form → its form.
_HAYES_SPECIMEN = re.compile(r"^(.*\bForm \d+[A-Z]?)\.\d+$")
# 'Form 3 Type F' (sub-type spelled out) → 'Form 3F', Hayes's own way of writing it.
_HAYES_TYPE = re.compile(r"^(.*\bForm \d+)\s+Type\s+([A-Z])$")


def hayes_form_id(form_id: str) -> str:
    """Canonical Hayes id: specimen numbers fold into their form; spelled-out sub-types are
    written as Hayes writes them. Anything else is left as printed."""
    if m := _HAYES_SPECIMEN.match(form_id):
        return m.group(1)
    if m := _HAYES_TYPE.match(form_id):
        return f"{m.group(1)}{m.group(2)}"
    return form_id


def _hayes(rec: FormRecord) -> FormRecord:
    """Hayes is ingested by PDF page (profile offset 0, no text layer to probe), which left the
    PDF page number in ``page_printed``. Record the page actually printed in the book, so a
    citation ("Hayes 1972, 112") is right; and canonicalize the form id (``hayes_form_id``)."""
    rec = rec.model_copy(update={"id": hayes_form_id(rec.id)})
    src = rec.source
    if src is None or src.page_pdf is None:
        return rec
    printed = src.page_pdf - HAYES_PRINTED_OFFSET
    return rec.model_copy(update={"source": src.model_copy(update={"page_printed": printed})})


RULES: dict[str, Callable[[FormRecord], FormRecord]] = {"keay": _keay, "hayes": _hayes}
# Rules that need the whole book at once; applied after merging (iaccm hpc fetch / compare).
GROUP_RULES: dict[str, Callable[[list[FormRecord]], list[FormRecord]]] = {"keay": _keay_inherit}


def apply_book_rules(name: str | None, recs: list[FormRecord]) -> list[FormRecord]:
    """Apply a book's per-record rule, merge records that now share an id (field union), then its
    whole-book rule. Idempotent: running it twice gives the same records."""
    rules = get_rules(name)
    if rules is None:
        return recs
    out: dict[str, FormRecord] = {}
    for r in map(rules, recs):
        out[r.id] = out[r.id].union(r) if r.id in out else r
    group = GROUP_RULES.get(name or "")
    return group(list(out.values())) if group else list(out.values())


def get_rules(name: str | None) -> Callable[[FormRecord], FormRecord] | None:
    if name is None:
        return None
    try:
        return RULES[name]
    except KeyError:
        raise KeyError(f"unknown source rules {name!r}; known: {', '.join(RULES)}") from None
