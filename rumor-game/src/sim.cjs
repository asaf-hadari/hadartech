'use strict';
// חוקי המשחק, ללא תלות בדפדפן
const { TYPES, LEAD, CHAPTERS, HUNTER, makeLook } = require('./cast.cjs');

const EDGE = 41; // גבול ההליכה
const BLOCK = 10.4; // חצי רוחב בלוק בניינים
const BLOCKS = [-32, 0, 32].flatMap((x) => [-32, 0, 32].map((z) => ({ x, z }))).filter((b) => b.x || b.z);
const ROUND = [{ x: 0, z: 0, r: 2.6 }, { x: 6.5, z: -6.5, r: 2.1 }]; // עץ הכיכר והקיוסק
const REACH = 3.4;
const CELL = 2, GN = 42;

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const dist = (a, b) => Math.hypot(a.x - b.x, a.z - b.z);
const angle = (a, b) => Math.atan2(b.x - a.x, b.z - a.z);
const turn = (f, t, k) => f + Math.atan2(Math.sin(t - f), Math.cos(t - f)) * k;
function rng(a) {
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const inBlock = (x, z, r = 0) => BLOCKS.some((b) => Math.abs(x - b.x) < BLOCK + r && Math.abs(z - b.z) < BLOCK + r);
const blocked = (x, z, r = 0) => Math.abs(x) > EDGE || Math.abs(z) > EDGE || inBlock(x, z, r) || ROUND.some((c) => Math.hypot(x - c.x, z - c.z) < c.r + r);
function clear(a, b) {
  const n = Math.ceil(dist(a, b));
  for (let i = 1; i < n; i++) if (blocked(a.x + ((b.x - a.x) * i) / n, a.z + ((b.z - a.z) * i) / n, 0.3)) return false;
  return true;
}
function collide(o, r = 0.35) {
  for (const b of BLOCKS) {
    const dx = o.x - b.x, dz = o.z - b.z, px = BLOCK + r - Math.abs(dx), pz = BLOCK + r - Math.abs(dz);
    if (px > 0 && pz > 0) { if (px < pz) o.x += Math.sign(dx) * px; else o.z += Math.sign(dz) * pz; }
  }
  for (const c of ROUND) {
    const d = dist(o, c) || 0.01;
    if (d < c.r + r) { o.x = c.x + ((o.x - c.x) / d) * (c.r + r); o.z = c.z + ((o.z - c.z) / d) * (c.r + r); }
  }
  o.x = clamp(o.x, -EDGE, EDGE); o.z = clamp(o.z, -EDGE, EDGE);
}

// שדה זרימה: מרחקי BFS מהיעד, לניווט סביב הבניינים
const toCell = (v) => clamp(Math.floor((v + EDGE + 1) / CELL), 0, GN - 1);
const toPos = (i) => i * CELL - EDGE - 1 + CELL / 2;
const OPEN = Array.from({ length: GN * GN }, (_, k) => !blocked(toPos(k % GN), toPos(Math.floor(k / GN)), 0.35));
function flow(goal) {
  const d = new Int16Array(GN * GN).fill(-1), q = [toCell(goal.z) * GN + toCell(goal.x)];
  d[q[0]] = 0;
  for (let h = 0; h < q.length; h++) {
    const k = q[h], x = k % GN, z = Math.floor(k / GN);
    for (const [i, j] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const a = x + i, b = z + j, m = b * GN + a;
      if (a >= 0 && b >= 0 && a < GN && b < GN && d[m] < 0 && OPEN[m]) { d[m] = d[k] + 1; q.push(m); }
    }
  }
  return d;
}
function heading(o, goal, field) {
  if (clear(o, goal)) return angle(o, goal);
  const cx = toCell(o.x), cz = toCell(o.z);
  let best = 1e9, to = goal;
  for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) {
    const a = cx + i, b = cz + j, v = a >= 0 && b >= 0 && a < GN && b < GN ? field[b * GN + a] : -1;
    if (v >= 0 && (!i || !j || (OPEN[cz * GN + a] && OPEN[b * GN + cx])) && v + Math.hypot(i, j) * 0.1 < best) { best = v + Math.hypot(i, j) * 0.1; to = { x: toPos(a), z: toPos(b) }; }
  }
  return angle(o, to);
}

function createSim(index = 0, seed = 7) {
  const chapter = CHAPTERS[index], rand = rng(seed + index * 101);
  const freeSpot = (ok = () => true) => {
    for (let i = 0; i < 4000; i++) {
      const p = { x: (rand() * 2 - 1) * EDGE, z: (rand() * 2 - 1) * EDGE };
      if (!blocked(p.x, p.z, 0.8) && ok(p)) return p;
    }
    return { x: 5, z: 5 };
  };
  const person = (look, p) => ({ look, type: look.type, name: look.name, job: look.job || TYPES[look.type].job, ...TYPES[look.type], job2: look.job,
    x: p.x, z: p.z, rot: rand() * 6.28, speedNow: 0, base: TYPES[look.type].speed, knows: false, wait: rand() * 5, goal: null, cool: 0, stun: 0, talk: 0 });

  const people = [];
  const start = LEAD.map((l) => l.type)[[2, 5, 0][index]];
  people.push(person(LEAD.find((l) => l.type === start), { x: 3, z: 6 }));
  for (const l of LEAD) if (l.type !== start) people.push(person(l, freeSpot((p) => Math.hypot(p.x, p.z) < 24 && people.every((o) => dist(o, p) > 3))));
  const kinds = LEAD.map((l) => l.type), used = {};
  while (people.length < chapter.people) {
    const t = kinds[people.length % kinds.length];
    used[t] = (used[t] || 0) + 1;
    people.push(person(makeLook(t, used[t] - 1, rand), freeSpot((p) => people.every((o) => dist(o, p) > 4))));
  }
  let target = null;
  if (chapter.target) {
    target = person(chapter.target, index ? { x: -38, z: -16 } : { x: 17, z: -38 });
    target.job = chapter.target.job;
    people.push(target);
  }
  const hunters = Array.from({ length: chapter.hunters }, (_, i) =>
    Object.assign(person(HUNTER(i), freeSpot((p) => Math.hypot(p.x, p.z) > 20)), { mode: 'patrol', lost: 0 }));

  const sim = { chapter, index, people, hunters, target, me: people[0], heat: 72, truth: 100, time: 0, status: 'playing', cause: '',
    whisper: null, links: [], events: [], calm: 0, turbo: 0, freeze: 0, hops: 0 };
  people[0].knows = true;
  sim.known = () => people.filter((p) => p.knows).length;
  sim.level = () => (sim.truth >= 75 ? 0 : sim.truth >= 50 ? 1 : sim.truth >= 25 ? 2 : 3);
  sim.phrase = () => chapter.said[sim.level()];
  const emit = (type, data = {}) => sim.events.push({ type, ...data });
  const change = (h, t) => { sim.heat = clamp(sim.heat + h, 0, 100); sim.truth = clamp(sim.truth + t, 5, 100); };
  const lose = (cause) => { if (sim.status === 'playing') { sim.status = 'lost'; sim.cause = cause; emit('end'); } };
  const win = () => { sim.status = 'won'; emit('end'); };

  // המאזין המועמד: הקרוב ביותר, עם העדפה למי שמולך ולמי שעוד לא יודע
  sim.candidate = () => {
    let best = null, score = 1e9;
    for (const p of people) {
      if (p === sim.me) continue;
      const d = dist(p, sim.me);
      if (d > REACH || !clear(sim.me, p)) continue;
      const s = d - Math.cos(angle(sim.me, p) - sim.me.rot) * 1.3 + (p.knows ? 2.5 : 0);
      if (s < score) { best = p; score = s; }
    }
    return best;
  };
  function reason(p) {
    if (p.need && sim.heat < p.need && !p.knows) return `${p.name} ספקנית. צריך חום ${p.need} לפחות`;
    if (p !== target) return '';
    if (sim.truth < chapter.truth) return `${p.name} לא ${p.look.fem ? 'מאמינה' : 'מאמין'} לזה. צריך ${chapter.truth}% אמת`;
    if (sim.known() < chapter.knowers) return `${p.name} רוצה לשמוע את זה מעוד אנשים: ${sim.known()} מתוך ${chapter.knowers}`;
    return '';
  }
  sim.whisperTo = () => {
    if (sim.status !== 'playing' || sim.whisper) return false;
    const to = sim.candidate();
    if (!to) return false;
    const no = reason(to);
    if (no) {
      if (sim.time - (to.refused ?? -9) > 2) { change(-6, 0); to.refused = sim.time; emit('refuse', { who: to, text: no }); }
      return false;
    }
    sim.whisper = { to, t: 0 };
    emit('lean', { who: to });
    return true;
  };
  function learn(p, from) {
    const fresh = !p.knows;
    p.knows = true;
    if (fresh) sim.links.push([from, p]);
    return fresh;
  }
  function hop(to) {
    const from = sim.me, fresh = learn(to, from);
    if (fresh) change(15 + to.heat, to.truth);
    else change(-4, 0);
    sim.me = to;
    sim.hops++;
    to.talk = 1.5;
    for (const h of hunters) if (h.mode === 'chase') { h.mode = 'search'; h.lost = 3.2; }
    emit('hop', { from, to, fresh, line: to === target ? 'מה?! תודה שסיפרת לי.' : fresh ? to.say[Math.floor(rand() * to.say.length)] : 'כבר שמעתי את זה…' });
    if (to === target) win();
    else checkSpread();
  }
  const checkSpread = () => { if (chapter.kind === 'spread' && sim.known() >= chapter.knowers) win(); };

  sim.skill = () => {
    const m = sim.me;
    if (sim.status !== 'playing' || m.cool > 0 || !m.skill || sim.whisper) return false;
    m.cool = 14;
    m.talk = 1.5;
    if (m.type === 'driver') change(30, -12);
    if (m.type === 'grandma' || m.type === 'physicist') change(-10, 18);
    if (m.type === 'barista') sim.calm = 7;
    if (m.type === 'courier') sim.turbo = 4;
    if (m.type === 'musician') sim.freeze = 5;
    let heard = 0;
    if (m.type === 'influencer') {
      for (const p of people) if (p !== target && dist(p, m) < 9 && learn(p, m)) heard++;
      change(heard * 5, -8);
    }
    emit('skill', { who: m, heard });
    checkSpread();
    return true;
  };

  function walk(o, a, speed, dt) {
    o.rot = turn(o.rot, a, 1 - Math.exp(-dt * 8));
    o.speedNow += (speed - o.speedNow) * (1 - Math.exp(-dt * 7));
    o.x += Math.sin(a) * o.speedNow * dt;
    o.z += Math.cos(a) * o.speedNow * dt;
    collide(o);
  }
  const stop = (o, dt) => { o.speedNow *= Math.exp(-dt * 9); };

  function npc(p, dt) {
    p.cool = Math.max(0, p.cool - dt);
    p.talk = Math.max(0, p.talk - dt);
    if (p === sim.me) return;
    const d = dist(p, sim.me);
    if (sim.whisper?.to === p || d < 2.6) { stop(p, dt); p.rot = turn(p.rot, angle(p, sim.me), 1 - Math.exp(-dt * 5)); return; }
    p.wait -= dt;
    if (p === target || p.wait > 0) return stop(p, dt);
    if (!p.goal) p.goal = freeSpot((q) => dist(q, p) < 18 && dist(q, p) > 5 && clear(p, q));
    if (dist(p, p.goal) < 0.8 || p.wait < -20) { p.goal = null; p.wait = 1.5 + rand() * 6; return; }
    walk(p, angle(p, p.goal), 1.25 * p.base, dt);
  }

  let field = null, fieldAge = 9;
  function hunter(h, dt) {
    if (sim.freeze > 0) return stop(h, dt);
    const d = dist(h, sim.me), sees = d < 15 && clear(h, sim.me);
    h.lost -= dt;
    if (h.mode === 'search' && h.lost > 0) { stop(h, dt); h.rot += dt * 2.4; return; }
    if (sees) { if (h.mode !== 'chase') emit('spotted', { who: h }); h.mode = 'chase'; h.lost = 4; }
    else if (h.lost <= 0) h.mode = 'patrol';
    if (h.mode === 'chase') {
      if (d > 1.1) walk(h, heading(h, sim.me, field), 4.5, dt); else stop(h, dt);
      if (d < 2 && !sim.whisper) { change(-26 * dt, 0); sim.danger = 1; }
    } else {
      // בסיור: מתקרב לאט לאזור השמועה ומשכיח ממי שכבר יודע
      const prey = people.filter((p) => p.knows && p !== sim.me).sort((a, b) => dist(a, h) - dist(b, h))[0];
      if (prey && dist(prey, h) < 10 && clear(h, prey)) {
        if (dist(prey, h) > 1.4) walk(h, angle(h, prey), 2, dt);
        else {
          stop(h, dt);
          h.erase = (h.erase || 0) + dt;
          if (h.erase > 2) { h.erase = 0; prey.knows = false; sim.links = sim.links.filter((l) => !l.includes(prey)); emit('erase', { who: prey }); }
        }
      } else walk(h, heading(h, sim.me, field), 1.6, dt);
    }
    for (const o of hunters) if (o !== h && dist(o, h) < 1.2) { h.x += (h.x - o.x) * dt * 2; h.z += (h.z - o.z) * dt * 2; }
  }

  sim.step = (dt, input = {}) => {
    if (sim.status !== 'playing') return;
    dt = Math.min(dt, 0.1);
    sim.time += dt;
    sim.danger = Math.max(0, (sim.danger || 0) - dt * 2);
    for (const k of ['calm', 'turbo', 'freeze']) sim[k] = Math.max(0, sim[k] - dt);
    const m = sim.me, len = Math.min(1, Math.hypot(input.x || 0, input.z || 0)), run = input.run && len > 0.1;
    if (sim.whisper) {
      const w = sim.whisper;
      stop(m, dt);
      m.rot = turn(m.rot, angle(m, w.to), 1 - Math.exp(-dt * 8));
      const d = dist(m, w.to);
      if (d > 1.05) { m.x += ((w.to.x - m.x) / d) * dt * 3.2; m.z += ((w.to.z - m.z) / d) * dt * 3.2; }
      w.t += dt / 0.8;
      if (w.t >= 1) { sim.whisper = null; hop(w.to); if (sim.status !== 'playing') return; }
    } else if (len > 0.08) walk(m, Math.atan2(input.x, input.z), (run ? 5.8 : 3.7) * len * m.base * (sim.turbo ? 1.8 : 1), dt);
    else stop(m, dt);
    fieldAge += dt;
    if (hunters.length && fieldAge > 0.3) { field = flow(sim.me); fieldAge = 0; }
    for (const p of people) npc(p, dt);
    for (const h of hunters) hunter(h, dt);
    if (!sim.calm) change(-(run ? 3.1 : 1.9) * dt, 0);
    if (sim.heat <= 0) lose(sim.danger > 0 ? 'המשתיקים כיבו אותך' : 'השמועה התקררה, ואיש כבר לא דיבר עליה');
    if (chapter.time && sim.time > chapter.time) lose('הגיעה חצות, והגג נשאר חצי ריק');
  };
  return sim;
}

module.exports = { createSim, CHAPTERS, BLOCKS, EDGE, ROUND, dist, angle, clamp, turn, rng, flow, heading, blocked, inBlock };
