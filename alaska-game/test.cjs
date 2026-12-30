'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { createWorld } = require('./src/world.cjs');
const { createGame } = require('./src/game.cjs');

const run = (g, sec, input) => { for (let i = 0; i < sec * 20; i++) g.step(0.05, input); };
const calm = (g) => { g.world.animals.length = 0; g.stormTimer = 1e9; return g; };
const put = (g, o, dx = 0) => { g.player.x = o.x + dx; g.player.z = o.z; g.player.vx = g.player.vz = 0; };

test('אותו seed יוצר אותו עולם', () => {
  const a = createWorld(7), b = createWorld(7), c = createWorld(8);
  assert.deepEqual(a.trees, b.trees);
  assert.notDeepEqual(a.trees, c.trees);
  assert.ok(a.trees.length > 400 && a.holes.length > 5, `${a.trees.length} trees, ${a.holes.length} holes`);
});

test('אפשר להגיע ברגל לכל אתר, לאסוף הכול ולנצח', () => {
  const g = calm(createGame());
  const walk = (t, stop) => {
    for (let i = 0; i < 4000; i++) {
      const p = g.player, d = Math.hypot(t.x - p.x, t.z - p.z);
      if (d < stop) return;
      p.warmth = p.food = 100;
      // עקיפת מכשולים פשוטה כשנתקעים
      const side = p.speed < 1 && i % 40 < 20 ? 1.3 : 0;
      const a = Math.atan2(t.x - p.x, t.z - p.z) + side;
      g.step(0.05, { x: Math.sin(a), z: Math.cos(a) });
    }
    assert.fail(`לא הגיע אל ${t.name || 'הבקתה'}`);
  };
  for (const part of g.parts) {
    walk(part, 3);
    g.interact();
    assert.ok(part.taken, part.name);
  }
  walk(g.world.cabin, 8);
  assert.equal(g.action().type, 'radio');
  g.interact();
  assert.equal(g.status, 'won');
});

test('קור הורג בחוץ, הבקתה מחממת', () => {
  const g = calm(createGame());
  put(g, { x: 60, z: 0 });
  g.player.warmth = 1;
  run(g, 60);
  assert.equal(g.status, 'lost');
  const h = calm(createGame());
  h.player.warmth = 20;
  run(h, 12);
  assert.equal(h.player.warmth, 100);
});

test('חטיבת עץ, מדורה ודיג', () => {
  const g = calm(createGame());
  const tree = g.world.trees[0];
  put(g, tree, 1);
  for (let i = 0; i < 3; i++) { g.interact(); run(g, 0.6); }
  assert.equal(tree.hp, 0);
  assert.equal(g.player.wood, 5);
  put(g, { x: 0, z: 12 });
  g.buildFire();
  assert.equal(g.fires.length, 1);
  assert.equal(g.player.wood, 2);
  put(g, g.world.holes.at(-1), 1);
  g.interact();
  assert.ok(g.fishing);
  while (g.fishing && !g.fishing.bite) g.step(0.05);
  g.interact();
  assert.equal(g.player.fish, 1);
  g.player.food = 10;
  g.eat();
  assert.ok(g.player.food > 30);
});

test('זאבים תוקפים בלילה ונסוגים מאש ומנביחות', () => {
  const g = createGame();
  g.world.animals = g.world.animals.filter((a) => a.kind === 'wolf').slice(0, 1);
  const w = g.world.animals[0];
  g.clock = 0.95;
  put(g, w, 8);
  run(g, 5);
  assert.ok(g.player.health < 100);
  g.bark();
  run(g, 1);
  assert.equal(w.mode, 'flee');
  g.fires.push({ x: g.player.x, z: g.player.z, left: 99 });
  const hp = g.player.health;
  run(g, 10);
  assert.ok(g.player.health >= hp);
});
