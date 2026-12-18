// Measures which of the wasm lowering passes and flags an engine needs: the module is lowered with each pass left out in turn, and each result is compiled with `new WebAssembly.Module`.
//
// Usage:
//   node lowering_passes.js produce <unlowered .wasm> <directory>   writes one module per left-out pass, and one rewritten by wasm-opt with no lowering pass at all (needs wasm-opt from Binaryen on PATH)
//   node lowering_passes.js check <directory> [--expect-required <pass>[,<pass>...]] [--expect-rewrite-only compiles|refused]   compiles each module on this Node
// The two steps are separate so that the version-pair jobs, which run old Node versions that Binaryen's own tools may not support, only compile modules that the build job produced. `check` prints, per pass, whether the module still compiles without it. With --expect-required it exits 1 unless the set of passes whose removal breaks compilation is exactly the one named, which is what decision 0003 states for the oldest Node. With --expect-rewrite-only it exits 1 unless the module that wasm-opt rewrote with no lowering pass behaves as named: on an engine that refuses only the compiler's encoding of indirect calls the plain rewrite is enough, and on the oldest Node it is not.
'use strict';

const childProcess = require('child_process');
const fs = require('fs');
const path = require('path');

const PASSES = {
  'memory-copy-fill': '--llvm-memory-copy-fill-lowering',
  signext: '--signext-lowering',
  'nontrapping-fptoint': '--llvm-nontrapping-fptoint-lowering',
  'mvp-features': '--mvp-features',
};

const [mode, first, second] = process.argv.slice(2);

// On Windows wasm-opt is a .cmd shim, which only a shell runs, and a shell joins the arguments without quoting them.
function wasmOpt(args, label) {
  const windows = process.platform === 'win32';
  const run = childProcess.spawnSync('wasm-opt', windows ? args.map((argument) => '"' + argument + '"') : args, { encoding: 'utf8', shell: windows });
  if (run.status !== 0) {
    console.error('wasm-opt failed for ' + label + ': ' + (run.stderr || String(run.error)).split('\n')[0]);
    process.exit(1);
  }
}

if (mode === 'produce') {
  fs.mkdirSync(second, { recursive: true });
  wasmOpt([first, '-o', path.join(second, 'rewrite-only.wasm')], 'the rewrite with no lowering pass');
  for (const left of Object.keys(PASSES)) {
    const args = [first, '-O3', ...Object.keys(PASSES).filter((name) => name !== left).map((name) => PASSES[name]), '-o', path.join(second, 'without-' + left + '.wasm')];
    wasmOpt(args, 'the build without the ' + left + ' pass');
  }
} else if (mode === 'check') {
  const expectIndex = process.argv.indexOf('--expect-required');
  const expected = expectIndex === -1 ? undefined : process.argv[expectIndex + 1].split(',').filter(Boolean).sort();
  const required = [];
  for (const left of Object.keys(PASSES)) {
    try {
      new WebAssembly.Module(fs.readFileSync(path.join(first, 'without-' + left + '.wasm')));
      console.log(left + ': the module compiles without it');
    } catch (error) {
      console.log(left + ': the module does not compile without it (' + error.message.split('\n')[0] + ')');
      required.push(left);
    }
  }
  required.sort();
  console.log('passes this Node needs: ' + (required.join(', ') || 'none'));
  let rewriteOnly = 'compiles';
  try {
    new WebAssembly.Module(fs.readFileSync(path.join(first, 'rewrite-only.wasm')));
  } catch (error) {
    rewriteOnly = 'refused';
    console.log('rewrite-only: ' + error.message.split('\n')[0]);
  }
  console.log('the module rewritten with no lowering pass: ' + rewriteOnly);
  const rewriteIndex = process.argv.indexOf('--expect-rewrite-only');
  if (rewriteIndex !== -1 && process.argv[rewriteIndex + 1] !== rewriteOnly) {
    console.error('expected the module rewritten with no lowering pass to be ' + process.argv[rewriteIndex + 1]);
    process.exit(1);
  }
  if (expected !== undefined && JSON.stringify(required) !== JSON.stringify(expected)) {
    console.error('expected the required passes to be: ' + (expected.join(', ') || 'none'));
    process.exit(1);
  }
} else {
  console.error('usage: lowering_passes.js produce <unlowered .wasm> <directory> | check <directory> [--expect-required <passes>]');
  process.exit(2);
}
