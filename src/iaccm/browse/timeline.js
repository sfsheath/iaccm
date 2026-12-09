// Timeline of the catalogue (iaccm browse): wares on the left, each with its spread of dates;
// the chosen forms on a time axis, with their drawings (or as date bars for large selections).
// Data: timeline.json (pages.timeline_data). State lives in the URL hash, so views can be shared.
(() => {
  "use strict";
  const me = document.currentScript;
  const root = document.getElementById("tl");
  if (!root || !me) return;
  const DRAW_MAX = +me.dataset.max || 500;
  const FLOOR = -1000;              // earlier starts are clamped (and marked): data outliers
  const TW = 72, TH = 56, CARD_H = 82, GAP = 6, BAR_H = 8, GROUP_H = 20;
  const $ = (id) => document.getElementById(id);
  const view = $("tlview"), wares = $("tlwares"), sum = $("tlsum"), peek = $("tlpeek");
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const yr = (y) => (y < 0 ? `${-y} BC` : `AD ${Math.max(1, y)}`);
  const span = (r) => (r.d0 == null ? `? – ${yr(r.d1)}` : r.d1 == null ? `${yr(r.d0)} – ?`
    : `${yr(r.d0)} – ${yr(r.d1)}`);
  const fold = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const median = (xs) => { const s = [...xs].sort((a, b) => a - b); return s[s.length >> 1]; };
  const hue = (s) => { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
  const colour = (s) => `hsl(${hue(s)},55%,42%)`;

  const st = { w: new Set(), v: "", s: "", z: 1, sort: "date" };
  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    st.w = new Set((p.get("w") || "").split("|").filter(Boolean));
    st.v = p.get("v") || ""; st.s = p.get("s") || ""; st.z = +p.get("z") || 1;
  }
  function writeHash() {
    const p = new URLSearchParams();
    if (st.w.size) p.set("w", [...st.w].join("|"));
    if (st.v) p.set("v", st.v);
    if (st.s) p.set("s", st.s);
    if (st.z !== 1) p.set("z", st.z);
    history.replaceState(null, "", "#" + p.toString());
  }

  let all = [], dated = [], sources = {}, G0 = FLOOR, G1 = 800;
  fetch(me.dataset.json).then((res) => res.json()).then(init).catch(() => {
    view.append(el("div", "tlhint", "Could not load the timeline data."));
  });

  function init(data) {
    sources = data.sources;
    all = data.records;
    for (const r of all) {
      if (r.d0 == null && r.d1 == null) continue;
      const a = r.d0 ?? r.d1, b = r.d1 ?? r.d0;
      r.open = r.d0 == null || r.d1 == null;
      r.clamped = a < FLOOR;
      r.a = Math.max(FLOOR, a); r.b = Math.max(r.a, b); r.mid = (r.a + r.b) / 2;
      dated.push(r);
    }
    G0 = Math.floor(Math.min(...dated.map((r) => r.a)) / 50) * 50;
    G1 = Math.ceil(Math.max(...dated.map((r) => r.b)) / 50) * 50;
    const srcSel = $("tls"), clsSel = $("tlv");
    const nSrc = {}, nCls = {};
    for (const r of dated) { nSrc[r.s] = (nSrc[r.s] || 0) + 1; nCls[r.v] = (nCls[r.v] || 0) + 1; }
    for (const [k, t] of Object.entries(sources)) {
      if (nSrc[k]) srcSel.append(new Option(`${t} (${nSrc[k]})`, k));
    }
    for (const v of Object.keys(nCls).filter(Boolean).sort()) {
      clsSel.append(new Option(`${v} (${nCls[v]})`, v));
    }
    readHash();
    srcSel.value = st.s; clsSel.value = st.v;
    srcSel.onchange = () => { st.s = srcSel.value; changed(true); };
    clsSel.onchange = () => { st.v = clsSel.value; changed(true); };
    $("tlwf").oninput = renderWares;
    $("tlsort").onchange = (e) => { st.sort = e.target.value; renderWares(); };
    $("tlclr").onclick = () => {
      st.w.clear(); st.v = ""; st.s = ""; st.z = 1; srcSel.value = ""; clsSel.value = "";
      changed(true);
    };
    $("tlzi").onclick = () => zoom(2);
    $("tlzo").onclick = () => zoom(0.5);
    $("tlzf").onclick = () => zoom(0);
    view.addEventListener("scroll", () => {
      for (const g of view.querySelectorAll(".tlg")) g.style.transform = `translateX(${view.scrollLeft}px)`;
    });
    view.addEventListener("mouseover", showPeek);
    view.addEventListener("mousemove", movePeek);
    view.addEventListener("mouseout", (e) => { if (e.target.dataset.k != null) peek.style.display = "none"; });
    let t = 0;
    window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(renderView, 150); });
    window.addEventListener("hashchange", () => {
      readHash(); srcSel.value = st.s; clsSel.value = st.v; changed(true, false);
    });
    if (!st.w.size && !st.v) {  // open on something: the first ware in the list, checked
      renderWares();
      if (listed.length) st.w.add(listed[0].w);
    }
    changed(true, !!st.w.size);
  }

  function changed(list, hash = true) {
    if (hash) writeHash();
    if (list) renderWares();
    renderView();
  }

  // Forms in the current source and class filters (the ware list counts these).
  const pool = () => dated.filter((r) => (!st.s || r.s === st.s) && (!st.v || r.v === st.v));

  // --- ware list ------------------------------------------------------------------------------
  let listed = [];
  function renderWares() {
    const by = new Map();
    for (const r of pool()) { if (!by.has(r.w)) by.set(r.w, []); by.get(r.w).push(r); }
    for (const w of st.w) if (!by.has(w)) by.set(w, []);  // a chosen ware stays visible
    const f = fold($("tlwf").value.trim());
    let rows = [...by.entries()].map(([w, rs]) => ({ w, rs, med: rs.length ? median(rs.map((r) => r.mid)) : 1e9 }));
    if (f) rows = rows.filter((x) => fold(x.w).includes(f) || st.w.has(x.w));
    const cmp = { az: (a, b) => a.w.localeCompare(b.w), n: (a, b) => b.rs.length - a.rs.length,
      date: (a, b) => a.med - b.med || a.w.localeCompare(b.w) }[st.sort];
    rows.sort((a, b) => (st.w.has(b.w) - st.w.has(a.w)) || cmp(a, b));  // chosen wares first
    listed = rows;
    wares.replaceChildren();
    for (const x of rows) {
      const row = el("label", "tlw" + (st.w.has(x.w) ? " on" : ""));
      const cb = el("input"); cb.type = "checkbox"; cb.checked = st.w.has(x.w);
      cb.onchange = () => { cb.checked ? st.w.add(x.w) : st.w.delete(x.w); row.classList.toggle("on", cb.checked); changed(false); };
      const srcs = [...new Set(x.rs.map((r) => sources[r.s] || r.s))].join(", ");
      const nm = el("span", "nm", x.w); nm.title = `${x.w}${srcs ? " — " + srcs : ""}`;
      const cv = el("canvas"); cv.width = 104; cv.height = 14;
      strip(cv, x.rs);
      cv.title = x.rs.length ? `${yr(Math.min(...x.rs.map((r) => r.a)))} – ${yr(Math.max(...x.rs.map((r) => r.b)))}` : "";
      row.append(cb, nm, el("span", "n", String(x.rs.length)), cv);
      wares.append(row);
    }
  }

  // Density of a ware's forms over the whole catalogue's span (each form spread over its range).
  function strip(cv, rs) {
    const g = cv.getContext("2d"), W = cv.width, H = cv.height, n = W / 2;
    const bins = new Float32Array(n), k = n / (G1 - G0);
    for (const r of rs) {
      const i0 = Math.max(0, Math.floor((r.a - G0) * k)), i1 = Math.min(n - 1, Math.floor((r.b - G0) * k));
      const wgt = 1 / (i1 - i0 + 1);
      for (let i = i0; i <= i1; i++) bins[i] += wgt;
    }
    const mx = Math.max(...bins) || 1;
    g.fillStyle = "#f3f0ea"; g.fillRect(0, 0, W, H);
    g.fillStyle = "#c9c2b5";  // AD 1
    g.fillRect(Math.round((0 - G0) * k * 2), 0, 1, H);
    g.fillStyle = "#8a3b12";
    for (let i = 0; i < n; i++) {
      if (!bins[i]) continue;
      const h = Math.max(2, Math.round((bins[i] / mx) * H));
      g.fillRect(i * 2, H - h, 2, h);
    }
  }

  // --- timeline -------------------------------------------------------------------------------
  let lastLo = 0, lastK = 1;
  function zoom(f) {
    const centre = lastLo + (view.scrollLeft + view.clientWidth / 2) / lastK;
    st.z = f === 0 ? 1 : Math.min(64, Math.max(1, st.z * f));
    writeHash(); renderView();
    view.scrollLeft = (centre - lastLo) * lastK - view.clientWidth / 2;
  }

  let shown = [];
  function renderView() {
    view.replaceChildren(); peek.style.display = "none"; shown = [];
    if (!st.w.size && !st.v) {
      sum.innerHTML = "&nbsp;";
      view.append(el("div", "tlhint", "Choose one or more wares on the left, or a vessel class "
        + "above (all wares). The strips show where each ware's forms fall in time; AD 1 is "
        + "the grey mark."));
      return;
    }
    const set = pool().filter((r) => !st.w.size || st.w.has(r.w));
    const undated = all.filter((r) => r.a == null && (!st.s || r.s === st.s) && (!st.v || r.v === st.v)
      && (!st.w.size || st.w.has(r.w))).length;
    if (!set.length) {
      sum.textContent = undated ? `${undated} forms, none dated.` : "No forms.";
      return;
    }
    const draw = set.length <= DRAW_MAX;
    let lo = Math.floor((Math.min(...set.map((r) => r.a)) - 25) / 50) * 50;
    let hi = Math.ceil((Math.max(...set.map((r) => r.b)) + 25) / 50) * 50;
    const avail = view.clientWidth - 2;
    const k = (avail / (hi - lo)) * st.z, W = Math.max(avail, Math.ceil((hi - lo) * k));
    lastLo = lo; lastK = k;
    const X = (y) => (y - lo) * k;
    const wareN = new Set(set.map((r) => r.w)).size, clsN = new Set(set.map((r) => r.v)).size;
    sum.textContent = `${set.length} dated form${set.length === 1 ? "" : "s"}, ${yr(lo + 25)} – ${yr(hi - 25)}`
      + (draw ? "" : ` — shown as date bars; narrow to ${DRAW_MAX} or fewer to see the drawings`)
      + (undated ? `; ${undated} undated not shown` : "")
      + (set.some((r) => r.clamped) ? `; starts before ${yr(FLOOR)} shown at ${yr(FLOOR)}` : "") + ".";

    // axis
    const axis = el("div", "tlaxis"); axis.style.width = W + "px";
    const step = [10, 25, 50, 100, 200, 250, 500, 1000].find((s) => s * k >= 70) || 1000;
    const body = el("div", "tlbody"); body.style.width = W + "px";
    for (let y = Math.ceil(lo / step) * step; y <= hi; y += step) {
      const t = el("span", "", yr(y)); t.style.left = X(y) + "px"; axis.append(t);
      const gl = el("div", "tlgl"); gl.style.left = X(y) + "px";
      if (y === 0) gl.style.background = "#c9c2b5";
      body.append(gl);
    }

    // groups: by vessel class when several, else by ware when several
    const key = clsN > 1 ? (r) => r.v || "(no class)" : wareN > 1 ? (r) => r.w : () => "";
    const gm = new Map();
    for (const r of set) { const g = key(r); if (!gm.has(g)) gm.set(g, []); gm.get(g).push(r); }
    const groups = [...gm.entries()].map(([name, rs]) => ({ name, rs, med: median(rs.map((r) => r.mid)) }))
      .sort((a, b) => a.med - b.med);

    let y = 6;
    for (const g of groups) {
      if (g.name) {
        const h = el("div", "tlg", `${g.name} (${g.rs.length})`); h.style.top = y + "px"; body.append(h);
        y += GROUP_H;
      }
      const items = g.rs.map((r) => {
        const x0 = X(r.a), x1 = Math.max(X(r.b), x0 + 2);
        if (!draw) return { r, x0, x1, L: x0, R: x1 };
        const tl = Math.min(Math.max((x0 + x1) / 2 - TW / 2, 0), W - TW);
        return { r, x0, x1, tl, L: Math.min(x0, tl), R: Math.max(x1, tl + TW) };
      }).sort((a, b) => a.L - b.L || a.R - b.R);
      const lanes = [], lh = draw ? CARD_H : BAR_H, pad = draw ? GAP : 3;
      for (const it of items) {
        let i = lanes.findIndex((e) => e <= it.L);
        if (i < 0) { i = lanes.length; lanes.push(0); }
        lanes[i] = it.R + pad;
        place(body, it, y + i * lh, draw);
      }
      y += lanes.length * lh + 12;
    }
    body.style.height = y + "px";
    view.append(axis, body);
    view.scrollTop = 0;
  }

  function place(body, it, top, draw) {
    const r = it.r, k = shown.push(r) - 1;
    const bar = el(draw ? "div" : "a", (draw ? "tlb" : "tlbar") + (r.open ? " open" : ""));
    bar.style.cssText = `left:${it.x0}px;width:${it.x1 - it.x0}px;background-color:${colour(r.w)};`
      + `top:${draw ? top + TH + 15 : top}px`;
    bar.dataset.k = k;
    if (!draw) { bar.href = r.u; body.append(bar); return; }
    const a = el("a", "tlc"); a.href = r.u; a.style.left = it.tl + "px"; a.style.top = top + "px";
    if (r.th) {
      const im = el("img"); im.loading = "lazy"; im.alt = r.i; im.src = r.th; im.dataset.k = k;
      im.onerror = () => { r.th = null; im.replaceWith(Object.assign(el("span", "noimg", r.i), { title: "no drawing" })); };
      a.append(im);
    } else {
      const s = el("span", "noimg", r.i); s.dataset.k = k; a.append(s);
    }
    const lab = el("span", "tll", r.i); lab.dataset.k = k;
    a.append(lab);
    body.append(a, bar);
  }

  // --- hover: a larger drawing and the facts, outside the scrolling box -----------------------
  function showPeek(e) {
    const k = e.target.dataset && e.target.dataset.k;
    if (k == null) return;
    const r = shown[+k];
    peek.replaceChildren();
    if (r.th) { const im = el("img"); im.src = r.th; im.alt = ""; peek.append(im); }
    peek.append(el("div", "", r.i), el("div", "muted", `${r.w}${r.v ? " · " + r.v : ""}`),
      el("div", "", span(r) + (r.clamped ? " (start out of range)" : "")),
      el("div", "muted small", sources[r.s] || r.s));
    peek.style.display = "block";
    movePeek(e);
  }
  function movePeek(e) {
    if (peek.style.display !== "block") return;
    const w = peek.offsetWidth, h = peek.offsetHeight;
    let x = e.clientX + 16, y = e.clientY + 16;
    if (x + w > innerWidth - 8) x = e.clientX - w - 16;
    if (y + h > innerHeight - 8) y = Math.max(8, innerHeight - h - 8);
    peek.style.left = x + "px"; peek.style.top = y + "px";
  }
})();
