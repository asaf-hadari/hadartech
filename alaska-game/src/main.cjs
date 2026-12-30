'use strict';
// חיבור המשחק לדפדפן: קלט, מצלמה, לוח מחוונים, מפה וקול
const { createGame } = require('./game.cjs');
const { createRenderer } = require('./render.cjs');
const { clamp } = require('./world.cjs');

const $ = (id) => document.getElementById(id);
const setText = (el, t) => { if (el.textContent !== t) el.textContent = t; };
const calmMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

function createSound() {
  let ctx, wind, out;
  const tones = { win: [523, 659, 784], pick: [440, 660], bite: [880, 880], miss: [190], chop: [120], fire: [160, 220], bark: [330, 260], growl: [85, 70], hit: [100], lose: [220, 165, 110] };
  return {
    muted: false,
    start() {
      if (ctx) return ctx.resume();
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      ctx = new AC();
      out = ctx.createGain();
      out.connect(ctx.destination);
      const buf = ctx.createBuffer(1, ctx.sampleRate * 3, ctx.sampleRate), d = buf.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
      const src = ctx.createBufferSource(), filter = ctx.createBiquadFilter();
      src.buffer = buf; src.loop = true;
      filter.type = 'bandpass'; filter.frequency.value = 320; filter.Q.value = 0.8;
      wind = ctx.createGain(); wind.gain.value = 0;
      src.connect(filter).connect(wind).connect(out);
      src.start();
    },
    update(storm, time, playing) {
      if (!ctx) return;
      out.gain.value = this.muted ? 0 : 1;
      wind.gain.value = playing ? (0.05 + storm * 0.28) * (0.75 + 0.25 * Math.sin(time * 0.7)) : 0.02;
    },
    play(name) {
      if (!ctx || !tones[name]) return;
      const rough = /chop|growl|hit|bark/.test(name);
      tones[name].forEach((f, i) => {
        const t = ctx.currentTime + i * 0.13, o = ctx.createOscillator(), g = ctx.createGain();
        o.type = rough ? 'sawtooth' : 'triangle';
        o.frequency.setValueAtTime(f, t);
        if (rough) o.frequency.exponentialRampToValueAtTime(f * 0.5, t + 0.16);
        g.gain.setValueAtTime(0.16, t);
        g.gain.exponentialRampToValueAtTime(0.001, t + 0.24);
        o.connect(g).connect(out);
        o.start(t); o.stop(t + 0.25);
      });
    },
  };
}

function boot() {
  const canvas = $('view'), sound = createSound();
  let game = createGame(), renderer;
  try {
    renderer = createRenderer(canvas, game.world);
  } catch (err) {
    console.error(err);
    $('start').hidden = true;
    $('lead').textContent = 'הדפדפן או המכשיר הזה לא תומכים ב-WebGL2, ולכן אי אפשר להציג את העולם. נסה דפדפן עדכני אחר.';
    return;
  }

  const keys = new Set();
  const cam = { yaw: Math.PI, pitch: 0.24, dist: 9, eye: [0, 5, 20], target: [0, 2, 0], gust: 0 };
  const stick = { id: null, x: 0, y: 0 };
  let mode = 'menu', toastLeft = 0, last = 0, time = 0;
  game.clock = 0.93; // תפריט הפתיחה מוצג בלילה, תחת הזוהר

  // מפה: ציור חד-פעמי של השטח
  const map = $('map'), mctx = map.getContext('2d'), M = map.width;
  const base = document.createElement('canvas');
  base.width = base.height = M;
  {
    const c = base.getContext('2d'), img = c.createImageData(M, M), W = game.world;
    for (let j = 0; j < M; j++) for (let i = 0; i < M; i++) {
      const x = (i / M * 2 - 1) * W.half, z = (j / M * 2 - 1) * W.half, h = W.groundAt(x, z);
      const shade = clamp(1 + (W.heightAt(x - 3, z - 3) - h) * -0.09, 0.62, 1.12);
      const col = h < 0 ? [74, 146, 184] : [214, 229, 240].map((v) => v * shade);
      img.data.set([...col, 255], (j * M + i) * 4);
    }
    c.putImageData(img, 0, 0);
  }
  function drawMap() {
    const at = (o) => [(o.x / game.world.half + 1) * M / 2, (o.z / game.world.half + 1) * M / 2];
    const dotAt = (o, r, fill) => {
      mctx.beginPath(); mctx.arc(...at(o), r, 0, 7);
      mctx.fillStyle = fill; mctx.fill();
      mctx.lineWidth = 3; mctx.strokeStyle = '#0a1c33'; mctx.stroke();
    };
    mctx.drawImage(base, 0, 0);
    for (const f of game.fires) dotAt(f, 5, '#ffb347');
    const [cx, cz] = at(game.world.cabin);
    mctx.fillStyle = '#0a1c33';
    mctx.beginPath(); mctx.moveTo(cx - 11, cz); mctx.lineTo(cx, cz - 12); mctx.lineTo(cx + 11, cz); mctx.lineTo(cx + 8, cz + 10); mctx.lineTo(cx - 8, cz + 10); mctx.fill();
    for (const p of game.parts) dotAt(p, p.taken ? 5 : 9, p.taken ? '#8fa6b8' : '#ff5a36');
    const [px, pz] = at(game.player);
    mctx.save(); mctx.translate(px, pz); mctx.rotate(Math.PI - game.player.rot);
    mctx.beginPath(); mctx.moveTo(0, -13); mctx.lineTo(9, 10); mctx.lineTo(0, 5); mctx.lineTo(-9, 10); mctx.closePath();
    mctx.fillStyle = '#fff'; mctx.fill(); mctx.lineWidth = 3; mctx.strokeStyle = '#0a1c33'; mctx.stroke();
    mctx.restore();
  }

  function toast(text) { $('toast').textContent = text; $('toast').classList.add('on'); toastLeft = 3.6; }

  function setMode(next) {
    mode = next;
    document.body.dataset.mode = next;
    keys.clear();
    if (next !== 'play') $('hurt').style.opacity = $('frost').style.opacity = 0;
    if (next !== 'play' && document.pointerLockElement) document.exitPointerLock();
    if (next === 'pause') {
      $('title').textContent = 'המשחק מושהה';
      $('lead').textContent = 'הקור מחכה בסבלנות.';
      $('start').textContent = 'המשך';
    }
    if (next === 'end') {
      const won = game.status === 'won', m = Math.floor(game.time / 60), s = String(Math.floor(game.time % 60)).padStart(2, '0');
      $('title').textContent = won ? 'ניצלת!' : 'אלסקה ניצחה';
      $('lead').textContent = won
        ? `הרדיו התעורר לחיים והמסוק בדרך אליך ואל בלטו. שרדת ${m}:${s} דקות.`
        : `${game.cause}. שרדת ${m}:${s} דקות ומצאת ${game.partsFound()} מתוך ${game.parts.length} חלקים.`;
      $('start').textContent = 'שחק שוב';
    }
    if (next !== 'play') $('start').focus({ preventScroll: true });
  }

  function begin() {
    sound.start();
    if (mode !== 'pause') {
      game = createGame();
      Object.assign(cam, { yaw: Math.PI * 0.94, pitch: 0.24 });
      toast('מצא 5 חלקי רדיו. בלטו ההאסקי רץ לעבר הקרוב ביותר');
    }
    setMode('play');
    canvas.focus();
  }
  $('start').onclick = begin;
  $('pause').onclick = () => setMode('pause');
  $('mute').onclick = () => {
    sound.muted = !sound.muted;
    $('mute').setAttribute('aria-pressed', sound.muted);
    $('mute').textContent = sound.muted ? 'הפעל קול' : 'השתק';
  };

  const act = { KeyE: () => game.interact(), Space: () => game.interact(), KeyF: () => game.buildFire(), KeyR: () => game.eat(), KeyQ: () => game.bark() };
  for (const [id, code] of [['act', 'KeyE'], ['fire', 'KeyF'], ['eat', 'KeyR'], ['bark', 'KeyQ']])
    $(id).addEventListener('pointerdown', (e) => { e.preventDefault(); if (mode === 'play') act[code](); });

  // e.code אינו תלוי בשפת המקלדת, ולכן עובד גם בעברית
  addEventListener('keydown', (e) => {
    if (mode !== 'play' || e.ctrlKey || e.metaKey) return;
    if (e.code === 'KeyP' || e.code === 'Escape') return setMode('pause');
    if (/^(Arrow|Space)/.test(e.code)) e.preventDefault();
    if (!e.repeat && act[e.code]) act[e.code]();
    keys.add(e.code);
  });
  addEventListener('keyup', (e) => keys.delete(e.code));
  addEventListener('blur', () => keys.clear());
  document.addEventListener('visibilitychange', () => { if (document.hidden && mode === 'play') setMode('pause'); });

  // גרירה מסובבת את המצלמה
  const drag = { id: null, x: 0, y: 0 };
  const look = (dx, dy, k) => { cam.yaw -= dx * k; cam.pitch = clamp(cam.pitch + dy * k * 0.7, -0.12, 1.1); };
  canvas.addEventListener('pointerdown', (e) => {
    if (mode !== 'play') return;
    if (e.pointerType === 'mouse' && canvas.requestPointerLock) {
      try { canvas.requestPointerLock()?.catch?.(() => {}); } catch { /* נשארת גרירה רגילה */ }
    }
    Object.assign(drag, { id: e.pointerId, x: e.clientX, y: e.clientY });
    try { canvas.setPointerCapture(e.pointerId); } catch { /* לא חובה */ }
  });
  canvas.addEventListener('pointermove', (e) => {
    if (mode !== 'play') return;
    if (document.pointerLockElement === canvas) return look(e.movementX, e.movementY, 0.0028);
    if (e.pointerId !== drag.id) return;
    look(e.clientX - drag.x, e.clientY - drag.y, 0.0065);
    drag.x = e.clientX; drag.y = e.clientY;
  });
  for (const ev of ['pointerup', 'pointercancel']) canvas.addEventListener(ev, () => { drag.id = null; });
  canvas.addEventListener('wheel', (e) => { e.preventDefault(); cam.dist = clamp(cam.dist + e.deltaY * 0.01, 5, 18); }, { passive: false });

  // ג'ויסטיק למסך מגע. דחיפה עד הקצה = ריצה
  const pad = $('stick'), knob = $('knob');
  const moveStick = (e) => {
    const b = pad.getBoundingClientRect(), R = b.width / 2;
    let x = (e.clientX - b.left - R) / R, y = (e.clientY - b.top - R) / R;
    const l = Math.hypot(x, y);
    if (l > 1) { x /= l; y /= l; }
    stick.x = x; stick.y = y;
    knob.style.transform = `translate(${x * R * 0.6}px,${y * R * 0.6}px)`;
  };
  pad.addEventListener('pointerdown', (e) => { stick.id = e.pointerId; pad.setPointerCapture(e.pointerId); moveStick(e); });
  pad.addEventListener('pointermove', (e) => { if (e.pointerId === stick.id) moveStick(e); });
  for (const ev of ['pointerup', 'pointercancel']) pad.addEventListener(ev, () => { stick.id = null; stick.x = stick.y = 0; knob.style.transform = ''; });

  function input() {
    const on = (...c) => c.some((k) => keys.has(k));
    let fwd = on('KeyW', 'ArrowUp') - on('KeyS', 'ArrowDown') - stick.y;
    let side = on('KeyD', 'ArrowRight') - on('KeyA', 'ArrowLeft') + stick.x;
    const s = Math.sin(cam.yaw), c = Math.cos(cam.yaw);
    return { x: s * fwd - c * side, z: c * fwd + s * side, run: on('ShiftLeft', 'ShiftRight') || Math.hypot(stick.x, stick.y) > 0.93 };
  }

  const W = game.world;
  function camera(dt) {
    if (mode === 'menu') {
      const a = 0.5 + (calmMotion ? 0 : Math.sin(time * 0.06) * 0.3), y = W.heightAt(0, 0);
      cam.eye = [Math.sin(a) * 21, y + 3, Math.cos(a) * 21];
      cam.eye[1] = Math.max(cam.eye[1], W.heightAt(cam.eye[0], cam.eye[2]) + 1.5);
      // במסך רחב הבקתה זזה שמאלה, כדי שהכותרת לא תכסה אותה
      const wide = canvas.clientWidth > canvas.clientHeight ? 6 : 0;
      cam.target = [Math.cos(a) * wide, y + 5.5, -Math.sin(a) * wide];
      return;
    }
    const p = game.player, cp = Math.cos(cam.pitch);
    const want = [p.x, p.y + 2.1, p.z], k = 1 - Math.exp(-dt * 12);
    cam.target = Math.hypot(want[0] - cam.target[0], want[2] - cam.target[2]) > 15 ? want : cam.target.map((v, i) => v + (want[i] - v) * k);
    // מקרבים את המצלמה אם גבעה או הבקתה מסתירות
    let d = cam.dist;
    const at = (q) => [cam.target[0] - Math.sin(cam.yaw) * cp * q, cam.target[1] + Math.sin(cam.pitch) * q, cam.target[2] - Math.cos(cam.yaw) * cp * q];
    for (let q = 2; q < d; q += 0.5) {
      const e = at(q);
      if (Math.hypot(e[0], e[2]) < 4.3 && e[1] < W.heightAt(0, 0) + 6) { d = q; break; }
    }
    cam.eye = at(d);
    cam.eye[1] = Math.max(cam.eye[1], W.heightAt(cam.eye[0], cam.eye[2]) + 0.8);
  }

  function hud(dt) {
    const p = game.player;
    for (const k of ['health', 'warmth', 'food', 'stamina']) {
      const el = $(k), v = Math.round(p[k]);
      el.style.setProperty('--v', v / 100);
      el.classList.toggle('low', v < 25);
      el.setAttribute('aria-valuenow', v);
    }
    setText($('wood'), String(p.wood));
    setText($('fish'), String(p.fish));
    setText($('found'), `${game.partsFound()}/${game.parts.length}`);
    const mins = Math.floor(game.clock * 144) * 10;
    setText($('clock'), `${String(Math.floor(mins / 60)).padStart(2, '0')}:${String(mins % 60).padStart(2, '0')}`);
    const left = game.parts.filter((q) => !q.taken);
    const goals = left.length ? left : [{ ...W.cabin, name: 'הבקתה' }];
    const near = goals.map((q) => ({ q, d: Math.hypot(q.x - p.x, q.z - p.z) })).sort((a, b) => a.d - b.d)[0];
    setText($('goal'), `${near.q.name}, ${Math.round(near.d)} מ׳`);
    // החץ מסתובב ביחס לכיוון המבט
    const rel = cam.yaw - Math.atan2(near.q.x - p.x, near.q.z - p.z);
    $('arrow').style.transform = `rotate(${rel}rad)`;
    const a = game.action();
    $('act').hidden = !a;
    if (a) setText($('actText'), a.label);
    $('act').classList.toggle('bite', !!game.fishing && game.fishing.bite > 0);
    $('fire').disabled = p.wood < 3;
    $('eat').disabled = !p.fish;
    $('bark').disabled = game.dog.bark > 0;
    $('hurt').style.opacity = Math.min(1, (game.hit || 0) * 0.7 + (p.health < 25 ? 0.35 : 0));
    $('frost').style.opacity = clamp((35 - p.warmth) / 35, 0, 1);
    toastLeft -= dt;
    if (toastLeft <= 0) $('toast').classList.remove('on');
    drawMap();
  }

  function frame(now) {
    const dt = Math.min(0.1, (now - last) / 1000 || 0);
    last = now;
    time += dt;
    if (mode === 'play') {
      for (let left = dt; left > 0; left -= 0.034) game.step(Math.min(left, 0.034), input());
      for (const e of game.events.splice(0)) {
        if (e.text) toast(e.text);
        if (e.sound) sound.play(e.sound);
      }
      hud(dt);
      if (game.status !== 'playing') setMode('end');
    }
    cam.gust += dt * game.storm * 7;
    camera(dt);
    renderer.draw(game, cam, time);
    sound.update(game.storm, time, mode === 'play');
    requestAnimationFrame(frame);
  }
  setMode('menu');
  requestAnimationFrame(frame);
  // גישה למצב המשחק מהקונסול, לבדיקות
  window.alaska = { get game() { return game; }, cam, begin };
}

module.exports = { boot };
