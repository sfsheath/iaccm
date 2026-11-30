"""Hayes 1972 — deterministic clean-up (loaded by iaccm.ingest.source_rules).

Hayes is ingested by PDF page (profile offset 0, no text layer to probe), which leaves the PDF page
number in ``page_printed``; ``record`` stores the page actually printed in the book, so a citation
("Hayes 1972, 112") is right, and canonicalizes the form id (``hayes_form_id``).
"""

from __future__ import annotations

import re

from iaccm.catalog.models import FormRecord

PRINTED_OFFSET = 26  # PDF page − 26 = printed page (checked at printed 14, 112, 210, 324)

# 'Form 12.1' / 'Form 171.51': a specimen (catalogue "no. 1") read as a form → its form.
_SPECIMEN = re.compile(r"^(.*\bForm \d+[A-Z]?)\.\d+$")
# 'Form 3 Type F' (sub-type spelled out) → 'Form 3F', Hayes's own way of writing it.
_TYPE = re.compile(r"^(.*\bForm \d+)\s+Type\s+([A-Z])$")
# 'Form 70var' / 'Form 91variant' / 'Form 104 variant' → 'Form 70 var.' (one spelling)
_VARIANT = re.compile(r"^(.*\bForm \d+[A-Z]?)\s*var(?:iant)?\.?$", re.IGNORECASE)


def hayes_form_id(form_id: str) -> str:
    """Canonical Hayes id: specimen numbers fold into their form; spelled-out sub-types are
    written as Hayes writes them; 'variant' has one spelling. Anything else is left as printed."""
    if m := _SPECIMEN.match(form_id):
        return m.group(1)
    if m := _TYPE.match(form_id):
        return f"{m.group(1)}{m.group(2)}"
    if m := _VARIANT.match(form_id):
        return f"{m.group(1)} var."
    return form_id


def record(rec: FormRecord) -> FormRecord:
    rec = rec.model_copy(update={"id": hayes_form_id(rec.id)})
    src = rec.source
    if src is None or src.page_pdf is None:
        return rec
    printed = src.page_pdf - PRINTED_OFFSET
    return rec.model_copy(update={"source": src.model_copy(update={"page_printed": printed})})
