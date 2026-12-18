// Measures which of the wasm lowering passes and flags an engine needs: the module is lowered with each pass left out in turn, and each result is compiled with `new WebAssembly.Module`.
//
// Usage:
//   node lowering_passes.js produce <unlowered .wasm> <directory>   writes one module per left-out pass (needs wasm-opt from Binaryen on PATH)
//   node lowering_passes.js check <directory> [--expect-required <pass>[,<pass>...]]   compiles each module on this Node
// The two steps are separate so that the version-pair jobs, which run old Node versions that Binaryen's own tools may not support, only compile modules that the build job produced. `check` prints, per pass, whether the module still compiles without it. With --expect-required it exits 1 unless the set of passes whose removal breaks compilation is exactly the one named, which is what decision 0003 states for the oldest Node.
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

if (mode === 'produce') {
  fs.mkdirSync(second, { recursive: true });
  for (const left of Object.keys(PASSES)) {
    const args = [first, '-O3', ...Object.keys(PASSES).filter((name) => name !== left).map((name) => PASSES[name]), '-o', path.join(second, 'without-' + left + '.wasm')];
    // On Windows wasm-opt is a .cmd shim, which only a shell runs, and a shell joins the arguments without quoting them.
    const windows = process.platform === 'win32';
    const run = childProcess.spawnSync('wasm-opt', windows ? args.map((argument) => '"' + argument + '"') : args, { encoding: 'utf8', shell: windows });
    if (run.status !== 0) {
      console.error('wasm-opt failed without the ' + left + ' pass: ' + (run.stderr || String(run.error)).split('\n')[0]);
      process.exit(1);
    }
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
  if (expected !== undefined && JSON.stringify(required) !== JSON.stringify(expected)) {
    console.error('expected the required passes to be: ' + (expected.join(', ') || 'none'));
    process.exit(1);
  }
} else {
  console.error('usage: lowering_passes.js produce <unlowered .wasm> <directory> | check <directory> [--expect-required <passes>]');
  process.exit(2);
}
