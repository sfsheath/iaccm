// Search for the static catalogue build (iaccm browse --build): filters search.json in the
// browser with the same filters as the live server's /search. Each query word must begin a word
// of the record's text or of the names it is cited by ("Hayes 50B", "Keay 25B"); records holding
// the whole query as a phrase come first.
(function () {
  "use strict";
  const box = document.getElementById("results");
  if (!box) return;
  const dataUrl = new URL("search.json", document.currentScript.src);
  const thumbs = box.dataset.thumbs === "1";
  const P = new URLSearchParams(location.search);
  const form = document.querySelector("form.search");
  for (const [k, v] of P) {
    const el = form.elements[k];
    if (!el) continue;
    if (el.type === "checkbox") el.checked = !!v; else el.value = v;
  }
  const head = document.querySelector("header input[name=q]");
  if (head) head.value = P.get("q") || "";
  const KEYS = ["q", "source", "ware", "vessel_class", "part", "origin", "archetype",
                "date_from", "date_to", "corrected", "undated"];
  if (!KEYS.some((k) => P.get(k))) return;

  const norm = (s) => s.replace(/ı/g, "i").normalize("NFKD").replace(/[̀-ͯ]/g, "")
    .toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  function year(t) { // '-50', '50 BC', 'AD 50', '50' → signed year (negative = BC)
    t = (t || "").trim().toUpperCase().replace("BCE", "BC").replace(/\bCE\b/, "");
    const m = t.match(/^(AD\s*)?(-?\d+)\s*(BC)?$/);
    if (!m) return null;
    const y = parseInt(m[2], 10);
    return m[3] ? -Math.abs(y) : y;
  }
  const phrase = " " + norm(P.get("q") || "");
  const q = {
    words: norm(P.get("q") || "").split(" ").filter(Boolean).map((w) => " " + w),
    source: P.get("source") || "", ware: P.get("ware") || "",
    v: P.get("vessel_class") || "", part: P.get("part") || "",
    origin: (P.get("origin") || "").toLowerCase(), arch: P.get("archetype") || "",
    from: year(P.get("date_from")), to: year(P.get("date_to")),
    corrected: !!P.get("corrected"), undated: !!P.get("undated"),
  };
  function ok(r) {
    if (q.source && r.s !== q.source) return false;
    if (q.ware && r.w !== q.ware) return false;
    if (q.v && r.v !== q.v) return false;
    if (q.part && !r.p.includes(q.part)) return false;
    if (q.origin && !r.o.toLowerCase().includes(q.origin)) return false;
    if (q.arch && !r.a.includes(q.arch)) return false;
    if (q.corrected && !r.c) return false;
    const dated = r.d0 !== null || r.d1 !== null;
    if (q.undated && dated) return false;
    if (q.from !== null || q.to !== null) {
      if (!dated) return false;
      const s = r.d0 !== null ? r.d0 : r.d1, e = r.d1 !== null ? r.d1 : r.d0;
      if (q.to !== null && s > q.to) return false;
      if (q.from !== null && e < q.from) return false;
    }
    return q.words.every((w) => (" " + r.x).includes(w));
  }
  const exact = (r) => (" " + r.x + " ").includes(phrase + " ");
  const MAX = 1000;
  box.innerHTML = "<p class=muted>Searching…</p>";
  fetch(dataUrl).then((res) => res.json()).then((data) => {
    let hits = data.records.filter(ok);
    if (q.words.length) hits = hits.filter(exact).concat(hits.filter((r) => !exact(r)));
    const rows = hits.slice(0, MAX).map((r) =>
      "<tr>" + (thumbs ? "<td class=th>" + (r.th ? "<a href='" + esc(r.u) + "'><img src='" +
        esc(r.th) + "' alt='' loading=lazy></a>" : "") + "</td>" : "") +
      "<td class=id><a href='" + esc(r.u) + "'>" + esc(r.i) + "</a>" +
      (r.c ? " <span class=ed title='corrected in review'>✎</span>" : "") +
      (r.m ? " <a href='" + esc(r.u) + "#model'><span class='badge auto' title='" +
        "Automatically generated 3D model: traced by computer from the drawing; not checked " +
        "by a specialist.'>3D · auto</span></a>" : "") + "</td>" +
      "<td class=small>" + esc(data.sources[r.s] || r.s) + "</td><td>" + esc(r.v || "—") +
      "</td><td class=small>" + esc(r.p.filter((p) => p !== "unknown").join(", ") || "—") +
      "</td><td>" + esc(r.dt) + "</td><td class=small>" + esc(r.o) + "</td><td class=small>" +
      esc(r.ci) + "</td></tr>").join("");
    box.innerHTML = "<p>" + hits.length + " record(s)" +
      (hits.length > MAX ? ", first " + MAX + " shown" : "") +
      ". <span class='small muted'>A date filter keeps records whose range overlaps it.</span>" +
      "</p>" + (hits.length ? "<table><tr>" + (thumbs ? "<th></th>" : "") +
      "<th>Record</th><th>Source</th><th>Shape</th><th>Parts</th><th>Date</th><th>Origin</th>" +
      "<th>Cited</th></tr>" + rows + "</table>" : "");
  }).catch((e) => { box.innerHTML = "<p>Search data could not be loaded: " + esc(e) + "</p>"; });
})();
