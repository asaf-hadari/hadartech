'use strict';
// פסקול חי: תופים ובס שמתחזקים ככל שהשמועה חמה יותר
function createSound() {
  let ctx, out, music, next = 0, beat = 0, noise, heat = 0.2, danger = 0, live = false;
  const osc = (type, f, t, len, vol, to, f2) => {
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = type; o.frequency.setValueAtTime(f, t); if (f2) o.frequency.exponentialRampToValueAtTime(f2, t + len);
    g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(vol, t + 0.012); g.gain.exponentialRampToValueAtTime(0.0001, t + len);
    o.connect(g).connect(to); o.start(t); o.stop(t + len + 0.02);
  };
  const hiss = (t, len, vol, freq, to) => {
    const s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
    s.buffer = noise; f.type = 'bandpass'; f.frequency.value = freq; f.Q.value = 0.9;
    g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(vol, t + len * 0.15); g.gain.exponentialRampToValueAtTime(0.0001, t + len);
    s.connect(f).connect(g).connect(to); s.start(t, Math.random()); s.stop(t + len);
  };
  const ROOTS = [55, 65.41, 49, 73.42], TUNE = [0, 3, 7, 10, 12, 10, 7, 3];
  function schedule() {
    const step = 60 / (92 + heat * 22) / 2;
    while (next < ctx.currentTime + 0.15) {
      const b = beat % 8, root = ROOTS[Math.floor(beat / 16) % 4];
      if (b % 4 === 0) osc('sine', 110, next, 0.22, 0.32, music, 42);
      if (b % 4 === 2 && heat > 0.3) hiss(next, 0.13, 0.13, 1900, music);
      if (heat > 0.5) hiss(next, 0.04, 0.05, 8000, music);
      if (b === 0 || b === 3 || b === 6) osc('triangle', root, next, step * 1.8, 0.2, music);
      if (heat > 0.42) osc('sine', root * 4 * 2 ** (TUNE[(beat * 5) % 8] / 12), next, 0.5, 0.045 * heat, music);
      if (beat % 16 === 0) for (const n of [0, 3, 7, 10]) osc('triangle', root * 2 * 2 ** (n / 12), next, step * 15, 0.03, music);
      if (danger > 0.2) osc('sawtooth', root * 2.12, next, 0.12, 0.05, music);
      next += step; beat++;
    }
  }
  const FX = {
    whisper: (t) => { hiss(t, 0.35, 0.22, 3200, out); hiss(t + 0.3, 0.3, 0.18, 4300, out); },
    hop: (t) => { [440, 660, 990].forEach((f, i) => osc('sine', f, t + i * 0.06, 0.4, 0.11, out)); },
    skill: (t) => osc('triangle', 220, t, 0.5, 0.18, out, 880), no: (t) => osc('triangle', 190, t, 0.25, 0.15, out, 120),
    alarm: (t) => { osc('sawtooth', 311, t, 0.2, 0.07, out); osc('sawtooth', 294, t + 0.2, 0.3, 0.07, out); },
    win: (t) => [392, 494, 587, 784].forEach((f, i) => osc('triangle', f, t + i * 0.14, 0.9, 0.12, out)), lose: (t) => [330, 262, 196].forEach((f, i) => osc('triangle', f, t + i * 0.24, 0.8, 0.12, out)),
  };
  return {
    muted: false,
    start() {
      if (ctx) return void ctx.resume();
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      ctx = new AC(); out = ctx.createGain(); music = ctx.createGain();
      music.connect(out); out.connect(ctx.destination);
      noise = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
      const d = noise.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
      next = ctx.currentTime + 0.1;
    },
    play(n) { if (ctx) FX[n]?.(ctx.currentTime); },
    update(h, d, on) {
      heat = h; danger = d; live = on;
      if (!ctx || ctx.state !== 'running') return;
      out.gain.value = this.muted ? 0 : 1; music.gain.value = live ? 0.8 : 0.3;
      if (next < ctx.currentTime) next = ctx.currentTime + 0.05;
      schedule();
    },
  };
}
module.exports = { createSound };
