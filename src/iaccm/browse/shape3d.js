// Live 3D models of the automatically generated vessel shapes (iaccm shapes; docs/shapes.md).
// Each <canvas class="m3d" data-p="[[r,z],…]"> holds a normalised half-section (height 1); it is
// spun about the axis here and drawn with Canvas 2D (no WebGL, no libraries, works offline and
// in the static build). Visible models turn slowly about their own axis; drag to rotate freely
// (a trackball: any axis, any orientation); double-click or a button[data-reset] resets the view;
// data-size="big" adds
// finer geometry. data-h (optional) holds handles — [[thickness, width, [[r,z],…]], …] — each
// swept as an oval tube on both sides of the vessel. A button[data-obj] downloads it as OBJ.
(function () {
  "use strict";
  const BASE = [178, 96, 58]; // earthenware
  const LIGHT = norm([-0.45, 0.6, -0.65]); // towards the light: up-left, on the viewer's side
  function norm(v) { const l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; }

  // 3x3 matrices, row-major arrays of 9
  function mul(A, B) {
    const C = new Array(9);
    for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++)
      C[r * 3 + c] = A[r * 3] * B[c] + A[r * 3 + 1] * B[3 + c] + A[r * 3 + 2] * B[6 + c];
    return C;
  }
  const I3 = () => [1, 0, 0, 0, 1, 0, 0, 0, 1];
  function rotX(a) { const c = Math.cos(a), s = Math.sin(a); return [1, 0, 0, 0, c, -s, 0, s, c]; }
  function rotY(a) { const c = Math.cos(a), s = Math.sin(a); return [c, 0, s, 0, 1, 0, -s, 0, c]; }
  function orthonormal(M) { // re-orthogonalise rows (Gram-Schmidt) so many small drags never drift
    let a = norm([M[0], M[1], M[2]]), b = [M[3], M[4], M[5]];
    const d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    b = norm([b[0] - d * a[0], b[1] - d * a[1], b[2] - d * a[2]]);
    const c = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    return [...a, ...b, ...c];
  }

  function thin(poly, max) { // keep at most `max` points, always the extremes of z
    if (poly.length <= max) return poly;
    const step = poly.length / max, out = [];
    for (let i = 0; i < max; i++) out.push(poly[Math.floor(i * step)]);
    return out;
  }

  function revolve(poly, seg) {
    const n = poly.length, v = new Float64Array(n * seg * 3), q = [];
    for (let i = 0; i < n; i++) {
      const r = Math.max(0, poly[i][0]), z = poly[i][1] - 0.5; // centre on the origin
      for (let j = 0; j < seg; j++) {
        const t = (2 * Math.PI * j) / seg, k = (i * seg + j) * 3;
        v[k] = r * Math.cos(t); v[k + 1] = r * Math.sin(t); v[k + 2] = z;
      }
    }
    for (let i = 0; i < n; i++) for (let j = 0; j < seg; j++) {
      const i2 = (i + 1) % n, j2 = (j + 1) % seg;
      q.push([i * seg + j, i2 * seg + j, i2 * seg + j2, i * seg + j2]);
    }
    // orient quads outward: flip all if the signed volume is negative
    let vol = 0;
    for (const [a, b, c] of q) {
      const A = a * 3, B = b * 3, C = c * 3;
      vol += v[A] * (v[B + 1] * v[C + 2] - v[B + 2] * v[C + 1]) -
             v[A + 1] * (v[B] * v[C + 2] - v[B + 2] * v[C]) +
             v[A + 2] * (v[B] * v[C + 1] - v[B + 1] * v[C]);
    }
    if (vol < 0) for (const f of q) f.reverse();
    return { v, q };
  }

  function tube(path, thick, width, side, seg, z0) { // an oval tube along a handle centreline
    const n = path.length, v = new Float64Array(n * seg * 3), q = [];
    const C = path.map((p) => [side * p[0], 0, p[1] - z0]);
    for (let i = 0; i < n; i++) {
      const a = C[Math.max(0, i - 1)], b = C[Math.min(n - 1, i + 1)];
      let tx = b[0] - a[0], tz = b[2] - a[2]; const l = Math.hypot(tx, tz) || 1; tx /= l; tz /= l;
      const ix = tz, iz = -tx; // in-plane normal (across = y)
      for (let j = 0; j < seg; j++) {
        const f = (2 * Math.PI * j) / seg, ca = Math.cos(f) * thick / 2, sb = Math.sin(f) * width / 2;
        const k = (i * seg + j) * 3;
        v[k] = C[i][0] + ca * ix; v[k + 1] = sb; v[k + 2] = C[i][2] + ca * iz;
      }
    }
    for (let i = 0; i < n - 1; i++) for (let j = 0; j < seg; j++) {
      const j2 = (j + 1) % seg;
      q.push([i * seg + j, (i + 1) * seg + j, (i + 1) * seg + j2, i * seg + j2]);
    }
    // outward: the first quad's normal must point away from the centreline
    const P = (k) => [v[k * 3], v[k * 3 + 1], v[k * 3 + 2]], f = q[0];
    const p0 = P(f[0]), p1 = P(f[1]), p2 = P(f[2]), p3 = P(f[3]);
    const u = [p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]], w = [p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2]];
    const nn = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
    const out = [(p0[0] + p2[0]) / 2 - (C[0][0] + C[1][0]) / 2, (p0[1] + p2[1]) / 2, (p0[2] + p2[2]) / 2 - (C[0][2] + C[1][2]) / 2];
    if (nn[0] * out[0] + nn[1] * out[1] + nn[2] * out[2] < 0) for (const g of q) g.reverse();
    return { v, q };
  }

  function merge(parts) {
    let nv = 0; for (const p of parts) nv += p.v.length;
    const v = new Float64Array(nv), q = []; let off = 0;
    for (const p of parts) {
      v.set(p.v, off); const base = off / 3;
      for (const f of p.q) q.push([f[0] + base, f[1] + base, f[2] + base, f[3] + base]);
      off += p.v.length;
    }
    return { v, q };
  }

  function solid(poly, handles, seg, hseg) {
    const parts = [revolve(poly, seg)];
    for (const [t, w, path] of handles) for (const s of [1, -1]) parts.push(tube(path, t, w, s, hseg, 0.5));
    return merge(parts);
  }

  function draw(m) {
    const { ctx, w, h, mesh, scale } = m;
    const cy = Math.cos(m.yaw), sy = Math.sin(m.yaw), cp = Math.cos(m.pitch), sp = Math.sin(m.pitch);
    const V = mesh.v, n = V.length / 3, P = new Float64Array(n * 3);
    // view space: x right, y up, depth +z away from the viewer. The vessel first spins about its
    // own axis (yaw) and is tilted so the mouth leans towards the viewer (pitch); then the
    // trackball rotation m.rot (any orientation, from dragging) is applied in view space.
    const R = m.rot;
    for (let i = 0; i < n; i++) {
      const x = V[i * 3], y = V[i * 3 + 1], z = V[i * 3 + 2];
      const x1 = x * cy - y * sy, y1 = x * sy + y * cy;
      const a = x1, b = z * cp + y1 * sp, c = y1 * cp - z * sp;
      P[i * 3] = R[0] * a + R[1] * b + R[2] * c;
      P[i * 3 + 1] = R[3] * a + R[4] * b + R[5] * c;
      P[i * 3 + 2] = R[6] * a + R[7] * b + R[8] * c;
    }
    const faces = [];
    for (const f of mesh.q) {
      const a = f[0] * 3, b = f[1] * 3, c = f[2] * 3, d = f[3] * 3;
      // normal of the quad from its diagonals (robust where an edge collapses on the axis)
      const ux = P[c] - P[a], uy = P[c + 1] - P[a + 1], uz = P[c + 2] - P[a + 2];
      const vx = P[d] - P[b], vy = P[d + 1] - P[b + 1], vz = P[d + 2] - P[b + 2];
      // (x right, y up, depth away) is a left-handed frame, so the cross product comes out
      // reversed: negate it to get the outward normal
      const nx = uz * vy - uy * vz, ny = ux * vz - uz * vx, nz = uy * vx - ux * vy;
      if (nz >= 0) continue; // outward normal points away from the viewer: hidden
      const l = Math.hypot(nx, ny, nz) || 1;
      const lum = Math.max(0, (nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2]) / l);
      faces.push([(P[a + 2] + P[b + 2] + P[c + 2] + P[d + 2]) / 4, f, 0.32 + 0.68 * lum]);
    }
    faces.sort((A, B) => B[0] - A[0]);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const s = scale * Math.min(w, h), ox = w / 2, oy = h / 2;
    ctx.lineJoin = "round"; ctx.lineWidth = 0.6;
    for (const [, f, k] of faces) {
      const col = `rgb(${BASE[0] * k | 0},${BASE[1] * k | 0},${BASE[2] * k | 0})`;
      ctx.beginPath();
      for (let t = 0; t < 4; t++) {
        const i = f[t] * 3, X = ox + P[i] * s, Y = oy - P[i + 1] * s;
        if (t) ctx.lineTo(X, Y); else ctx.moveTo(X, Y);
      }
      ctx.closePath(); ctx.fillStyle = col; ctx.strokeStyle = col; ctx.fill(); ctx.stroke();
    }
  }

  const models = [];
  function setup(cv) {
    let poly;
    try { poly = JSON.parse(cv.dataset.p); } catch (e) { return; }
    const big = cv.dataset.size === "big";
    const dpr = window.devicePixelRatio || 1;
    const w = Math.round(cv.clientWidth * dpr) || cv.width, h = Math.round(cv.clientHeight * dpr) || cv.height;
    cv.width = w; cv.height = h;
    let handles = [];
    try { handles = JSON.parse(cv.dataset.h || "[]"); } catch (e) { handles = []; }
    const p = thin(poly, big ? 220 : 70);
    const rmax = Math.max(...p.map((x) => x[0]),
      ...handles.map(([t, wd, path]) => Math.max(...path.map((x) => x[0])) + t / 2));
    const m = {
      cv, ctx: cv.getContext("2d"), w, h, mesh: solid(p, handles, big ? 64 : 28, big ? 12 : 8),
      scale: 0.92 / (2 * Math.hypot(rmax, 0.5)), yaw: Math.random() * 6.28, pitch: 0.32, rot: I3(),
      visible: false, held: 0, big,
    };
    models.push(m);
    draw(m);
    let drag = null;
    cv.addEventListener("pointerdown", (e) => { drag = [e.clientX, e.clientY]; m.held = Infinity; cv.setPointerCapture(e.pointerId); });
    cv.addEventListener("pointermove", (e) => {
      if (!drag) return;
      // trackball: the surface under the pointer follows it. Horizontal motion turns about the
      // screen's vertical axis, vertical motion about its horizontal axis; composed in view
      // space, so repeated drags reach every orientation (no limit on tilt, upside down too).
      const dx = (e.clientX - drag[0]) * 0.012, dy = (e.clientY - drag[1]) * 0.012;
      m.rot = orthonormal(mul(mul(rotX(-dy), rotY(-dx)), m.rot));
      drag = [e.clientX, e.clientY]; draw(m);
    });
    cv.addEventListener("dblclick", () => reset(m));
    const up = () => { drag = null; m.held = performance.now() + 2500; };
    cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up);
    io.observe(cv);
  }

  function reset(m) { m.rot = I3(); m.pitch = 0.32; m.held = 0; draw(m); }

  const io = new IntersectionObserver((es) => {
    for (const e of es) { const m = models.find((x) => x.cv === e.target); if (m) m.visible = e.isIntersecting; }
  });
  let last = 0;
  function tick(t) {
    const dt = Math.min(0.05, (t - last) / 1000); last = t;
    for (const m of models) {
      if (!m.visible || t < m.held) continue;
      m.yaw += dt * (m.big ? 0.5 : 0.7); draw(m);
    }
    requestAnimationFrame(tick);
  }

  function obj(cv) { // the full-resolution solid as OBJ
    const poly = JSON.parse(cv.dataset.p), seg = 96;
    const mesh = solid(poly, JSON.parse(cv.dataset.h || "[]"), seg, 16), V = mesh.v;
    const lines = ["# " + (cv.dataset.name || "vessel") +
      " — AUTOMATICALLY GENERATED from a typology drawing (IACCM). Height normalised to 1."];
    for (let i = 0; i < V.length; i += 3)
      lines.push("v " + V[i].toFixed(5) + " " + V[i + 1].toFixed(5) + " " + (V[i + 2] + 0.5).toFixed(5));
    for (const f of mesh.q) lines.push("f " + f.map((k) => k + 1).join(" "));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/plain" }));
    a.download = (cv.dataset.name || "vessel").replace(/[^A-Za-z0-9._-]+/g, "_") + ".obj";
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  function start() {
    document.querySelectorAll("canvas.m3d").forEach(setup);
    document.querySelectorAll("button[data-obj]").forEach((b) => b.addEventListener("click", () => {
      const cv = document.getElementById(b.dataset.obj); if (cv) obj(cv);
    }));
    document.querySelectorAll("button[data-reset]").forEach((b) => b.addEventListener("click", () => {
      const m = models.find((x) => x.cv.id === b.dataset.reset); if (m) reset(m);
    }));
    if (models.length) requestAnimationFrame(tick);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
