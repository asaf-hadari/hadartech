'use strict';
const http = require('node:http');
const { bundle } = require('./bundle.cjs');

const port = Number(process.env.PORT) || 3000;
const host = process.env.HOST || '127.0.0.1';

http.createServer((req, res) => {
  if (req.url.split('?')[0] !== '/') {
    res.writeHead(404).end();
    return;
  }
  try {
    const html = bundle();
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' }).end(html);
  } catch (err) {
    console.error(err);
    res.writeHead(500).end('build error');
  }
}).listen(port, host, () => console.log(`המשחק מוכן: http://localhost:${port}`));
