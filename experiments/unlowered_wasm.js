// Shows what the wasm lowering is for: the compiler's own output uses instructions later than the original feature set, which an older engine refuses, and the lowered module compiles.
//
// Usage: node unlowered_wasm.js <unlowered .wasm> <lowered .wasm> [--expect-refusal]
// It prints whether each module compiles on this Node. With --expect-refusal it exits 1 unless the unlowered module is refused and the lowered one compiles, which is what the oldest supported Node must do.
'use strict';

const fs = require('fs');

function compiles(file) {
  try {
    new WebAssembly.Module(fs.readFileSync(file));
    return true;
  } catch (error) {
    console.log(file + ': ' + error.message.split('\n')[0]);
    return false;
  }
}

const [unlowered, lowered] = [compiles(process.argv[2]), compiles(process.argv[3])];
console.log('unlowered module compiles: ' + unlowered + '; lowered module compiles: ' + lowered);
if (!lowered) process.exit(1);
if (process.argv.includes('--expect-refusal') && unlowered) {
  console.error('the unlowered module compiled on a Node expected to refuse it');
  process.exit(1);
}
