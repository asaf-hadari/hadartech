'use strict';
// חוקי המשחק. ללא תלות בדפדפן, ולכן אפשר להריץ ולבדוק אותם ב-Node.
const { createWorld, rng, clamp, smooth } = require('./world.cjs');

const DAY_LENGTH = 260; // שניות ליממה
const FIRE_COST = 3;
const FIRE_TIME = 75;
const KINDS = {
  wolf: { walk: 2, run: 8.6, sight: 34, reach: 1.9, damage: 9, rest: 1.5 },
  bear: { walk: 1.5, run: 9, sight: 15, reach: 2.5, damage: 24, rest: 2.2 },
  moose: { walk: 1.3, run: 10, sight: 12 },
};
const dist = (a, b) => Math.hypot(a.x - b.x, a.z - b.z);
const turn = (from, to, k) => from + Math.atan2(Math.sin(to - from), Math.cos(to - from)) * k;

function createGame(seed) {
  const world = createWorld(seed);
  const random = rng((seed || 1867) + 99);
  const { cabin } = world;
  const cabinSolid = { x: cabin.x, z: cabin.z, r: 4.2 };
  const parts = world.landmarks.map((l) => ({ ...l, taken: false }));

  const player = { x: 0, z: 9, vx: 0, vz: 0, y: 0, rot: Math.PI, phase: 0, speed: 0, chop: 0,
    health: 100, warmth: 100, food: 85, stamina: 100, winded: false, wood: 3, fish: 0 };
  const dog = { x: 3, z: 10, rot: 0, phase: 0, speed: 0, bark: 0 };
  const game = { world, player, dog, parts, fires: [], fishing: null, status: 'playing', cause: '',
    time: 0, clock: 0.4, storm: 0, stormTimer: 100, stormOn: false, events: [] };

  const say = (text, sound) => game.events.push({ text, sound });
  const partsFound = () => parts.filter((p) => p.taken).length;
  const daylight = () => smooth(-0.12, 0.25, Math.sin((game.clock - 0.25) * Math.PI * 2));
  const isNight = () => daylight() < 0.3;
  const fireNear = (o, r) => game.fires.find((f) => dist(f, o) < r);

  // הפעולה הזמינה כרגע: משמשת גם לכפתור וגם לביצוע
  function action() {
    if (game.fishing) return { type: 'reel', label: game.fishing.bite > 0 ? 'משוך עכשיו!' : 'ממתין לדג…' };
    const near = (list, r, ok) => {
      let best = null, bd = r;
      for (const o of list) {
        const d = dist(o, player);
        if (d < bd && ok(o)) { best = o; bd = d; }
      }
      return best;
    };
    const part = near(parts, 3.5, (p) => !p.taken);
    if (part) return { type: 'part', target: part, label: `קח ${part.part}` };
    if (dist(cabin, player) < 8.5) {
      if (partsFound() === parts.length) return { type: 'radio', label: 'הפעל את הרדיו' };
      if (isNight()) return { type: 'sleep', label: 'לישון עד הבוקר' };
    }
    const bush = near(world.bushes, 2.6, (b) => b.regrow <= 0);
    if (bush) return { type: 'berries', target: bush, label: 'קטוף גרגרים' };
    const hole = near(world.holes, 3, (h) => h.rest <= 0);
    if (hole) return { type: 'fish', target: hole, label: 'דוג בקרח' };
    const tree = near(world.trees, 2.8, (t) => t.hp > 0);
    if (tree) return { type: 'chop', target: tree, label: 'חטוב עץ' };
    return null;
  }

  function interact() {
    if (game.status !== 'playing') return;
    const a = action();
    if (!a) return;
    const t = a.target;
    if (a.type === 'part') {
      t.taken = true;
      const left = parts.length - partsFound();
      say(left ? `מצאת ${t.part}. נשארו ${left} חלקים` : 'כל החלקים בידך! חזור לבקתה והפעל את הרדיו', 'win');
    } else if (a.type === 'radio') {
      game.status = 'won';
      say('המסוק בדרך!', 'win');
    } else if (a.type === 'sleep') {
      game.clock = 0.3;
      game.stormOn = false;
      game.storm = 0;
      player.food = Math.max(5, player.food - 22);
      player.warmth = 100;
      player.health = Math.min(100, player.health + 35);
      say('בוקר חדש. התחממת, אבל הרעב גבר');
    } else if (a.type === 'berries') {
      t.regrow = 160;
      player.food = Math.min(100, player.food + 14);
      say('גרגרי יער קפואים. טעים!', 'pick');
    } else if (a.type === 'fish') {
      game.fishing = { hole: t, wait: 1.5 + random() * 3.5, bite: 0 };
      say('החכה במים. לחץ שוב כשהדג נושך');
    } else if (a.type === 'reel') {
      const caught = game.fishing.bite > 0;
      if (caught) {
        player.fish++;
        game.fishing.hole.rest = 25;
      }
      game.fishing = null;
      say(caught ? 'תפסת סלמון!' : 'משכת מוקדם מדי', caught ? 'pick' : 'miss');
    } else if (a.type === 'chop' && player.chop <= 0) {
      player.chop = 0.45;
      t.hp--;
      t.shake = 0.4;
      if (t.hp > 0) say('', 'chop');
      else {
        player.wood += 2;
        say('העץ נפל. קיבלת 2 בולי עץ', 'chop');
      }
    }
  }

  function buildFire() {
    if (game.status !== 'playing') return;
    if (player.wood < FIRE_COST) return say(`למדורה צריך ${FIRE_COST} בולי עץ`, 'miss');
    const x = player.x + Math.sin(player.rot) * 2, z = player.z + Math.cos(player.rot) * 2;
    if (world.isIce(x, z)) return say('אי אפשר להדליק מדורה על הקרח', 'miss');
    player.wood -= FIRE_COST;
    game.fires.push({ x, z, left: FIRE_TIME });
    say('המדורה בוערת. זאבים יתרחקו ממנה', 'fire');
  }

  function eat() {
    if (game.status !== 'playing') return;
    if (!player.fish) return say('אין לך דגים', 'miss');
    player.fish--;
    const cooked = fireNear(player, 6) || dist(cabin, player) < 9;
    player.food = Math.min(100, player.food + (cooked ? 48 : 22));
    if (cooked) player.warmth = Math.min(100, player.warmth + 10);
    say(cooked ? 'סלמון צלוי ליד האש. מצוין!' : 'דג נא. ליד אש הוא היה משביע יותר', 'pick');
  }

  function bark() {
    if (game.status !== 'playing' || dog.bark > 0) return;
    dog.bark = 14;
    let scared = 0;
    for (const a of world.animals)
      if (dist(a, player) < 24) { a.scared = a.kind === 'bear' ? 3 : 7; scared++; }
    say(scared ? 'הנביחות הבריחו את החיות' : 'בלטו נובח אל הלילה', 'bark');
  }

  function collide(o, r) {
    const push = (s, sr) => {
      const dx = o.x - s.x, dz = o.z - s.z, d = Math.hypot(dx, dz) || 0.01;
      if (d < sr + r) { o.x = s.x + (dx / d) * (sr + r); o.z = s.z + (dz / d) * (sr + r); }
    };
    push(cabinSolid, cabinSolid.r);
    for (const t of world.trees) if (t.hp > 0 && Math.abs(t.x - o.x) < 3) push(t, 0.45);
    for (const k of world.rocks) if (Math.abs(k.x - o.x) < 4) push(k, k.size * 0.75);
    const m = world.half - 14;
    o.x = clamp(o.x, -m, m);
    o.z = clamp(o.z, -m, m);
  }

  function hurt(amount, cause) {
    player.health -= amount;
    if (player.health <= 0 && game.status === 'playing') {
      player.health = 0;
      game.status = 'lost';
      game.cause = cause;
      say('', 'lose');
    }
  }

  // input: x,z = כיוון תנועה בעולם (אורך עד 1), run = ריצה
  function movePlayer(dt, input) {
    const p = player;
    let mx = input.x || 0, mz = input.z || 0;
    const len = Math.hypot(mx, mz);
    if (len > 1) { mx /= len; mz /= len; }
    if (len > 0.3 && game.fishing) { game.fishing = null; say('הפסקת לדוג'); }
    if (p.stamina <= 0) p.winded = true;
    if (p.stamina > 25) p.winded = false;
    const running = input.run && len > 0.1 && !p.winded && p.food > 0;
    p.stamina = clamp(p.stamina + (running ? -13 : 15) * dt, 0, 100);
    const uphill = clamp((world.heightAt(p.x + mx * 1.5, p.z + mz * 1.5) - world.heightAt(p.x, p.z)) / 1.5, 0, 2);
    const speed = (running ? 11 : 6.5) / (1 + uphill * 0.8) * (1 - game.storm * 0.2);
    const grip = 1 - Math.exp(-dt * (world.isIce(p.x, p.z) ? 1.8 : 11)); // הקרח חלק
    p.vx += (mx * speed - p.vx) * grip;
    p.vz += (mz * speed - p.vz) * grip;
    p.x += p.vx * dt;
    p.z += p.vz * dt;
    collide(p, 0.5);
    p.speed = Math.hypot(p.vx, p.vz);
    if (len > 0.1) p.rot = turn(p.rot, Math.atan2(mx, mz), 1 - Math.exp(-dt * 10));
    p.phase += len > 0.1 ? p.speed * dt * 1.5 : 0;
    p.y = world.heightAt(p.x, p.z);
    p.chop = Math.max(0, p.chop - dt);
  }

  function step1(o, dt, tx, tz, speed) {
    const a = Math.atan2(tx - o.x, tz - o.z);
    o.rot = turn(o.rot, a, 1 - Math.exp(-dt * 6));
    o.speed += (speed - o.speed) * (1 - Math.exp(-dt * 5));
    o.x += Math.sin(o.rot) * o.speed * dt;
    o.z += Math.cos(o.rot) * o.speed * dt;
    o.phase += o.speed * dt * 1.6;
  }

  function moveDog(dt) {
    dog.bark = Math.max(0, dog.bark - dt);
    // בלטו רץ מעט לפני השחקן, לעבר היעד הבא
    const left = parts.filter((p) => !p.taken).sort((a, b) => dist(a, player) - dist(b, player));
    const goal = left[0] || cabin;
    const a = Math.atan2(goal.x - player.x, goal.z - player.z);
    const tx = player.x + Math.sin(a) * 4.5, tz = player.z + Math.cos(a) * 4.5;
    const d = Math.hypot(tx - dog.x, tz - dog.z);
    if (d > 40) { dog.x = player.x - 3; dog.z = player.z; }
    if (d > 1.2) step1(dog, dt, tx, tz, Math.min(13, d * 2.2));
    else { dog.speed = 0; dog.rot = turn(dog.rot, a, 1 - Math.exp(-dt * 5)); }
    collide(dog, 0.4);
  }

  function moveAnimal(a, dt) {
    const k = KINDS[a.kind], d = dist(a, player), night = isNight();
    a.cooldown = Math.max(0, a.cooldown - dt);
    a.scared = Math.max(0, a.scared - dt);
    a.timer -= dt;
    const safe = dist(player, cabin) < 13;
    const fire = fireNear(a, 13);
    const sight = a.kind === 'wolf' && !night ? 9 : k.sight;
    if (a.scared > 0 || fire || (safe && a.mode === 'chase')) a.mode = 'flee';
    else if (a.kind === 'moose') a.mode = d < k.sight ? 'flee' : 'wander';
    else if (d < sight && !safe) {
      if (a.mode !== 'chase') say(a.kind === 'wolf' ? 'זאבים בעקבותיך!' : 'דוב גריזלי תוקף!', 'growl');
      a.mode = 'chase';
    } else if (a.mode !== 'chase' || d > sight * 1.5) a.mode = 'wander';

    if (a.mode === 'flee') {
      const from = fire || player;
      step1(a, dt, a.x * 2 - from.x, a.z * 2 - from.z, k.run);
    } else if (a.mode === 'chase') {
      if (d > k.reach * 0.8) step1(a, dt, player.x, player.z, a.cooldown > 0 ? k.walk : k.run);
      if (d < k.reach && a.cooldown <= 0) {
        a.cooldown = k.rest;
        say('', 'hit');
        game.hit = 1;
        hurt(k.damage, a.kind === 'wolf' ? 'להקת זאבים השיגה אותך' : 'דוב גריזלי הכריע אותך');
      }
    } else {
      if (a.timer <= 0) {
        a.timer = 3 + random() * 6;
        a.idle = random() < 0.35;
        a.goalX = a.homeX + (random() - 0.5) * 44;
        a.goalZ = a.homeZ + (random() - 0.5) * 44;
      }
      if (!a.idle && a.goalX !== undefined && Math.hypot(a.goalX - a.x, a.goalZ - a.z) > 2) step1(a, dt, a.goalX, a.goalZ, k.walk);
      else a.speed = 0;
    }
    collide(a, 0.7);
  }

  function weather(dt) {
    game.stormTimer -= dt;
    if (game.stormTimer <= 0) {
      game.stormOn = !game.stormOn;
      game.stormTimer = game.stormOn ? 30 + random() * 20 : 90 + random() * 70;
      say(game.stormOn ? 'סופת שלגים מתקרבת. חפש מחסה או הדלק מדורה' : 'הסופה חלפה', game.stormOn ? 'growl' : '');
    }
    game.storm = clamp(game.storm + (game.stormOn ? dt : -dt) / 7, 0, 1);
  }

  function survive(dt) {
    const p = player;
    const atFire = fireNear(p, 7), atCabin = dist(p, cabin) < 10;
    game.warming = !!(atFire || atCabin);
    const cold = (0.42 + (1 - daylight()) * 0.4) * (1 + game.storm * 1.2);
    p.warmth = clamp(p.warmth + (game.warming ? 9 : -cold) * dt, 0, 100);
    p.food = clamp(p.food - 0.24 * dt, 0, 100);
    if (p.warmth <= 0) hurt(3.5 * dt, 'קפאת בשלג');
    if (p.food <= 0) hurt(1.8 * dt, 'גוועת ברעב');
    if (p.warmth > 40 && p.food > 30 && p.health > 0) p.health = Math.min(100, p.health + 0.9 * dt);
  }

  function step(dt, input = {}) {
    if (game.status !== 'playing') return;
    dt = Math.min(dt, 0.1);
    game.time += dt;
    game.clock = (game.clock + dt / DAY_LENGTH) % 1;
    game.hit = Math.max(0, (game.hit || 0) - dt * 2);
    movePlayer(dt, input);
    moveDog(dt);
    for (const a of world.animals) moveAnimal(a, dt);
    weather(dt);
    for (const f of game.fires) f.left -= dt;
    game.fires = game.fires.filter((f) => f.left > 0);
    for (const b of world.bushes) b.regrow = Math.max(0, b.regrow - dt);
    for (const h of world.holes) h.rest = Math.max(0, h.rest - dt);
    for (const t of world.trees) t.shake = Math.max(0, t.shake - dt);
    const f = game.fishing;
    if (f) {
      if (f.wait > 0) {
        f.wait -= dt;
        if (f.wait <= 0) { f.bite = 1.3; say('הדג נושך!', 'bite'); }
      } else {
        f.bite -= dt;
        if (f.bite <= 0) { game.fishing = null; say('הדג ברח', 'miss'); }
      }
    }
    survive(dt);
  }

  player.y = world.heightAt(player.x, player.z);
  return Object.assign(game, { step, interact, buildFire, eat, bark, action, daylight, isNight, partsFound });
}

module.exports = { createGame, DAY_LENGTH };
