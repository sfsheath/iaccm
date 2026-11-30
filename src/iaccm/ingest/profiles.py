"""Per-source ingest profiles.

DICOCER and Sciallano & Sibella 1994 are the same *genre* (published ceramic typologies) but
idiosyncratic in layout, identity scheme, media and metadata. A ``SourceProfile`` bundles the
scalar knobs (offset, dpi, title) plus a source-specific ``prompt_body`` that describes that book's
layout/identity/metadata conventions. They all sit on top of one shared ``BASE_PROMPT`` that owns
the non-negotiables (breadth-before-depth, paraphrase-don't-copy, archetype tagging, bbox, the
copyright firewall) so every future source inherits them. Adding a third book is a registry entry,
not a fork (CLAUDE.md: "ingest them all").

Keep these concrete: params + a prompt string. No prompt-fragment DSL, no checksum auto-detection —
design discovered from real books, not imagined ones.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from ..catalog.archetypes import ARCHETYPES
from ..catalog.models import PartType


class SourceProfile(BaseModel):
    slug: str  # selector, e.g. "dicocer" | "sciallano-1994"
    short_title: str  # stored on every SourcePointer.short_title
    page_offset: int  # printed page + offset = 1-based PDF page
    dpi: int = 200
    # The render TOPOLOGY — the one thing that ever forks code. "forms-per-page": many forms on a
    # plate (DICOCER). "entry-per-page": one catalogue entry per page, occasionally a spread
    # (Sciallano). "class-window": one entry spanning MULTIPLE pages whose continuation pages carry
    # no identity anchor, so it is rendered as one multi-image call (Peacock & Williams). See
    # ingest/windows.py.
    layout: Literal["forms-per-page", "entry-per-page", "class-window"]
    prompt_body: str  # source-specific layout/identity/metadata instructions
    # class-window only: a regex with ONE integer capture group that locates an entry header on a
    # rendered page's text layer (used to set window boundaries; extraction stays visual). Match is
    # MULTILINE — anchor with ^ so a running-text mention ("see Class 27") is not mistaken for a
    # header. Required when layout == "class-window".
    window_header: str | None = None
    # forms-per-page only: also attach the PREVIOUS page as a context-only image, so a
    # continuation page (no "FORM N" header — e.g. a form's numbered specimen list running over)
    # can be read as part of the entry it continues. Pages are still extracted independently, so
    # concurrency and resume are unchanged; the cost is one extra image per call.
    prev_page_context: bool = False
    # Whether the stored id is "<ware> <form_id>" (default) or just the form_id. Off when the ware
    # is decided per TYPE from evidence that only some pages carry (Keay: origin stated on text and
    # table pages, not on figures) — a ware in the id would split one type into several records.
    id_with_ware: bool = True
    # Ware for a form whose page states none (and no --ware override applies).
    default_ware: str | None = None
    # Deterministic clean-up applied to every extracted record (ingest/source_rules.py: RULES).
    rules: str | None = None


def _archetype_menu() -> str:
    return "\n".join(f"  {a.id}: {a.name} — {a.gloss}" for a in ARCHETYPES)


# Non-negotiables shared by every source. {layout_body} is the per-profile section; the page
# context (title + printed page) is appended last by build_prompt().
BASE_PROMPT = """You are cataloguing the published ceramic typology "{short_title}" \
(printed page {printed_page}). The page image is attached.

Breadth is critical (this is the project's first rule): enumerate EVERY distinct published form
relevant to this page — never skip one and never merge two forms into one. A missed form becomes
an unfindable candidate later.

Copyright: return FACTS ONLY. Paraphrase diagnostic features IN YOUR OWN WORDS — never copy the
book's sentences verbatim. We store pointers and facts, never page content.

{layout_body}

For each form return:
- ware: see the layout note above.
- form_id: see the layout note above.
- vessel_class: the shape word(s) exactly as printed in the book's own language (do not translate \
yourself — it is canonicalized to English downstream).
- part_types: zero or more of: {part_values}.
- description: a SHORT paraphrase of the diagnostic features (rim, wall, base, decoration).
- origin / contents: production origin/region and transported product if the page states them
  (e.g. origin "Baetica", contents "wine"); else null.
- date_start / date_end: years if given (negative = BCE), else null.
- cross_refs: any printed equivalences to OTHER typologies (e.g. "Hayes 50B", "Lamboglia 40").
- archetype_ids: the 1–2 closest gross-shape archetypes from this controlled vocabulary:
{archetype_menu}
- figure_label / item_label: the printed plate/figure label and the item number on it, if shown.
- bbox: if this form's PROFILE DRAWING appears on this page, a tight normalized box
  [x0,y0,x1,y1] (0–1, origin top-left) around just that drawing; null if it is only described.
"""


_DICOCER_BODY = """This page is a typology plate: it may carry MANY distinct numbered forms, \
grouped under a running ware header.
- ware: the running ware/header on the page (e.g. "CLAIR-C").
- form_id: the printed catalogue number exactly as shown (e.g. "Dn 9.11", "16")."""


_SCIALLANO_BODY = """This page is one catalogue entry: ONE named amphora type per page (a few span \
two pages — use the same id on both so they merge). Some pages are section dividers or photo-only \
spreads with no new type — return no forms for those.
- ware: the production-region / cultural family, in French as the book groups them, e.g.
  "Amphore italique", "Amphore gauloise", "Amphore de Bétique", "Amphore africaine",
  "Amphore grecque", "Amphore orientale". This is the coarse retrieval axis; the finer place goes
  in `origin`.
- form_id: the canonical type NAME as printed and as specialists cite it — e.g. "Dressel 1A",
  "Gauloise 4", "Pascual 1", "Beltrán IIB", "Africaine II", "Late Roman 1". This book has no
  catalogue numbers; the name IS the identity.
- part_types: whole amphorae are rarely found whole — users photograph a sherd. Tag EVERY \
diagnostic part the drawing shows (rim, handle, toe, wall) AND `complete`, so a rim/toe/handle \
sherd still retrieves this type. Do not tag `complete` alone.
- The metadata box gives origin (Origine), contents (Produit transporté) and date range (Époque
  de circulation) — read them into `origin` / `contents` / `date_start` / `date_end`.
- The row of small drawings at the bottom are dated provenance VARIANTS of the same type — \
summarize them in `description` (with their dates if useful); do NOT emit them as separate forms.
- figure_label: the type title printed at the top of the entry (the robust locator for this book).
- bbox: the main large profile drawing near the top of the entry."""


_PEACOCK_BODY = """The attached images are ONE catalogue entry (a "class") of this book, spanning \
one or more pages. The FIRST image carries the entry header "CLASS N (...)"; later images are its \
continuation (sections ORIGIN, OCCURRENCE, PRINCIPAL CONTENT, DATE RANGE, FABRIC) and its profile \
drawing. The continuation pages do NOT repeat the class number, so use the header to fix identity.
Return EXACTLY ONE form: the class named in the "CLASS N" header. The TOP of the first image may \
show the tail of the PREVIOUS class, and the BOTTOM of the last image may show the head of the \
NEXT class — IGNORE both; extract only the named class.
- form_id: the entry number written as "Class N" (e.g. "Class 4"). This IS the identity.
- ware: the broad amphora family the class belongs to (e.g. "Roman amphora"); the specific \
production region goes in `origin`, not here.
- cross_refs: EVERY concordance the entry prints — the equivalent names in other typologies, \
chiefly the ones in the header parentheses (e.g. "Dressel 1B", "Ostia XX", "Camulodunum 181", \
"Callender 1"). These are how specialists cross-cite the type; capture them all.
- description: a SHORT paraphrase of DISTINCTIVE FEATURES (fold in a diagnostic phrase from FABRIC \
or OCCURRENCE if useful). Your own words — never copy the book's sentences.
- origin: the ORIGIN section (production area). contents: the PRINCIPAL CONTENT (transported good).
- date_start / date_end: the DATE RANGE in years (negative = BCE).
- part_types: tag EVERY diagnostic part the profile drawing shows (rim, handle, toe, wall) AND \
`complete`, so a sherd of any part still retrieves this class. Do not tag `complete` alone.
- figure_label: the drawing's printed caption (e.g. "Fig. 29").
- bbox: a tight box around the MAIN profile drawing only.
- bbox_image_index: the 0-based position, among the attached images, of the image the drawing is \
on (first attached image = 0). Required so the citation points at the right page."""


_ETTLINGER_BODY = """This is a two-page SPREAD of the Conspectus catalogue of Italian terra \
sigillata (Arretine). The LEFT page is descriptive text for ONE numbered Form (header "Form N", \
multilingual — German / English / French); the RIGHT page is that Form's plate ("Tafel"), with \
profile drawings of the Form's sub-types and their examples. There is NO usable text layer — read \
everything from the image.

Emit ONE record per TYPE at the X.Y level (e.g. 18.1, 18.2, 18.3) — the typology's \
granularity. The THIRD decimal (18.2.1, 18.2.2 …) marks specific EXAMPLE drawings of a type; do \
NOT emit a record per example. If a Form has no sub-types (only Form N with examples N.1, N.2 …), \
emit a single record with form_id "Conspectus N".
- ware: "Italian terra sigillata".
- form_id: the type number as "Conspectus X.Y" (e.g. "Conspectus 18.2"); this is the identity.
- vessel_class: the English shape word for this type (cup, bowl, dish, plate, beaker, lid …).
- item_label: the SINGLE most representative example number for this type (e.g. "18.2.2") — the \
nearest example a sherd would be matched to; null if the plate shows no sub-numbered examples.
- bbox: a tight box around that representative example drawing on the RIGHT (plate) half.
- part_types: tag every diagnostic part the profile shows (rim, wall, base, foot) AND `complete`.
- description: a SHORT paraphrase of the rim/wall/foot profile that distinguishes THIS type (and \
the spread of its examples). Your own words — never copy the book's sentences.
- origin / date_start / date_end: from the Form's text (Production, Date) if stated — usually \
given at the Form level and shared by its types.
- cross_refs: EVERY concordance the entry prints (Goudineau, Haltern, Dragendorff, Oxé …).
- figure_label: the plate label, e.g. "Tafel 17" (the plate number may differ from the Form no.).
A spread that is front-matter or back-matter (no "Form N" plate) has no forms — return none."""


_HAYES_BODY = """This is a page of Hayes 1972, a scanned typology of Late Roman fine wares. A page \
is one of two kinds — handle each:
(a) a TEXT catalogue page: bold "FORM N" headers, each followed by a prose description and then a \
numbered list of dated example specimens ("50. Ostia… D. c. 38…"). The running header is the \
BOOK TITLE, not the ware — ignore it.
(b) a FIGURE plate: grouped profile line-drawings, each labelled "FORM N", at a stated scale (e.g. \
"scale 1:3"), with no descriptive prose.
- form_id: the form label as "Form N", keeping any letter suffix with NO space ("Form 8A", \
"Form 99B"). Use this EXACT spelling on both text and figure pages so the two halves merge.
- ware: use the authoritative WARE stated above; it is not printed on the page.
- On a TEXT page, per FORM: paraphrase the diagnostic features (rim/wall/base/decoration) into \
`description` in your own words; SUMMARIZE the numbered dated examples into ONE `date_start`/\
`date_end` range for the form (negative = BCE) — do NOT emit individual specimens as forms; put \
printed equivalences (Lamboglia, Salomonson, Waagé, Ostia, Atlante…) in `cross_refs`; leave `bbox` \
null. Emit one record per FORM (often several per page).
- On a FIGURE plate, per labelled drawing: emit a record with `bbox` tight around THAT drawing and \
the part_types / archetype_ids you can read from its profile; `description` may be empty.
- SUB-TYPES: some forms are divided into lettered types or variants under one FORM header \
("Type A", "Type B", "variant C"…). Emit each as its own record with the letter attached to the \
form number, no space ("Form 3C") — the way specialists cite it ("Hayes 3C") and the way the \
figure plate labels it. Never emit a bare "Type C" without its form number.
- SPECIMENS ARE NEVER FORMS: the numbers in a form's example list ("11.", "12. Athens…", \
"13–17") are catalogue numbers of individual pieces, even when each has its own short description \
or drawing. A record needs a printed "FORM N" header (or a lettered sub-type of one, as above); \
a bare number with a findspot or museum is a specimen — fold it into its form's description and \
dates, never into a new form_id. A page that OPENS with such numbered items (no header above \
them) is continuing the last form/type of the previous page: emit no records for those items.
- STAMPED DECORATION: the stamp/motif catalogue (numbered stamp types or motifs, e.g. a cross, \
a peacock, a hare) uses its own numbering, separate from the forms. Emit each as \
form_id "Stamp N" (the printed number, e.g. "Stamp 70"), vessel_class "stamp", plus the motif in \
`description`. Never call a stamp "Form N": stamp and form numbers overlap and would collide.
- A page that is neither (front matter, maps, photo plates) has no forms — return none."""


_KEAY_BODY = """This is a two-page SPREAD (scanned, two printed pages side by side) from \
Keay 1984, the typology of Late Roman amphorae in the western Mediterranean. Its OCR text layer is \
poor — read everything from the image. A spread is one or more of:
(a) OVERVIEW PLATES: whole-vessel drawings, each labelled "TYPE XXV.B", "TYPE XXIIIBis" etc.;
(b) TYPE TEXT: a "TYPE N" heading (Roman numeral), "Variant A", "Variant B"… sub-headings, and \
sections (Rim, Foot, Fabric, Epigraphy, Origin and content, Dating Evidence);
(c) TYPE FIGURES: headed "TYPE XXVA" (numeral + variant letter fused), with NUMBERED drawings \
and a caption listing find codes ("1. B/2/9; 2. T/1/239; …  FIG. 77");
(d) the closing SUMMARY TABLE (type → date → origin).
- form_id: "Keay " + the Roman numeral of the TYPE, then a space and the variant letter if there \
is one: "Keay XXV B" — whether the page prints "TYPE XXVA", "TYPE XXV.B" or a "Variant B" heading \
under TYPE XXV. A type without variants is just "Keay XXV". Keep extra markers as printed after \
the letter: "Keay XXV Z.3", "Keay XXIII bis". Use this EXACT spelling on every kind of page so the \
text, the figures, the overview plates and the summary table merge into one record per variant.
- SPECIMENS ARE NEVER FORMS: the numbered drawings (1, 2, 3 …) and the find codes in a figure \
caption (T/1/239, E/P/58, R/5/1804 …) are individual excavated pieces. Never emit a record per \
numbered drawing; each drawing belongs to the TYPE/variant heading above it on the figure.
- ware: a DICOCER ware code, exactly as written here. Default "A-AFR" (African) — UNLESS this \
page directly states a non-African origin for the type (text "Origin and content", or the summary \
table's origin column). Then: Baetica → "A-BET"; Lusitania → "A-LUS"; Tarraconensis → "A-TAR"; \
Gaul → "A-GAUL"; Italy (incl. Sicily, Calabria) → "A-ITI"; East Mediterranean (Aegean, Asia \
Minor, Cyprus, Levant, Egypt) → "A-ORI"; any other stated non-African origin → "A-ROM". An \
origin given as "Not known" or uncertain, or no origin on this page (e.g. a figure), keeps \
"A-AFR". The region itself still goes in `origin`. Never let the ware change the form_id.
- vessel_class: "amphora".
- origin / contents: from "Origin and content" (production province/region; olive oil, wine, \
fish products…), or the summary table's origin column.
- date_start / date_end: from "Dating Evidence" or the summary table, in years (centuries → \
e.g. "fourth to middle fifth century AD" = 300–450).
- cross_refs: EVERY equivalence the text names in other typologies (Dressel, Beltrán, Almagro, \
Ostia, Africana, Lamboglia, Panella, Manacorda, Riley, Peacock & Williams…).
- part_types: on a figure, the parts the drawings show (most are rims: rim, plus handle / neck / \
toe when drawn); on an overview plate, every part shown AND `complete`.
- bbox: on a TYPE FIGURE, the FIRST numbered drawing under that variant's heading (usually a rim — \
the part a sherd will be matched to); on an overview plate, the whole vessel; on a text page or \
the summary table, null. item_label: that drawing's printed number. figure_label: e.g. "Fig. 77".
- A spread with no TYPE heading, figure or table row (introduction, site plans, distribution \
tables, maps, bibliography) has no forms — return none."""


PROFILES: dict[str, SourceProfile] = {
    "dicocer": SourceProfile(
        slug="dicocer",
        short_title="DICOCER (Lattara 6)",
        page_offset=2,
        layout="forms-per-page",
        prompt_body=_DICOCER_BODY,
    ),
    "sciallano-1994": SourceProfile(
        slug="sciallano-1994",
        short_title="Sciallano & Sibella 1994",
        page_offset=0,  # user passes PDF page numbers directly; page_pdf is the locator of record
        layout="entry-per-page",
        prompt_body=_SCIALLANO_BODY,
    ),
    "peacock-1991": SourceProfile(
        slug="peacock-1991",
        short_title="Peacock & Williams 1991",
        page_offset=19,  # printed 82 → 1-based PDF 101 (catalogue Classes 1–55, printed pp.82–211)
        layout="class-window",
        window_header=r"^\s*CLASS\s+(\d{1,2})\b",  # all-caps header at line start; (n) = class no.
        prompt_body=_PEACOCK_BODY,
    ),
    "ettlinger-1990": SourceProfile(
        slug="ettlinger-1990",
        short_title="Ettlinger Conspectus 1990",
        page_offset=0,  # scanned two-page spreads; pass 1-based PDF page numbers (no text layer)
        dpi=200,  # large landscape pages, small reference text
        layout="entry-per-page",  # one Form per spread, but many X.Y type records per spread
        prompt_body=_ETTLINGER_BODY,
    ),
    "hayes-1972": SourceProfile(
        slug="hayes-1972",
        short_title="Hayes 1972 Late Roman Pottery",
        page_offset=0,  # scanned, no text layer; pass 1-based PDF page numbers (like Ettlinger)
        dpi=200,
        layout="forms-per-page",  # many "FORM N" per page; ware supplied per section via --ware
        prompt_body=_HAYES_BODY,
        prev_page_context=True,  # specimen lists run over pages with no FORM header
        rules="hayes",  # page_printed = PDF page − 26
    ),
    "keay-1984": SourceProfile(
        slug="keay-1984",
        short_title="Keay 1984 Late Roman Amphorae",
        page_offset=0,  # scanned two-page spreads; pass 1-based PDF page numbers (like Ettlinger)
        dpi=200,
        layout="forms-per-page",  # a spread may carry several types/variants, text or figures
        prompt_body=_KEAY_BODY,
        prev_page_context=True,  # a variant's text and figures run across spreads
        id_with_ware=False,  # ware is per type (origin), stated on text/table pages only
        default_ware="A-AFR",  # DICOCER code, as the rest of the catalogue uses
        rules="keay",  # canonical "Keay I A" ids; ware computed from origin (source_rules.py)
    ),
}


def get_profile(slug: str) -> SourceProfile:
    try:
        return PROFILES[slug]
    except KeyError:
        known = ", ".join(sorted(PROFILES))
        raise KeyError(f"unknown source profile {slug!r}; known: {known}") from None


PREV_PAGE_NOTE = """
CONTEXT IMAGE: the SECOND attached image is the PREVIOUS page, for context only. Use it to see \
which form/type heading the top of THIS page continues (a page that opens mid-entry belongs to the \
last heading on the previous page). Extract NOTHING from the previous page, and give every \
`bbox` relative to the FIRST image (this page).
"""


def build_prompt(
    profile: SourceProfile, printed_page: int, ware: str | None = None, with_prev: bool = False
) -> str:
    """Compose the full extraction prompt: shared base + profile layout body + page context.

    ``ware`` (from ``iaccm ingest --ware``) is for section-organized books whose ware never appears
    on the page: it is stated as authoritative context so the model assigns it to every form."""
    prompt = BASE_PROMPT.format(
        short_title=profile.short_title,
        printed_page=printed_page,
        layout_body=profile.prompt_body,
        part_values=", ".join(p.value for p in PartType),
        archetype_menu=_archetype_menu(),
    )
    if ware:
        prompt += (
            f"\nWARE (authoritative for this page range): every form on this page belongs to "
            f'"{ware}". Use it as the `ware` for all of them; ignore the page\'s running header.\n'
        )
    if with_prev:
        prompt += PREV_PAGE_NOTE
    return prompt


__all__ = ["SourceProfile", "PROFILES", "get_profile", "build_prompt"]
