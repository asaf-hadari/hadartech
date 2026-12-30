'use strict';
// אורז את מודולי ה-CommonJS של src לקובץ HTML אחד שרץ בדפדפן
const fs = require('node:fs');
const path = require('node:path');

const SRC = path.join(__dirname, 'src');
const MODULES = ['world', 'game', 'models', 'render', 'main'];

function bundle() {
  const defs = MODULES.map((name) => {
    const code = fs.readFileSync(path.join(SRC, `${name}.cjs`), 'utf8').replace(/<\/script/gi, '<\\/script');
    return `'./${name}.cjs': (module, exports, require) => {\n${code}}`;
  });
  const script = `{
const defs = {\n${defs.join(',\n')}\n};
const cache = {};
const load = (id) => {
  if (!cache[id]) { cache[id] = { exports: {} }; defs[id](cache[id], cache[id].exports, load); }
  return cache[id].exports;
};
load('./main.cjs').boot();
}`;
  return fs.readFileSync(path.join(SRC, 'page.html'), 'utf8').replace('/*BUNDLE*/', () => script);
}

module.exports = { bundle };

if (require.main === module) {
  const out = path.join(__dirname, 'dist', 'index.html');
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, bundle());
  console.log(`נוצר ${out}`);
}
