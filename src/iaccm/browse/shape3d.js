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

  // --- the traced section → a smooth profile -------------------------------------------------
  // The section is a pixel contour, so it steps 1 px at a time; on a shallow wall (a plate floor)
  // the steps become rings. Resample it at 1 drawing-pixel, smooth it on a scale of a few pixels
  // (σ = 4 px: the profile stays within ~1-2 px of the trace; rims and feet are tens of pixels),
  // then resample evenly.
  // Points on the vessel axis stay on it.
  const AXIS = 1e-6;
  function perimeter(p) {
    let L = 0;
    for (let i = 0; i < p.length; i++) {
      const q = p[(i + 1) % p.length]; L += Math.hypot(q[0] - p[i][0], q[1] - p[i][1]);
    }
    return L;
  }
  function resample(p, step) { // closed polyline → points every `step` along it (corners kept)
    const out = [], n = p.length;
    let carry = 0;
    for (let i = 0; i < n; i++) {
      const a = p[i], b = p[(i + 1) % n], L = Math.hypot(b[0] - a[0], b[1] - a[1]);
      const axis = a[0] <= AXIS && b[0] <= AXIS;
      let t = carry;
      if (t === 0) out.push([a[0], a[1], axis || a[0] <= AXIS]);
      for (t = (t === 0 ? step : t); t < L; t += step) {
        const f = t / L; out.push([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, axis]);
      }
      carry = t - L;
    }
    return out;
  }
  function corners(p, w, deg) { // indices where the outline turns by > `deg` over ±w points
    const n = p.length, c = Math.cos((deg * Math.PI) / 180), ang = new Float64Array(n), out = [];
    if (n < 4 * w) return out;
    for (let i = 0; i < n; i++) {
      const a = p[(i - w + n) % n], b = p[i], d = p[(i + w) % n];
      const ux = b[0] - a[0], uy = b[1] - a[1], vx = d[0] - b[0], vy = d[1] - b[1];
      const l = Math.hypot(ux, uy) * Math.hypot(vx, vy) || 1;
      ang[i] = (ux * vx + uy * vy) / l; // cosine of the turn
    }
    for (let i = 0; i < n; i++) { // the sharpest point of each turn (local minimum of the cosine)
      if (ang[i] >= c) continue;
      let best = true;
      for (let j = -w; j <= w && best; j++) {
        const k = (i + j + n) % n;
        if (ang[k] < ang[i] || (ang[k] === ang[i] && j < 0)) best = false;
      }
      if (best) out.push(i);
    }
    return out;
  }
  // closed Gaussian smoothing (sigma in points) that never crosses a corner: corner points stay
  // exactly where they were traced, each stretch between corners is smoothed on its own, and
  // axis points keep r = 0
  function gauss(p, sigma, fixed) {
    const n = p.length, k = Math.max(1, Math.ceil(3 * sigma)), w = [];
    if (n < 5 || sigma <= 0) return p;
    const isFixed = new Uint8Array(n);
    for (const i of fixed || []) isFixed[i] = 1;
    for (let j = 0; j <= k; j++) w.push(Math.exp(-(j * j) / (2 * sigma * sigma)));
    return p.map((pt, i) => {
      if (isFixed[i]) return pt;
      let r = pt[0] * w[0], z = pt[1] * w[0], W = w[0];
      for (const dir of [1, -1]) {
        for (let j = 1; j <= k; j++) {
          const q = p[((i + dir * j) % n + n) % n];
          r += q[0] * w[j]; z += q[1] * w[j]; W += w[j];
          if (isFixed[((i + dir * j) % n + n) % n]) break; // a corner ends the stretch
        }
      }
      return [pt[2] ? 0 : Math.max(0, r / W), z / W, pt[2]];
    });
  }
  function decimate(p, fixed, step) { // keep every fixed point; between them, even spacing
    const n = p.length, keep = [...new Set(fixed)].sort((x, y) => x - y), out = [];
    if (!keep.length) keep.push(0);
    for (let c = 0; c < keep.length; c++) {
      const i0 = keep[c], i1 = c + 1 < keep.length ? keep[c + 1] : keep[0] + n;
      let L = 0;
      const cum = [0];
      for (let i = i0; i < i1; i++) {
        const a = p[i % n], b = p[(i + 1) % n]; L += Math.hypot(b[0] - a[0], b[1] - a[1]); cum.push(L);
      }
      out.push([...p[i0 % n].slice(0, 3), true]); // a corner (or the start)
      const m = Math.max(1, Math.round(L / step));
      for (let t = 1, j = 0; t < m; t++) { // interior points at even arc length
        const target = (L * t) / m;
        while (cum[j + 1] < target) j++;
        const f = (target - cum[j]) / ((cum[j + 1] - cum[j]) || 1);
        const A = p[(i0 + j) % n], B = p[(i0 + j + 1) % n];
        out.push([A[0] + (B[0] - A[0]) * f, A[1] + (B[1] - A[1]) * f, A[2] && B[2], false]);
      }
    }
    return out;
  }
  // A version-2 profile (iaccm shapes) is already smoothed and lists its corners: use it as it
  // is. Each point's normal averages its two segments; a corner gets two rings, one lit from
  // each side, so rims, feet and carinations stay crisp (as shape/revolve.py writes the OBJ).
  function stored(poly, corners, maxN) {
    const n = poly.length, cset = new Set(corners), seg = [], onAxis = [];
    let area = 0;
    for (let i = 0; i < n; i++) { const q = poly[(i + 1) % n]; area += poly[i][0] * q[1] - q[0] * poly[i][1]; }
    const sgn = area >= 0 ? 1 : -1;
    for (let i = 0; i < n; i++) {
      const q = poly[(i + 1) % n], dr = q[0] - poly[i][0], dz = q[1] - poly[i][1];
      const l = Math.hypot(dr, dz) || 1;
      seg.push([sgn * dz / l, -sgn * dr / l]); // outward normal of segment i → i+1
      onAxis.push(poly[i][0] <= AXIS && q[0] <= AXIS);
    }
    const unit = (v) => { const l = Math.hypot(v[0], v[1]) || 1; return [v[0] / l, v[1] / l]; };
    const p = [], nn = [];
    for (let i = 0; i < n; i++) {
      const ia = (i - 1 + n) % n;
      let before = seg[ia], after = seg[i];
      if (onAxis[ia]) before = after;
      if (onAxis[i]) after = before;
      const xy = [poly[i][0], poly[i][1]];
      if (cset.has(i)) { p.push(xy, xy); nn.push(unit(before), unit(after)); }
      else { p.push(xy); nn.push(unit([before[0] + after[0], before[1] + after[1]])); }
    }
    // the stored outline is lean (few points along a gentle curve); a canvas shades each band
    // flat, so subdivide, blending the normals between points (as smooth shading would)
    const m = p.length;
    let L = 0;
    for (let i = 0; i < m; i++) { const q = p[(i + 1) % m]; L += Math.hypot(q[0] - p[i][0], q[1] - p[i][1]); }
    const step = L / (maxN || 300), P = [], N = [];
    for (let i = 0; i < m; i++) {
      const a = p[i], b = p[(i + 1) % m], na = nn[i], nb = nn[(i + 1) % m];
      P.push(a); N.push(na);
      const k = Math.floor(Math.hypot(b[0] - a[0], b[1] - a[1]) / step);
      for (let t = 1; t < k; t++) {
        const f = t / k;
        P.push([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]);
        N.push(unit([na[0] + (nb[0] - na[0]) * f, na[1] + (nb[1] - na[1]) * f]));
      }
    }
    return { p: P, n: N };
  }
  function profile(poly, px, maxN) { // → { p: [[r, z]…], n: [[nr, nz]…] outward unit normals }
    const unit = 1 / (px > 20 ? px : 200);
    // corners: the outline turns by more than 35° within ±6 drawing-pixels (a pixel staircase
    // never does: over 6 px its steps average out); where it meets the axis is a corner too
    const raw = resample(poly, unit), fixed = corners(raw, 6, 35);
    for (let i = 0; i < raw.length; i++) {
      if (raw[i][2] !== raw[(i + 1) % raw.length][2]) fixed.push(raw[i][2] ? i : (i + 1) % raw.length);
    }
    const sm = gauss(raw, 4, fixed);
    const p = decimate(sm, fixed, Math.max(unit, perimeter(sm) / maxN));
    const n = p.length;
    let area = 0;
    for (let i = 0; i < n; i++) { const q = p[(i + 1) % n]; area += p[i][0] * q[1] - q[0] * p[i][1]; }
    const sgn = area >= 0 ? 1 : -1; // counter-clockwise in (r, z): outward = (dz, -dr)
    const seg = [], onAxis = [];
    for (let i = 0; i < n; i++) {
      const q = p[(i + 1) % n], dr = q[0] - p[i][0], dz = q[1] - p[i][1], l = Math.hypot(dr, dz) || 1;
      seg.push([dr / l, dz / l]);
      onAxis.push(p[i][0] <= AXIS && q[0] <= AXIS); // inside the solid, never seen
    }
    // vertex normals: segment directions averaged over ~12 drawing pixels, stopping at corners,
    // so the shading is smooth along a curve and breaks sharply at a rim, foot or carination.
    // At a corner point the normal is its incoming side's; the faces either side of the corner
    // ring are lit by their own side (see revolve: a corner ring is duplicated).
    const step = perimeter(p) / n, sig = Math.max(1, 12 * unit / step), k = Math.ceil(2 * sig);
    const nrm = (i, side) => { // side: -1 = the segments before point i, +1 = after, 0 = both
      let tr = 0, tz = 0;
      for (const dir of side ? [side] : [-1, 1]) {
        for (let j = 0; j < k; j++) {
          const sIdx = dir > 0 ? (i + j) % n : ((i - 1 - j) % n + n) % n;
          if (!onAxis[sIdx]) {
            const wgt = Math.exp(-((j + 0.5) * (j + 0.5)) / (2 * sig * sig));
            tr += seg[sIdx][0] * wgt; tz += seg[sIdx][1] * wgt;
          }
          const nextPt = dir > 0 ? (sIdx + 1) % n : sIdx; // the point this segment leads to
          if (p[nextPt][3]) break; // a corner ends the run
        }
      }
      if (!tr && !tz) { const d = seg[i]; tr = d[0]; tz = d[1]; }
      const l = Math.hypot(tr, tz) || 1;
      return [sgn * tz / l, -sgn * tr / l];
    };
    const out = [], nOut = [];
    for (let i = 0; i < n; i++) {
      if (p[i][3]) { // a corner: two rings at the same place, one lit from each side
        out.push([p[i][0], p[i][1]]); nOut.push(nrm(i, -1));
        out.push([p[i][0], p[i][1]]); nOut.push(nrm(i, 1));
      } else { out.push([p[i][0], p[i][1]]); nOut.push(nrm(i, 0)); }
    }
    return { p: out, n: nOut };
  }

  function revolve(prof, seg) {
    const poly = prof.p, N = prof.n;
    const n = poly.length, v = new Float64Array(n * seg * 3), nv = new Float64Array(n * seg * 3), q = [];
    for (let i = 0; i < n; i++) {
      const r = Math.max(0, poly[i][0]), z = poly[i][1] - 0.5; // centre on the origin
      for (let j = 0; j < seg; j++) {
        const t = (2 * Math.PI * j) / seg, k = (i * seg + j) * 3, c = Math.cos(t), s = Math.sin(t);
        v[k] = r * c; v[k + 1] = r * s; v[k + 2] = z;
        nv[k] = N[i][0] * c; nv[k + 1] = N[i][0] * s; nv[k + 2] = N[i][1];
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
    return { v, q, n: nv };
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

  function merge(parts) { // vertex normals where a part has them (the body), zero elsewhere
    let nv = 0; for (const p of parts) nv += p.v.length;
    const v = new Float64Array(nv), N = new Float64Array(nv), q = []; let off = 0;
    for (const p of parts) {
      v.set(p.v, off); if (p.n) N.set(p.n, off); const base = off / 3;
      for (const f of p.q) q.push([f[0] + base, f[1] + base, f[2] + base, f[3] + base]);
      off += p.v.length;
    }
    return { v, q, n: N };
  }

  function solid(prof, handles, seg, hseg) {
    const parts = [revolve(prof, seg)];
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
    const R = m.rot, NV = mesh.n, Q = new Float64Array(n * 3);
    // one orthogonal map for points and (smooth-shading) vertex normals alike
    const T = (src, dst, i) => {
      const x = src[i * 3], y = src[i * 3 + 1], z = src[i * 3 + 2];
      const x1 = x * cy - y * sy, y1 = x * sy + y * cy;
      const a = x1, b = z * cp + y1 * sp, c = y1 * cp - z * sp;
      dst[i * 3] = R[0] * a + R[1] * b + R[2] * c;
      dst[i * 3 + 1] = R[3] * a + R[4] * b + R[5] * c;
      dst[i * 3 + 2] = R[6] * a + R[7] * b + R[8] * c;
    };
    for (let i = 0; i < n; i++) { T(V, P, i); T(NV, Q, i); }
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
      // light from the averaged vertex normals (smooth shading of the revolved body); the
      // face's own normal where there are none (handles)
      let sx = Q[a] + Q[b] + Q[c] + Q[d], sy2 = Q[a + 1] + Q[b + 1] + Q[c + 1] + Q[d + 1];
      let sz = Q[a + 2] + Q[b + 2] + Q[c + 2] + Q[d + 2];
      if (sx * sx + sy2 * sy2 + sz * sz < 1e-9) { sx = nx; sy2 = ny; sz = nz; }
      const l = Math.hypot(sx, sy2, sz) || 1;
      const lum = Math.max(0, (sx * LIGHT[0] + sy2 * LIGHT[1] + sz * LIGHT[2]) / l);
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
    const corners = cv.dataset.c ? JSON.parse(cv.dataset.c) : null;
    const p = corners ? stored(poly, corners, big ? 300 : 90)
      : profile(poly, +cv.dataset.px || 0, big ? 300 : 90);
    const rmax = Math.max(...p.p.map((x) => x[0]),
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
    const poly = JSON.parse(cv.dataset.p), corners = cv.dataset.c ? JSON.parse(cv.dataset.c) : null;
    const prof = corners ? stored(poly, corners, 600) : profile(poly, +cv.dataset.px || 0, 600);
    const seg = 96;
    const mesh = solid(prof, JSON.parse(cv.dataset.h || "[]"), seg, 16), V = mesh.v;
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
