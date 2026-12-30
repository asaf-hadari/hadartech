'use strict';
const http = require('node:http');
const fs = require('node:fs');
const { bundle, THREE_FILE } = require('./bundle.cjs');

const port = Number(process.env.PORT) || 3000;
const host = process.env.HOST || '127.0.0.1';
const routes = {
  '/': () => ['text/html; charset=utf-8', bundle()],
  '/vendor/three.min.js': () => ['text/javascript; charset=utf-8', fs.readFileSync(THREE_FILE)],
};

http.createServer((req, res) => {
  const route = routes[req.url.split('?')[0]];
  if (!route) return void res.writeHead(404).end();
  try {
    const [type, body] = route();
    res.writeHead(200, { 'content-type': type, 'cache-control': 'no-store' }).end(body);
  } catch (err) {
    console.error(err);
    res.writeHead(500).end('build error');
  }
}).listen(port, host, () => console.log(`המשחק מוכן: http://localhost:${port}`));
