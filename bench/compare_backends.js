// Compares the native and wasm backends of the Node facade inside one process, so each figure is the cost on wasm divided by the cost on native for the same call, with the baseline and the clock cancelling.
//
// Usage: node compare_backends.js <directory containing the oa package>
//
// bench.js divides each backend by a baseline measured in its own process, which leaves the two columns exposed to differences between processes. Here both facades are loaded side by side (the facade picks its backend from OA_BACKEND when it is first required), the two calls of a pair are timed back to back in alternation, and the figure is the median over rounds of the ratio within a round.
'use strict';

const path = require('path');

const ROUNDS = 9;
const directory = path.resolve(process.argv[2]);

function load(backend) {
  process.env.OA_BACKEND = backend;
  delete require.cache[require.resolve(directory)];
  for (const key of Object.keys(require.cache)) {
    if (key.startsWith(directory + path.sep)) delete require.cache[key];
  }
  const facade = require(directory);
  if (facade.backend !== backend) throw new Error('compare_backends: asked for ' + backend + ' and got ' + facade.backend);
  return facade;
}

const native = load('native');
const wasm = load('wasm');

let sink = 0;
let timers = 0;
// A fresh copy of the loop for every timing, so no timing inherits an optimisation made for another callback.
function timeOf(fn, calls) {
  const loop = new Function('now', `/* paired timer ${timers++} */ return function (fn, calls) { const start = now(); for (let i = 0; i < calls; i++) fn(); return Number(now() - start) / calls; };`)(process.hrtime.bigint);
  return loop(() => {
    sink += fn() === undefined ? 0 : 1;
  }, calls);
}

function median(values) {
  const sorted = values.slice().sort((a, b) => a - b);
  return sorted[sorted.length >> 1];
}

// The order of the two timings alternates every round, so garbage left by one loop is paid by each backend in turn. The same call timed against itself gives the figure the method returns for two identical backends: a row whose wasm-over-native ratio does not stand clear of its own same-backend ratio cannot tell the backends apart.
function pair(name, nativeCall, wasmCall, calls) {
  const ratios = [];
  const same = [];
  for (let round = 0; round < ROUNDS; round++) {
    let n;
    let w;
    if (round % 2 === 0) {
      n = timeOf(nativeCall, calls);
      w = timeOf(wasmCall, calls);
    } else {
      w = timeOf(wasmCall, calls);
      n = timeOf(nativeCall, calls);
    }
    ratios.push(w / n);
    const first = timeOf(nativeCall, calls);
    const second = timeOf(nativeCall, calls);
    same.push(second / first);
  }
  console.log(`${name.padEnd(46)} ${median(ratios).toFixed(2).padStart(7)} x  (range ${Math.min(...ratios).toFixed(2)} to ${Math.max(...ratios).toFixed(2)}; same backend twice ${median(same).toFixed(2)} x, range ${Math.min(...same).toFixed(2)} to ${Math.max(...same).toFixed(2)})`);
}

console.log('# wasm cost divided by native cost, one process, paired rounds in alternating order, each beside the same backend timed against itself');
const xs = Array.from({ length: 1024 }, (_, i) => BigInt(i * 7919 + 1));
const ys = Array.from({ length: 1024 }, (_, i) => BigInt(i * 104729 + 3));
let k = 0;
pair('generated facade add', () => native.add(xs[k & 1023], ys[k++ & 1023]), () => wasm.add(xs[k & 1023], ys[k++ & 1023]), 100000);

for (const size of [1 << 10, 1 << 16, 1 << 22]) {
  const data = new Uint8Array(size).map((_, i) => i & 255);
  const calls = size < 1 << 20 ? 200 : 20;
  pair(`echo ${size} bytes`, () => native.echo(data), () => wasm.echo(data), calls);
}
for (const count of [1000, 100000]) {
  const floats = Array.from({ length: count }, (_, i) => i * 0.5);
  pair(`sum ${count} floats`, () => native.sum_f64(floats), () => wasm.sum_f64(floats), count < 10000 ? 2000 : 40);
}

// The two ways of returning a response from the native call, in one process: the caller-owned buffer against a new Buffer per call.
const addon = require(path.join(directory, '_oa_native.node'));
const frame = Buffer.from([7, 2, 0, 0, 0, 3, 2, 0, 0, 0, 0, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0]);
const out = Buffer.alloc(65536);
console.log('# new Buffer cost divided by caller-owned buffer cost, native, raw call');
pair('raw call', () => addon.call(0, frame, out), () => addon.call(0, frame), 100000);
