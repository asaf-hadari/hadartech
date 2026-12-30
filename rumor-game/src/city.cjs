'use strict';
// הרחוב: בניינים בסגנון באוהאוס, חנויות מוארות, פנסים, דקלים, כביש רטוב ושמיים
const THREE = require('three');
const { BLOCKS, rng } = require('./sim.cjs');

const NIGHT = new THREE.Color(0x0b2a33);
const FOG = 0.0125;
const SHOPS = [
  ['מאפיית רוזה', '#ffb84d', '#5a2c12'], ['קולנוע אסתר', '#ff5a4a', '#3a0f12'], ['פלאפל הכיכר', '#9be564', '#26401c'],
  ['תקליטים', '#4fd8d0', '#123a3d'], ['בר לילה', '#ff7ab0', '#3d1026'], ['ספרים ישנים', '#ffd98a', '#40301a'],
  ['מספרה', '#7cc7ff', '#17304a'], ['פרחים', '#ff9d7a', '#3f2417'], ['קפה נועה', '#fff0cf', '#42281a'],
];

function canvas(w, h, draw) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

// איחוד גאומטריות לקריאת ציור אחת
class Batch {
  constructor() { this.p = []; this.n = []; this.u = []; this.c = []; }
  add(geo, m, color = 0xffffff) {
    if (m) geo.applyMatrix4(m);
    const g = geo.index ? geo.toNonIndexed() : geo, k = new THREE.Color(color), a = g.attributes;
    for (let i = 0; i < a.position.count; i++) {
      this.p.push(a.position.getX(i), a.position.getY(i), a.position.getZ(i));
      this.n.push(a.normal.getX(i), a.normal.getY(i), a.normal.getZ(i));
      this.u.push(a.uv ? a.uv.getX(i) : 0, a.uv ? a.uv.getY(i) : 0);
      this.c.push(k.r, k.g, k.b);
    }
    return this;
  }
  mesh(mat) {
    const g = new THREE.BufferGeometry();
    for (const [k, v, s] of [['position', this.p, 3], ['normal', this.n, 3], ['uv', this.u, 2], ['color', this.c, 3]]) g.setAttribute(k, new THREE.Float32BufferAttribute(v, s));
    return new THREE.Mesh(g, mat);
  }
}
const at = (x, y, z, ry = 0, sx = 1, sy = 1, sz = 1, rx = 0) => new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), new THREE.Quaternion().setFromEuler(new THREE.Euler(rx, ry, 0, 'YXZ')), new THREE.Vector3(sx, sy, sz));

// מנסרה עם פינות מעוגלות. u לפי היקף, v לפי גובה
function prism(w, d, r, h, uv = 6, vv = 3.2) {
  const pts = [];
  for (const [cx, cz, a0] of [[w / 2 - r, d / 2 - r, 0], [w / 2 - r, -d / 2 + r, 1], [-w / 2 + r, -d / 2 + r, 2], [-w / 2 + r, d / 2 - r, 3]])
    for (let i = 0; i <= 6; i++) { const a = (a0 + i / 6) * Math.PI / 2; pts.push([cx + Math.sin(a) * r, cz + Math.cos(a) * r, Math.sin(a), Math.cos(a)]); }
  const P = [], N = [], U = [];
  let len = 0;
  pts.forEach((a, i) => {
    const b = pts[(i + 1) % pts.length], l = Math.hypot(a[0] - b[0], a[1] - b[1]);
    for (const [q, y, u] of [[a, 0, len], [b, 0, len + l], [b, h, len + l], [a, 0, len], [b, h, len + l], [a, h, len]]) { P.push(q[0], y, q[1]); N.push(q[2], 0, q[3]); U.push(u / uv, y / vv); }
    for (const [q, y] of [[a, h], [b, h], [[0, 0], h]]) { P.push(q[0], y, q[1]); N.push(0, 1, 0); U.push(0.01, 0.01); }
    for (const [q, y] of [[b, 0], [a, 0], [[0, 0], 0]]) { P.push(q[0], y, q[1]); N.push(0, -1, 0); U.push(0.01, 0.01); }
    len += l;
  });
  // הכיוון של היקף השעון הפוך לציר y, ולכן הופכים משולשים
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(N, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(U, 2));
  return g;
}

function shopAtlas(emissive) {
  return canvas(2048, 1536, (c, W, H) => {
    const rand = rng(5);
    SHOPS.forEach(([name, neon, wall], i) => {
      const w = W / 3, h = H / 3, x = (i % 3) * w, y = Math.floor(i / 3) * h;
      c.save(); c.translate(x, y); c.beginPath(); c.rect(0, 0, w, h); c.clip();
      c.fillStyle = emissive ? '#000' : wall; c.fillRect(0, 0, w, h);
      // חלון ראווה
      const g = c.createLinearGradient(0, 170, 0, 490);
      g.addColorStop(0, '#ffcf8a'); g.addColorStop(1, '#b5622c');
      c.fillStyle = g; c.fillRect(30, 170, w - 60, 320);
      for (let r = 0; r < 3; r++) {
        c.fillStyle = '#4a2814'; c.fillRect(40, 250 + r * 78, w - 260, 8);
        for (let q = 0; q < 17; q++) {
          const bh = 18 + rand() * 38;
          c.fillStyle = ['#7a2f22', '#e8dcc0', '#2c5a58', '#c98a3a', '#3d2416', '#8a4a5a'][Math.floor(rand() * 6)];
          c.beginPath(); c.roundRect(46 + q * 24, 250 + r * 78 - bh, 12 + rand() * 9, bh, 4); c.fill();
        }
      }
      c.fillStyle = '#3d2212'; c.fillRect(30, 448, w - 60, 42);
      c.fillStyle = '#1c1512'; // דלת ומשקופים
      for (const q of [30, 235, w - 215, w - 40]) c.fillRect(q, 165, 10, 330);
      c.fillRect(30, 162, w - 60, 10);
      c.fillStyle = '#ffe2ae55'; c.fillRect(w - 200, 180, 155, 300);
      // שלט
      c.fillStyle = emissive ? '#060505' : '#14100e'; c.fillRect(20, 28, w - 40, 108);
      c.font = '700 84px Karantina, Rubik, Arial, sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.direction = 'rtl';
      c.shadowColor = neon; c.shadowBlur = 26; c.fillStyle = neon; c.fillText(name, w / 2, 86); c.shadowBlur = 8; c.fillText(name, w / 2, 86);
      c.shadowBlur = 0; c.restore();
    });
  });
}

function facade(variant, emissive) {
  return canvas(512, 256, (c, W, H) => { // יחידה: 6 מ׳ על קומה אחת, כפול 4 קומות
    c.fillStyle = emissive ? '#000' : ['#d9cfbb', '#c9b59a', '#a9b5ad'][variant]; c.fillRect(0, 0, W, H);
    const rand = rng(variant * 31 + 3);
    for (let f = 0; f < 2; f++) for (let i = 0; i < 4; i++) {
      const x = i * 128 + 20, y = f * 128 + 34, w = i % 2 ? 88 : 60, lit = rand() < 0.42;
      const color = ['#ffc46b', '#ffb052', '#ffe3b0', '#8fd3d6'][Math.floor(rand() * 4)];
      if (!emissive) { c.fillStyle = '#7d7566'; c.fillRect(x - 5, y - 5, w + 10, 72); c.fillStyle = '#e8dfcd'; c.fillRect(x - 8, y + 66, w + 16, 6); }
      if (!emissive || lit) { c.fillStyle = lit ? color : '#15262c'; c.fillRect(x, y, w, 62); }
      if (lit) { c.fillStyle = '#5a2c1488'; c.fillRect(x, y, w * 0.2, 62); c.fillRect(x + w * 0.82, y, w * 0.18, 62); if (rand() < 0.4) { c.fillStyle = '#20120c'; c.beginPath(); c.arc(x + w * 0.5, y + 34, 8, 0, 7); c.fill(); c.fillRect(x + w * 0.5 - 12, y + 42, 24, 20); } }
      c.fillStyle = emissive ? '#000' : '#5f584c'; c.fillRect(x + w / 2 - 2, y, 4, 62);
      if (!emissive && i % 2 === 0) { c.fillStyle = '#efe8da'; c.fillRect(x + 66, y + 38, 30, 20); }
    }
  });
}

const NOISE = `float hash(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}`;

function createCity(scene) {
  const rand = rng(11), lamps = [], upd = [];
  scene.background = NIGHT.clone().multiplyScalar(0.5);
  scene.fog = new THREE.FogExp2(NIGHT.getHex(), FOG);

  // שמיים: ירח, כוכבים וענן אור עירוני
  const sky = new THREE.Mesh(new THREE.SphereGeometry(170, 32, 16), new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false, fog: false,
    vertexShader: 'varying vec3 d;void main(){d=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
    fragmentShader: `varying vec3 d;${NOISE}void main(){vec3 n=normalize(d);float y=max(n.y,0.);
      vec3 c=mix(vec3(.02,.075,.095),vec3(.003,.012,.03),smoothstep(0.,.55,y)); c+=vec3(.32,.13,.045)*exp(-y*9.);
      vec2 p=n.xz/(y+.25); float cl=noise(p*2.)*.6+noise(p*5.)*.3; c+=vec3(.05,.045,.045)*smoothstep(.45,.85,cl)*smoothstep(0.,.2,y);
      vec3 m=normalize(vec3(-.45,.5,-.75)); float q=dot(n,m); c+=vec3(1.5,1.4,1.15)*smoothstep(.9988,.9991,q)*(.8+.3*noise(n.xy*90.))+vec3(.12,.13,.12)*pow(max(q,0.),90.);
      c+=step(.996,hash(floor(p*60.)))*.35*smoothstep(.1,.5,y)*(1.-smoothstep(.4,.7,cl)); gl_FragColor=vec4(c,1.);}` }));
  sky.renderOrder = -1;
  scene.add(sky);

  const facades = [0, 1, 2].map((v) => ({ v, batch: new Batch() })), solid = new Batch(), glow = new Batch(), shops = new Batch();
  const quad = (x, y, z, ry, w, h, i) => {
    const g = new THREE.PlaneGeometry(w, h), u = g.attributes.uv, X = i % 3, Y = 2 - Math.floor(i / 3);
    for (let k = 0; k < 4; k++) u.setXY(k, (X + u.getX(k)) / 3, (Y + u.getY(k)) / 3);
    shops.add(g, at(x, y, z, ry));
  };
  let shop = 0;
  const flip = (g) => g;
  for (const b of BLOCKS) for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
    const x = b.x + sx * 5, z = b.z + sz * 5, h = 3.6 + 3.2 * (3 + Math.floor(rand() * 4)), v = Math.floor(rand() * 3), W = 9.7;
    solid.add(flip(prism(W, W, 1.4, 3.6)), at(x, 0, z), 0x4a4038);
    facades[v].batch.add(flip(prism(W, W, 1.4, h - 3.6, 12, 6.4)), at(x, 3.6, z));
    solid.add(prism(W + 0.5, W + 0.5, 1.6, 0.35), at(x, h, z), 0xb9ae99);
    // מרפסות סרט אופייניות, רק לכיוון הרחוב
    for (let f = 1; f * 3.2 + 3.6 < h; f++) if (rand() < 0.75) {
      const alongX = rand() < 0.5, y = 3.6 + f * 3.2 - 0.25, len = 5 + rand() * 3.4;
      const px = alongX ? x : x + sx * 5.2, pz = alongX ? z + sz * 5.2 : z;
      solid.add(prism(alongX ? len : 1.6, alongX ? 1.6 : len, 0.75, 1.15), at(px, y, pz), v === 2 ? 0xc4cbc2 : 0xded3bd);
      if (rand() < 0.5) for (let q = 0; q < 4; q++) solid.add(new THREE.IcosahedronGeometry(0.28 + rand() * 0.2, 0), at(px + (alongX ? (rand() - 0.5) * len * 0.8 : sx * 0.4), y + 1.25, pz + (alongX ? sz * 0.4 : (rand() - 0.5) * len * 0.8)), 0x2f5a35);
    }
    for (let q = 0; q < 3; q++) solid.add(new THREE.CylinderGeometry(0.45, 0.45, 1.2, 10), at(x + (rand() - 0.5) * 6, h + 0.95, z + (rand() - 0.5) * 6), 0xd8d8d2); // דודי שמש
    // חנויות
    for (const [dx, dz, ry] of [[sx, 0, sx * Math.PI / 2], [0, sz, sz > 0 ? 0 : Math.PI]]) {
      const i = shop++ % 9, qx = x + dx * 4.9, qz = z + dz * 4.9;
      quad(qx, 1.8, qz, ry, 6.6, 3.4, i);
      const aw = new THREE.Color(SHOPS[i][1]).multiplyScalar(0.45);
      solid.add(new THREE.BoxGeometry(6.4, 0.06, 1.3), at(qx + dx * 0.62, 2.62, qz + dz * 0.62, ry, 1, 1, 1, 0.28), aw);
      lamps.push({ x: qx + dx * 1.6, z: qz + dz * 1.6, y: 2.1, c: new THREE.Color(SHOPS[i][1]).lerp(new THREE.Color(0xffb060), 0.35), p: 0.75 });
    }
    // שלט ניאון אנכי
    if (rand() < 0.6) {
      const c = new THREE.Color(SHOPS[(shop * 5) % 9][1]), nx = x + sx * 5.6, nz = z + (rand() - 0.5) * 4;
      solid.add(new THREE.BoxGeometry(1.1, 3.4, 0.22), at(nx, 6.6, nz), 0x15110f);
      for (const k of [1, -1]) for (let q = 0; q < 4; q++) glow.add(new THREE.BoxGeometry(q % 2 ? 0.6 : 0.34, 0.09, 0.05), at(nx, 5.5 + q * 0.72, nz + k * 0.14), c);
      for (const k of [1, -1]) glow.add(new THREE.BoxGeometry(0.05, 3.3, 0.24), at(nx + k * 0.52, 6.6, nz), c);
    }
  }

  // פנסי רחוב
  const post = (x, z, dx, dz) => {
    solid.add(new THREE.CylinderGeometry(0.05, 0.09, 5.2, 8), at(x, 2.6, z), 0x1c2224);
    solid.add(new THREE.BoxGeometry(Math.abs(dx) * 1.5 + 0.08, 0.07, Math.abs(dz) * 1.5 + 0.08), at(x + dx * 0.7, 5.2, z + dz * 0.7), 0x1c2224);
    glow.add(new THREE.BoxGeometry(0.3 + Math.abs(dx) * 0.4, 0.07, 0.3 + Math.abs(dz) * 0.4), at(x + dx * 1.3, 5.14, z + dz * 1.3), 0xffc27a);
    lamps.push({ x: x + dx * 1.3, z: z + dz * 1.3, y: 4.9, c: new THREE.Color(0xffa656), p: 1.5 });
  };
  for (const s of [-1, 1]) for (const k of [-34, -20, 0, 20, 34]) { post(s * 13, k + 1.5, s, 0); post(k - 1.5, s * 19.2, 0, -s); }
  // דקלים
  const palm = (x, z, h) => {
    for (let i = 0; i < 7; i++) solid.add(new THREE.CylinderGeometry(0.13, 0.17, h / 7 + 0.05, 7), at(x + Math.sin(i * 0.3) * 0.16, (i + 0.5) * h / 7, z), 0x5a4632);
    for (let i = 0; i < 11; i++) for (let q = 0; q < 5; q++) {
      const a = i * 0.571, r = 0.35 + q * 0.5, y = h + 0.5 + Math.sin(q * 0.75) * 0.5 - q * q * 0.11;
      solid.add(new THREE.BoxGeometry(0.42 - q * 0.05, 0.025, 0.6), at(x + 0.13 + Math.sin(a) * r, y, z + Math.cos(a) * r, a, 1, 1, 1, -0.55 + q * 0.33), q > 2 ? 0x3f6b3a : 0x2c5130);
    }
  };
  for (const [x, z] of [[-8.5, -8.5], [8.5, 8.5], [-8.5, 8.5], [12.8, -26], [-12.8, 27], [19.4, 12.8], [-19.4, -12.8], [-34, 12.9], [30, -12.9]]) palm(x, z, 6 + rand() * 2.5);
  // עץ הכיכר: פיקוס ענק עם נורות
  solid.add(new THREE.CylinderGeometry(2.3, 2.4, 0.5, 28), at(0, 0.25, 0), 0xa99b82);
  for (let i = 0; i < 6; i++) solid.add(new THREE.CylinderGeometry(0.13, 0.42, 4.4, 8), at(Math.sin(i * 1.05) * 0.35, 2.4, Math.cos(i * 1.05) * 0.35, i * 1.05, 1, 1, 1, 0.16), 0x54402e);
  for (let i = 0; i < 46; i++) {
    const a = i * 2.4, r = Math.sqrt(i / 46) * 3.4;
    solid.add(new THREE.IcosahedronGeometry(1 + rand() * 0.7, 1), at(Math.sin(a) * r, 5.6 + (1 - r / 3.4) * 1.6 + rand() * 0.7, Math.cos(a) * r, a), [0x24482c, 0x2f5a34, 0x1d3d28][i % 3]);
  }
  const bulbs = (a, b, n, sag) => { for (let i = 0; i <= n; i++) { const t = i / n; glow.add(new THREE.SphereGeometry(0.055, 6, 5), at(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t - Math.sin(t * Math.PI) * sag, a[2] + (b[2] - a[2]) * t), 0xffcf87); } };
  for (const [x, z] of [[-13, -13], [13, 13], [-13, 13], [13, -13], [13, 1.5], [-13, 1.5]]) bulbs([0, 5.4, 0], [x, 5, z], 22, 1.1);
  lamps.push({ x: 0, z: 4, y: 3.8, c: new THREE.Color(0xffb866), p: 1.1 }, { x: -4, z: -2, y: 3.8, c: new THREE.Color(0xffb866), p: 1.1 });
  // קיוסק, ספסלים, שולחנות, אופניים ומכוניות
  solid.add(new THREE.CylinderGeometry(1.75, 1.75, 1.1, 12), at(6.5, 0.55, -6.5), 0x1f6a66).add(new THREE.CylinderGeometry(2.4, 2.1, 0.22, 12), at(6.5, 2.85, -6.5), 0xe6dcc6).add(new THREE.ConeGeometry(2.1, 0.8, 12), at(6.5, 3.35, -6.5), 0x1f6a66);
  glow.add(new THREE.CylinderGeometry(1.5, 1.5, 1.45, 12), at(6.5, 1.95, -6.5), 0xd98a3c);
  for (let i = 0; i < 12; i++) solid.add(new THREE.BoxGeometry(0.09, 1.7, 0.09), at(6.5 + Math.sin(i * 0.5236) * 1.65, 1.95, -6.5 + Math.cos(i * 0.5236) * 1.65), 0xe6dcc6);
  lamps.push({ x: 4.4, z: -4.4, y: 2, c: new THREE.Color(0xffb060), p: 1 });
  for (const [x, z, r] of [[-5, 6.4, 0.7], [-6.4, -3, 1.9], [8.6, 2.6, 1.4]]) {
    for (let i = 0; i < 4; i++) solid.add(new THREE.BoxGeometry(1.9, 0.05, 0.11), at(x + Math.sin(r) * (i * 0.14 - 0.2), 0.46, z + Math.cos(r) * (i * 0.14 - 0.2), r), 0x7a4f2f);
    solid.add(new THREE.BoxGeometry(1.8, 0.42, 0.08), at(x - Math.sin(r) * 0.1, 0.22, z - Math.cos(r) * 0.1, r), 0x23282a);
  }
  const car = (x, z, ry, c) => {
    const m = at(x, 0, z, ry), put = (g, X, Y, Z, k, b = solid, o = []) => b.add(g, m.clone().multiply(at(X, Y, Z, ...o)), k);
    put(prism(1.75, 4.1, 0.5, 0.62), 0, 0.32, 0, c); put(prism(1.5, 2.2, 0.5, 0.52), 0, 0.92, -0.2, 0x0d1518); put(prism(1.42, 1.8, 0.5, 0.07), 0, 1.43, -0.2, c);
    for (const X of [-0.8, 0.8]) for (const Z of [-1.3, 1.3]) solid.add(new THREE.CylinderGeometry(0.32, 0.32, 0.22, 14).rotateZ(Math.PI / 2), m.clone().multiply(at(X, 0.32, Z)), 0x0a0b0c);
    for (const X of [-0.6, 0.6]) { put(new THREE.BoxGeometry(0.3, 0.13, 0.05), X, 0.7, 2.03, 0xffe9c0, glow); put(new THREE.BoxGeometry(0.3, 0.1, 0.05), X, 0.74, -2.03, 0xc4261c, glow); }
    return put;
  };
  const taxi = car(20.6, 3, 0, 0xe8e2d2);
  taxi(new THREE.BoxGeometry(0.5, 0.18, 0.2), 0, 1.6, -0.2, 0xffc13a, glow);
  car(20.6, -27, 0, 0x8a2f2a); car(-20.6, 6, Math.PI, 0x2f6d78); car(-20.6, -31, Math.PI, 0xc9a24a); car(5, 20.7, Math.PI / 2, 0x39424a); car(-29, -20.7, -Math.PI / 2, 0xb9c4c2); car(32, 20.7, Math.PI / 2, 0x7a8f56);

  // קו רקיע רחוק
  const far = new Batch();
  for (let i = 0; i < 70; i++) { const a = i * 0.0898 + rand() * 0.05, r = 74 + rand() * 50, h = 14 + rand() ** 3 * 55; far.add(prism(9 + rand() * 7, 9 + rand() * 7, 0.6, h, 12, 6.4), at(Math.sin(a) * r, 0, Math.cos(a) * r)); }

  for (const { v, batch } of facades) {
    const map = facade(v, false), em = facade(v, true);
    for (const t of [map, em]) t.wrapS = t.wrapT = THREE.RepeatWrapping;
    const mat = new THREE.MeshStandardMaterial({ map, emissiveMap: em, emissive: 0xffffff, emissiveIntensity: 1.25, roughness: 0.9 });
    scene.add(batch.mesh(mat));
    if (v === 1) scene.add(far.mesh(mat));
  }
  const drawShops = () => new THREE.MeshStandardMaterial({ map: shopAtlas(false), emissiveMap: shopAtlas(true), emissive: 0xffffff, emissiveIntensity: 1.7, roughness: 0.35 });
  const shopMesh = shops.mesh(drawShops());
  scene.add(shopMesh, solid.mesh(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.75 })), glow.mesh(new THREE.MeshBasicMaterial({ vertexColors: true, color: new THREE.Color(3.2, 3.2, 3.2) })));
  // השלטים מצוירים מחדש כשהגופן נטען
  document.fonts?.load('700 84px Karantina', 'א').then(() => { shopMesh.material = drawShops(); }).catch(() => {});

  // כביש רטוב: בריכות אור והשתקפות מישורית
  const L = lamps.slice(0, 64), pool = new Float32Array(64 * 4), tint = new Float32Array(64 * 3);
  // הפנסים החזקים קודמים, ולכן הם תמיד נכנסים למערך
  [...lamps].sort((a, b) => b.p - a.p).slice(0, 64).forEach((l, i) => { pool.set([l.x, l.z, l.p, l.y], i * 4); tint.set([l.c.r, l.c.g, l.c.b], i * 3); });
  const u = { uRef: { value: null }, uRefM: { value: new THREE.Matrix4() }, uRefOn: { value: 1 }, uTime: { value: 0 }, uPool: { value: pool }, uTint: { value: tint }, uFog: { value: NIGHT }, uPulse: { value: new THREE.Vector4(0, 0, -1, 0) } };
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(300, 300).rotateX(-Math.PI / 2), new THREE.ShaderMaterial({ uniforms: u,
    vertexShader: 'uniform mat4 uRefM;varying vec3 p;varying vec4 r;void main(){p=position;r=uRefM*vec4(p,1.);gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);}',
    fragmentShader: `precision highp float;varying vec3 p;varying vec4 r;uniform sampler2D uRef;uniform float uRefOn,uTime;uniform vec4 uPool[${L.length}],uPulse;uniform vec3 uTint[${L.length}],uFog;${NOISE}
    float fbm(vec2 q){return noise(q)*.5+noise(q*2.1+7.)*.3+noise(q*4.3+3.)*.2;}
    void main(){ vec2 a=abs(p.xz); float d=distance(p,cameraPosition);
     float sq=max(a.x,a.y); bool inX=a.x>13.4&&a.x<18.6, inZ=a.y>13.4&&a.y<18.6; bool road=(inX||inZ)&&sq<60.;
     vec3 c; float wet;
     if(road){ c=vec3(.03,.033,.036)*(.7+.6*noise(p.xz*18.)); wet=.45;
       bool cross=inX&&inZ; vec2 q=inX?p.xz:p.zx; float o=abs(abs(q.x)-16.);
       if(!cross){ float along=q.y; float near=abs(abs(along)-16.);
         if(near>3.2&&near<5.4){ c=mix(c,vec3(.42),step(.5,fract(q.x*.95))*step(noise(p.xz*9.),.72)); }
         else if(near>5.4) c=mix(c,vec3(.4),step(o,.07)*step(.5,fract(along*.35))*.8); }
     } else { vec2 t=sq<12.?p.xz*1.1:p.xz*1.6; if(sq<12.) t=mat2(.707,.707,-.707,.707)*t; vec2 f=fract(t); vec2 id=floor(t);
       float edge=smoothstep(.0,.05,min(min(f.x,1.-f.x),min(f.y,1.-f.y)));
       c=mix(vec3(.13,.12,.105),vec3(.19,.165,.135),hash(id))*(sq<12.&&mod(id.x+id.y,2.)<1.?vec3(.62,.72,.72):vec3(1.))*mix(.45,1.,edge)*(.8+.4*noise(p.xz*14.)); wet=.16; }
     float curb=min(abs(a.x-13.4),min(abs(a.x-18.6),min(abs(a.y-13.4),abs(a.y-18.6)))); if(curb<.09&&(!(inX||inZ)||!road)) c=vec3(.3);
     float puddle=smoothstep(.52,.62,fbm(p.xz*.33+11.)); wet=mix(wet,1.,puddle);
     c*=mix(1.,.45,wet);
     vec3 l=vec3(.09,.17,.2);
     for(int i=0;i<${L.length};i++){ vec2 q=p.xz-uPool[i].xy; float k=dot(q,q); l+=uTint[i]*uPool[i].z*2.3/(1.+k*.2)/(1.+k*.012); }
     c*=l;
     vec3 V=normalize(cameraPosition-p); float fr=.05+.95*pow(1.-max(V.y,0.),4.);
     if(uRefOn>.5){ vec2 uv=r.xy/r.w; float rough=mix(.02,.003,puddle)*(.4+min(d,30.)*.02);
       vec2 w=(vec2(noise(p.xz*3.+uTime*.6),noise(p.xz*3.+40.-uTime*.5))-.5)*.012*puddle; vec3 s=vec3(0);
       for(int i=0;i<7;i++){ float t=(float(i)+hash(gl_FragCoord.xy+float(i)))/7.*2.-1.; s+=texture2D(uRef,uv+w+vec2(t*rough*.35,t*rough*2.2)).rgb; }
       c+=min(s/7.,vec3(4.))*fr*mix(.25,1.,wet)*wet; }
     if(uPulse.z>=0.){ float q=abs(distance(p.xz,uPulse.xy)-uPulse.z); c+=vec3(1.,.55,.15)*exp(-q*q*3.)*uPulse.w; }
     float f=1.-exp(-pow(d*${FOG},2.)); gl_FragColor=vec4(mix(c,uFog,f),1.); }` }));
  scene.add(ground);

  // גשם דק
  const N = 1400, rp = new Float32Array(N * 6), side = new Float32Array(N * 2);
  for (let i = 0; i < N; i++) { const a = [rand(), rand(), rand()]; rp.set([...a, ...a], i * 6); side[i * 2 + 1] = 1; }
  const rg = new THREE.BufferGeometry();
  rg.setAttribute('position', new THREE.BufferAttribute(rp, 3)); rg.setAttribute('aS', new THREE.BufferAttribute(side, 1));
  const rain = new THREE.LineSegments(rg, new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { uTime: u.uTime },
    vertexShader: `attribute float aS;uniform float uTime;varying float v;void main(){vec3 B=vec3(26.,12.,26.);vec3 p=position*B+vec3(uTime*1.2,-uTime*11.,0.);
      p=mod(p-cameraPosition,B)-B*.5+cameraPosition;p+=aS*vec3(-.035,.32,0.);v=smoothstep(13.,5.,distance(p,cameraPosition));gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);}`,
    fragmentShader: 'varying float v;void main(){gl_FragColor=vec4(vec3(.45,.55,.58)*.32*v,1.);}' }));
  rain.frustumCulled = false;
  scene.add(rain);
  return { lamps, ground, rain, u, sky, upd };
}
module.exports = { createCity, NIGHT };
