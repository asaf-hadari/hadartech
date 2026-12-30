'use strict';
// מודלים מצולעים שנבנים בקוד. כל קודקוד: מיקום(3) נורמל(3) צבע(3) זוהר(1) גפה(1)
// "גפה": גובה הציר שסביבו הקודקוד מתנדנד בהליכה. הסימן קובע לאיזה כיוון.

const hex = (h) => [16, 8, 0].map((s) => (((h >> s) & 255) / 255) ** 2.2);

function builder() {
  const v = [];
  const tri = (a, b, c, col, glow = 0, limb = 0) => {
    const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], w = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
    const l = Math.hypot(...n) || 1;
    for (const p of [a, b, c]) v.push(p[0], p[1], p[2], n[0] / l, n[1] / l, n[2] / l, col[0], col[1], col[2], glow, limb);
  };
  const quad = (a, b, c, d, ...r) => { tri(a, b, c, ...r); tri(a, c, d, ...r); };
  const m = {
    // תיבה לפי מרכז ומידות. taper מקטין את הפאה העליונה
    box(x, y, z, w, h, d, color, { glow = 0, limb = 0, taper = 1 } = {}) {
      const c = hex(color), X = w / 2, Y = h / 2, Z = d / 2, t = taper;
      const p = (i, j, k) => [x + i * X * (j > 0 ? t : 1), y + j * Y, z + k * Z * (j > 0 ? t : 1)];
      quad(p(-1, -1, 1), p(1, -1, 1), p(1, 1, 1), p(-1, 1, 1), c, glow, limb);
      quad(p(1, -1, -1), p(-1, -1, -1), p(-1, 1, -1), p(1, 1, -1), c, glow, limb);
      quad(p(1, -1, 1), p(1, -1, -1), p(1, 1, -1), p(1, 1, 1), c, glow, limb);
      quad(p(-1, -1, -1), p(-1, -1, 1), p(-1, 1, 1), p(-1, 1, -1), c, glow, limb);
      quad(p(-1, 1, 1), p(1, 1, 1), p(1, 1, -1), p(-1, 1, -1), c, glow, limb);
      quad(p(-1, -1, -1), p(1, -1, -1), p(1, -1, 1), p(-1, -1, 1), c, glow, limb);
      return m;
    },
    cone(x, y, z, r, h, color, { sides = 7, top = 0, glow = 0, twist = 0 } = {}) {
      const c = hex(color);
      const at = (i, rad, yy) => {
        const a = (i / sides) * Math.PI * 2 + twist;
        return [x + Math.sin(a) * rad, yy, z + Math.cos(a) * rad];
      };
      for (let i = 0; i < sides; i++) {
        if (top) {
          quad(at(i, r, y), at(i + 1, r, y), at(i + 1, top, y + h), at(i, top, y + h), c, glow);
          tri(at(i, top, y + h), at(i + 1, top, y + h), [x, y + h, z], c, glow);
        } else tri(at(i, r, y), at(i + 1, r, y), [x, y + h, z], c, glow);
        tri(at(i + 1, r, y), at(i, r, y), [x, y, z], c, glow);
      }
      return m;
    },
    // גג משולש לאורך ציר z
    roof(x, y, z, w, h, d, color) {
      const c = hex(color), X = w / 2, Z = d / 2;
      const a = [x - X, y, z + Z], b = [x + X, y, z + Z], t = [x, y + h, z + Z];
      const a2 = [x - X, y, z - Z], b2 = [x + X, y, z - Z], t2 = [x, y + h, z - Z];
      tri(a, b, t, c); tri(b2, a2, t2, c);
      quad(b, b2, t2, t, c); quad(a2, a, t, t2, c); quad(a, a2, b2, b, c);
      return m;
    },
    done: () => new Float32Array(v),
  };
  return m;
}

// הולך על ארבע: גוף, ראש ורגליים לפי מידות
function beast(o) {
  const b = builder();
  const { w, h, len, leg, fur, dark, head, legW } = o;
  const by = leg + h / 2;
  b.box(0, by, 0, w, h, len, fur, { taper: 0.86 });
  b.box(0, by + h * 0.16, len * 0.28, w * 1.1, h * 1.0, len * 0.42, o.mane || fur, { taper: 0.8 });
  for (const [x, z, s] of [[-1, 1, 1], [1, 1, -1], [-1, -1, -1], [1, -1, 1]])
    b.box(x * w * 0.32, leg / 2 + 0.05, z * len * 0.37, legW, leg + 0.1, legW, dark, { limb: s * (leg + 0.1) });
  const hy = by + h * o.neck, hz = len / 2 + head * 0.45;
  b.box(0, (by + hy) / 2, len * 0.46, w * 0.55, h * 0.9, head * 0.9, fur);
  b.box(0, hy, hz, head, head * 0.85, head, fur, { taper: 0.85 });
  b.box(0, hy - head * 0.16, hz + head * (0.5 + o.snout / 2), head * 0.5, head * 0.42, head * o.snout, o.muzzle || dark);
  b.box(0, hy - head * 0.06, hz + head * (0.5 + o.snout), head * 0.22, head * 0.16, 0.05, 0x111111);
  for (const s of [-1, 1]) {
    b.box(s * head * 0.33, hy + head * 0.55, hz - head * 0.2, head * 0.24, head * o.ear, head * 0.16, dark, { taper: 0.3 });
    b.box(s * head * 0.3, hy + head * 0.12, hz + head * 0.48, head * 0.13, head * 0.13, 0.04, o.eye || 0x101010, { glow: o.eyeGlow || 0 });
  }
  return { b, by, hy, hz };
}

function buildModels() {
  const out = {};

  const tree = builder().cone(0, -0.4, 0, 0.26, 1.7, 0x4a3426, { sides: 5, top: 0.2 });
  [[1.0, 1.75, 2.1], [2.2, 1.4, 1.9], [3.35, 1.05, 1.7], [4.4, 0.68, 1.5]].forEach(([y, r, h], i) => {
    tree.cone(0, y, 0, r, h, [0x1f4a3c, 0x24543f, 0x2a5e46, 0x31684c][i], { sides: 7, twist: i });
    tree.cone(0, y + h * 0.36, 0, r * 0.68, h * 0.66, 0xeaf3fa, { sides: 7, twist: i });
  });
  out.tree = tree.done();
  out.stump = builder().cone(0, -0.3, 0, 0.3, 0.75, 0x5a3f2c, { sides: 6, top: 0.24 }).cone(0, 0.44, 0, 0.2, 0.04, 0xd9a86c, { sides: 6, top: 0.18 }).done();
  out.rock = builder().box(0, 0.35, 0, 1.6, 1.3, 1.3, 0x59636f, { taper: 0.6 }).box(0.5, 0.15, 0.4, 0.9, 0.8, 0.9, 0x4a535f, { taper: 0.6 })
    .box(0, 1.02, 0, 1.02, 0.14, 0.84, 0xf2f7fb, { taper: 0.8 }).done();

  const bush = builder().cone(0, -0.1, 0, 0.7, 0.75, 0x6b2f33, { sides: 6, top: 0.35 }).cone(0.4, -0.1, 0.3, 0.5, 0.5, 0x7d383a, { sides: 6, top: 0.25 });
  out.bushBare = bush.done();
  for (let i = 0; i < 9; i++) bush.box(Math.sin(i * 2.4) * 0.52, 0.2 + (i % 4) * 0.15, Math.cos(i * 2.4) * 0.52, 0.13, 0.13, 0.13, 0xff3b4a, { glow: 0.35 });
  out.bush = bush.done();

  const hole = builder().cone(0, 0.02, 0, 0.95, 0.12, 0xdfeef7, { sides: 10, top: 0.85 }).cone(0, 0.1, 0, 0.68, 0.06, 0x0b2f4a, { sides: 10, top: 0.66 });
  hole.box(1.15, 0.45, 0, 0.07, 1.1, 0.07, 0x7a5636).box(0.75, 1.0, 0, 0.9, 0.06, 0.06, 0x7a5636).box(1.15, 1.1, 0, 0.3, 0.2, 0.05, 0xff5a36, { glow: 0.3 });
  out.hole = hole.done();

  // בקתת בולי עץ. הדלת פונה דרומה (+z)
  const cabin = builder();
  for (let i = 0; i < 6; i++) cabin.box(0, 0.25 + i * 0.5, 0, 6.2 + (i % 2) * 0.3, 0.47, 5 + ((i + 1) % 2) * 0.3, i % 2 ? 0x7a4c2c : 0x8a5833);
  cabin.roof(0, 3.0, 0, 7.6, 2.3, 6.4, 0x5b3822).roof(0, 3.28, 0, 7.8, 2.4, 6.6, 0xf4f8fc);
  cabin.box(0, 1.1, 2.66, 1.2, 2.2, 0.12, 0x3f2616).box(0.38, 1.1, 2.75, 0.1, 0.1, 0.1, 0xffc27a, { glow: 0.6 });
  for (const [x, z, w, d] of [[-1.95, 2.66, 1, 0.12], [1.95, 2.66, 1, 0.12], [3.24, 0, 0.12, 1.4], [-3.24, 0, 0.12, 1.4]]) {
    cabin.box(x, 1.7, z, w + (w > 0.5 ? 0.24 : 0), 1.2, d + (d > 0.5 ? 0.24 : 0), 0x3f2616);
    cabin.box(x * 1.003, 1.7, z * 1.02, w + 0.02, 0.95, d + 0.02, 0xffb45a, { glow: 1 });
  }
  cabin.box(2, 5.1, -1.2, 0.9, 2.2, 0.9, 0x626b75).box(2, 6.25, -1.2, 1.05, 0.16, 1.05, 0xf4f8fc);
  cabin.box(-4.4, 4, -2, 0.12, 8, 0.12, 0x9aa5b1).box(-4.4, 7, -2, 1.6, 0.07, 0.07, 0x9aa5b1).box(-4.4, 6.2, -2, 1.1, 0.07, 0.07, 0x9aa5b1);
  cabin.box(-4.4, 8.1, -2, 0.22, 0.22, 0.22, 0xff3b2f, { glow: 1 });
  for (let i = 0; i < 9; i++) cabin.box(4.1, 0.2 + Math.floor(i / 3) * 0.32, -1.4 + (i % 3) * 0.36, 1.3, 0.3, 0.32, i % 2 ? 0x8a5b35 : 0xa06c40);
  out.cabin = cabin.done();

  // מחסן מזון מורם על כלונסאות, כמו שבונים בפנים אלסקה כדי להרחיק דובים
  const cache = builder();
  for (const x of [-1, 1]) for (const z of [-0.8, 0.8]) cache.box(x, 1.4, z, 0.2, 3.6, 0.2, 0x6b472c);
  for (let i = 0; i < 4; i++) cache.box(0, 3.3 + i * 0.36, 0, 2.6 + (i % 2) * 0.2, 0.34, 2.2, i % 2 ? 0x7a4c2c : 0x8a5833);
  cache.roof(0, 4.6, 0, 3.4, 1.2, 3, 0xf4f8fc).box(0, 3.8, 1.13, 0.8, 0.9, 0.06, 0x3f2616);
  for (let i = 0; i < 6; i++) cache.box(0, 0.4 + i * 0.5, 1.5 - i * 0.05, 0.7, 0.08, 0.08, 0x9b7048);
  out.cache = cache.done();

  out.part = builder().box(0, 0.45, 0, 1.1, 0.8, 0.8, 0xff5a36, { glow: 0.35 }).box(0, 0.45, 0, 1.14, 0.14, 0.84, 0xfff2dc, { glow: 0.3 })
    .box(0.35, 1.5, 0, 0.05, 1.5, 0.05, 0xcfd8e0).box(0.35, 2.28, 0, 0.16, 0.16, 0.16, 0xffe08a, { glow: 1 }).done();
  out.beam = builder().cone(0, 0, 0, 0.55, 70, 0xff7a4a, { sides: 8, top: 0.3, glow: 1 }).done();
  out.logs = builder().box(0, 0.12, 0, 1.5, 0.2, 0.2, 0x4d3220).box(0, 0.2, 0, 0.2, 0.2, 1.5, 0x5c3d27).box(0, 0.05, 0, 1.0, 0.1, 1.0, 0x201a18).done();
  out.flame = builder().cone(0, 0.1, 0, 0.5, 1.5, 0xff6a1c, { sides: 5, glow: 1 }).cone(0.1, 0.1, 0.1, 0.3, 1.0, 0xffd35c, { sides: 5, glow: 1, twist: 1 })
    .cone(-0.32, 0.1, 0.2, 0.25, 0.8, 0xff8f2c, { sides: 4, glow: 1 }).done();
  out.disc = builder().cone(0, 0, 0, 1, 0.01, 0x000000, { sides: 14, top: 0.98 }).done();

  // השחקן: מעיל כתום עם ברדס פרווה
  const man = builder();
  for (const s of [-1, 1]) {
    man.box(s * 0.19, 0.42, 0, 0.27, 0.84, 0.3, 0x27364f, { limb: s * 0.9 });
    man.box(s * 0.19, 0.1, 0.07, 0.31, 0.22, 0.46, 0x3b2a20, { limb: s * 0.9 });
    man.box(s * 0.48, 1.12, 0.02, 0.22, 0.68, 0.26, 0xe04a26, { limb: -s * 1.45 });
    man.box(s * 0.48, 0.73, 0.02, 0.22, 0.18, 0.24, 0x27364f, { limb: -s * 1.45 });
  }
  man.box(0, 1.14, 0, 0.78, 0.86, 0.48, 0xff5a36, { taper: 0.88 }).box(0, 0.76, 0, 0.84, 0.14, 0.54, 0xe8d9c2);
  man.box(0, 1.8, -0.03, 0.56, 0.54, 0.5, 0xff5a36, { taper: 0.8 }).box(0, 1.78, 0.22, 0.52, 0.5, 0.12, 0xe8d9c2).box(0, 1.77, 0.27, 0.34, 0.33, 0.08, 0xd9a07a);
  man.box(-0.08, 1.81, 0.315, 0.05, 0.06, 0.02, 0x15110f).box(0.08, 1.81, 0.315, 0.05, 0.06, 0.02, 0x15110f);
  man.box(0, 1.2, -0.38, 0.56, 0.68, 0.28, 0x3f5b45).box(0, 1.62, -0.38, 0.66, 0.2, 0.22, 0xc9b48c);
  out.player = man.done();

  const husky = beast({ w: 0.42, h: 0.42, len: 1.05, leg: 0.42, fur: 0x5d6b7c, dark: 0xeef3f7, head: 0.38, legW: 0.13, neck: 0.95, snout: 0.5, ear: 0.45, eye: 0x7fd4ff, eyeGlow: 0.6, muzzle: 0xf4f7fa });
  husky.b.box(0, husky.by - 0.12, 0.05, 0.44, 0.2, 1.0, 0xeef3f7).box(0, husky.by + 0.36, -0.52, 0.16, 0.42, 0.18, 0xeef3f7).box(0, husky.by + 0.24, 0.46, 0.34, 0.1, 0.36, 0xff5a36);
  out.husky = husky.b.done();

  const wolf = beast({ w: 0.52, h: 0.52, len: 1.4, leg: 0.6, fur: 0x4b515b, mane: 0x3a3f48, dark: 0x2c3037, head: 0.42, legW: 0.15, neck: 0.75, snout: 0.6, ear: 0.45, eye: 0xffd24a, eyeGlow: 1 });
  wolf.b.box(0, wolf.by - 0.05, -0.85, 0.18, 0.2, 0.6, 0x3a3f48);
  out.wolf = wolf.b.done();
  out.bear = beast({ w: 1.25, h: 1.15, len: 2.3, leg: 0.75, fur: 0x6b4126, mane: 0x7d4e2f, dark: 0x452a19, head: 0.75, legW: 0.4, neck: 0.42, snout: 0.45, ear: 0.3, muzzle: 0xa77a50 }).b.done();

  const moose = beast({ w: 0.85, h: 1.0, len: 2.1, leg: 1.35, fur: 0x4d3527, mane: 0x3e2a1f, dark: 0x8d7a69, head: 0.5, legW: 0.2, neck: 0.95, snout: 0.9, ear: 0.4, muzzle: 0x5d4433 });
  for (const s of [-1, 1]) {
    moose.b.box(s * 0.55, moose.hy + 0.42, moose.hz - 0.1, 0.7, 0.1, 0.12, 0xd8c3a0).box(s * 1.05, moose.hy + 0.58, moose.hz - 0.1, 0.55, 0.14, 0.62, 0xe3d0ae);
    for (let i = 0; i < 3; i++) moose.b.box(s * (0.9 + i * 0.2), moose.hy + 0.85, moose.hz + 0.12 - i * 0.16, 0.08, 0.45, 0.08, 0xe3d0ae, { taper: 0.4 });
  }
  out.moose = moose.b.done();
  return out;
}

module.exports = { buildModels, hex };
