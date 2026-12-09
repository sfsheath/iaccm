"""The local HTTP server behind ``iaccm browse --serve`` (stdlib only).

Copyright firewall (docs/copyright.md): drawing crops are rendered on demand from the user's own
PDFs, sent with ``Cache-Control: no-store``, and only when the server is bound to loopback. Bound
to anything else, the server serves facts and citations only and ``/crop`` answers 403."""

from __future__ import annotations

import io
import json
import re
import threading
import webbrowser
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ..catalog.models import FormRecord, SourcePointer, resolve_drawing_form
from ..config import get_settings
from ..ingest import pdf as pdfmod
from ..ingest.profiles import load_profiles
from ..log import get_logger
from ..shape.store import manifest_path
from . import pages
from .index import BrowseIndex, Query

log = get_logger(__name__)

LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
CROP_DPI = 150
THUMB_DPI = 150  # rendered, then downsampled into THUMB_PX (sharper than rendering small)
THUMB_PX = (800, 640)  # shown at 80x64, enlarged 5x on hover: 2x density at full size


@dataclass
class Response:
    status: int
    body: bytes
    ctype: str = "text/html; charset=utf-8"
    headers: dict[str, str] = field(default_factory=dict)


def parse_year(text: str) -> int | None:
    """'-50', '50 BC', 'AD 50', '50' → a signed year (negative = BC); blank or junk → None."""
    t = text.strip().upper().replace("BCE", "BC").replace("CE", "")
    m = re.fullmatch(r"(AD\s*)?(-?\d+)\s*(BC)?", t)
    if not m:
        return None
    y = int(m.group(2))
    return -abs(y) if m.group(3) else y


def query_from(params: dict[str, list[str]]) -> Query:
    def one(k: str) -> str:
        return params.get(k, [""])[0].strip()

    return Query(
        q=one("q"), source=one("source"), ware=one("ware"), vessel_class=one("vessel_class"),
        part=one("part"), origin=one("origin"), archetype=one("archetype"),
        date_from=parse_year(one("date_from")), date_to=parse_year(one("date_to")),
        corrected=bool(one("corrected")), undated=bool(one("undated")),
    )


class PdfResolver:
    """``find_source_pdf`` without re-hashing every PDF on every request: file name first (cheap),
    then content checksum, each PDF hashed once per (size, mtime)."""

    def __init__(self) -> None:
        self._sums: dict[tuple[Path, int, int], str] = {}
        self._lock = threading.Lock()

    def _checksum(self, p: Path) -> str:
        st = p.stat()
        key = (p, st.st_size, int(st.st_mtime))
        with self._lock:
            if key not in self._sums:
                self._sums[key] = pdfmod.checksum(p)
            return self._sums[key]

    def find(self, src: SourcePointer) -> Path | None:
        pdfs = pdfmod.local_pdfs()
        if src.source_file:
            for p in pdfs:
                if p.name == src.source_file:
                    return p
        if src.checksum:
            for p in pdfs:
                if self._checksum(p) == src.checksum:
                    return p
        return pdfs[0] if len(pdfs) == 1 else None


class BrowserApp:
    """Routes a GET to a page. The index is rebuilt when the catalogue, a profile or a
    corrections file changes on disk, so a re-run of ``apply-rules`` shows up on reload."""

    def __init__(self, crops_enabled: bool) -> None:
        self.crops_enabled = crops_enabled
        self.pdfs = PdfResolver()
        self._ix: BrowseIndex | None = None
        self._sig: tuple[tuple[str, float], ...] = ()
        self._lock = threading.Lock()
        self._render_lock = threading.Lock()
        self._thumbs: dict[str, bytes] = {}  # record id → PNG, in memory only, per index

    def _signature(self) -> tuple[tuple[str, float], ...]:
        s = get_settings()
        files = [s.bundle_path / "catalog.jsonl", manifest_path()]  # + generated 3D shapes
        for pat in ("*/profile.yaml", "*/corrections.yaml", "*/shapes.yaml"):
            files += sorted(s.sources_path.glob(pat))
        return tuple((str(f), f.stat().st_mtime) for f in files if f.exists())

    def index(self) -> BrowseIndex:
        with self._lock:
            sig = self._signature()
            if self._ix is None or sig != self._sig:
                load_profiles.cache_clear()
                self._ix = BrowseIndex.load()
                self._thumbs.clear()
                self._sig = sig
                log.info("browse: indexed %d records", len(self._ix.records))
            return self._ix

    def drawing(self, ix: BrowseIndex, rec: FormRecord) -> pages.Drawing:
        if not self.crops_enabled:
            return pages.Drawing("disabled")
        form = resolve_drawing_form(rec, ix.wares.get(rec.ware, []))
        if form is None or form.source is None or form.source.page_pdf is None:
            return pages.Drawing("no-pointer")
        pdf = self.pdfs.find(form.source)
        if pdf is None:
            return pages.Drawing("no-pdf", form)
        return pages.Drawing("ok", form, pdf.name)

    def pdf_here(self, ix: BrowseIndex) -> dict[str, bool]:
        names = {p.name for p in pdfmod.local_pdfs()}
        out: dict[str, bool] = {}
        for slug, s in ix.sources.items():
            files = {r.source.source_file for r in s.records if r.source} | {s.pdf}
            out[slug] = bool(names & {f for f in files if f})
        return out

    def handle(self, path: str, params: dict[str, list[str]]) -> Response:
        ix = self.index()

        def html(doc: str, status: int = 200) -> Response:
            return Response(status, doc.encode("utf-8"))

        def arg(k: str) -> str:
            return params.get(k, [""])[0]

        if path == "/":
            return html(pages.home(ix, self.pdf_here(ix), self.crops_enabled))
        if path == "/source":
            s = ix.sources.get(arg("s"))
            if s is None:
                return html(pages.not_found(f"No source {arg('s')!r}."), 404)
            here = self.pdf_here(ix).get(s.slug, False)
            return html(pages.source_page(ix, s, here, thumbs=self.crops_enabled and here))
        if path == "/ware":
            if arg("w") not in ix.wares:
                return html(pages.not_found(f"No ware {arg('w')!r}."), 404)
            return html(pages.ware_page(ix, arg("w"), thumbs=self.crops_enabled))
        if path == "/record":
            r = ix.by_id.get(arg("id"))
            if r is None:
                return html(pages.not_found(f"No record {arg('id')!r}."), 404)
            return html(pages.record_page(ix, r, self.drawing(ix, r)))
        if path == "/search":
            q = query_from(params)
            res = None if q.is_empty() else ix.search(q)
            return html(pages.search_page(ix, q, res, thumbs=self.crops_enabled))
        if path in ("/shape3d.js", "/timeline.js"):
            js = Path(__file__).with_name(path[1:]).read_bytes()
            return Response(200, js, "text/javascript; charset=utf-8")
        if path == "/timeline":
            return html(pages.timeline_page(ix))
        if path == "/timeline.json":
            data = pages.timeline_data(ix, thumbs=self.crops_enabled)
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            return Response(200, body, "application/json; charset=utf-8")
        if path == "/crop":
            n = int(arg("d")) if arg("d").isdigit() else 0
            return self.crop(ix, arg("id"), whole_page=bool(arg("page")), thumb=bool(arg("thumb")),
                             n=n)
        if path == "/favicon.ico":
            return Response(204, b"", "image/x-icon")
        return html(pages.not_found(path), 404)

    def crop(
        self, ix: BrowseIndex, rec_id: str, whole_page: bool = False, thumb: bool = False,
        n: int = 0,
    ) -> Response:
        """Drawing ``n`` of a record: 0 its main drawing (or its type's), k its k-th further
        drawing (``FormRecord.drawings``, the record's own only)."""
        if not self.crops_enabled:
            return Response(403, b"drawings are served on loopback only", "text/plain")
        r = ix.by_id.get(rec_id)
        if n:
            if r is None or n > len(r.drawings) or r.drawings[n - 1].page_pdf is None or thumb:
                return Response(404, b"no drawing", "text/plain")
            src = r.drawings[n - 1]
        else:
            d = self.drawing(ix, r) if r else None
            if d is None or d.state != "ok" or d.form is None or d.form.source is None:
                return Response(404, b"no drawing", "text/plain")
            src = d.form.source
        pdf = self.pdfs.find(src)
        if pdf is None or src.page_pdf is None:
            return Response(404, b"source PDF not found", "text/plain")
        nocache = {"Cache-Control": "no-store, private"}
        if thumb:
            if not src.bbox:  # no located drawing: a whole page is no use as a thumbnail
                return Response(404, b"no drawing located", "text/plain")
            if rec_id not in self._thumbs:
                self._thumbs[rec_id] = self._thumbnail(pdf, src.page_pdf, src.bbox, src.rotate)
            return Response(200, self._thumbs[rec_id], "image/png", nocache)
        bbox = None if whole_page else src.bbox
        with self._render_lock:  # PyMuPDF rendering, one at a time
            png = pdfmod.render_region(pdf, src.page_pdf, bbox, dpi=CROP_DPI,
                                       rotate=0 if whole_page else src.rotate)
            data = png.read_bytes()
        return Response(200, data, "image/png", nocache)

    def _thumbnail(self, pdf: Path, page_pdf: int, bbox: list[float], rotate: int = 0) -> bytes:
        from PIL import Image

        with self._render_lock:
            png = pdfmod.render_region(pdf, page_pdf, bbox, dpi=THUMB_DPI, rotate=rotate)
            img = Image.open(png)
            img.load()
        img.thumbnail(THUMB_PX)
        buf = io.BytesIO()
        img.save(buf, "PNG", optimize=True)
        return buf.getvalue()


def _handler(app: BrowserApp) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (stdlib name)
            u = urlsplit(self.path)
            try:
                resp = app.handle(u.path, parse_qs(u.query))
            except Exception:  # a page bug must not kill the server
                log.exception("browse: %s failed", self.path)
                resp = Response(500, b"internal error (see the log)", "text/plain")
            self.send_response(resp.status)
            self.send_header("Content-Type", resp.ctype)
            self.send_header("Content-Length", str(len(resp.body)))
            for k, v in resp.headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(resp.body)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            log.debug("browse: " + format, *args)

    return Handler


def serve(host: str = "127.0.0.1", port: int = 7870, open_browser: bool = False) -> None:
    crops = host in LOOPBACK
    app = BrowserApp(crops_enabled=crops)
    app.index()  # fail fast on a bad catalogue, before announcing the URL
    server = ThreadingHTTPServer((host, port), _handler(app))
    shown = "127.0.0.1" if host in ("", "0.0.0.0") else host
    link = f"http://{shown}:{server.server_address[1]}/"
    print(f"IACCM catalogue browser: {link}  (Ctrl-C to stop)")
    if not crops:
        print("⚠  not bound to loopback: drawings are off (facts and citations only).")
    if open_browser:
        webbrowser.open(link)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
