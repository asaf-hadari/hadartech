'use strict';
// יצירת העולם: שטח, אגמים קפואים, אתרים, עצים וחיות. דטרמיניסטי לפי seed.

const HALF = 240; // חצי רוחב העולם
const STEP = 2; // מרחק בין נקודות ברשת הגבהים
const N = (HALF * 2) / STEP + 1;

// האתרים בהשראת מקומות אמיתיים באלסקה, במיקום יחסי מקורב
const LANDMARKS = [
  { id: 'denali', name: 'הר דנאלי', part: 'אנטנה', x: 5, z: -165 },
  { id: 'nome', name: 'נום', part: 'סוללה', x: -185, z: -60 },
  { id: 'yukon', name: 'נהר יוקון', part: 'משדר', x: 165, z: -45 },
  { id: 'kodiak', name: 'קודיאק', part: 'סליל נחושת', x: -110, z: 165 },
  { id: 'juneau', name: "ג'ונו", part: 'מיקרופון', x: 165, z: 160 },
];
const CABIN = { x: 0, z: 0 };

function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const smooth = (a, b, v) => {
  const t = clamp((v - a) / (b - a), 0, 1);
  return t * t * (3 - 2 * t);
};

function makeNoise(seed) {
  const hash = (x, y) => {
    let h = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed, 1274126177);
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  };
  const noise = (x, y) => {
    const xi = Math.floor(x), yi = Math.floor(y);
    const xf = x - xi, yf = y - yi;
    const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
    const a = hash(xi, yi), b = hash(xi + 1, yi);
    const c = hash(xi, yi + 1), d = hash(xi + 1, yi + 1);
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
  };
  return (x, y, octaves) => {
    let sum = 0, amp = 0.5, norm = 0;
    for (let i = 0; i < octaves; i++) {
      sum += amp * noise(x, y);
      norm += amp;
      amp *= 0.5;
      x = x * 2.03 + 17;
      y = y * 2.03 + 31;
    }
    return sum / norm;
  };
}

const riverZ = (x) => 48 + Math.sin(x / 42) * 22;

function createWorld(seed = 1867) {
  const fbm = makeNoise(seed);
  const rand = rng(seed);

  function rawHeight(x, z) {
    let h = (fbm(x / 70 + 50, z / 70 + 50, 4) - 0.4) * 26;
    // רכס אלסקה בצפון
    const ridge = 1 - Math.abs(fbm(x / 60 + 9, z / 60 + 9, 3) * 2 - 1);
    h += smooth(-70, -170, z) * ridge * 24;
    h += 46 * Math.exp(-((x - 5) ** 2 + (z + 170) ** 2) / (2 * 38 ** 2));
    // הרים בגבול העולם
    h += smooth(HALF - 28, HALF, Math.max(Math.abs(x), Math.abs(z))) * 40;
    // נהר קפוא
    const river = smooth(15, 5, Math.abs(z - riverZ(x)));
    return h * (1 - river) - 2 * river;
  }

  const pads = [{ ...CABIN, r: 17 }, ...LANDMARKS.map((l) => ({ x: l.x, z: l.z, r: 9 }))];
  for (const p of pads) p.y = Math.max(rawHeight(p.x, p.z), 1.6);

  const heights = new Float32Array(N * N);
  for (let j = 0; j < N; j++) {
    for (let i = 0; i < N; i++) {
      const x = i * STEP - HALF, z = j * STEP - HALF;
      let h = rawHeight(x, z);
      for (const p of pads) {
        const k = smooth(p.r * 2, p.r * 0.6, Math.hypot(x - p.x, z - p.z));
        h += (p.y - h) * k;
      }
      heights[j * N + i] = h;
    }
  }

  // גובה הקרקע (עשוי להיות מתחת לקרח), זהה בדיוק למשולשים המצוירים
  function groundAt(x, z) {
    const gx = clamp((x + HALF) / STEP, 0, N - 1.001);
    const gz = clamp((z + HALF) / STEP, 0, N - 1.001);
    const i = Math.floor(gx), j = Math.floor(gz);
    const u = gx - i, v = gz - j, k = j * N + i;
    const a = heights[k], b = heights[k + 1], c = heights[k + N], d = heights[k + N + 1];
    return u + v <= 1 ? a + (b - a) * u + (c - a) * v : d + (c - d) * (1 - u) + (b - d) * (1 - v);
  }
  const heightAt = (x, z) => Math.max(0, groundAt(x, z));
  const isIce = (x, z) => groundAt(x, z) < 0;
  const slopeAt = (x, z) =>
    Math.hypot(heightAt(x + 1.5, z) - heightAt(x - 1.5, z), heightAt(x, z + 1.5) - heightAt(x, z - 1.5)) / 3;

  const nearPad = (x, z, m) => pads.some((p) => Math.hypot(x - p.x, z - p.z) < p.r + m);
  const spot = () => [(rand() * 2 - 1) * (HALF - 32), (rand() * 2 - 1) * (HALF - 32)];
  function scatter(count, ok, make) {
    const out = [];
    for (let tries = 0; out.length < count && tries < count * 60; tries++) {
      const [x, z] = spot();
      if (ok(x, z)) out.push(make(x, z));
    }
    return out;
  }

  const trees = scatter(
    950,
    (x, z) => {
      const g = groundAt(x, z);
      return g > 0.5 && g < 24 && slopeAt(x, z) < 0.6 && !nearPad(x, z, -3) && Math.hypot(x, z) > 27 && fbm(x / 34, z / 34, 2) > 0.36 + rand() * 0.22;
    },
    (x, z) => ({ x, z, rot: rand() * 6.28, size: 0.75 + rand() * 0.75, hp: 3, shake: 0 })
  );
  const rocks = scatter(
    170,
    (x, z) => groundAt(x, z) > 0.4 && !nearPad(x, z, 0),
    (x, z) => ({ x, z, rot: rand() * 6.28, size: 0.5 + rand() * 1.5 })
  );
  const bushes = scatter(
    55,
    (x, z) => groundAt(x, z) > 0.6 && groundAt(x, z) < 14 && !nearPad(x, z, 0),
    (x, z) => ({ x, z, rot: rand() * 6.28, size: 0.8 + rand() * 0.4, regrow: 0 })
  );
  const holes = scatter(
    22,
    (x, z) => groundAt(x, z) < -0.9,
    (x, z) => ({ x, z, rest: 0 })
  );
  // חור דיג מובטח על הנהר, ליד הבקתה
  holes.push({ x: 12, z: riverZ(12), rest: 0 });

  const animal = (kind, x, z) => ({
    kind, x, z, homeX: x, homeZ: z, rot: rand() * 6.28, phase: 0, speed: 0,
    mode: 'wander', timer: rand() * 3, cooldown: 0, scared: 0,
  });
  const far = (x, z) => groundAt(x, z) > 0.3 && Math.hypot(x, z) > 65 && slopeAt(x, z) < 0.5;
  const animals = [];
  for (const [x, z] of scatter(4, far, (a, b) => [a, b]))
    for (let i = 0; i < 2; i++) animals.push(animal('wolf', x + i * 3, z + i * 2));
  for (const [x, z] of scatter(3, far, (a, b) => [a, b])) animals.push(animal('bear', x, z));
  for (const [x, z] of scatter(8, far, (a, b) => [a, b])) animals.push(animal('moose', x, z));

  return { seed, half: HALF, step: STEP, n: N, heights, landmarks: LANDMARKS, cabin: CABIN,
    trees, rocks, bushes, holes, animals, groundAt, heightAt, isIce, slopeAt };
}

module.exports = { createWorld, rng, clamp, smooth };
