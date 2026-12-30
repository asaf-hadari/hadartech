'use strict';
// מנוע תצוגה קטן ב-WebGL2: שטח, מופעים, שמיים עם זוהר צפוני ושלג
const { buildModels, hex } = require('./models.cjs');
const { clamp, smooth } = require('./world.cjs');

const NOISE = `
float hash(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
 return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}`;

const VS = `#version 300 es
layout(location=0) in vec3 aPos; layout(location=1) in vec3 aNor; layout(location=2) in vec4 aCol; layout(location=3) in float aLimb;
layout(location=4) in vec4 iPos; layout(location=5) in vec2 iMod;
uniform mat4 uVP; out vec3 vP,vN; out vec4 vC;
void main(){
 vec3 p=aPos; p.z+=sign(aLimb)*max(0.,abs(aLimb)-p.y)*iMod.y; p*=iMod.x;
 float s=sin(iPos.w),c=cos(iPos.w); mat3 R=mat3(c,0,-s, 0,1,0, s,0,c);
 vP=R*p+iPos.xyz; vN=R*aNor; vC=aCol; gl_Position=uVP*vec4(vP,1);
}`;

const FS = `#version 300 es
precision highp float; in vec3 vP,vN; in vec4 vC; out vec4 o;
uniform vec3 uEye,uSun,uSunCol,uAmbUp,uAmbDn,uFog; uniform float uDens,uAlpha,uNight; uniform int uMode; uniform vec4 uLamp[4];
${NOISE}
void main(){
 vec3 n=normalize(vN),c=vC.rgb,V=uEye-vP; float d=length(V); V/=d; float spec=0.;
 if(uMode==1){ // שלג
  float g=noise(vP.xz*.9)*.5+noise(vP.xz*4.)*.25; c*=.88+.16*g; n=normalize(n+vec3(noise(vP.xz*2.)-.5,0,noise(vP.xz*2.+9.)-.5)*.18);
  if(d<40.) spec=step(.985,hash(floor(vP.xz*14.)))*.6*(1.-d/40.)*smoothstep(.88,.97,normalize(vN).y);
 } else if(uMode==2){ // קרח
  float k=abs(noise(vP.xz*.35)-.5)+abs(noise(vP.xz*1.3+7.)-.5)*.35; float crack=smoothstep(.035,.0,k);
  float snow=smoothstep(.52,.8,noise(vP.xz*.11+3.)); c=mix(vec3(.10,.30,.42),vec3(.62,.78,.88),snow*.8+crack*.7);
  spec=pow(max(dot(reflect(-V,n),uSun),0.),60.)*1.4*(1.-snow)+pow(1.-max(dot(n,V),0.),4.)*.35;
 }
 float l=max(dot(n,uSun),0.);
 vec3 L=mix(uAmbDn,uAmbUp,n.y*.5+.5)+uSunCol*l;
 for(int i=0;i<4;i++){ vec3 q=uLamp[i].xyz-vP; float r=length(q); L+=vec3(1.,.48,.16)*uLamp[i].w*(max(dot(n,q/r),0.)*.8+.2)/(1.+r*r*.045); }
 vec3 col=mix(c*L,c*1.9,min(vC.a,1.))+spec*(uSunCol+uAmbUp*.6);
 float f=1.-exp(-pow(d*uDens,2.)); if(uAlpha<1.) f*=.6;
 col=mix(col,uFog,f*(1.-vC.a*.5));
 col=col/(1.+col*.32); o=vec4(pow(col,vec3(1./2.2)),uAlpha);
}`;

const SKY_VS = `#version 300 es
out vec2 q; void main(){ q=vec2((gl_VertexID<<1)&2,gl_VertexID&2)*2.-1.; gl_Position=vec4(q,1,1); }`;
const SKY_FS = `#version 300 es
precision highp float; in vec2 q; out vec4 o;
uniform vec3 uR,uU,uF,uZen,uFog,uSunDir,uSunCol; uniform vec2 uTan; uniform float uNight,uTime,uStorm;
${NOISE}
void main(){
 vec3 d=normalize(uF+uR*q.x*uTan.x+uU*q.y*uTan.y); float y=max(d.y,0.);
 vec3 c=mix(uFog,uZen,pow(smoothstep(0.,.75,y),.6));
 float s=max(dot(d,uSunDir),0.); c+=uSunCol*(pow(s,700.)*6.+pow(s,14.)*.22)*(1.-uStorm);
 float clear=uNight*(1.-uStorm);
 if(clear>.01&&d.y>0.){
  vec2 g=d.xz/(d.y+.35)*70.; vec2 id=floor(g); float h=hash(id);
  c+=step(.985,h)*smoothstep(.45,.05,length(fract(g)-.5))*(.5+.5*sin(uTime*2.+h*900.))*clear*smoothstep(0.,.2,d.y);
  vec3 a=vec3(0); // זוהר צפוני: שכבות של וילון אור
  for(int i=0;i<18;i++){
   float t=(float(i)+hash(gl_FragCoord.xy*.013))/18.; vec2 p=d.xz/(d.y+.12)*(1.+t*.55);
   p+=vec2(noise(p*1.1+uTime*.03),noise(p*1.1+20.-uTime*.02))*1.5;
   float r=1.-abs(noise(p*.75+vec2(uTime*.02,0))*2.-1.); r=pow(r,11.)*(.45+.55*noise(p*5.+uTime*.15));
   a+=mix(vec3(.08,1.,.48),vec3(.55,.18,.85),t*t+.05)*r*exp(-t*2.1);
  }
  c+=a*.2*clear*smoothstep(.02,.28,d.y);
 }
 c=c/(1.+c*.32); o=vec4(pow(c,vec3(1./2.2)),1);
}`;

const SNOW_VS = `#version 300 es
uniform mat4 uVP; uniform vec3 uEye; uniform float uTime,uStorm,uPx; out float a;
float h(float n){return fract(sin(n)*43758.5453);}
void main(){ float i=float(gl_VertexID); vec3 B=vec3(46,30,46);
 vec3 p=vec3(h(i*1.31),h(i*2.17+3.),h(i*3.73+7.))*B; float v=.6+h(i*5.1)*.8;
 p+=uTime*vec3(1.2,-2.4,.5)*v+vec3(sin(uTime+i),0,cos(uTime*.8+i))*.4;
 p=mod(p-uEye,B)-B*.5+uEye; gl_Position=uVP*vec4(p,1);
 a=smoothstep(23.,12.,distance(p,uEye)); gl_PointSize=clamp(uPx*(.045+.03*h(i))/gl_Position.w,1.,9.);
}`;
const SNOW_FS = `#version 300 es
precision mediump float; in float a; out vec4 o; uniform vec3 uTint;
void main(){ float r=length(gl_PointCoord-.5); o=vec4(uTint,a*.85*smoothstep(.5,.2,r)); }`;

const mix3 = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
const norm = (v) => { const l = Math.hypot(...v); return v.map((x) => x / l); };
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

function createRenderer(canvas, world) {
  const gl = canvas.getContext('webgl2', { antialias: true, powerPreference: 'high-performance' });
  if (!gl) throw new Error('webgl2');

  function program(vs, fs) {
    const p = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(p, s);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const u = {};
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
      const name = gl.getActiveUniform(p, i).name.replace('[0]', '');
      u[name] = gl.getUniformLocation(p, name);
    }
    return { p, u };
  }
  const main = program(VS, FS), sky = program(SKY_VS, SKY_FS), snow = program(SNOW_VS, SNOW_FS);

  function vertexLayout(data) {
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    [[0, 3, 0], [1, 3, 12], [2, 4, 24], [3, 1, 40]].forEach(([loc, size, off]) => {
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 44, off);
    });
  }

  const meshes = {};
  for (const [name, data] of Object.entries(buildModels())) {
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    vertexLayout(data);
    const inst = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, inst);
    [[4, 4, 0], [5, 2, 16]].forEach(([loc, size, off]) => {
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 24, off);
      gl.vertexAttribDivisor(loc, 1);
    });
    meshes[name] = { vao, inst, count: data.length / 11, list: [] };
  }
  const put = (name, x, y, z, rot = 0, scale = 1, swing = 0) => meshes[name].list.push(x, y, z, rot, scale, swing);
  function flush(name) {
    const m = meshes[name];
    if (!m.list.length) return;
    gl.bindVertexArray(m.vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, m.inst);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(m.list), gl.DYNAMIC_DRAW);
    gl.drawArraysInstanced(gl.TRIANGLES, 0, m.count, m.list.length / 6);
    m.list.length = 0;
  }

  // רשת השטח
  const { n, step, half, heights } = world;
  const verts = new Float32Array(n * n * 11);
  const SNOW = hex(0xf3f8fd), ROCK = hex(0x5a6472), SHORE = hex(0xb9d3e2);
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const at = (a, b) => heights[clamp(b, 0, n - 1) * n + clamp(a, 0, n - 1)];
    const h = at(i, j), nor = norm([at(i - 1, j) - at(i + 1, j), step * 2, at(i, j - 1) - at(i, j + 1)]);
    const rock = smooth(0.8, 0.62, nor[1] + Math.sin(i * 1.7 + j * 2.3) * 0.03);
    const col = mix3(mix3(SHORE, SNOW, smooth(-0.5, 1.6, h)), ROCK, rock);
    verts.set([i * step - half, h, j * step - half, ...nor, ...col, 0, 0], (j * n + i) * 11);
  }
  const index = new Uint32Array((n - 1) * (n - 1) * 6);
  let w = 0;
  for (let j = 0; j < n - 1; j++) for (let i = 0; i < n - 1; i++) {
    const a = j * n + i;
    index.set([a, a + n, a + 1, a + 1, a + n, a + n + 1], w);
    w += 6;
  }
  const land = gl.createVertexArray();
  gl.bindVertexArray(land);
  vertexLayout(verts);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, index, gl.STATIC_DRAW);
  const ice = gl.createVertexArray();
  gl.bindVertexArray(ice);
  const S = half + 10, corner = (x, z) => [x, 0, z, 0, 1, 0, 1, 1, 1, 0, 0];
  vertexLayout(new Float32Array([[-S, -S], [-S, S], [S, S], [-S, -S], [S, S], [S, -S]].flatMap((c) => corner(...c))));
  const blank = gl.createVertexArray();

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.6);
    const cw = Math.round(canvas.clientWidth * dpr), ch = Math.round(canvas.clientHeight * dpr);
    if (canvas.width !== cw || canvas.height !== ch) { canvas.width = cw; canvas.height = ch; }
  }

  function draw(game, cam, time) {
    resize();
    if (!canvas.width || !canvas.height) return;
    const day = game.daylight(), night = 1 - day, storm = game.storm;
    const ang = (game.clock - 0.25) * Math.PI * 2;
    const sunDir = norm([Math.cos(ang), Math.sin(ang) * 0.62, 0.55]);
    const low = smooth(0.45, 0.05, Math.abs(sunDir[1])) * smooth(-0.25, 0, sunDir[1]); // זריחה ושקיעה
    const light = day > 0.12 ? sunDir : norm([-0.45, 0.75, 0.35]);
    let sunCol = mix3([1.35, 1.24, 1.06], [2.0, 0.92, 0.45], low).map((v) => v * day);
    if (day <= 0.12) sunCol = [0.16, 0.25, 0.42].map((v) => v * (1 - day / 0.12));
    sunCol = sunCol.map((v) => v * (1 - storm * 0.75));
    let fog = mix3(mix3([0.018, 0.045, 0.11], [0.5, 0.68, 0.86], day), [1.0, 0.45, 0.28], low * 0.75);
    fog = mix3(fog, mix3([0.05, 0.075, 0.12], [0.55, 0.63, 0.7], day), storm);
    let zen = mix3(mix3([0.004, 0.012, 0.045], [0.07, 0.24, 0.6], day), [0.2, 0.16, 0.42], low * 0.5);
    zen = mix3(zen, fog, storm * 0.9);
    const ambUp = mix3([0.10, 0.17, 0.31], [0.36, 0.47, 0.66], day), ambDn = mix3([0.05, 0.08, 0.15], [0.26, 0.31, 0.4], day);

    // מצלמה
    const f = norm(cam.target.map((v, i) => v - cam.eye[i])), r = norm(cross(f, [0, 1, 0])), up = cross(r, f);
    const aspect = canvas.width / canvas.height, tan = Math.tan(aspect < 1 ? 0.62 : 0.5), near = 0.3, far = 700;
    const e = cam.eye, A = 1 / (tan * aspect), B = 1 / tan, C = -(far + near) / (far - near), D = (-2 * far * near) / (far - near);
    const dx = -dot(r, e), dy = -dot(up, e), dz = dot(f, e);
    const vp = new Float32Array([
      r[0] * A, up[0] * B, -f[0] * C, f[0], r[1] * A, up[1] * B, -f[1] * C, f[1],
      r[2] * A, up[2] * B, -f[2] * C, f[2], dx * A, dy * B, dz * C + D, -dz,
    ]);

    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.CULL_FACE);
    gl.depthFunc(gl.LEQUAL);
    gl.depthMask(true);
    gl.disable(gl.BLEND);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

    const u = main.u;
    gl.useProgram(main.p);
    gl.uniformMatrix4fv(u.uVP, false, vp);
    for (const [k, v] of Object.entries({ uEye: e, uSun: light, uSunCol: sunCol, uAmbUp: ambUp, uAmbDn: ambDn, uFog: fog })) if (u[k]) gl.uniform3fv(u[k], v);
    gl.uniform1f(u.uDens, 0.0042 + storm * 0.016);
    gl.uniform1f(u.uAlpha, 1);
    const flick = (i) => 0.85 + Math.sin(time * 11 + i * 4) * 0.08 + Math.sin(time * 17 + i) * 0.07;
    const cy = world.heightAt(world.cabin.x, world.cabin.z), lamps = [[world.cabin.x, cy + 2, world.cabin.z + 5, 0.35 + night * 1.3]];
    [...game.fires].sort((a, b) => Math.hypot(a.x - e[0], a.z - e[2]) - Math.hypot(b.x - e[0], b.z - e[2])).slice(0, 3)
      .forEach((q, i) => lamps.push([q.x, world.heightAt(q.x, q.z) + 1.3, q.z, (0.8 + night * 2.4) * flick(i) * Math.min(1, q.left / 10)]));
    while (lamps.length < 4) lamps.push([0, -99, 0, 0]);
    gl.uniform4fv(u.uLamp, lamps.flat());

    gl.vertexAttrib4f(4, 0, 0, 0, 0);
    gl.vertexAttrib2f(5, 1, 0);
    gl.uniform1i(u.uMode, 1);
    gl.bindVertexArray(land);
    gl.drawElements(gl.TRIANGLES, index.length, gl.UNSIGNED_INT, 0);
    gl.uniform1i(u.uMode, 2);
    gl.bindVertexArray(ice);
    gl.drawArrays(gl.TRIANGLES, 0, 6);

    // עצמים
    gl.uniform1i(u.uMode, 0);
    const H = world.heightAt, view = storm > 0.6 ? 110 : 330;
    const visible = (o) => {
      const x = o.x - e[0], z = o.z - e[2], d = Math.hypot(x, z);
      return d < 14 || (d < view && x * f[0] + z * f[2] > -8);
    };
    const swing = (o) => Math.sin(o.phase) * Math.min(1, o.speed / 5) * 0.6;
    const shadow = (o, s) => put('disc', o.x, H(o.x, o.z) + 0.05, o.z, 0, s);
    for (const t of world.trees) if (visible(t)) {
      if (t.hp > 0) put('tree', t.x + Math.sin(t.shake * 45) * t.shake * 0.25, H(t.x, t.z), t.z, t.rot, t.size);
      else put('stump', t.x, H(t.x, t.z), t.z, t.rot, t.size);
    }
    for (const k of world.rocks) if (visible(k)) put('rock', k.x, H(k.x, k.z) - 0.1, k.z, k.rot, k.size);
    for (const b of world.bushes) if (visible(b)) put(b.regrow > 0 ? 'bushBare' : 'bush', b.x, H(b.x, b.z), b.z, b.rot, b.size);
    for (const h of world.holes) if (visible(h)) put('hole', h.x, 0, h.z);
    put('cabin', world.cabin.x, cy, world.cabin.z);
    for (const p of game.parts) {
      put('cache', p.x + 5, H(p.x + 5, p.z - 3), p.z - 3, -0.5);
      if (!p.taken) {
        put('part', p.x, H(p.x, p.z) + Math.sin(time * 2) * 0.08, p.z, time * 0.6);
        put('beam', p.x, H(p.x, p.z), p.z);
      }
    }
    game.fires.forEach((q, i) => {
      const y = H(q.x, q.z), k = Math.min(1, q.left / 12);
      put('logs', q.x, y, q.z);
      put('flame', q.x, y, q.z, time * 3 + i, (0.5 + 0.6 * k) * flick(i));
      put('flame', q.x, y, q.z, -time * 4, 0.7 * k * flick(i + 5));
    });
    for (const a of world.animals) if (visible(a)) {
      put(a.kind, a.x, H(a.x, a.z), a.z, a.rot, 1, swing(a));
      shadow(a, a.kind === 'wolf' ? 0.65 : 1.15);
    }
    const p = game.player, d = game.dog;
    put('player', p.x, p.y, p.z, p.rot, 1, p.chop > 0 ? Math.sin(p.chop * 14) * 0.8 : swing(p));
    put('husky', d.x, H(d.x, d.z) + Math.abs(Math.sin(d.phase * 1.5)) * Math.min(1, d.speed / 6) * 0.1, d.z, d.rot, 1, swing(d));
    shadow(p, 0.55);
    shadow(d, 0.5);
    for (const name in meshes) if (name !== 'disc' && name !== 'beam') flush(name);

    // שמיים ואחריהם שכבות שקופות
    gl.disable(gl.CULL_FACE);
    gl.useProgram(sky.p);
    gl.bindVertexArray(blank);
    for (const [k, v] of Object.entries({ uR: r, uU: up, uF: f, uZen: zen, uFog: fog, uSunDir: sunDir, uSunCol: mix3([1, 0.9, 0.7], [1, 0.5, 0.2], low).map((v) => v * smooth(-0.12, 0.05, sunDir[1])) })) gl.uniform3fv(sky.u[k], v);
    gl.uniform2f(sky.u.uTan, tan * aspect, tan);
    gl.uniform1f(sky.u.uNight, night);
    gl.uniform1f(sky.u.uTime, time);
    gl.uniform1f(sky.u.uStorm, storm);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    gl.enable(gl.BLEND);
    gl.depthMask(false);
    gl.useProgram(main.p);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.uniform1f(u.uAlpha, 0.28);
    flush('disc');
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
    gl.uniform1f(u.uAlpha, 0.2 + night * 0.1);
    flush('beam');

    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(snow.p);
    gl.bindVertexArray(blank);
    gl.uniformMatrix4fv(snow.u.uVP, false, vp);
    gl.uniform3fv(snow.u.uEye, e);
    gl.uniform1f(snow.u.uTime, time + (cam.gust || 0));
    gl.uniform1f(snow.u.uPx, canvas.height);
    gl.uniform3fv(snow.u.uTint, mix3([0.5, 0.62, 0.8], [1, 1, 1], day));
    gl.drawArrays(gl.POINTS, 0, Math.round(700 + storm * 6500));
    gl.depthMask(true);
  }
  return { draw };
}

module.exports = { createRenderer };
