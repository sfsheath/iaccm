"""HTML pages of the catalogue browser. Pure functions of the index (plus what the server knows
about local PDFs), returning complete documents. A drawing appears only as an ``<img>`` pointing
at an image URL (the local ``/crop`` endpoint, or a static build's crop file), never inline.

Every URL comes from the current ``Links`` (``use_links``): the live server's query URLs by
default, a static build's file paths when ``browse/build.py`` renders the pages."""

from __future__ import annotations

import collections
import contextlib
import re
import html
import json
from collections.abc import Iterator, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote, urlencode

from ..catalog.archetypes import ARCHETYPES, ARCHETYPES_BY_ID
from ..catalog.models import FormRecord, PartType, SourcePointer
from ..ingest.profiles import Rights
from ..report import _cite, _dates
from ..shape.extract import FLAGS as SHAPE_FLAGS
from ..shape.models import Profile
from .index import BrowseIndex, Query, RefLink, SourceInfo


@dataclass
class Drawing:
    """What the record page can show of a form's drawing."""

    state: Literal["ok", "disabled", "no-pointer", "no-pdf", "none"]
    form: FormRecord | None = None  # the record whose figure is rendered (may be a sibling)
    pdf_name: str | None = None


def esc(x: object) -> str:
    return html.escape(str(x), quote=True)


def url(path: str, **params: object) -> str:
    qs = urlencode({k: v for k, v in params.items() if v not in (None, "", False)})
    return f"{path}?{qs}" if qs else path


class Links:
    """URLs of the live server (``iaccm browse --serve``): query URLs, drawings from ``/crop``."""

    live = True  # pages are served from the user's machine, next to their PDFs
    home = "/"
    search_action = "/search"
    timeline_path = "/timeline"
    timeline_json = "/timeline.json"
    drawing_note = "Rendered from your own PDF; not stored or shared."

    def timeline(self, ware: str = "") -> str:
        return self.timeline_path + (f"#w={quote(ware, safe='')}" if ware else "")

    def record(self, rec_id: str) -> str:
        return url("/record", id=rec_id)

    def source(self, slug: str) -> str:
        return url("/source", s=slug)

    def ware(self, ware: str) -> str:
        return url("/ware", w=ware)

    def search(self, **params: object) -> str:
        return url(self.search_action, **params)

    def crop(self, rec_id: str, n: int = 0) -> str | None:
        """Drawing ``n`` of a record: 0 its main drawing, k its k-th further drawing."""
        return url("/crop", id=rec_id, d=n or None)

    def thumb(self, rec_id: str) -> str | None:
        return url("/crop", id=rec_id, thumb=1)

    def page(self, rec_id: str, n: int = 0) -> str | None:
        return url("/crop", id=rec_id, page=1, d=n or None)


_LINKS: ContextVar[Links] = ContextVar("browse_links", default=Links())  # noqa: B039


def links() -> Links:
    return _LINKS.get()


@contextlib.contextmanager
def use_links(lk: Links) -> Iterator[None]:
    token = _LINKS.set(lk)
    try:
        yield
    finally:
        _LINKS.reset(token)


def rec_link(r: FormRecord, text: str | None = None) -> str:
    mark = ' <span class="ed" title="corrected in review">✎</span>' if r.corrections else ""
    return f'<a href="{esc(links().record(r.id))}">{esc(text or r.id)}</a>{mark}'


def ware_link(w: str) -> str:
    return f'<a href="{esc(links().ware(w))}">{esc(w)}</a>'


def source_link(s: SourceInfo) -> str:
    return f'<a href="{esc(links().source(s.slug))}">{esc(s.title)}</a>'


_CSS = """
body{font:15px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;color:#1d1d1f;
background:#fafaf8}
header{background:#2b2a27;color:#eee;padding:.6rem 1.2rem;display:flex;gap:1.2rem;
align-items:center;flex-wrap:wrap}
header a{color:#f3e3c3;text-decoration:none;font-weight:600}
header form{margin-left:auto}
header input{padding:.3rem .5rem;width:18rem;border-radius:4px;border:0}
main{max-width:1150px;margin:0 auto;padding:1rem 1.2rem 3rem}
h1{font-size:1.5rem;margin:.6rem 0}h2{font-size:1.15rem;margin:1.6rem 0 .5rem;
border-bottom:1px solid #ddd;padding-bottom:.2rem}
a{color:#8a3b12}
table{border-collapse:collapse;width:100%;margin:.4rem 0}
th,td{text-align:left;padding:.25rem .5rem;border-bottom:1px solid #e8e6e1;vertical-align:top}
th{font-size:.8rem;text-transform:uppercase;letter-spacing:.03em;color:#666}
tr.fam td{background:#f1eee8;font-weight:600;font-size:.9rem}
tr.var td.id{padding-left:1.6rem}
td.th{width:84px;padding:.15rem .3rem}
td.th img{max-width:80px;max-height:64px;display:block;background:#fff;position:relative;
transform-origin:left center;transition:transform .12s ease-out}
td.th img:hover{transform:scale(5);z-index:10;border:1px solid #bbb;
box-shadow:0 6px 24px rgba(0,0,0,.25)}
.muted{color:#777}.small{font-size:.85rem}.ed{color:#b5560f}
.num{text-align:right;font-variant-numeric:tabular-nums}
dl.facts{display:grid;grid-template-columns:9rem 1fr;gap:.25rem .8rem;margin:0}
dl.facts dt{color:#666}dl.facts dd{margin:0}
.cols{display:grid;grid-template-columns:1fr 360px;gap:1.5rem}
@media (max-width:800px){.cols{grid-template-columns:1fr}}
.drawing{background:#fff;border:1px solid #ddd;padding:.5rem;text-align:center}
.drawing img{max-width:100%;max-height:520px}
.more-drawings{margin-top:.6rem;border-top:1px solid #eee;padding-top:.4rem}
.more-drawings figure{margin:.4rem 0}
.more-drawings img{max-height:320px}
.arch{display:flex;gap:.6rem;align-items:center;margin:.3rem 0}
.arch svg{width:56px;height:56px;background:#fff;border:1px solid #ddd}
.badge{display:inline-block;font-size:.75rem;padding:0 .4rem;border-radius:3px;
background:#e7e2d8;color:#444;margin-left:.3rem}
.nav{display:flex;justify-content:space-between;margin:.3rem 0}
form.search{display:grid;grid-template-columns:repeat(auto-fill,minmax(13rem,1fr));gap:.5rem;
background:#f1eee8;padding:.8rem;border-radius:6px}
form.search label{display:flex;flex-direction:column;font-size:.8rem;color:#555}
form.search input,form.search select{font-size:.95rem;padding:.2rem}
ul.corr li{margin-bottom:.3rem}
.badge.auto{background:#fff1dc;color:#8a4b00;border:1px dashed #c98a2b}
a:has(>.badge.auto){text-decoration:none}
.autonote{background:#fff6e8;border:1px dashed #c98a2b;color:#5c3a00;padding:.45rem .6rem;
border-radius:4px;font-size:.85rem;margin:.4rem 0}
td.m3{width:68px;padding:.1rem .3rem}
canvas.m3d{display:block;background:#fff;border:1px solid #e3ded4;border-radius:4px;cursor:grab;
touch-action:none}
canvas.m3d:active{cursor:grabbing}
.tlctl{display:flex;flex-wrap:wrap;gap:.4rem 1rem;align-items:center;background:#f1eee8;
padding:.5rem .7rem;border-radius:6px;margin-bottom:.6rem;font-size:.85rem}
.tlctl select,.tlctl input,.tlside input,.tlside select{font-size:.85rem;padding:.1rem}
.tlgrid{display:grid;grid-template-columns:310px 1fr;gap:1rem;align-items:start}
@media (max-width:900px){.tlgrid{grid-template-columns:1fr}}
.tlside{display:flex;flex-direction:column;gap:.3rem}
#tlwares{max-height:76vh;overflow:auto;border:1px solid #ddd;background:#fff;font-size:.8rem}
.tlw{display:grid;grid-template-columns:auto 1fr auto 104px;gap:.35rem;align-items:center;
padding:.1rem .4rem;cursor:pointer;border-bottom:1px solid #f0ede7}
.tlw:hover{background:#faf7f1}.tlw.on{background:#fbe6d6}
.tlw .nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tlw .n{color:#888;font-variant-numeric:tabular-nums}
#tlview{position:relative;height:76vh;overflow:auto;border:1px solid #ddd;background:#fcfbf8}
.tlhint{padding:2rem;color:#777;max-width:36rem}
.tlaxis{position:sticky;top:0;height:22px;background:#fcfbf8;border-bottom:1px solid #ccc;
z-index:4}
.tlaxis span{position:absolute;top:4px;font-size:.7rem;color:#555;transform:translateX(-50%);
white-space:nowrap}
.tlbody{position:relative}
.tlgl{position:absolute;top:0;bottom:0;width:1px;background:#ebe7df}
.tlg{position:absolute;left:4px;font-size:.78rem;font-weight:600;color:#5a4a3a;z-index:3;
background:#fcfbf8e6;padding:0 .3rem;white-space:nowrap}
a.tlc{position:absolute;width:72px;display:flex;flex-direction:column;align-items:center;
text-decoration:none;z-index:1}
a.tlc img,a.tlc .noimg{width:72px;height:56px;object-fit:contain;background:#fff;
border:1px solid #ddd;border-radius:3px;box-sizing:border-box}
a.tlc .noimg{display:flex;align-items:center;justify-content:center;font-size:.65rem;
color:#999;border-style:dashed;overflow:hidden}
a.tlc:hover img{border-color:#8a3b12}
a.tlc .tll{font-size:.66rem;color:#444;white-space:nowrap;overflow:hidden;
text-overflow:ellipsis;max-width:72px;line-height:13px}
.tlb,a.tlbar{position:absolute;border-radius:2px;opacity:.8}
.tlb{height:4px}a.tlbar{height:5px}
.tlb:hover,a.tlbar:hover{opacity:1;outline:1px solid #222}
.tlb.open,a.tlbar.open{background-image:repeating-linear-gradient(90deg,transparent 0 3px,
#fff 3px 5px)}
#tlpeek{position:fixed;z-index:50;pointer-events:none;background:#fff;border:1px solid #bbb;
box-shadow:0 6px 24px rgba(0,0,0,.25);padding:.4rem;max-width:340px;font-size:.8rem;display:none}
#tlpeek img{display:block;max-width:320px;max-height:300px;margin:0 auto .3rem}
.model{background:#fff;border:1px solid #ddd;padding:.5rem;margin-top:1rem}
.model canvas.m3d{margin:.3rem auto;border:0}
"""

AUTO_NOTE = (
    "Automatically generated: the profile was traced by computer from the published drawing "
    "and spun into a solid. Not checked by a specialist. Shape only: height = 1, no scale."
)


def auto_badge(href: str | None = None) -> str:
    b = f"<span class='badge auto' title='{esc(AUTO_NOTE)}'>3D · auto</span>"
    return f"<a href='{esc(href)}'>{b}</a>" if href else b


def model_canvas(r: FormRecord, prof: Profile, size: str = "small", cid: str = "") -> str:
    """A live 3D model: shape3d.js spins the half-section in the page (no mesh files)."""
    w = {"small": 64, "big": 330}[size]
    poly = json.dumps([[round(a, 4), round(b, 4)] for a, b in prof.polygon],
                      separators=(",", ":"))
    ident = f" id='{esc(cid)}'" if cid else ""
    # a version-2 profile is already smoothed and lists its corners: the viewer uses it as is
    cn = f" data-c='{json.dumps(prof.corners)}'" if prof.version >= 2 else ""
    hd = ""
    if prof.handles:
        hs = [[round(h.thickness, 4), round(h.width, 4),
               [[round(a, 4), round(b, 4)] for a, b in h.path]] for h in prof.handles]
        hd = f" data-h='{esc(json.dumps(hs, separators=(',', ':')))}'"
    return (f"<canvas class=m3d{ident} data-size='{'big' if size == 'big' else 'small'}' "
            f"data-name='{esc(r.id)}' data-p='{esc(poly)}' data-px='{prof.px_height}'{cn}{hd} "
            f"width={w} height={w} "
            f"style='width:{w}px;height:{w}px' title='{esc(AUTO_NOTE)}'></canvas>")


def _shape_notes(prof: Profile) -> str:
    return "; ".join(SHAPE_FLAGS.get(f, f) for f in prof.flags) or "none"


def _method(prof: Profile) -> str:
    return "filled section" if prof.method == "section" else "single-line wall (thickness nominal)"


def layout(title: str, body: str, q: str = "") -> str:
    lk = links()
    home, act = esc(lk.home), esc(lk.search_action)
    return (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        '<meta name=viewport content="width=device-width,initial-scale=1">'
        '<meta name=robots content="noindex">'
        f"<title>{esc(title)} — IACCM catalogue</title><style>{_CSS}</style></head><body>"
        f'<header><a href="{home}">IACCM catalogue</a><a href="{home}#sources">Sources</a>'
        f'<a href="{home}#wares">Wares</a><a href="{esc(lk.timeline())}">Timeline</a>'
        f'<a href="{act}">Search</a>'
        f'<form action="{act}"><input name=q value="{esc(q)}" '
        'placeholder="id, reference (Hayes 50B), word…"></form></header>'
        f"<main>{body}</main>"
        f'<script src="{home}shape3d.js" defer></script></body></html>'
    )


def _pct(n: int, d: int) -> str:
    return f"{n / d:.0%}" if d else "—"


def _source_stats(s: SourceInfo) -> dict[str, str]:
    recs = s.records
    n = len(recs)
    dated = sum(1 for r in recs if r.date_start is not None or r.date_end is not None)
    drawn = sum(1 for r in recs if r.source and r.source.bbox)
    return {
        "records": str(n),
        "wares": str(len({r.ware for r in recs})),
        "dated": _pct(dated, n),
        "drawn": _pct(drawn, n),
        "corrected": str(sum(1 for r in recs if r.corrections)),
        "open": str(len(s.corrections.open) if s.corrections else 0),
    }


def citation_html(text: str | None) -> str:
    """A profile's citation as HTML: escaped, *title* in italics."""
    return re.sub(r"\*([^*]+)\*", r"<em>\1</em>", esc(text or ""))


# --- home ----------------------------------------------------------------------------------


def home(ix: BrowseIndex, pdf_here: Mapping[str, bool], crops: bool) -> str:
    rows = []
    for s in ix.sources.values():
        st = _source_stats(s)
        here = "yes" if pdf_here.get(s.slug) else '<span class="muted">no</span>'
        here_td = f"<td>{here}</td>" if links().live else ""
        rows.append(
            f"<tr><td>{source_link(s)}</td><td class=small>{citation_html(s.citation)}"
            f"<div class=muted>{esc(s.kind or '')}</div></td>"
            f"<td class=num>{st['records']}</td><td class=num>{st['wares']}</td>"
            f"<td class=num>{st['dated']}</td><td class=num>{st['drawn']}</td>"
            f"<td class=num>{st['corrected']}</td><td class=num>{st['open']}</td>"
            f"{here_td}</tr>"
        )
    wrows = []
    for w, recs in ix.wares.items():
        per = collections.Counter(ix.sources[ix.slug_of(r)].title for r in recs)
        srcs = "; ".join(f"{esc(t)} ({n})" for t, n in per.most_common())
        wrows.append(
            f"<tr><td>{ware_link(w)}</td><td class=num>{len(recs)}</td>"
            f"<td class='small'>{srcs}</td></tr>"
        )
    note = (
        ("Drawings are rendered on demand from your own copies of the PDFs and are not stored or "
         "shared." if links().live else
         "Drawings are crops from the source books, shared with project members only.")
        if crops
        else "Drawings are off: this server is reachable beyond this machine, so it serves "
        "facts and citations only (copyright firewall)."
    )
    body = (
        f"<h1>Catalogue of the ingested typologies</h1>"
        f"<p>{len(ix.records)} records from {len(ix.sources)} sources, {len(ix.wares)} wares"
        + (f", {len(ix.shapes)} automatically generated 3D model"
           f"{'' if len(ix.shapes) == 1 else 's'} <span class='small muted'>(traced from the "
           "drawings by computer; not checked by a specialist)</span>" if ix.shapes else "")
        + f". <span class=muted>{note}</span></p>"
        + "<h2 id=sources>Sources</h2><table><tr><th>Source</th><th>Citation</th><th>Records</th>"
        "<th>Wares</th><th>Dated</th><th>Drawing located</th><th>Corrected</th><th>Open items"
        + ("</th><th>PDF here" if links().live else "")
        + f"</th></tr>{''.join(rows)}</table>"
        "<h2 id=wares>Wares</h2><p class='small muted'>As each source names them (DICOCER codes "
        "such as A-AFR, the books' own names elsewhere).</p>"
        f"<table><tr><th>Ware</th><th>Records</th><th>Sources</th></tr>{''.join(wrows)}</table>"
    )
    return layout("Home", body)


# --- record tables ---------------------------------------------------------------------------


def _thumb(r: FormRecord) -> str:
    """A small drawing, from the local ``/crop`` endpoint; removed if the form has none here."""
    href = esc(links().record(r.id))
    thumb = links().thumb(r.id)
    if thumb is None:
        return "<td class=th></td>"
    src = esc(thumb)
    return (f"<td class=th><a href='{href}'><img src='{src}' alt='' loading=lazy "
            "onerror='this.remove()'></a></td>")


def _row(
    r: FormRecord, ix: BrowseIndex, show_source: bool, cls: str = "", thumbs: bool = False,
    m3d: bool = False,
) -> str:
    parts = ", ".join(p.value for p in r.part_types if p != PartType.UNKNOWN)
    src = f"<td class=small>{esc(ix.sources[ix.slug_of(r)].title)}</td>" if show_source else ""
    flags = ""
    if r.source and r.source.bbox:
        flags += '<span class=badge title="drawing located on the page">drawn</span>'
    prof = ix.shapes.get(r.id)
    if prof:
        flags += auto_badge(links().record(r.id) + "#model")
    cell = ""
    if m3d:
        cell = f"<td class=m3>{model_canvas(r, prof) if prof else ''}</td>"
    return (
        f"<tr class='{cls}'>{_thumb(r) if thumbs else ''}{cell}"
        f"<td class=id>{rec_link(r)}</td>{src}"
        f"<td>{esc(r.vessel_class or '—')}</td>"
        f"<td class=small>{esc(parts or '—')}</td><td>{esc(_dates(r))}</td>"
        f"<td class=small>{esc(r.origin or '')}</td><td class=small>{esc(_cite(r))}</td>"
        f"<td>{flags}</td></tr>"
    )


def records_table(
    ix: BrowseIndex,
    recs: list[FormRecord],
    show_source: bool = False,
    group: bool = True,
    thumbs: bool = False,
) -> str:
    m3d = any(r.id in ix.shapes for r in recs)
    head = (
        "<tr>" + ("<th></th>" if thumbs else "")
        + (f"<th title='{esc(AUTO_NOTE)}'>3D</th>" if m3d else "") + "<th>Record</th>"
        + ("<th>Source</th>" if show_source else "")
        + "<th>Shape</th><th>Parts</th><th>Date</th><th>Origin</th><th>Cited</th><th></th></tr>"
    )
    rows: list[str] = []
    cols = (8 if show_source else 7) + thumbs + m3d
    if group:
        for key, members in ix.families(recs):
            if len(members) == 1:
                rows.append(_row(members[0], ix, show_source, thumbs=thumbs, m3d=m3d))
                continue
            rows.append(
                f"<tr class=fam><td colspan={cols}>{esc(key)} "
                f"<span class='muted small'>({len(members)} records)</span></td></tr>"
            )
            rows += [_row(r, ix, show_source, "var", thumbs, m3d) for r in members]
    else:
        rows = [_row(r, ix, show_source, thumbs=thumbs, m3d=m3d) for r in recs]
    return f"<table>{head}{''.join(rows)}</table>"


# --- source / ware ---------------------------------------------------------------------------


def source_page(ix: BrowseIndex, s: SourceInfo, pdf_here: bool, thumbs: bool = False) -> str:
    st = _source_stats(s)
    by = collections.Counter(b for r in s.records for b in (r.extracted_by or ["(not recorded)"]))
    cf = s.corrections
    out = [
        f"<h1>{esc(s.title)}</h1>",
        f"<p class=muted>{esc(s.kind or '')}</p>",
        "<dl class=facts>",
        f"<dt>Citation</dt><dd>{citation_html(s.citation)}</dd>" if s.citation else "",
        (f"<dt>PDF</dt><dd>{esc(s.pdf or '—')} "
         + ("<span class=badge>found here</span>" if pdf_here else
            "<span class=badge>not found here</span>") + "</dd>") if links().live else "",
        f"<dt>Rights</dt><dd>{rights_note(s.rights) or esc(s.rights.label)}"
        + (" Whole pages shared." if s.rights.share == "pages" else "") + "</dd>",
        f"<dt>Records</dt><dd>{st['records']} in {st['wares']} ware(s)</dd>",
        f"<dt>Dated</dt><dd>{st['dated']}</dd><dt>Drawing located</dt><dd>{st['drawn']}</dd>",
        "<dt>Extracted by</dt><dd>"
        + ", ".join(f"<code>{esc(k)}</code> ({v})" for k, v in by.most_common()) + "</dd>",
        f"<dt>Corrected</dt><dd>{st['corrected']} records "
        f"(<a href='{esc(links().search(source=s.slug, corrected=1))}'>list</a>)"
        + (f"; reviewed by {esc(cf.reviewed_by)}" if cf and cf.reviewed_by else "") + "</dd>",
        "</dl>",
    ]
    if cf and cf.method:
        out.append(f"<h2>How it was reviewed</h2><p>{esc(cf.method.strip())}</p>")
    if cf and cf.open:
        out.append("<h2>Open items</h2><ul>" + "".join(f"<li>{esc(o)}</li>" for o in cf.open)
                   + "</ul>")
    dropped = [c for c in (cf.corrections if cf else []) if c.drop]
    if dropped:
        out.append("<h2>Removed in review</h2><ul>" + "".join(
            f"<li><code>{esc(c.id or c.type)}</code> — {esc(c.note)} "
            f"<span class=muted>[{esc(c.source)}]</span></li>" for c in dropped) + "</ul>")
    wares: dict[str, list[FormRecord]] = {}
    for r in s.records:
        wares.setdefault(r.ware, []).append(r)
    if len(wares) > 1:
        out.append("<p>Wares: " + " · ".join(
            f"<a href='#w{i}'>{esc(w)}</a> ({len(v)})" for i, (w, v) in enumerate(wares.items()))
            + "</p>")
    for i, (w, recs) in enumerate(wares.items()):
        out.append(f"<h2 id=w{i}>{ware_link(w)} <span class='muted small'>({len(recs)})</span>"
                   f"</h2>{records_table(ix, recs, thumbs=thumbs)}")
    return layout(s.title, "".join(out))


def ware_page(ix: BrowseIndex, ware: str, thumbs: bool = False) -> str:
    recs = ix.wares.get(ware, [])
    out = [f"<h1>{esc(ware)}</h1><p>{len(recs)} record{'' if len(recs) == 1 else 's'}. "
           f"<a href='{esc(links().timeline(ware))}'>On the timeline</a></p>"]
    by_src: dict[str, list[FormRecord]] = {}
    for r in recs:
        by_src.setdefault(ix.slug_of(r), []).append(r)
    for slug, rs in by_src.items():
        out.append(f"<h2>{source_link(ix.sources[slug])} <span class='muted small'>"
                   f"({len(rs)})</span></h2>{records_table(ix, rs, thumbs=thumbs)}")
    return layout(ware, "".join(out))


# --- timeline --------------------------------------------------------------------------------

TIMELINE_DRAW_MAX = 500  # larger selections are shown as date bars only (timeline.js)


def timeline_page(ix: BrowseIndex) -> str:
    """The shell of the timeline; timeline.js fills it from ``timeline_data``."""
    lk = links()
    dated = sum(1 for r in ix.records if r.date_start is not None or r.date_end is not None)
    body = (
        "<h1>Timeline</h1>"
        f"<p class='small muted'>{dated} of {len(ix.records)} forms carry a published date range "
        "and are placed by it. Choose wares in the list (each with its spread of dates) or a "
        f"vessel class. Up to {TIMELINE_DRAW_MAX} forms are shown with their drawings, larger "
        "selections as date bars; hover for a larger drawing, click to open the form. "
        "Dashed bars: only one end of the range is published.</p>"
        "<div id=tl><div class=tlctl>"
        "<label>Source <select id=tls><option value=''>all</option></select></label>"
        "<label>Vessel class <select id=tlv><option value=''>any</option></select></label>"
        "<span>Zoom <button id=tlzo title='Zoom out'>−</button>"
        "<button id=tlzf title='Fit the width'>fit</button>"
        "<button id=tlzi title='Zoom in'>+</button></span>"
        "<button id=tlclr>Clear selection</button></div>"
        "<div class=tlgrid><div class=tlside>"
        "<div><input id=tlwf type=search placeholder='filter wares…'> "
        "<select id=tlsort><option value=date>by date</option><option value=az>A–Z</option>"
        "<option value=n>by count</option></select></div><div id=tlwares></div></div>"
        "<div><div id=tlsum class=small>&nbsp;</div><div id=tlview></div></div></div>"
        "<div id=tlpeek></div></div>"
        f"<script src='{esc(lk.home)}timeline.js' data-json='{esc(lk.timeline_json)}' "
        f"data-max='{TIMELINE_DRAW_MAX}' defer></script>"
    )
    return layout("Timeline", body)


def timeline_data(ix: BrowseIndex, thumbs: bool) -> dict[str, object]:
    """What timeline.js draws: one compact entry per form, in catalogue order; ``d0``/``d1`` only
    when published, ``th`` only when a drawing can be shown."""
    lk = links()
    recs: list[dict[str, object]] = []
    for r in ix.records:
        e: dict[str, object] = {"i": r.id, "u": lk.record(r.id), "s": ix.slug_of(r), "w": r.ware,
                                "v": r.vessel_class or ""}
        if r.date_start is not None:
            e["d0"] = r.date_start
        if r.date_end is not None:
            e["d1"] = r.date_end
        th = lk.thumb(r.id) if thumbs else None
        if th:
            e["th"] = th
        recs.append(e)
    return {"sources": {k: s.title for k, s in ix.sources.items()}, "records": recs}


# --- record ----------------------------------------------------------------------------------

_MATCH_NOTE = {
    "exact": "",
    "partial": "part of the reference",
    "family": "the type's variants",
}


def _ref_item(link: RefLink) -> str:
    if not link.targets:
        return f"<li>{esc(link.text)} <span class='muted small'>(not in the catalogue)</span></li>"
    targets = ", ".join(rec_link(t) for t in link.targets)
    note = _MATCH_NOTE[link.match]
    note = f" <span class='muted small'>({note})</span>" if note else ""
    return f"<li>{esc(link.text)} → {targets}{note}</li>"


def rights_note(rights: Rights) -> str:
    """The credit shown with a shareable source's images: status, scan provider, licence."""
    if rights.status == "in-copyright":
        return ""
    scan = rights.attribution or "scan"
    scan = f"<a href='{esc(rights.scan)}'>{esc(scan)}</a>" if rights.scan else esc(scan)
    lic = f", {esc(rights.scan_licence)}" if rights.scan_licence else ""
    return f"{esc(rights.label)}. Scan: {scan}{lic}."


def _drawing_box(rec: FormRecord, d: Drawing, rights: Rights | None = None) -> str:
    if d.state == "disabled":
        why = "on a server reachable beyond this machine" if links().live else "in this build"
        return f"<div class='drawing muted small'>Drawings are off {why}.</div>"
    if d.state == "none":
        return "<div class='drawing muted small'>No drawing located for this form.</div>"
    if d.state == "no-pointer" or d.form is None or d.form.source is None:
        return "<div class='drawing muted small'>No page pointer for a drawing.</div>"
    src = d.form.source
    if d.state == "no-pdf":
        return (f"<div class='drawing muted small'>Source PDF not found on this machine "
                f"(<code>{esc(src.source_file or '?')}</code>). Put it in "
                "<code>sources/&lt;slug&gt;/</code> to see drawings.</div>")
    crop, page = links().crop(rec.id), links().page(rec.id)
    if crop is None:
        return "<div class='drawing muted small'>No drawing located for this form.</div>"
    what = "Drawing" if src.bbox else "Page (no drawing located)"
    sib = (f"<br><span class=small>drawn as {rec_link(d.form)} (same type)</span>"
           if d.form.id != rec.id else "")
    img = f"<img src='{esc(crop)}' alt='{esc(what)} of {esc(rec.id)}' loading=lazy>"
    where = f"p. {src.page_printed} (PDF {src.page_pdf})"
    if page:
        img = f"<a href='{esc(page)}' target=_blank>{img}</a>"
        where += f" · <a href='{esc(page)}' target=_blank>whole page</a>"
    note = rights_note(rights) if rights else ""
    label = _fig(src)
    return (
        f"<div class=drawing>{img}<div class=small>{what}{label}, {where}{sib}</div>"
        + _more_drawings(d.form if d.form.id == rec.id else None)
        + f"<div class='small muted'>{note or esc(links().drawing_note)}</div></div>"
    )


def _fig(p: SourcePointer) -> str:
    """ ", Abb. 1a" — the printed figure and item label of a drawing, if recorded."""
    lab = " ".join(x for x in (p.figure_label, p.item_label) if x)
    return f", {esc(lab)}" if lab else ""


def _more_drawings(rec: FormRecord | None) -> str:
    """The record's further drawings (``FormRecord.drawings``), below its main one."""
    extra = [p for p in rec.drawings if p.bbox] if rec else []
    if not rec or not extra:
        return ""
    items = []
    for n, p in enumerate(rec.drawings, 1):
        if not p.bbox:
            continue
        crop, page = links().crop(rec.id, n), links().page(rec.id, n)
        if crop is None:
            continue
        img = f"<img src='{esc(crop)}' alt='Further drawing of {esc(rec.id)}' loading=lazy>"
        where = f"p. {p.page_printed} (PDF {p.page_pdf})"
        if page:
            img = f"<a href='{esc(page)}' target=_blank>{img}</a>"
            where += f" · <a href='{esc(page)}' target=_blank>whole page</a>"
        items.append(f"<figure>{img}<figcaption class=small>Drawing{_fig(p)}, {where}"
                     "</figcaption></figure>")
    if not items:
        return ""
    return ("<div class=more-drawings><div class='small muted'>Further drawings of this form"
            "</div>" + "".join(items) + "</div>")


def _model_box(r: FormRecord, prof: Profile) -> str:
    return (
        "<div class=model id=model>"
        f"<div class=autonote><strong>Automatically generated 3D model.</strong> {esc(AUTO_NOTE)}"
        "</div>"
        + model_canvas(r, prof, "big", cid="m3d-main")
        + "<div class=small>Drag to rotate freely · <button data-reset=m3d-main>Reset view</button>"
        " · <button data-obj=m3d-main>Download OBJ</button></div>"
        "<dl class='facts small' style='margin-top:.4rem'>"
        f"<dt>Traced as</dt><dd>{esc(_method(prof))}</dd>"
        f"<dt>Max diameter ÷ height</dt><dd>{prof.aspect:.2f}</dd>"
        + (f"<dt>Handles</dt><dd>{len(prof.handles) * 2}, traced from the section side and "
           "placed opposite; width "
           + ("from the drawn handle section" if all(h.width_measured for h in prof.handles)
              else "estimated") + "</dd>" if prof.handles else "")
        + f"<dt>Extraction notes</dt><dd>{esc(_shape_notes(prof))}</dd>"
        f"<dt>From</dt><dd>{esc(prof.source)}, PDF p. {esc(prof.page_pdf or '?')}</dd>"
        "</dl></div>"
    )


def record_page(ix: BrowseIndex, r: FormRecord, d: Drawing) -> str:
    s = ix.sources[ix.slug_of(r)]
    fam_key, fam = ix.family(r)
    prev, nxt = ix.neighbours(r)
    parts = ", ".join(p.value for p in r.part_types) or "—"
    nav = (
        "<div class='nav small'><span>"
        + (f"← {rec_link(prev)}" if prev else "") + "</span><span>"
        + (f"{rec_link(nxt)} →" if nxt else "") + "</span></div>"
    )
    crumbs = f"<p class=small>{source_link(s)} › {ware_link(r.ware)}"
    if len(fam) > 1:
        crumbs += f" › type {esc(fam_key)}"
    crumbs += "</p>"
    facts = [
        ("Source", source_link(s)),
        ("Ware", ware_link(r.ware)),
        ("Shape", f"<a href='{esc(links().search(vessel_class=r.vessel_class))}'>"
                  f"{esc(r.vessel_class)}</a>" if r.vessel_class else "—"),
        ("Parts", esc(parts)),
        ("Date", esc(_dates(r))),
        ("Origin", esc(r.origin or "—")),
        ("Contents", esc(r.contents or "—")),
        ("Cited", esc(_cite(r))),
        ("Pointer", f"<span class=small>{esc(r.source.cite())}</span>" if r.source else "—"),
        ("Extracted by", ", ".join(f"<code>{esc(b)}</code>" for b in r.extracted_by)
         or "<span class=muted>not recorded</span>"),
    ]
    out = [
        nav, crumbs,
        f"<h1>{esc(r.id)}" + (" <span class=ed title='corrected in review'>✎</span>"
                               if r.corrections else "") + "</h1>",
        "<div class=cols><div><dl class=facts>"
        + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in facts) + "</dl>",
    ]
    if r.description:
        out.append(f"<h2>Description</h2><p>{esc(r.description)}</p>")
        if len(r.description_by_page) > 1:
            out.append("<details><summary class=small>By PDF page</summary><ul class=small>"
                       + "".join(f"<li>p. {p or '?'}: {esc(t)}</li>"
                                 for p, t in r.description_by_page.items()) + "</ul></details>")
    if r.attributes:
        out.append("<h2>Attributes</h2><dl class=facts>" + "".join(
            f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in r.attributes.items()) + "</dl>")
    prof = ix.shapes.get(r.id)
    rights = ix.rights_of(d.form or r)
    out.append(f"</div><div>{_drawing_box(r, d, rights)}"
               f"{_model_box(r, prof) if prof else ''}</div></div>")
    if r.archetype_ids:
        out.append("<h2>Profile archetypes</h2>")
        for aid in r.archetype_ids:
            a = ARCHETYPES_BY_ID.get(aid)
            if a is None:
                out.append(f"<div class=arch><code>{esc(aid)}</code> (unknown)</div>")
                continue
            href = esc(links().search(archetype=a.id))
            out.append(
                f"<div class=arch>{a.svg or ''}<div><a href='{href}'>"
                f"{esc(a.name)}</a> <code class=small>{esc(a.id)}</code><br>"
                f"<span class='small muted'>{esc(a.gloss)}</span></div></div>"
            )
    refs = ix.links(r)
    if refs:
        out.append("<h2>Cross-references</h2><ul>" + "".join(_ref_item(x) for x in refs)
                   + "</ul>")
    cited = ix.cited_by(r)
    if cited:
        out.append("<h2>Cited by</h2><ul>" + "".join(
            f"<li>{rec_link(c)} <span class='small muted'>({esc(ix.sources[ix.slug_of(c)].title)}"
            f", as “{esc(t)}”)</span></li>" for c, t in cited) + "</ul>")
    if len(fam) > 1:
        out.append(f"<h2>Type {esc(fam_key)}</h2><p>" + " · ".join(
            f"<strong>{esc(m.id)}</strong>" if m.id == r.id else rec_link(m) for m in fam)
            + "</p>")
    if r.corrections:
        out.append("<h2>Corrections from review</h2><p class='small muted'>field: old → new — "
                   "reason [evidence]</p><ul class=corr>"
                   + "".join(f"<li>{esc(c)}</li>" for c in r.corrections) + "</ul>")
    return layout(r.id, "".join(out))


# --- search ----------------------------------------------------------------------------------


def _select(name: str, label: str, options: list[tuple[str, str]], value: str) -> str:
    opts = "".join(
        f"<option value='{esc(v)}'{' selected' if v == value else ''}>{esc(t)}</option>"
        for v, t in [("", "any"), *options]
    )
    return f"<label>{label}<select name={name}>{opts}</select></label>"


def _year(v: int | None) -> str:
    return "" if v is None else str(v)


def search_page(
    ix: BrowseIndex, q: Query, results: list[FormRecord] | None, thumbs: bool = False
) -> str:
    form = (
        f"<form class=search action='{esc(links().search_action)}'>"
        f"<label>Text or reference<input name=q value='{esc(q.q)}'></label>"
        + _select("source", "Source", [(s.slug, s.title) for s in ix.sources.values()], q.source)
        + _select("ware", "Ware", [(w, w) for w in ix.wares], q.ware)
        + _select("vessel_class", "Shape", [(v, v) for v in ix.values("vessel_class")],
                  q.vessel_class)
        + _select("part", "Part", [(p, p) for p in ix.values("part_types")], q.part)
        + _select("archetype", "Archetype", [(a.id, a.name) for a in ARCHETYPES], q.archetype)
        + f"<label>Origin contains<input name=origin value='{esc(q.origin)}'></label>"
        + f"<label>Date from (−50 = 50 BC)<input name=date_from value='{_year(q.date_from)}'>"
          "</label>"
        + f"<label>Date to<input name=date_to value='{_year(q.date_to)}'></label>"
        + "<label>&nbsp;<span><input type=checkbox name=corrected value=1"
        + (" checked" if q.corrected else "") + "> corrected only</span></label>"
        + "<label>&nbsp;<span><input type=checkbox name=undated value=1"
        + (" checked" if q.undated else "") + "> undated only</span></label>"
        + "<label>&nbsp;<button>Search</button></label></form>"
    )
    body = "<h1>Search</h1>" + form
    if not links().live:  # a static build searches in the browser (search.js + search.json)
        body += (f"<div id=results data-thumbs='{int(thumbs)}'></div>"
                 f"<script src='{esc(links().home)}search.js'></script>")
    if results is not None:
        body += (f"<p>{len(results)} record(s). <span class='small muted'>A date filter keeps "
                 "records whose range overlaps it.</span></p>")
        if results:
            body += records_table(ix, results, show_source=True, group=False, thumbs=thumbs)
    return layout("Search", body, q=q.q)


def not_found(what: str) -> str:
    return layout("Not found", f"<h1>Not found</h1><p>{esc(what)}</p>")
