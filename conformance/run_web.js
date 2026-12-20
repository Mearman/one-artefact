// Runs conformance/cases.json against the generated browser facade in real browser engines.
//
// Usage: node run_web.js <directory containing the web oa package> <engine>...
//
// An engine is chromium, firefox or webkit. Playwright must be resolvable from NODE_PATH, with the engines installed. Exits 0 only when every case passes in every engine named.
'use strict';

const fs = require('fs');
const http = require('http');
const path = require('path');

const packageDir = path.resolve(process.argv[2]);
const engines = process.argv.slice(3);
if (engines.length === 0) {
  console.error('usage: node run_web.js <web oa package directory> <engine>...');
  process.exit(2);
}
const playwright = require('playwright');

const PAGE = `<!doctype html>
<meta charset="utf-8">
<script src="/conformance/tagged.js"></script>
<script type="module">
  import * as oa from '/oa/index.mjs';
  try {
    // The documented consumer call: no argument, so the module is found beside the script.
    await oa.load();
    const cases = (await (await fetch('/conformance/cases.json')).json()).cases;
    const failures = window.Tagged.run(oa, cases);
    // The other ways to supply the module, each in a fresh instance of the facade: the bytes, and a response served without the wasm media type (which cannot be compiled while streaming).
    const sources = {
      bytes: async () => (await fetch('/oa/oa.wasm')).arrayBuffer(),
      // Views over the same bytes, one of them not the whole of its buffer: every engine must accept the same inputs, and V8 alone refuses a DataView given straight to the compiler.
      'data view': async () => new DataView(await (await fetch('/oa/oa.wasm')).arrayBuffer()),
      'offset view': async () => {
        const module = new Uint8Array(await (await fetch('/oa/oa.wasm')).arrayBuffer());
        const padded = new Uint8Array(module.length + 8);
        padded.set(module, 4);
        return padded.subarray(4, 4 + module.length);
      },
      'plain response': async () => fetch('/oa/oa.wasm?type=plain'),
      // A URL the facade fetches itself, from a server that does not send the wasm media type: the module is compiled from its bytes, since streaming compilation refuses the type.
      'plain url': async () => '/oa/oa.wasm?type=plain',
    };
    for (const [label, source] of Object.entries(sources)) {
      const other = await import('/oa/index.mjs?' + label.replace(' ', '-'));
      await other.load(await source());
      if (other.add(2n, 3n) !== 5n) failures.push('FAIL load from ' + label + ': add(2, 3) was not 5');
    }
    window.__result = { backend: oa.backend, count: cases.length, failures };
  } catch (error) {
    window.__result = { error: String(error && error.stack || error) };
  }
</script>`;

const TYPES = { '.mjs': 'text/javascript', '.js': 'text/javascript', '.json': 'application/json', '.wasm': 'application/wasm' };

function serve() {
  const server = http.createServer((request, response) => {
    const url = request.url.split('?')[0];
    let file;
    if (url === '/') {
      response.setHeader('content-type', 'text/html');
      response.end(PAGE);
      return;
    }
    if (url.startsWith('/oa/')) file = path.join(packageDir, path.basename(url));
    else if (url.startsWith('/conformance/')) file = path.join(__dirname, path.basename(url));
    if (file === undefined || !fs.existsSync(file)) {
      response.statusCode = 404;
      response.end();
      return;
    }
    const plain = request.url.includes('type=plain');
    response.setHeader('content-type', plain ? 'application/octet-stream' : TYPES[path.extname(file)] || 'application/octet-stream');
    response.end(fs.readFileSync(file));
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve(server)));
}

(async () => {
  const server = await serve();
  const origin = 'http://127.0.0.1:' + server.address().port + '/';
  let failed = false;
  for (const engine of engines) {
    const browser = await playwright[engine].launch();
    const page = await browser.newPage();
    await page.goto(origin);
    await page.waitForFunction(() => window.__result !== undefined, undefined, { timeout: 60000 });
    const result = await page.evaluate(() => window.__result);
    await browser.close();
    if (result.error !== undefined) {
      console.log(engine + ': ' + result.error);
      failed = true;
      continue;
    }
    for (const line of result.failures) console.log(engine + ': ' + line);
    console.log(engine + ' (' + result.backend + ') ' + result.count + ' cases, ' + result.failures.length + ' failed');
    if (result.failures.length > 0) failed = true;
  }
  server.close();
  process.exit(failed ? 1 : 0);
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
