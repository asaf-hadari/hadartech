'use strict';
const THREE = require('three');
const { createSim, CHAPTERS, dist, angle, clamp, turn, inBlock } = require('./sim.cjs');
const { LEAD, TYPES } = require('./cast.cjs');
const { Human } = require('./humans.cjs');
const { createCity } = require('./city.cjs');
const { createView } = require('./view.cjs');
const { createSound } = require('./sound.cjs');

const $ = (id) => document.getElementById(id);
const setText = (el, t) => { if (el.textContent !== t) el.textContent = t; };
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const store = { get: () => { try { return Number(localStorage.getItem('rumor-night')) || 0; } catch { return 0; } }, set: (v) => { try { localStorage.setItem('rumor-night', v); } catch { /* בלי שמירה */ } } };

function boot() {
  const sound = createSound(), scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(42, 1, 0.08, 240);
  camera.layers.enable(1);
  let view;
  try { view = createView($('view')); } catch (e) {
    console.error(e);
    $('start').hidden = true;
    $('lead').textContent = 'הדפדפן הזה לא תומך ב-WebGL, ולכן אי אפשר להציג את הרחוב. נסה דפדפן עדכני אחר.';
    return;
  }
  const city = createCity(scene);

  // תאורה: אור כללי, מפתח קולנועי ושלושה מקורות שנצמדים לפנסים הקרובים
  scene.add(new THREE.HemisphereLight(0x7fb0bd, 0x4a3426, 1.15));
  const key = new THREE.DirectionalLight(0xffe2c8, 1.25);
  scene.add(key, key.target);
  const near = [0, 1, 2].map(() => { const l = new THREE.PointLight(0xffffff, 0, 16, 1.6); scene.add(l); return l; });
  const mine = new THREE.PointLight(0xffa040, 0, 7, 1.8);
  scene.add(mine);

  // צל רך מתחת לכל דמות
  const blobTex = (() => { const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d'), g = x.createRadialGradient(32, 32, 2, 32, 32, 31); g.addColorStop(0, '#000d'); g.addColorStop(0.5, '#0007'); g.addColorStop(1, '#0000'); x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); })();
  const blobs = new THREE.InstancedMesh(new THREE.PlaneGeometry(1.25, 1.25).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: blobTex, transparent: true, depthWrite: false }), 60);
  blobs.frustumCulled = false;
  scene.add(blobs);

  // השמועה עצמה: ניצוץ עם זנב, וקשתות בין מי שכבר יודע
  const additive = { transparent: true, depthWrite: false, blending: THREE.AdditiveBlending };
  const spark = new THREE.Mesh(new THREE.SphereGeometry(0.035, 12, 10), new THREE.MeshBasicMaterial({ color: new THREE.Color(9, 5, 1.6) }));
  scene.add(spark);
  const TRAIL = 40, trailPos = new Float32Array(TRAIL * 3), trailCol = new Float32Array(TRAIL * 3);
  for (let i = 0; i < TRAIL; i++) { const k = (1 - i / TRAIL) ** 2 * 3; trailCol.set([k, k * 0.55, k * 0.15], i * 3); }
  const trail = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ vertexColors: true, ...additive }));
  trail.geometry.setAttribute('position', new THREE.BufferAttribute(trailPos, 3)); trail.geometry.setAttribute('color', new THREE.BufferAttribute(trailCol, 3));
  trail.frustumCulled = false;
  scene.add(trail);
  const MAX = 40, SEG = 20, arcPos = new Float32Array(MAX * SEG * 6), arcT = new Float32Array(MAX * SEG * 2);
  for (let a = 0; a < MAX; a++) for (let i = 0; i < SEG; i++) { arcT[(a * SEG + i) * 2] = i / SEG + a * 0.37; arcT[(a * SEG + i) * 2 + 1] = (i + 1) / SEG + a * 0.37; }
  const arcs = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.ShaderMaterial({ ...additive, uniforms: { uTime: city.u.uTime },
    vertexShader: 'attribute float aT;varying float v;void main(){v=aT;gl_Position=projectionMatrix*viewMatrix*vec4(position,1.);}',
    fragmentShader: 'varying float v;uniform float uTime;void main(){float p=pow(.5+.5*sin((v-uTime*.6)*6.283),12.);gl_FragColor=vec4(vec3(1.,.55,.18)*(.3+p*2.5),1.);}' }));
  arcs.geometry.setAttribute('position', new THREE.BufferAttribute(arcPos, 3)); arcs.geometry.setAttribute('aT', new THREE.BufferAttribute(arcT, 1));
  arcs.frustumCulled = false;
  scene.add(arcs);
  // עמוד אור מעל היעד
  const beacon = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.4, 26, 16, 1, true), new THREE.ShaderMaterial({ ...additive, side: THREE.DoubleSide,
    vertexShader: 'varying float h;void main(){h=uv.y;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}', fragmentShader: 'varying float h;void main(){gl_FragColor=vec4(vec3(.25,1.,.85)*.22*pow(1.-h,1.5)*smoothstep(0.,.14,h),1.);}' }));
  scene.add(beacon);

  let sim = null, mode = 'menu', night = 0, time = 0, last = 0, cine = null, pulse = -1, toastLeft = 0, bubble = null, ending = 0, shake = 0;
  const cam = { yaw: 0, pitch: 0.12, dist: 3.9, pos: new THREE.Vector3(), look: new THREE.Vector3(), fov: 42 };
  const bodies = new Map(), cache = new Map(), queue = [];
  const v3 = new THREE.Vector3(), sparkPos = new THREE.Vector3(0, 1.6, 0);
  const bodyFor = (look, seed) => {
    const id = JSON.stringify(look) + seed;
    if (!cache.has(id)) cache.set(id, new Human(look, seed, seed >= 20));
    return cache.get(id);
  };
  const headOf = (p, out = new THREE.Vector3()) => {
    if (!bodies.has(p)) spawn(queue.findIndex((q) => q.p === p)); // עוד לא נבנתה
    return bodies.get(p).b.head.getWorldPosition(out).add(v3.set(0, 0.07, 0));
  };

  const lineup = LEAD.map((look, i) => ({ look, x: (i - 3) * 0.92, z: 9.4 - Math.abs(i - 3) * 0.3, rot: (3 - i) * 0.07, speedNow: 0, knows: false }));
  function clearBodies() { for (const b of bodies.values()) scene.remove(b.mesh); bodies.clear(); queue.length = 0; }
  function showMenu() {
    clearBodies();
    sim = null;
    lineup.forEach((p, i) => { const h = bodyFor(p.look, i + 1); bodies.set(p, h); scene.add(h.mesh); });
    setMode('menu');
  }
  function load(i) {
    night = i;
    clearBodies();
    sim = createSim(i, 7 + Math.floor(Math.random() * 1000));
    // בונים קודם את מי שקרוב, והשאר בפריימים הבאים, כדי שהמסך לא ייתקע
    const seedOf = (p, k) => (LEAD.includes(p.look) ? LEAD.indexOf(p.look) + 1 : k + 20);
    queue.push(...[...sim.people, ...sim.hunters].map((p, k) => ({ p, seed: seedOf(p, k) })).sort((a, b) => dist(a.p, sim.me) - dist(b.p, sim.me)));
    while (queue.length && dist(queue[0].p, sim.me) < 12) spawn();
    Object.assign(cam, { yaw: Math.PI, pitch: 0.1 });
    sim.me.rot = Math.PI;
    sparkPos.copy(headOf(sim.me));
    for (let k = 0; k < TRAIL; k++) sparkPos.toArray(trailPos, k * 3);
    cine = null; bubble = null; ending = 0;
  }
  function spawn(i = 0) { const [{ p, seed }] = queue.splice(i, 1), h = bodyFor(p.look, seed); bodies.set(p, h); scene.add(h.mesh); }

  function setMode(m) {
    mode = m;
    document.body.dataset.mode = m;
    keys.clear();
    if (m !== 'play' && document.pointerLockElement) document.exitPointerLock();
    const won = sim?.status === 'won', done = won && night === CHAPTERS.length - 1;
    if (m === 'menu') {
      setText($('title'), 'שמועה');
      setText($('lead'), 'אתה לא הגיבור. אתה הסיפור שעובר מפה לאוזן. היכנס לראש של אנשים, זוז דרכם בעיר, והזהר: כל אחד מהם משנה אותך קצת.');
      const saved = clamp(store.get(), 0, CHAPTERS.length - 1);
      setText($('start'), saved ? `המשך ללילה ${saved + 1}` : 'התחל לספר');
      $('again').hidden = !saved;
      setText($('again'), 'מההתחלה');
      $('start').onclick = () => intro(saved); $('again').onclick = () => { store.set(0); intro(0); };
    }
    if (m === 'brief') {
      const c = CHAPTERS[night];
      setText($('title'), c.title); setText($('lead'), c.brief);
      setText($('start'), 'לך על זה'); $('again').hidden = true;
      $('quote').textContent = `״${c.said[0]}״`; $('task').textContent = c.goal;
      $('start').onclick = () => { sound.start(); setMode('play'); toast(night ? c.goal : 'גש למישהו ולחש לו. השליטה תעבור אליו'); };
    }
    if (m === 'pause') { setText($('title'), 'רגע של שקט'); setText($('lead'), CHAPTERS[night].goal); setText($('start'), 'המשך'); $('again').hidden = false; setText($('again'), 'לתפריט'); $('start').onclick = () => setMode('play'); $('again').onclick = showMenu; }
    if (m === 'end') {
      setText($('title'), done ? 'העיר התעוררה' : won ? 'הסיפור הגיע' : 'השמועה מתה');
      setText($('lead'), won ? sim.chapter.win : `${sim.cause}.`);
      $('quote').textContent = `״${sim.phrase()}״`;
      const s = Math.floor(sim.time);
      $('task').textContent = `${sim.known()} אנשים ידעו, ${Math.round(sim.truth)}% אמת, ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} דקות`;
      setText($('start'), !won ? 'נסה שוב' : done ? 'לתפריט' : 'ללילה הבא');
      if (won) store.set(done ? 0 : night + 1);
      $('start').onclick = () => (won ? (done ? showMenu() : intro(night + 1)) : intro(night));
      $('again').hidden = done; setText($('again'), won && !done ? 'שחק שוב' : 'לתפריט'); $('again').onclick = () => (won && !done ? intro(night) : showMenu());
    }
    $('quote').hidden = $('task').hidden = m !== 'brief' && m !== 'end';
    if (m !== 'play') $('start').focus({ preventScroll: true });
  }
  function intro(i) { sound.start(); load(i); setMode('brief'); }

  function toast(t) { $('toast').textContent = t; $('toast').classList.add('on'); toastLeft = 3.2; }
  function say(who, text, secs) { bubble = { who, left: secs }; $('bubble').textContent = text; $('bubble').classList.add('on'); }

  function handle(e) {
    if (e.type === 'refuse') { toast(e.text); sound.play('no'); }
    if (e.type === 'lean') sound.play('whisper');
    if (e.type === 'hop') {
      sound.play('hop'); pulse = 0; city.u.uPulse.value.set(e.to.x, e.to.z, 0, 1);
      say(e.to, e.line, 3.2);
      cine = { t: 0, len: e.to === sim.target ? 3 : e.fresh ? (sim.hops < 4 ? 1.9 : 1.25) : 0.35, from: e.from, to: e.to, side: Math.random() < 0.5 ? 1 : -1 };
      if (calm) cine.len = Math.min(cine.len, 0.8);
    }
    if (e.type === 'skill') { sound.play('skill'); pulse = 0; city.u.uPulse.value.set(e.who.x, e.who.z, 0, 1); toast(e.who.type === 'influencer' ? `${e.heard} אנשים שמעו את השידור` : `${e.who.skill}: ${e.who.about}`); }
    if (e.type === 'spotted') { toast('משתיק זיהה אותך. לחש למישהו כדי להיעלם'); sound.play('alarm'); }
    if (e.type === 'erase') { toast(`המשתיקים השכיחו את ${e.who.name}`); sound.play('no'); }
    if (e.type === 'end') { ending = sim.status === 'won' ? 2.6 : 1.6; sound.play(sim.status === 'won' ? 'win' : 'lose'); }
  }

  // קלט
  const keys = new Set(), stick = { id: null, x: 0, y: 0 }, drag = { id: null, x: 0, y: 0 };
  const act = { KeyE: () => { if (!sim.whisperTo() && !sim.candidate() && !sim.whisper) toast('אין אף אחד מספיק קרוב'); }, KeyQ: () => sim.skill() };
  act.Space = act.KeyE;
  const press = (c) => { if (mode !== 'play') return; if (cine) { cine.t = Math.max(cine.t, cine.len - 0.15); return; } act[c]?.(); };
  $('whisper').addEventListener('pointerdown', (e) => { e.preventDefault(); press('KeyE'); });
  $('skill').addEventListener('pointerdown', (e) => { e.preventDefault(); press('KeyQ'); });
  $('pause').onclick = () => setMode('pause');
  $('mute').onclick = () => { sound.muted = !sound.muted; $('mute').setAttribute('aria-pressed', sound.muted); $('mute').textContent = sound.muted ? 'הפעל קול' : 'השתק'; };
  addEventListener('keydown', (e) => {
    if (mode !== 'play' || e.ctrlKey || e.metaKey) return;
    if (e.code === 'Escape' || e.code === 'KeyP') return setMode('pause');
    if (/^(Arrow|Space)/.test(e.code)) e.preventDefault();
    if (!e.repeat && act[e.code]) press(e.code);
    keys.add(e.code);
  });
  addEventListener('keyup', (e) => keys.delete(e.code));
  addEventListener('blur', () => keys.clear());
  document.addEventListener('visibilitychange', () => { if (document.hidden && mode === 'play') setMode('pause'); });
  const look = (dx, dy, k) => { cam.yaw -= dx * k; cam.pitch = clamp(cam.pitch + dy * k * 0.6, -0.12, 0.75); };
  const cv = $('view');
  cv.addEventListener('pointerdown', (e) => {
    if (mode !== 'play') return;
    if (e.pointerType === 'mouse') try { cv.requestPointerLock()?.catch?.(() => {}); } catch { /* גרירה רגילה */ }
    Object.assign(drag, { id: e.pointerId, x: e.clientX, y: e.clientY });
    try { cv.setPointerCapture(e.pointerId); } catch { /* לא חובה */ }
  });
  cv.addEventListener('pointermove', (e) => {
    if (mode !== 'play') return;
    if (document.pointerLockElement === cv) return look(e.movementX, e.movementY, 0.0025);
    if (e.pointerId !== drag.id) return;
    look(e.clientX - drag.x, e.clientY - drag.y, 0.006); drag.x = e.clientX; drag.y = e.clientY;
  });
  for (const t of ['pointerup', 'pointercancel']) cv.addEventListener(t, () => { drag.id = null; });
  const pad = $('stick'), move = (e) => {
    const b = pad.getBoundingClientRect(), R = b.width / 2; let x = (e.clientX - b.left - R) / R, y = (e.clientY - b.top - R) / R; const l = Math.hypot(x, y);
    if (l > 1) { x /= l; y /= l; }
    stick.x = x; stick.y = y; $('knob').style.transform = `translate(${x * R * 0.6}px,${y * R * 0.6}px)`;
  };
  pad.addEventListener('pointerdown', (e) => { stick.id = e.pointerId; pad.setPointerCapture(e.pointerId); move(e); });
  pad.addEventListener('pointermove', (e) => { if (e.pointerId === stick.id) move(e); });
  for (const t of ['pointerup', 'pointercancel']) pad.addEventListener(t, () => { stick.id = null; stick.x = stick.y = 0; $('knob').style.transform = ''; });
  function input() {
    const on = (...c) => (c.some((k) => keys.has(k)) ? 1 : 0), f = on('KeyW', 'ArrowUp') - on('KeyS', 'ArrowDown') - stick.y, r = on('KeyD', 'ArrowRight') - on('KeyA', 'ArrowLeft') + stick.x;
    const s = Math.sin(cam.yaw), c = Math.cos(cam.yaw);
    return { x: s * f - c * r, z: c * f + s * r, run: on('ShiftLeft', 'ShiftRight') || Math.hypot(stick.x, stick.y) > 0.94 };
  }

  const wantPos = new THREE.Vector3(), wantLook = new THREE.Vector3(), tmp = new THREE.Vector3();
  function moveCamera(dt) {
    let fov = 42, snap = false;
    if (mode === 'menu') {
      const wide = camera.aspect > 1.15, t = calm ? 0 : Math.sin(time * 0.12);
      // במסך רחב הדמויות עומדות משמאל לכותרת, ובצר מתחתיה
      wantPos.set(wide ? 1.75 + t * 0.3 : t * 0.4, 1.4, wide ? 19.6 : 21); wantLook.set(wide ? 1.75 : 0, wide ? 1.35 : 2.6, 9); fov = wide ? 33 : 40; snap = true;
    } else if (cine) {
      const h = headOf(cine.to, tmp), a = angle(cine.to, cine.from) + 0.42 * cine.side, k = cine.t / cine.len;
      wantPos.set(h.x + Math.sin(a) * (1.02 - k * 0.12), h.y + 0.03, h.z + Math.cos(a) * (1.02 - k * 0.12));
      wantLook.set(h.x, h.y - 0.035, h.z); fov = 34; snap = cine.t < 0.05 && cine.len > 0.5;
      if (inBlock(wantPos.x, wantPos.z, 0.1)) { cine.side *= -1; }
    } else {
      const m = sim.me, cp = Math.cos(cam.pitch), hgt = (m.look.h || 1) * 1.6, brief = mode === 'brief' ? 1 : 0;
      const y = cam.yaw + (brief ? Math.PI * 0.86 : 0), off = brief ? (camera.aspect > 1 ? 0.62 : 0) : 0.42, sx = -Math.cos(y) * off, sz = Math.sin(y) * off;
      wantLook.set(m.x + sx, hgt, m.z + sz);
      let d = brief ? 2.3 : cam.dist;
      for (let q = 0.4; q <= d; q += 0.15) if (inBlock(wantLook.x - Math.sin(y) * cp * q, wantLook.z - Math.cos(y) * cp * q, 0.25)) { d = Math.max(0.5, q - 0.15); break; }
      wantPos.set(wantLook.x - Math.sin(y) * cp * d, Math.max(0.35, hgt + 0.12 + Math.sin(cam.pitch) * d), wantLook.z - Math.cos(y) * cp * d);
      if (sim.whisper) fov = 36;
      if (sim.me.speedNow > 5) fov = 48;
      if (camera.aspect < 0.8) fov += 12;
    }
    const k = snap ? 1 : 1 - Math.exp(-dt * (cine ? 9 : 11));
    cam.pos.lerp(wantPos, k); cam.look.lerp(wantLook, k); cam.fov += (fov - cam.fov) * (snap ? 1 : 1 - Math.exp(-dt * 6));
    camera.position.copy(cam.pos); camera.lookAt(cam.look); camera.fov = cam.fov;
    if (shake > 0 && !calm) { camera.position.x += (Math.random() - 0.5) * 0.03 * shake; camera.position.y += (Math.random() - 0.5) * 0.03 * shake; }
    // אור מפתח מהצד של המצלמה
    camera.getWorldDirection(tmp);
    key.target.position.copy(cam.look); key.position.set(cam.look.x - tmp.x * 4 - tmp.z * 3.5, cam.look.y + 3, cam.look.z - tmp.z * 4 + tmp.x * 3.5);
    const lit = [...city.lamps].sort((a, b) => Math.hypot(a.x - cam.look.x, a.z - cam.look.z) - Math.hypot(b.x - cam.look.x, b.z - cam.look.z));
    near.forEach((l, i) => { const q = lit[i]; l.position.set(q.x, q.y, q.z); l.color.copy(q.c); l.intensity = q.p * 4.2; });
  }

  function animate(dt) {
    const list = sim ? [...sim.people, ...sim.hunters] : lineup, m = new THREE.Matrix4();
    let n = 0;
    for (const p of list) {
      const h = bodies.get(p);
      if (!h) continue;
      h.mesh.position.set(p.x, 0, p.z); h.mesh.rotation.y = p.rot;
      m.makeTranslation(p.x, 0.012 + n * 0.0002, p.z); blobs.setMatrixAt(n++, m);
      const d = Math.hypot(p.x - camera.position.x, p.z - camera.position.z);
      h.mesh.visible = !sim || cine || p === sim.me || d > 1.5; // לא להסתיר את המצלמה
      h.mesh.layers.set(d < 20 ? 0 : 1); // רחוקים לא מצוירים בהשתקפות
      if (d > 45 && Math.random() > 0.25) continue; // רחוקים מתעדכנים לעתים רחוקות
      const st = { speed: p.speedNow, knows: p.knows };
      if (sim) {
        const w = sim.whisper, face = (q) => Math.atan2(Math.sin(angle(p, q) - p.rot), Math.cos(angle(p, q) - p.rot));
        st.whisper = !!w && p === sim.me && w.t > -0.2;
        st.listen = !!w && p === w.to || (cine && p === cine.to && cine.t < cine.len * 0.35);
        st.talk = p.talk > 0 && !st.listen;
        if (p !== sim.me && dist(p, sim.me) < 6) st.yaw = face(sim.me);
        if (cine && p === cine.to) { p.rot = turn(p.rot, angle(p, cine.from), 0.15); st.yaw = cine.side * 0.22; }
      } else { st.talk = Math.sin(time * 0.5 + p.x * 2) > 0.75; st.yaw = Math.sin(time * 0.3 + p.x) * 0.3 - p.rot; st.knows = Math.sin(time * 0.6 - p.x * 1.2) > 0.55; }
      h.update(dt, time, st);
    }
    blobs.count = n; blobs.instanceMatrix.needsUpdate = true;

    // ניצוץ
    let goal = null;
    if (sim) goal = headOf(sim.me, tmp).add(v3.set(Math.sin(time * 3) * 0.2, 0.27 + Math.sin(time * 5) * 0.03, Math.cos(time * 3) * 0.2));
    else goal = tmp.set(Math.sin(time * 0.6) * 3.1, 1.95 + Math.sin(time * 1.7) * 0.16, 9.6 + Math.cos(time * 1.2) * 0.4);
    sparkPos.lerp(goal, 1 - Math.exp(-dt * 9));
    spark.position.copy(sparkPos);
    const hot = sim ? sim.heat / 100 : 0.8;
    spark.scale.setScalar(0.55 + hot * 0.8 + Math.sin(time * 9) * 0.08);
    trailPos.copyWithin(3, 0, (TRAIL - 1) * 3); sparkPos.toArray(trailPos, 0);
    trail.geometry.attributes.position.needsUpdate = true;
    mine.position.copy(sparkPos); mine.intensity = cine ? 0.25 : 0.35 + hot * 0.9;

    // רשת היודעים
    const links = sim ? sim.links.slice(-MAX) : [];
    links.forEach(([a, b], i) => {
      const hgt = 2.2 + dist(a, b) * 0.16, P = (t) => [a.x + (b.x - a.x) * t, 1.75 + Math.sin(t * Math.PI) * hgt, a.z + (b.z - a.z) * t];
      for (let k = 0; k < SEG; k++) arcPos.set([...P(k / SEG), ...P((k + 1) / SEG)], (i * SEG + k) * 6);
    });
    arcs.geometry.setDrawRange(0, links.length * SEG * 2); arcs.geometry.attributes.position.needsUpdate = true;
    beacon.visible = !!sim?.target && !cine;
    if (sim?.target) beacon.position.set(sim.target.x, 15.2, sim.target.z);
  }

  const project = (v, el, dy = 0) => {
    v.project(camera);
    const ok = v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1, w = innerWidth, h = innerHeight;
    if (ok) el.style.transform = `translate(-50%,-100%) translate(${clamp((v.x * 0.5 + 0.5) * w, 90, w - 90)}px,${clamp((-v.y * 0.5 + 0.5) * h + dy, 150, h - 40)}px)`;
    return ok;
  };
  function hud(dt) {
    const m = sim.me, c = sim.chapter;
    setText($('phrase'), `״${m.prefix}${sim.phrase()}״`);
    for (const k of ['heat', 'truth']) { $(k).style.setProperty('--v', sim[k] / 100); $(k).setAttribute('aria-valuenow', Math.round(sim[k])); }
    $('heat').classList.toggle('low', sim.heat < 25);
    $('truth').classList.toggle('low', sim.truth < c.truth);
    $('need').style.setProperty('--n', c.truth / 100); $('need').hidden = !c.truth;
    setText($('goal'), c.goal);
    const left = Math.max(0, c.time - sim.time);
    setText($('count'), `${sim.known()}${c.knowers ? `/${c.knowers}` : ''} יודעים${c.time ? ` · ${Math.floor(left / 60)}:${String(Math.floor(left % 60)).padStart(2, '0')}` : ''}${sim.target ? ` · ${Math.round(dist(m, sim.target))} מ׳ עד ${sim.target.name}` : ''}`);
    $('arrow').style.display = sim.target ? '' : 'none';
    if (sim.target) $('arrow').style.transform = `rotate(${cam.yaw - angle(m, sim.target)}rad)`;
    setText($('name'), m.name); setText($('job'), `${m.job}, ${m.trait}`);
    $('skill').hidden = !m.skill; $('skill').disabled = m.cool > 0;
    setText($('skillName'), m.cool > 0 ? `${m.skill} (${Math.ceil(m.cool)})` : m.skill); setText($('skillAbout'), m.about);
    const to = !cine && !sim.whisper && sim.status === 'playing' ? sim.candidate() : null;
    $('whisper').hidden = !to;
    let tagged = false;
    if (to && bodies.has(to)) {
      setText($('whisperText'), `לחש ל${to.name}`);
      const T = TYPES[to.type], sign = (v) => (v > 0 ? `+${v}` : `−${-v}`);
      setText($('tagName'), `${to.name}, ${to.job}`);
      setText($('tagInfo'), to === sim.target ? 'היעד שלך' : to.knows ? (to.look.fem ? 'כבר יודעת' : 'כבר יודע') : [T.trait, T.truth ? `אמת ${sign(T.truth)}` : '', T.need ? `צריך חום ${T.need}` : ''].filter(Boolean).join(' · '));
      tagged = project(headOf(to, tmp).add(v3.set(0, 0.28, 0)), $('tag'));
    }
    $('tag').classList.toggle('on', tagged);
    if (bubble) {
      bubble.left -= dt;
      let ok = bubble.left > 0 && bodies.has(bubble.who);
      if (ok && cine) $('bubble').style.transform = `translate(-50%,-100%) translate(${innerWidth / 2}px,${innerHeight * 0.88}px)`;
      else if (ok) ok = project(headOf(bubble.who, tmp).add(v3.set(0, 0.3, 0)), $('bubble'));
      $('bubble').classList.toggle('on', !!ok);
      if (bubble.left <= 0) bubble = null;
    }
    $('hud').classList.toggle('cine', !!cine);
    toastLeft -= dt;
    if (toastLeft <= 0) $('toast').classList.remove('on');
  }

  function frame(now) {
    const dt = Math.min(0.1, (now - last) / 1000 || 0);
    last = now; time += dt;
    if (queue.length) spawn();
    if (sim && mode === 'play') {
      if (cine) { cine.t += dt; if (cine.t >= cine.len) { cam.yaw = cine.len > 0.5 ? angle(cine.from, cine.to) : cam.yaw; cine = null; } }
      else if (sim.status === 'playing') for (let q = dt; q > 0; q -= 0.034) sim.step(Math.min(q, 0.034), input());
      else if ((ending -= dt) <= 0) { setMode('end'); }
      for (const e of sim.events.splice(0)) handle(e);
      hud(dt);
    }
    if (mode !== 'play') { $('bubble').classList.remove('on'); $('tag').classList.remove('on'); }
    shake = sim?.danger || 0;
    animate(dt);
    moveCamera(dt);
    if (pulse >= 0) { pulse += dt * 11; city.u.uPulse.value.z = pulse; city.u.uPulse.value.w = Math.max(0, 1 - pulse / 14); if (pulse > 14) { pulse = -1; city.u.uPulse.value.z = -1; } }
    city.u.uTime.value = time;
    city.sky.position.copy(camera.position);
    const live = sim && mode === 'play';
    view.render(scene, camera, city, { time, danger: live ? sim.danger || 0 : 0, cold: live && sim.heat < 25 ? 1 - sim.heat / 25 : sim?.status === 'lost' ? 1 : 0, bars: cine ? Math.min(1, cine.t * 6, (cine.len - cine.t) * 6) : 0 }, dt);
    sound.update(live ? sim.heat / 100 : 0.2, live ? sim.danger || 0 : 0, live);
    requestAnimationFrame(frame);
  }
  showMenu();
  cam.pos.set(2, 1.45, 15);
  requestAnimationFrame(frame);
  window.rumor = { get sim() { return sim; }, get mode() { return mode; }, get cine() { return cine; }, get queue() { return queue.length; }, cam, view, load, setMode };
}
module.exports = { boot };
