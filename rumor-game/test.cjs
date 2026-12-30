'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { createSim, dist, flow, heading, blocked } = require('./src/sim.cjs');

const near = (s, p) => { p.x = s.me.x; p.z = s.me.z + 1.5; p.goal = null; p.wait = 99; };
const alone = (s, ...keep) => s.people.forEach((p, i) => { if (p !== s.me && !keep.includes(p)) { p.x = -39 + i; p.z = 39; p.wait = 999; } });
const run = (s, sec, input) => { for (let i = 0; i < sec * 20; i++) s.step(0.05, input); };

// שחקן אוטומטי פשוט: אוסף מאזינים חדשים, ואז הולך אל היעד
function bot(index, seed) {
  const s = createSim(index, seed);
  let goal = null, field, age = 9;
  while (s.status === 'playing' && s.time < 400) {
    const ready = s.target && s.truth >= s.chapter.truth + 3 && s.known() >= s.chapter.knowers;
    const cost = (p) => dist(p, s.me) + (ready ? dist(p, s.target) * 0.7 : 0) + (p.truth < 0 && s.truth < 85 && s.target ? 14 : 0) + (p.need > s.heat ? 60 : 0);
    if ((age += 0.05) > 0.5) {
      const fresh = s.people.filter((p) => !p.knows && p !== s.target).sort((a, b) => cost(a) - cost(b))[0];
      goal = ready && (dist(s.me, s.target) < 4 + s.heat * 0.9 || !fresh) ? s.target : fresh;
      if (goal) field = flow(goal);
      age = 0;
    }
    if (s.truth < 80 && s.me.truth > 5 && s.heat > 40) s.skill();
    if (s.heat < 55 && s.me.type === 'driver') s.skill();
    const c = s.candidate(), chased = s.hunters.some((h) => h.mode === 'chase' && dist(h, s.me) < 4);
    if (c && (c === goal || (chased && c !== s.target && !(c.need > s.heat)))) s.whisperTo();
    const a = goal ? heading(s.me, goal, field) : 0;
    s.step(0.05, { x: Math.sin(a), z: Math.cos(a), run: chased });
  }
  return s;
}

test('כל הדמויות נוצרות ברחוב ולא בתוך בניין', () => {
  for (const i of [0, 1, 2]) for (const p of [...createSim(i).people, ...createSim(i).hunters]) assert.ok(!blocked(p.x, p.z), p.name);
});
test('לחישה מעבירה את השליטה, והאופי משנה את השמועה', () => {
  const s = createSim(0), avi = s.people.find((p) => p.type === 'driver');
  alone(s, avi); near(s, avi);
  assert.ok(s.whisperTo());
  run(s, 1);
  assert.equal(s.me, avi);
  assert.equal(s.truth, 87);
  assert.equal(s.known(), 2);
});
test('ספקנית מסרבת לשמועה קרה, והיעד מסרב לשמועה מעוותת', () => {
  const s = createSim(0), t = s.people.find((p) => p.type === 'physicist');
  alone(s, t); near(s, t);
  s.heat = 30;
  assert.equal(s.whisperTo(), false);
  alone(s, s.target); near(s, s.target);
  s.people.slice(0, 5).forEach((p) => { p.knows = true; });
  s.heat = 90; s.truth = 20;
  assert.equal(s.whisperTo(), false);
  s.truth = 90;
  assert.ok(s.whisperTo());
  run(s, 1);
  assert.equal(s.status, 'won');
});
test('שמועה שלא מסופרת מתקררת ומתה', () => {
  const s = createSim(0);
  alone(s);
  run(s, 60);
  assert.equal(s.status, 'lost');
});
test('משתיק מכבה מהר, ומעבר לאדם אחר מבלבל אותו', () => {
  const s = createSim(2), h = s.hunters[0], p = s.people.find((q) => q.type === 'barista' && q !== s.me);
  s.hunters.length = 1;
  alone(s, p);
  h.x = s.me.x + 1.5; h.z = s.me.z;
  run(s, 1);
  assert.ok(s.heat < 55);
  near(s, p);
  s.whisperTo();
  run(s, 1);
  assert.equal(h.mode, 'search');
});
test('כל לילה אפשרי לניצחון', () => {
  for (const i of [0, 1, 2]) {
    const wins = [];
    for (let seed = 1; seed <= 12; seed++) { const s = bot(i, seed); if (s.status === 'won') wins.push(Math.round(s.time)); }
    console.log(`לילה ${i + 1}: ${wins.length}/12, זמנים ${wins}`);
    assert.ok(wins.length >= 3, `לילה ${i + 1}: ${wins.length}`);
  }
});
