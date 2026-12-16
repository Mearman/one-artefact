// Measures the cost of crossing the boundary from Node, as ratios to baselines run in the same process.
//
// Usage: node bench.js <directory containing the oa package>
//
// Every figure is a ratio of two timings taken in one process on one machine, so the absolute speed of the machine cancels. Each timing is the minimum of several repeats of a fixed number of calls. Run it once per backend: OA_BACKEND=native and OA_BACKEND=wasm.
'use strict';

const path = require('path');

const REPEATS = 7;
const oa = require(path.resolve(process.argv[2]));

let sink = 0;

function perCall(fn, calls) {
  let best = Infinity;
  for (let r = 0; r < REPEATS; r++) {
    const start = process.hrtime.bigint();
    for (let i = 0; i < calls; i++) sink += fn() === undefined ? 0 : 1;
    const elapsed = Number(process.hrtime.bigint() - start);
    if (elapsed < best) best = elapsed;
  }
  return best / calls;
}

function report(name, ratio, baseline) {
  console.log(`${name.padEnd(58)} ${ratio.toFixed(2).padStart(10)} x ${baseline}`);
}

const backend = oa.backend;
console.log(`# backend: ${backend}`);

function add(a, b) {
  return a + b;
}
const base = perCall(() => add(2n, 3n), 1000000);
if (backend === 'native') {
  const native = require(path.resolve(process.argv[2], '_oa_native.node'));
  const frame = Buffer.from([7, 2, 0, 0, 0, 3, 2, 0, 0, 0, 0, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0]);
  const out = Buffer.alloc(65536);
  report('raw native call returning a new Buffer, frame prebuilt', perCall(() => native.call(0, frame), 200000) / base, 'adding two bigints in JavaScript');
  report('raw native call into a caller-owned buffer, frame prebuilt', perCall(() => native.call(0, frame, out), 200000) / base, 'adding two bigints in JavaScript');
}
report(`generated facade add (${backend})`, perCall(() => oa.add(2n, 3n), 200000) / base, 'adding two bigints in JavaScript');

for (const size of [1 << 10, 1 << 16, 1 << 22]) {
  const data = new Uint8Array(size).map((_, i) => i & 255);
  const calls = size < 1 << 20 ? 200 : 20;
  const copy = perCall(() => new Uint8Array(data), calls);
  const echo = perCall(() => oa.echo(data), calls);
  report(`echo ${size} bytes through the facade (${backend})`, echo / copy, 'copying the same bytes in JavaScript');
}

for (const count of [10, 1000, 100000]) {
  const values = Array.from({ length: count }, (_, i) => i);
  const calls = Math.max(5, Math.floor(200000 / count));
  const local = perCall(() => values.reduce((a, b) => a + b, 0), calls);
  const crossing = perCall(() => oa.sum_f64(values), calls);
  report(`sum ${count} floats through the facade (${backend})`, crossing / local, 'reduce() over the same array in JavaScript');
}

if (sink < 0) console.log(sink);
