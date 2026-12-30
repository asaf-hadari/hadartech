'use strict';
// בני אדם פרוצדורליים: פנים מפוסלות, שיער, בגדים, שלד והנפשה
const THREE = require('three');
const { rng, clamp } = require('./sim.cjs');

const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const bell = (v, c, s) => Math.exp(-((v - c) ** 2) / (2 * s * s));
const col = (h) => new THREE.Color(h);
const mix = (a, b, t) => a.clone().lerp(b, t);

// שם, הורה, מיקום במנוחה. צד L הוא ‎+x
const BONES = [
  ['hips', null, 0, 0.94, 0], ['spine', 'hips', 0, 1.08, 0], ['chest', 'spine', 0, 1.26, -0.01], ['neck', 'chest', 0, 1.47, -0.015], ['head', 'neck', 0, 1.55, 0],
  ['jaw', 'head', 0, 1.6, 0.0], ['lids', 'head', 0, 1.637, 0.066],
  ['armL', 'chest', 0.185, 1.42, -0.01], ['foreL', 'armL', 0.2, 1.14, -0.01], ['handL', 'foreL', 0.205, 0.89, 0],
  ['armR', 'chest', -0.185, 1.42, -0.01], ['foreR', 'armR', -0.2, 1.14, -0.01], ['handR', 'foreR', -0.205, 0.89, 0],
  ['legL', 'hips', 0.092, 0.91, 0], ['shinL', 'legL', 0.095, 0.5, 0.005], ['footL', 'shinL', 0.097, 0.09, -0.01],
  ['legR', 'hips', -0.092, 0.91, 0], ['shinR', 'legR', -0.095, 0.5, 0.005], ['footR', 'shinR', -0.097, 0.09, -0.01],
];
const B = Object.fromEntries(BONES.map((b, i) => [b[0], i]));
const HEAD = [0, 1.625, 0.005];

function sculptor() {
  const pos = [], color = [], rough = [], si = [], sw = [], idx = [];
  const vert = (p, c, r, a, b = a, w = 0) => { pos.push(...p); color.push(c.r, c.g, c.b); rough.push(r); si.push(B[a], B[b], 0, 0); sw.push(1 - w, w, 0, 0); };
  const vertMany = (p, c, r, list) => { // עד 4 עצמות
    pos.push(...p); color.push(c.r, c.g, c.b); rough.push(r);
    for (let i = 0; i < 4; i++) { si.push(list[i]?.[0] || 0); sw.push(list[i]?.[1] || 0); }
  };
  const stitch = (base, rows, seg, flip) => {
    for (let j = 0; j < rows - 1; j++) for (let i = 0; i < seg; i++) {
      const a = base + j * seg + i, b = base + j * seg + ((i + 1) % seg), c = a + seg, d = b + seg;
      if (flip) idx.push(a, d, b, a, c, d); else idx.push(a, b, d, a, d, c);
    }
  };
  const S = {
    // צינור מטבעות אופקיות: [x, y, z, rx, rz, עצם, עצם2, משקל, צבע, חספוס]
    loft(rings, { seg = 16, pow = 1, fold = 0 } = {}) {
      const base = pos.length / 3;
      // החלקת הטבעות בעקומת Catmull-Rom
      const weights = (q) => { const m = {}; m[B[q[5]]] = 1 - (q[7] || 0); if (q[7]) m[B[q[6]]] = (m[B[q[6]]] || 0) + q[7]; return m; };
      const fine = [];
      rings.forEach((q, i) => {
        const nx = rings[i + 1], w0 = weights(q), steps = nx ? (Math.abs(nx[1] - q[1]) < 0.012 ? 1 : 3) : 1;
        for (let k = 0; k < steps; k++) {
          const t = k / steps, a = rings[i - 1] || q, d = rings[i + 2] || nx, o = [];
          for (let v = 0; v < 5; v++) o[v] = !nx ? q[v] : 0.5 * (2 * q[v] + (nx[v] - a[v]) * t + (2 * a[v] - 5 * q[v] + 4 * nx[v] - d[v]) * t * t + (3 * q[v] - a[v] - 3 * nx[v] + d[v]) * t ** 3);
          const m = {}, w1 = nx ? weights(nx) : w0;
          for (const b in w0) m[b] = (m[b] || 0) + w0[b] * (1 - t);
          for (const b in w1) m[b] = (m[b] || 0) + w1[b] * t;
          o[5] = Object.entries(m).map(([b, w]) => [+b, w]).sort((x, y) => y[1] - x[1]).slice(0, 4);
          const sum = o[5].reduce((n, x) => n + x[1], 0);
          o[5].forEach((x) => { x[1] /= sum; });
          o[8] = nx ? mix(q[8], nx[8], t) : q[8]; o[9] = q[9] ?? 0.85;
          fine.push(o);
        }
      });
      const first = fine[0], last = fine.at(-1);
      const cap = (q) => { const o = q.slice(); o[3] = o[4] = 0.0001; return o; };
      const all = [cap(first), ...fine, cap(last)];
      all.forEach((r, j) => {
        for (let i = 0; i < seg; i++) {
          const a = (i / seg) * Math.PI * 2, s = Math.sin(a), c = Math.cos(a);
          const k = 1 + fold * Math.sin(a * 3 + j * 2.1) * Math.sin(a * 2 - j * 1.3);
          const f = (v) => Math.sign(v) * Math.abs(v) ** pow;
          vertMany([r[0] + f(s) * r[3] * k, r[1], r[2] + f(c) * r[4] * k], r[8], r[9], r[5]);
        }
      });
      stitch(base, all.length, seg, last[1] < first[1]);
      return S;
    },
    // משטח כדורי עם פונקציית צורה. רזולוציה צפופה יותר בפנים
    shell(fn, { seg = 32, rows = 24, warp = 0, face = false } = {}) {
      const base = pos.length / 3, lat = [];
      // בפנים מרכזים שורות סביב העיניים והפה
      if (face) {
        const M = 2000, cdf = [0];
        for (let i = 1; i <= M; i++) { const e = (i / M - 0.5) * Math.PI; cdf[i] = cdf[i - 1] + 1 + 5 * bell(e, -0.42, 0.2) + 2.2 * bell(e, 0.12, 0.2); }
        for (let j = 0, i = 0; j < rows; j++) { while (i < M && cdf[i] < (cdf[M] * j) / (rows - 1)) i++; lat[j] = (i / M - 0.5) * Math.PI * 0.9999; }
      }
      for (let j = 0; j < rows; j++) for (let i = 0; i < seg; i++) {
        const u = (i / seg) * Math.PI * 2 - Math.PI, az = u - warp * Math.sin(u), el = lat[j] ?? (j / (rows - 1) - 0.5) * Math.PI * 0.9999;
        vert(...fn(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)));
      }
      stitch(base, rows, seg, false);
      return S;
    },
    blob(x, y, z, rx, ry, rz, c, bone, r = 0.6, o = {}) {
      return S.shell((a, b, d) => [[x + a * rx, y + b * ry, z + d * rz], c, r, bone], { seg: 12, rows: 9, ...o });
    },
    // גאומטריה של three המוצמדת לעצם
    add(geo, m, c, bone, r = 0.5) {
      if (m) geo.applyMatrix4(m);
      const g = geo.index ? geo.toNonIndexed() : geo, p = g.attributes.position, base = pos.length / 3;
      for (let i = 0; i < p.count; i++) { vert([p.getX(i), p.getY(i), p.getZ(i)], c, r, bone); idx.push(base + i); }
      return S;
    },
    build() {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
      g.setAttribute('color', new THREE.Float32BufferAttribute(color, 3));
      g.setAttribute('aR', new THREE.Float32BufferAttribute(rough, 1));
      g.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(si, 4));
      g.setAttribute('skinWeight', new THREE.Float32BufferAttribute(sw, 4));
      g.setIndex(idx);
      g.computeVertexNormals();
      return g;
    },
  };
  return S;
}

// צורת הראש: נקודה יחסית למרכז הראש, לפי כיוון. f = מאפיינים אישיים
function headPoint(dx, dy, dz, f) {
  let x = dx * 0.076, y = dy * 0.115, z = dz * 0.096;
  const low = smooth(0.01, -0.1, y), front = smooth(-0.1, 0.6, dz);
  x *= 1 - low * (0.3 - f.jaw * 0.14);
  z *= 1 - low * (dz < 0 ? 0.35 : 0.04);
  if (dz < 0) z *= 1.07;
  if (y > 0.05) x *= 1 + (y - 0.05) * 0.6;
  z += front * low * 0.008;
  const ax = Math.abs(x);
  let o = 0;
  o -= 0.0125 * bell(ax, 0.031, 0.0135) * bell(y, 0.012, 0.0115); // ארובות עיניים
  o += 0.0055 * bell(y, 0.034, 0.008) * bell(ax, 0.028, 0.02) * (1 - f.fem * 0.55); // קשת הגבה
  o += 0.004 * bell(ax, 0.045, 0.014) * bell(y, -0.016, 0.013); // לחיים
  o -= 0.0045 * bell(ax, 0.043, 0.012) * bell(y, -0.048, 0.015) * (1 - f.age * 0.2);
  const bridge = smooth(0.022, -0.012, y) * smooth(-0.031, -0.024, y); // אף
  o += (0.005 + 0.017 * bridge * f.nose) * bell(ax, 0, 0.0068 + 0.0035 * bridge) * smooth(0.032, 0.01, y) * smooth(-0.034, -0.026, y);
  o += 0.0058 * bell(ax, 0.0115, 0.0048) * bell(y, -0.0235, 0.0052) * f.nose; // נחיריים
  o -= 0.0022 * bell(ax, 0, 0.004) * bell(y, -0.036, 0.004);
  const lip = Math.max(0, 1 - (ax / 0.026) ** 2);
  o += lip * f.lips * (0.0062 * bell(y, -0.0445, 0.0034) + 0.0072 * bell(y, -0.0545, 0.0042)) - lip * 0.0042 * bell(y, -0.0493, 0.0016);
  o -= 0.003 * bell(y, -0.066, 0.005) * bell(ax, 0, 0.018);
  o += 0.007 * bell(y, -0.084, 0.011) * bell(ax, 0, 0.018 + f.jaw * 0.008); // סנטר
  o -= f.age * 0.0022 * bell(ax - 0.022 - (-0.03 - y) * 0.35, 0, 0.0028) * smooth(-0.022, -0.032, y) * smooth(-0.062, -0.05, y); // קמטי צחוק
  o -= f.age * 0.0011 * Math.max(0, Math.sin(y * 900)) * smooth(0.045, 0.052, y) * smooth(0.08, 0.07, y) * smooth(0.05, 0.03, ax);
  return [x, y, z + o * front];
}

function buildHuman(look, seed, crowd) {
  const D = crowd ? 0.66 : 1; // ניצבים בפירוט נמוך יותר
  const res = (seg, rows, o) => ({ seg: Math.round(seg * D), rows: Math.round(rows * D), ...o });
  const s = sculptor(), rand = rng(seed + 17);
  const fem = look.fem ? 1 : 0, wide = look.wide || 1, age = look.age || 0;
  const f = { fem, age, jaw: fem ? 0.25 + rand() * 0.3 : 0.6 + rand() * 0.5, nose: (fem ? 0.75 : 0.95) + rand() * 0.35, lips: (fem ? 1 : 0.7) + rand() * 0.25 };
  const skin = col(look.skin), hair = col(look.hairC), top = col(look.top), leg = col(look.leg ?? 0x333333), dark = col(0x0c0a0a);
  const blush = mix(skin, col(0xc0392f), 0.3), lipC = mix(skin, col(fem ? 0xa82f38 : 0x8a4038), fem ? 0.55 : 0.32), shade = mix(skin, col(0x3a1810), 0.35);
  const at = (p, k = 0) => [HEAD[0] + p[0], HEAD[1] + p[1] + k, HEAD[2] + p[2]];

  // פנים
  s.shell((dx, dy, dz) => {
    const p = headPoint(dx, dy, dz, f), [x, y] = p, ax = Math.abs(x), fr = dz > 0.2;
    let c = skin.clone();
    if (fr) {
      c.lerp(blush, 0.55 * bell(ax, 0.042, 0.014) * bell(y, -0.02, 0.014) + 0.4 * bell(ax, 0, 0.01) * bell(y, -0.02, 0.008));
      c.lerp(shade, 0.5 * bell(ax, 0.031, 0.015) * bell(y, 0.014, 0.01));
      const inLip = 1 - (ax / 0.025) ** 2 - ((y + 0.0495) / 0.0105) ** 2;
      c.lerp(lipC, smooth(0, 0.3, inLip));
      c.lerp(dark, 0.75 * bell(y, -0.0493, 0.0013) * smooth(0.024, 0.018, ax));
      c.lerp(dark, 0.55 * bell(ax, 0.0075, 0.0026) * bell(y, -0.0285, 0.002));
      const by = 0.0315 - (ax - 0.03) ** 2 * 6 + (fem ? 0.0015 : 0); // גבות
      c.lerp(mix(hair, dark, 0.3), 0.9 * smooth(fem ? 0.0036 : 0.0055, 0.0014, Math.abs(y - by)) * smooth(0.012, 0.016, ax) * smooth(0.052, 0.044, ax));
    }
    if (look.beard) c.lerp(hair, look.beard * 0.5 * smooth(-0.025, -0.045, y) * smooth(-0.35, 0.1, dz) * (1 - smooth(0, 0.25, 1 - (ax / 0.025) ** 2 - ((y + 0.0495) / 0.01) ** 2)));
    const jaw = smooth(-0.049, -0.053, y) * smooth(0, 0.35, dz);
    return [at(p), c, 0.52, 'head', 'jaw', jaw];
  }, res(80, 84, { warp: 0.66, face: true }));

  // עיניים: לובן, קשתית, אישון ועפעפיים
  const iris = col([0x3a2314, 0x2a1a10, 0x4a6b52, 0x3f6480, 0x5b4022][Math.floor(rand() * 5)]), white = col(0xf0ebe4);
  for (const side of [1, -1]) {
    const ex = side * 0.0312, ey = 0.012, ez = 0.0665, R = 0.0133;
    s.shell((a, b, c) => { // הקוטב פונה קדימה
      const r = Math.hypot(a, c), cc = b > 0.972 ? dark : b > 0.875 ? iris : b > 0.85 ? mix(iris, dark, 0.6) : r > 0.8 ? mix(white, blush, 0.35) : white;
      return [at([ex + a * R, ey - c * R, ez + b * R]), cc, 0.08, 'head'];
    }, res(18, 30));
    s.shell((a, b, c) => { // עפעף עליון
      const el = Math.max(b, 0.46 + (c > 0 ? 0 : 0.2)), k = R * 1.09;
      const l = Math.hypot(a, el, c) || 1;
      return [at([ex + (a / l) * k * 1.02, ey + (el / l) * k, ez + (c / l) * k]), el < 0.5 && c > 0 ? dark : mix(skin, shade, 0.35), 0.5, 'lids'];
    }, res(20, 14));
    // אוזן
    s.shell((a, b, c) => {
      const inner = side * a > 0.2 ? 0.45 * bell(Math.hypot(b, c), 0.45, 0.2) : 0;
      return [at([side * 0.0755 + a * 0.008 + side * Math.max(0, -c) * 0.008, -0.004 + b * 0.031 * (b < 0 ? 0.9 : 1), -0.008 + c * 0.018]), mix(skin, shade, inner), 0.55, 'head'];
    }, { seg: 16, rows: 12 });
  }

  // שיער: מעטפת מעל הגולגולת, העובי נקבע לפי התסרוקת
  const style = look.hair, curly = style === 'curly' || style === 'afro';
  if (style !== 'bald') s.shell((dx, dy, dz) => {
    const p = headPoint(dx, dy, dz, { ...f, nose: 0, lips: 0 }), y = p[1], ax = Math.abs(p[0]);
    const side = style === 'bob' || style === 'long' ? -0.075 : style === 'short' || style === 'quiff' ? -0.012 : style === 'bun' ? -0.02 : -0.04;
    const longish = style === 'bob' || style === 'long';
    const line = dz > 0.1 ? 0.061 - 6 * Math.max(0, ax - 0.022) ** 2 - smooth(0.05, 0.071, ax) * (longish ? 0.13 : 0.052) : dz > -0.12 ? side + smooth(-0.12, 0.1, dz) * 0.02 : longish ? -0.1 : -0.062;
    const on = smooth(line - 0.012, line + 0.013, y);
    let t = { short: 0.009, quiff: 0.011, bun: 0.01, bob: 0.02, long: 0.018, curly: 0.036, afro: 0.045 }[style];
    if (style === 'quiff') t += 0.034 * smooth(0.05, 0.1, y) * smooth(-0.1, 0.7, dz);
    if (style === 'short') t += 0.008 * smooth(0.06, 0.11, y);
    const az = Math.atan2(dx, dz), strand = Math.sin(az * 34 + dy * 7) * Math.sin(az * 13 - dy * 5);
    t *= 1 + (curly ? 0.22 * Math.sin(az * 9 + dy * 14) * Math.cos(dy * 17 + az * 4) : 0.1 * strand);
    const k = -0.007 + (t + 0.007) * on, l = Math.hypot(dx, dy * 0.85, dz) || 1;
    const q = [p[0] + (dx / l) * k, p[1] + (dy * 0.85 / l) * k, p[2] + (dz / l) * k];
    return [at(q), mix(hair, strand > 0 ? col(0xffd9b0) : dark, Math.abs(strand) * (strand > 0 ? 0.13 : 0.35)), 0.42, 'head'];
  }, res(72, 60, { warp: 0.3 }));
  if (style === 'bun') s.blob(0, HEAD[1] + 0.098, -0.075, 0.042, 0.038, 0.042, mix(hair, dark, 0.12), 'head', 0.45, { seg: 18, rows: 14 });
  if (style === 'long') s.loft([[0, 1.6, -0.065, 0.082, 0.045, 'head'], [0, 1.5, -0.075, 0.092, 0.042, 'head', 'chest', 0.3], [0, 1.4, -0.105, 0.098, 0.036, 'head', 'chest', 0.75], [0, 1.28, -0.118, 0.08, 0.024, 'chest'], [0, 1.23, -0.115, 0.05, 0.012, 'chest']].map((r) => { r[7] ??= 0; r[8] = hair; r[9] = 0.42; return r; }), { seg: 28, fold: 0.09 });
  if (look.beard >= 0.6 || look.beard === 0.5) s.shell((dx, dy, dz) => {
    const p = headPoint(dx, dy, dz, f), [x, y] = p, ax = Math.abs(x), line = -0.066 + smooth(0.02, 0.062, ax) * 0.052;
    const on = Math.max(smooth(line + 0.01, line - 0.012, y), bell(y, -0.0365, 0.0045) * smooth(0.032, 0.024, ax)) * smooth(-0.15, 0.1, dz);
    const k = -0.004 + on * (0.005 + 0.007 * look.beard);
    return [at([x * (1 + k * 6), y - k * 0.7, p[2] + k * dz]), mix(hair, dark, 0.25 * rand()), 0.6, 'head', 'jaw', smooth(-0.05, -0.058, y)];
  }, res(60, 60, { warp: 0.55, face: true }));

  // צוואר וגוף
  const n = [0.046 + 0.008 * (1 - fem), 0.05 + 0.006 * (1 - fem)];
  s.loft([[0, 1.43, -0.012, n[0] * 1.35, n[1] * 1.2, 'chest', '', 0, skin, 0.55], [0, 1.48, -0.012, n[0], n[1], 'neck', '', 0, skin, 0.55], [0, 1.56, -0.004, n[0] * 0.95, n[1], 'neck', 'head', 0.7, mix(skin, shade, 0.5), 0.55]], { seg: 20 });
  const w = wide, sh = fem ? 0.155 : 0.178, belly = (wide - 1) * 0.22, suit = look.suit || look.coat;
  const T = (y, rx, rz, z, a, b, m, c = top) => [0, y, z, rx * w, rz * w, a, b, m, c, suit ? 0.65 : 0.88];
  const hem = suit ? 0.78 : 0.84;
  const body = [T(hem, 0.18, 0.13, 0, 'hips', '', 0, mix(top, dark, 0.25)), T(hem + 0.01, 0.182, 0.132, 0, 'hips'), T(0.95, fem ? 0.166 : 0.16, 0.119 + belly * 0.5, 0.004 + belly * 0.3, 'hips', 'spine', 0.4),
    T(1.06, fem ? 0.126 : 0.146, 0.098 + belly, 0.006 + belly * 0.6, 'spine'), T(1.17, fem ? 0.134 : 0.155, 0.106 + belly * 0.8, 0.006 + belly * 0.4, 'spine', 'chest', 0.5),
    T(1.27, sh * 0.97, fem ? 0.126 : 0.114, fem ? 0.018 : 0.006, 'chest'), T(1.35, sh, 0.106, -0.002, 'chest'), T(1.41, sh * 0.93, 0.086, -0.012, 'chest'), T(1.45, sh * 0.62, 0.068, -0.014, 'chest'), T(1.475, 0.068, 0.06, -0.012, 'chest', 'neck', 0.4, mix(top, dark, 0.15)), T(1.47, 0.052, 0.05, -0.012, 'chest', 'neck', 0.4, mix(top, dark, 0.5))];
  s.loft(body, { seg: 32, pow: 0.86, fold: suit ? 0.008 : 0.016 });

  for (const [L, k] of [['L', 1], ['R', -1]]) {
    const arm = `arm${L}`, fore = `fore${L}`, hand = `hand${L}`, x0 = 0.185 * k * (0.75 + 0.25 * w) * (fem ? 0.93 : 1), x1 = 0.2 * k, x2 = 0.205 * k;
    const g = (fem ? 0.9 : 1) * (0.7 + 0.3 * w), short = look.apron || (rand() < 0.25 && !suit && !age);
    const A = (x, y, r, a, b, m, c, z = -0.01) => [x, y, z, r * g, r * 1.08 * g, a, b, m, c, c === skin ? 0.55 : 0.88];
    const sleeve = short ? skin : top;
    s.loft([A(x0 * 0.6, 1.452, 0.02, 'chest', arm, 0.25, top), A(x0 * 0.75, 1.44, 0.04, 'chest', arm, 0.45, top), A(x0 * 0.87, 1.41, 0.054, arm, 'chest', 0.35, top), A(x0 * 0.95, 1.36, 0.057, arm, 'chest', 0.12, top), A(x0 * 1.01, 1.3, 0.053, arm, '', 0, top), A(x1, 1.235, 0.05, arm, '', 0, top),
      A(x1, 1.225, short ? 0.04 : 0.049, arm, '', 0, sleeve), A(x1, 1.17, 0.043, arm, fore, 0.25, sleeve), A(x1, 1.14, 0.043, arm, fore, 0.5, sleeve), A(x1, 1.105, 0.043, fore, arm, 0.2, sleeve), A(x1, 1.03, short ? 0.035 : 0.042, fore, '', 0, sleeve, -0.005), A(x2, 0.93, short ? 0.026 : 0.036, fore, '', 0, sleeve, 0), A(x2, 0.905, short ? 0.025 : 0.036, fore, '', 0, sleeve, 0)], { seg: 18, fold: short ? 0 : 0.035 });
    // כף יד ואצבעות
    s.loft([[x2, 0.93, 0, 0.02, 0.025, fore, hand, 0.4, skin, 0.55], [x2, 0.89, 0.002, 0.017, 0.031, hand, '', 0, skin, 0.55], [x2 - k * 0.002, 0.85, 0.004, 0.0165, 0.041, hand, '', 0, skin, 0.55], [x2 - k * 0.004, 0.815, 0.004, 0.0135, 0.039, hand, '', 0, skin, 0.55]], { seg: 14 });
    for (let i = 0; i < 4; i++) {
      const z = 0.034 - i * 0.02, len = [0.06, 0.07, 0.066, 0.05][i], r = 0.0082 - i * 0.0004;
      s.loft([0, 0.35, 0.75, 1].map((t) => [x2 - k * (0.004 + t * t * 0.022), 0.822 - len * t, z, r * (1 - t * 0.3), r * (1 - t * 0.3), hand, '', 0, t === 1 ? blush : skin, 0.5]), { seg: 7 });
    }
    s.loft([0, 0.4, 0.8, 1].map((t) => [x2 - k * (0.006 + t * 0.016), 0.872 - t * 0.062, 0.03 + Math.sin(t * 1.7) * 0.027, 0.0105 * (1 - t * 0.3), 0.0105 * (1 - t * 0.3), hand, '', 0, skin, 0.5]), { seg: 8 });

    // רגליים ונעליים
    const thigh = `leg${L}`, shin = `shin${L}`, foot = `foot${L}`, lx = 0.092 * k;
    const P = (y, rx, rz, a, b, m, z = 0, x = lx) => [x, y, z, rx * w, rz * w, a, b, m, look.skirt ? mix(skin, dark, 0.45) : leg, 0.85];
    s.loft([P(0.93, 0.06, 0.085, 'hips', thigh, 0.4, 0, lx * 0.82), P(0.86, 0.074, 0.09, thigh, 'hips', 0.45), P(0.76, 0.073, 0.085, thigh), P(0.62, 0.063, 0.071, thigh), P(0.54, 0.055, 0.061, thigh, shin, 0.3), P(0.5, 0.053, 0.058, thigh, shin, 0.5, 0.004), P(0.46, 0.051, 0.056, shin, thigh, 0.3), P(0.36, 0.05, 0.059, shin, '', 0, -0.008), P(0.2, 0.044, 0.049, shin, '', 0, -0.008), P(0.09, 0.047, 0.055, shin, '', 0, -0.006), P(0.07, 0.048, 0.057, shin, '', 0, -0.004)], { seg: 18, fold: look.skirt ? 0 : 0.03 });
    const shoe = suit ? dark : look.type === 'courier' || look.type === 'influencer' ? col(0xf2efe8) : mix(leg, col(0x5b3a26), 0.7);
    s.shell((a, b, c) => { const y = Math.max(-0.55, b); return [[lx * 1.05 + a * 0.044, 0.05 + y * 0.055 * (c > 0.2 ? 1 - c * 0.35 : 1.15), 0.048 + c * 0.142], y < -0.35 ? mix(shoe, dark, 0.5) : shoe, 0.4, foot]; }, { seg: 20, rows: 14 });
  }

  // פריטים אישיים
  const M = (x, y, z, rx = 0, ry = 0, rz = 0) => new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), new THREE.Quaternion().setFromEuler(new THREE.Euler(rx, ry, rz)), new THREE.Vector3(1, 1, 1));
  const box = (x, y, z, a, b, c, h, bone, r = 0.6, rot = []) => s.add(new THREE.BoxGeometry(a, b, c), M(x, y, z, ...rot), col(h), bone, r);
  if (look.skirt) s.loft([[0, 0.98, 0, 0.15 * w, 0.115 * w, 'hips'], [0, 0.85, 0, 0.176 * w, 0.126 * w, 'hips'], [0, 0.62, 0.005, 0.2 * w, 0.165 * w, 'hips'], [0, 0.38, 0.005, 0.215 * w, 0.18 * w, 'hips']].map((r) => [...r, '', 0, col(look.skirt), 0.9]), { seg: 36, fold: 0.05 });
  if (look.apron) {
    s.loft([[0, 0.66, 0.012, 0.195, 0.142, 'hips'], [0, 0.95, 0.01, 0.178, 0.136, 'hips'], [0, 1.08, 0.01, 0.148, 0.122, 'spine']].map((r) => [...r, '', 0, col(look.apron), 0.9]), { seg: 28, pow: 0.9 });
    box(0, 1.2, 0.154, 0.18, 0.26, 0.02, look.apron, 'chest', 0.9, [-0.03]);
  }
  if (suit) {
    s.add(new THREE.CylinderGeometry(0.008, 0.024, 0.3, 4), M(0, 1.28, 0.128, -0.02), col(look.coat ? 0xe9e2d3 : 0x2b3338), 'chest', 0.4);
    for (const k of [1, -1]) box(k * 0.045, 1.33, 0.12, 0.028, 0.2, 0.012, look.coat ? 0x8f241f : 0x757f85, 'chest', 0.6, [-0.08, k * 0.25, k * 0.28]);
  }
  if (look.scarf || look.type === 'target' && !fem) s.add(new THREE.TorusGeometry(0.068, 0.026, 10, 28), M(0, 1.475, 0, Math.PI / 2 - 0.12), col(look.scarf || 0x8c6a3a), 'neck', 0.95);
  if (look.cap) {
    s.shell((a, b, c) => [at([a * 0.092, 0.05 + Math.max(0, b) * 0.082, c * 0.106 - 0.004]), col(look.cap), 0.8, 'head'], { seg: 28, rows: 18 });
    s.shell((a, b, c) => [at([a * 0.075, 0.053 + b * 0.005 - Math.max(0, c) * 0.01, 0.075 + c * 0.075]), mix(col(look.cap), dark, 0.3), 0.7, 'head'], { seg: 20, rows: 8 });
  }
  if (look.glasses || look.shades) for (const k of [1, -1]) {
    s.add(new THREE.TorusGeometry(0.0205, 0.0018, 6, 24), M(k * 0.032, HEAD[1] + 0.01, 0.0945, 0, k * 0.12), col(0x16120f), 'head', 0.25);
    if (look.shades) s.add(new THREE.CylinderGeometry(0.02, 0.02, 0.003, 20), M(k * 0.032, HEAD[1] + 0.01, 0.0945, Math.PI / 2, 0, -k * 0.12), col(0x050608), 'head', 0.05);
    box(k * 0.068, HEAD[1] + 0.013, 0.046, 0.002, 0.004, 0.1, 0x16120f, 'head', 0.3, [0, -k * 0.3]);
    if (k > 0) box(0, HEAD[1] + 0.013, 0.0975, 0.02, 0.0025, 0.0025, 0x16120f, 'head', 0.3);
  }
  if (look.pack) {
    box(0, 1.23, -0.31, 0.42, 0.44, 0.36, look.pack, 'chest', 0.55); box(0, 1.36, -0.31, 0.426, 0.02, 0.366, 0xf4f1e8, 'chest', 0.4);
    for (const k of [1, -1]) box(k * 0.095, 1.3, 0.122, 0.035, 0.27, 0.014, 0x14171a, 'chest', 0.8, [-0.06]);
  }
  if (look.guitar) {
    const g = new THREE.Matrix4().makeTranslation(0, 1.18, -0.185).multiply(new THREE.Matrix4().makeRotationZ(0.62));
    const part = (geo, m, h, r) => s.add(geo, g.clone().multiply(m), col(h), 'chest', r);
    part(new THREE.CylinderGeometry(0.17, 0.17, 0.085, 28), M(0, -0.18, 0, Math.PI / 2), 0xa5602a, 0.25);
    part(new THREE.CylinderGeometry(0.13, 0.13, 0.085, 28), M(0, 0.05, 0, Math.PI / 2), 0xa5602a, 0.25);
    part(new THREE.CylinderGeometry(0.045, 0.045, 0.004, 20), M(0, -0.03, -0.045, Math.PI / 2), 0x0c0806, 0.8);
    part(new THREE.BoxGeometry(0.05, 0.52, 0.03), M(0, 0.4, 0), 0x3a2014, 0.4);
    part(new THREE.BoxGeometry(0.075, 0.13, 0.025), M(0, 0.71, 0), 0x24130c, 0.4);
    box(0.02, 1.27, 0.125, 0.035, 0.42, 0.008, 0x2a1a12, 'chest', 0.7, [-0.04, 0, 0.7]);
  }
  if (look.phone) box(-0.185, 0.8, 0.02, 0.01, 0.15, 0.075, 0x101216, 'handR', 0.1);
  return s.build();
}

const uniforms = { uRim: { value: new THREE.Color(0x4fb7c4) } };
function humanMaterial() {
  const m = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1 });
  m.userData.glow = { value: 0 };
  m.onBeforeCompile = (sh) => {
    sh.uniforms.uGlow = m.userData.glow;
    sh.uniforms.uRim = uniforms.uRim;
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute float aR; varying float vR; varying vec3 vO;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvR=aR; vO=position;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying float vR; varying vec3 vO; uniform float uGlow; uniform vec3 uRim;')
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor=vR;')
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        if(vR>.6){ vec3 q=vO*vec3(24.,15.,24.); q+=sin(q.zxy*1.7)*1.1; // קפלי בד ומרקם
          normal=normalize(normal+(vec3(sin(q.x+q.y),sin(q.y*1.3+q.z),0.)*.1+vec3(sin(vO.y*900.),sin(vO.x*900.),0.)*.035)); }`)
      .replace('#include <emissivemap_fragment>', `float fr=pow(1.-saturate(dot(normal,normalize(vViewPosition))),3.);
        totalEmissiveRadiance+=fr*(uRim*.3*(1.-uGlow)+vec3(1.,.5,.12)*uGlow*.5);`);
  };
  m.customProgramCacheKey = () => 'human';
  return m;
}

class Human {
  constructor(look, seed, crowd = false) {
    const bones = BONES.map(([name, , x, y, z]) => Object.assign(new THREE.Bone(), { name, userData: { p: [x, y, z] } }));
    BONES.forEach(([, parent, x, y, z], i) => {
      if (!parent) return bones[i].position.set(x, y, z);
      const q = bones[B[parent]];
      q.add(bones[i]);
      bones[i].position.set(x - q.userData.p[0], y - q.userData.p[1], z - q.userData.p[2]);
    });
    this.b = Object.fromEntries(bones.map((b) => [b.name, b]));
    this.mesh = new THREE.SkinnedMesh(buildHuman(look, seed, crowd), humanMaterial());
    this.mesh.add(bones[0]);
    this.mesh.updateMatrixWorld(true);
    this.mesh.bind(new THREE.Skeleton(bones));
    this.mesh.geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0.95, 0), 1.3);
    this.mesh.boundingSphere = this.mesh.geometry.boundingSphere;
    this.mesh.scale.setScalar(look.h || 1);
    this.look = look;
    this.seed = seed;
    this.phase = seed;
    this.pose = {};
    this.glow = this.mesh.material.userData.glow;
  }
  // state: speed, talk, whisper, listen, yaw (כיוון מבט), scared
  update(dt, time, st = {}) {
    const b = this.b, p = this.pose, k = 1 - Math.exp(-dt * 9), t = time + this.seed * 3.7;
    const ease = (name, v) => (p[name] = (p[name] ?? v) + (v - (p[name] ?? v)) * k);
    const speed = ease('speed', st.speed || 0), walk = Math.min(1, speed / 1.2), run = smooth(4, 6, speed);
    this.phase += dt * (speed * (2.9 - run * 0.7) + 0.0001);
    const s = Math.sin(this.phase), c = Math.cos(this.phase), amp = walk * (0.3 + Math.min(speed, 6) * 0.065);
    const talk = ease('talk', st.talk ? 1 : 0), wh = ease('whisper', st.whisper ? 1 : 0), li = ease('listen', st.listen ? 1 : 0), phone = this.look.phone ? 1 : 0;
    const leg = (L, v, q) => {
      b[`leg${L}`].rotation.x = -v * amp * 1.05 - run * 0.15;
      b[`shin${L}`].rotation.x = walk * (0.12 + Math.max(0, q) * (0.75 + run * 0.75));
      b[`foot${L}`].rotation.x = v * amp * 0.4;
    };
    leg('L', s, c); leg('R', -s, -c);
    b.hips.position.y = 0.94 - amp * amp * 0.1 + Math.abs(c) * 0.03 * walk + Math.sin(t * 1.6) * 0.002;
    b.hips.position.x = Math.sin(t * 0.5) * 0.012 * (1 - walk);
    b.hips.rotation.set(0, s * 0.1 * walk, s * 0.025 * walk + Math.sin(t * 0.5) * 0.025 * (1 - walk));
    b.spine.rotation.set(0.03 + run * 0.16 + wh * 0.16, -s * 0.09 * walk, -b.hips.rotation.z);
    b.chest.rotation.set(Math.sin(t * 1.6) * 0.012 + (this.look.age === 1 ? 0.13 : 0), -s * 0.1 * walk, 0);
    const beat = Math.sin(t * 5.3) * 0.5 + Math.sin(t * 3.1) * 0.5;
    const arm = (L, k2, v) => {
      const right = L === 'R', up = right ? wh : 0, tk = talk * (right ? 1 : 0.55) * (1 - up), ph = right ? phone * (1 - up) : 0;
      const free = 1 - Math.max(up, tk, ph);
      b[`arm${L}`].rotation.set(v * amp * 0.85 * free - up * 0.8 - tk * (0.45 + beat * 0.12) - ph * 0.62, 0, k2 * (0.075 + this.look.wide * 0.03 || 0.1) + (right ? up * 0.25 : 0));
      b[`fore${L}`].rotation.set(-(0.16 + walk * 0.22 + run * 1.1) * free - up * 2.05 - tk * (1.25 + beat * 0.3 * k2) - ph * 1.35, 0, right ? up * 0.45 + ph * 0.3 : -tk * 0.2);
      b[`hand${L}`].rotation.set(0, right ? -up * 0.8 : 0, k2 * (0.06 + tk * 0.3 * beat));
    };
    arm('L', 1, s); arm('R', -1, -s);
    const yaw = ease('yaw', clamp(st.yaw || 0, -1.1, 1.1));
    b.neck.rotation.set(0.02 - run * 0.1, yaw * 0.35, 0);
    b.head.rotation.set((this.look.age === 1 ? -0.1 : 0) + phone * 0.1 * (1 - talk) + talk * Math.sin(t * 4.1) * 0.035 + Math.sin(t * 0.7) * 0.02 - run * 0.08, yaw * 0.55 + Math.sin(t * 0.37) * 0.07 * (1 - li), li * 0.12 + Math.sin(t * 0.6) * 0.02);
    b.jaw.rotation.x = Math.max(0, (talk + wh * 0.5) * (Math.sin(t * 15) * 0.5 + Math.sin(t * 9.3) * 0.5) * 0.13 + li * 0.03);
    const cyc = (t * 0.31) % 1;
    b.lids.rotation.x = cyc < 0.045 ? Math.sin((cyc / 0.045) * Math.PI) * 0.95 : this.look.age * 0.12 || 0.02 - li * 0.08;
    const g = st.knows ? 1 : 0;
    this.glow.value += (g - this.glow.value) * k * 0.6;
  }
}
module.exports = { Human, humanUniforms: uniforms };
