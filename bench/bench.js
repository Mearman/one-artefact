// Measures the cost of crossing the boundary from Node, as ratios to baselines run in the same process.
//
// Usage: node bench.js <directory containing the oa package>
//
// Every figure is a ratio of two timings taken in one process on one machine, so the absolute speed of the machine cancels. Each timing is the minimum of several repeats of a fixed number of calls. Run it once per backend: OA_BACKEND=native and OA_BACKEND=wasm.
'use strict';

const childProcess = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const REPEATS = 7;
const oa = require(path.resolve(process.argv[2]));

let sink = 0;

// Each timing gets its own copy of the loop. A loop shared by several callbacks is optimised for the first one it sees, which would make the first measurement cheaper than the later ones and so distort every ratio; a unique comment makes each compile separately.
let timers = 0;
function makeTimer() {
  return new Function(
    'REPEATS',
    'now',
    `/* timer ${timers++} */ return function (fn, calls) {
      let best = Infinity;
      for (let r = 0; r < REPEATS; r++) {
        const start = now();
        for (let i = 0; i < calls; i++) fn();
        const elapsed = Number(now() - start);
        if (elapsed < best) best = elapsed;
      }
      return best / calls;
    };`,
  )(REPEATS, process.hrtime.bigint);
}

function perCall(fn, calls) {
  return makeTimer()(() => {
    sink += fn() === undefined ? 0 : 1;
  }, calls);
}

function report(name, ratio, baseline) {
  console.log(`${name.padEnd(58)} ${ratio.toFixed(2).padStart(10)} x ${baseline}`);
}

const backend = oa.backend;
console.log(`# backend: ${backend}`);

function add(a, b) {
  return a + b;
}
function noop(a) {
  return a;
}
// Operands come from arrays indexed by a counter, so the engine cannot fold the addition at compile time; a constant-operand baseline measured nothing but the timing loop. Every timing that takes integers reads them the same way.
const xs = Array.from({ length: 1024 }, (_, i) => BigInt(i * 7919 + 1));
const ys = Array.from({ length: 1024 }, (_, i) => BigInt(i * 104729 + 3));
let k = 0;
const base = perCall(() => add(xs[k & 1023], ys[k++ & 1023]), 1000000);
const empty = perCall(() => noop(xs[k & 1023], ys[k++ & 1023]), 1000000);
report('the baseline addition against an empty call with the same operands', base / empty, 'an empty JavaScript function call');
if (backend === 'native') {
  const native = require(path.resolve(process.argv[2], '_oa_native.node'));
  const frame = Buffer.from([7, 2, 0, 0, 0, 3, 2, 0, 0, 0, 0, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0]);
  const out = Buffer.alloc(65536);
  report('raw native call returning a new Buffer, frame prebuilt', perCall(() => native.call(0, frame), 200000) / base, 'adding two bigints in JavaScript');
  report('raw native call into a caller-owned buffer, frame prebuilt', perCall(() => native.call(0, frame, out), 200000) / base, 'adding two bigints in JavaScript');
}
report(`generated facade add (${backend})`, perCall(() => oa.add(xs[k & 1023], ys[k++ & 1023]), 200000) / base, 'adding two bigints in JavaScript');

// Two earlier designs are measured by generating the same facade with one decision undone, placed beside the same native and wasm files, so only the facade differs. The schema's digest is the original file's, so the facade accepts the backend.
function facadeVariant(patch, editSchema) {
  const root = path.resolve(__dirname, '..');
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'oa-variant-'));
  const built = path.resolve(process.argv[2]);
  // The variant is a second entry file beside the built package, so it loads the same native and wasm files from the same directory and nothing that is loaded is ever copied or deleted: a loaded native addon cannot be deleted on Windows.
  const variantFile = path.join(built, 'index.variant-' + variants++ + '.js');
  try {
    const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
    const code = [
      'import json, sys',
      'sys.path.insert(0, sys.argv[1])',
      'import generate',
      patch,
      'text = open(sys.argv[2], "rb").read()',
      'schema = json.loads(text.decode("utf-8"))',
      editSchema,
      'generate.generate(schema, sys.argv[3], generate.schema_digest(text))',
    ].join('\n');
    childProcess.execFileSync(python, ['-c', code, path.join(root, 'gen'), path.join(root, 'schema', 'api.json'), path.join(work, 'generated')], { stdio: ['ignore', 'ignore', 'inherit'] });
    fs.copyFileSync(path.join(work, 'generated', 'node', 'oa', 'index.js'), variantFile);
    return require(variantFile);
  } finally {
    fs.rmSync(variantFile, { force: true });
    fs.rmSync(work, { recursive: true, force: true });
  }
}
let variants = 0;

// The design before the integer path was specialised: the same operation through the generic codec.
const generic = facadeVariant('generate.is_integer_call = lambda params, result: False', '');
if (generic.add(2n, 3n) !== 5n) throw new Error('the generic-codec facade did not add');
report(`add through the generic codec (${backend})`, perCall(() => generic.add(xs[k & 1023], ys[k++ & 1023]), 200000) / base, 'adding two bigints in JavaScript');

// The design before floats were packed: one tagged value per element, made by declaring the parameter a list of any value.
const perElement = facadeVariant('', 'for op in schema["operations"]:\n    if op["name"] == "sum_f64":\n        op["params"][0]["type"] = "list<any>"');
if (perElement.sum_f64([0.5, 0.25]) !== 0.75) throw new Error('the per-element facade did not sum');

for (const size of [1 << 10, 1 << 16, 1 << 22]) {
  const data = new Uint8Array(size).map((_, i) => i & 255);
  const calls = size < 1 << 20 ? 200 : 20;
  const copy = perCall(() => new Uint8Array(data), calls);
  const echo = perCall(() => oa.echo(data), calls);
  report(`echo ${size} bytes through the facade (${backend})`, echo / copy, 'copying the same bytes in JavaScript');
}

// Ten elements is omitted: the plain-loop baseline over so few takes a few nanoseconds, too short to give a stable ratio. The per-call cost is the `add` row.
for (const count of [1000, 100000]) {
  const values = Array.from({ length: count }, (_, i) => i * 0.5 + 0.25);
  const calls = Math.max(5, Math.floor(200000 / count));
  const local = perCall(() => {
    let total = 0;
    for (let i = 0; i < values.length; i++) total += values[i];
    return total;
  }, calls);
  const crossing = perCall(() => oa.sum_f64(values), calls);
  report(`sum ${count} floats through the facade (${backend})`, crossing / local, 'a plain loop summing the same array in JavaScript');
  const tagged = perCall(() => perElement.sum_f64(values), calls);
  report(`sum ${count} floats framed per element (${backend})`, tagged / local, 'a plain loop summing the same array in JavaScript');
}

if (sink < 0) console.log(sink);
