'use strict';
// צנרת תמונה: השתקפות, HDR, הילה (bloom), מיפוי גוונים וגרעין
const THREE = require('three');

function createView(canvas) {
  const gl = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' });
  gl.toneMapping = THREE.NoToneMapping;
  gl.outputColorSpace = THREE.LinearSRGBColorSpace;
  gl.info.autoReset = false;
  const target = (o = {}) => new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false, ...o });
  const main = target({ depthBuffer: true, samples: 4 }), mirror = target({ depthBuffer: true });
  const levels = Array.from({ length: 4 }, () => [target(), target()]);
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)), qs = new THREE.Scene(), qc = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  quad.frustumCulled = false; qs.add(quad);
  const vertexShader = 'varying vec2 v;void main(){v=uv;gl_Position=vec4(position.xy,0.,1.);}';
  const mat = (uniforms, fragmentShader) => new THREE.ShaderMaterial({ uniforms, vertexShader, fragmentShader, depthTest: false, depthWrite: false });
  const blur = mat({ t: { value: null }, d: { value: new THREE.Vector2() }, cut: { value: 0 } }, `varying vec2 v;uniform sampler2D t;uniform vec2 d;uniform float cut;
    void main(){vec3 c=vec3(0);float w=0.;for(int i=-4;i<=4;i++){float k=exp(-float(i*i)*.12);vec3 s=min(texture2D(t,v+d*float(i)).rgb,vec3(12.));
    if(cut>0.){float l=max(s.r,max(s.g,s.b));s*=smoothstep(cut,cut*2.4,l);}c+=s*k;w+=k;}gl_FragColor=vec4(c/w,1.);}`);
  const fin = mat({ t: { value: null }, b0: { value: null }, b1: { value: null }, b2: { value: null }, b3: { value: null }, time: { value: 0 }, danger: { value: 0 }, cold: { value: 0 }, bars: { value: 0 } }, `varying vec2 v;uniform sampler2D t,b0,b1,b2,b3;uniform float time,danger,cold,bars;
    vec3 aces(vec3 x){return clamp((x*(2.51*x+.03))/(x*(2.43*x+.59)+.14),0.,1.);}
    void main(){vec2 q=v-.5;float r=dot(q,q);vec2 o=q*r*(.006+danger*.03);
     vec3 c=vec3(texture2D(t,v+o).r,texture2D(t,v).g,texture2D(t,v-o).b);
     c+=(texture2D(b0,v).rgb*.35+texture2D(b1,v).rgb*.3+texture2D(b2,v).rgb*.3+texture2D(b3,v).rgb*.3)*.8;
     c=aces(c*1.18); float l=dot(c,vec3(.3,.59,.11));
     c=mix(c,vec3(l)*vec3(.8,.98,1.08),clamp(danger*.6+cold*.55,0.,.85));
     c=mix(c,c*c*(3.-2.*c),.35); c*=1.-r*(.85+danger*.9);
     c=pow(c,vec3(1./2.2)); c+=(fract(sin(dot(gl_FragCoord.xy+mod(time,7.)*31.,vec2(12.9898,78.233)))*43758.5453)-.5)*.028;
     if(abs(q.y)>.5-bars*.085)c=vec3(.01,.03,.035); gl_FragColor=vec4(c,1.);}`);
  const pass = (m, to) => { quad.material = m; gl.setRenderTarget(to); gl.render(qs, qc); };

  let scale = Math.min(window.devicePixelRatio || 1, 1.5), reflect = true, slow = 0, frames = 0, W = 0, H = 0;
  function resize(camera) {
    const cw = canvas.clientWidth, ch = canvas.clientHeight, w = Math.max(2, Math.round(cw * scale)), h = Math.max(2, Math.round(ch * scale));
    if (w === W && h === H) return;
    W = w; H = h;
    gl.setPixelRatio(1); gl.setSize(w, h, false);
    main.setSize(w, h); mirror.setSize(w >> 1, h >> 1);
    levels.forEach(([a, b], i) => { const k = 2 << i; a.setSize(Math.max(2, w / k | 0), Math.max(2, h / k | 0)); b.setSize(a.width, a.height); });
    camera.aspect = w / h;
  }
  const mc = new THREE.PerspectiveCamera(), dir = new THREE.Vector3(), up = new THREE.Vector3();

  function render(scene, camera, city, fx, dt) {
    // הורדת איכות הדרגתית במכשירים איטיים
    frames++;
    if (frames > 60) slow += dt > 0.03 ? 1 : -0.5;
    slow = Math.max(0, slow);
    if (slow > 45) { slow = 0; if (scale > 0.8) scale = Math.max(0.75, scale * 0.8); else reflect = false; }
    resize(camera);
    camera.updateProjectionMatrix(); camera.updateMatrixWorld();
    city.u.uRefOn.value = reflect ? 1 : 0;
    if (reflect) {
      camera.getWorldDirection(dir);
      up.set(0, 1, 0).applyQuaternion(camera.quaternion);
      mc.position.copy(camera.position); mc.position.y *= -1;
      mc.up.set(up.x, -up.y, up.z).negate();
      mc.lookAt(mc.position.x + dir.x, mc.position.y - dir.y, mc.position.z + dir.z);
      mc.updateMatrixWorld(); mc.projectionMatrix.copy(camera.projectionMatrix); mc.projectionMatrixInverse.copy(camera.projectionMatrixInverse);
      city.u.uRefM.value.set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1).multiply(mc.projectionMatrix).multiply(mc.matrixWorldInverse);
      city.ground.visible = city.rain.visible = false;
      gl.setRenderTarget(mirror); gl.render(scene, mc);
      city.ground.visible = city.rain.visible = true;
      city.u.uRef.value = mirror.texture;
    }
    gl.setRenderTarget(main); gl.render(scene, camera);
    let src = main.texture;
    levels.forEach(([a, b], i) => {
      blur.uniforms.cut.value = i ? 0 : 0.95;
      blur.uniforms.t.value = src; blur.uniforms.d.value.set(1.2 / a.width, 0); pass(blur, a);
      blur.uniforms.cut.value = 0;
      blur.uniforms.t.value = a.texture; blur.uniforms.d.value.set(0, 1.2 / a.height); pass(blur, b);
      src = b.texture;
    });
    fin.uniforms.t.value = main.texture;
    levels.forEach((l, i) => { fin.uniforms[`b${i}`].value = l[1].texture; });
    for (const k in fx) fin.uniforms[k].value = fx[k];
    pass(fin, null);
  }
  return { render, gl, get quality() { return { scale, reflect }; } };
}
module.exports = { createView };
