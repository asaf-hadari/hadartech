'use strict';
// אורז את מודולי ה-CommonJS של src לדף אחד, ולצידו קובץ three.js
const fs = require('node:fs');
const path = require('node:path');

const SRC = path.join(__dirname, 'src');
const MODULES = ['cast', 'sim', 'humans', 'city', 'view', 'sound', 'main'];
const THREE_FILE = path.join(__dirname, 'node_modules', 'three', 'build', 'three.min.js');

function bundle() {
  const defs = MODULES.map((name) => `'./${name}.cjs': (module, exports, require) => {\n${fs.readFileSync(path.join(SRC, `${name}.cjs`), 'utf8').replace(/<\/script/gi, '<\\/script')}}`);
  const script = `{
const defs = {\n${defs.join(',\n')}\n};
const cache = { three: { exports: window.THREE } };
const load = (id) => {
  if (!cache[id]) { cache[id] = { exports: {} }; defs[id](cache[id], cache[id].exports, load); }
  return cache[id].exports;
};
load('./main.cjs').boot();
}`;
  return fs.readFileSync(path.join(SRC, 'page.html'), 'utf8').replace('/*BUNDLE*/', () => script);
}

module.exports = { bundle, THREE_FILE };

if (require.main === module) {
  const out = path.join(__dirname, 'dist');
  fs.mkdirSync(path.join(out, 'vendor'), { recursive: true });
  fs.writeFileSync(path.join(out, 'index.html'), bundle());
  fs.copyFileSync(THREE_FILE, path.join(out, 'vendor', 'three.min.js'));
  console.log(`נוצר ${out}`);
}
