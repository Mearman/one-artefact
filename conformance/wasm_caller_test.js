// Checks the wasm adapter against a stand-in instance whose addresses lie above 2 GiB.
//
// A wasm i32 reaches JavaScript as a signed number, so an address at or above 2 GiB arrives negative. The adapter must read it as unsigned; with a real instance this needs a payload of over a gigabyte, so the instance is faked: it returns the signed form of fixed high addresses over a sparse buffer, which the operating system does not back until it is touched.
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');

const source = fs.readFileSync(path.join(__dirname, '..', 'gen', 'templates', 'wasm-call.js.tmpl'), 'utf8').replace('@@SCHEMA_DIGEST@@', '0');
// The adapter shares the codec's scope in the generated facade, where typedArrayLength is defined; the test supplies the same definition.
const prelude = "const typedArrayLength = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(Uint8Array.prototype), 'length').get;\n";
const { wasmCaller, recoveringCaller } = new Function(prelude + source + '\nreturn { wasmCaller, recoveringCaller };')();

const HIGH = 0x80000000;
const memory = { buffer: new ArrayBuffer(HIGH + 0x4000) };
const view = new Uint8Array(memory.buffer);
const inAddress = HIGH + 0x100;
const outAddress = HIGH + 0x2000;
view.set([9, 8, 7], outAddress);

const freed = [];
const instanceExports = {
  memory,
  oa_alloc: () => inAddress | 0,
  oa_call: () => outAddress | 0,
  oa_result_len: () => 3,
  oa_free: (ptr, len) => freed.push([ptr >>> 0, len]),
};

const call = wasmCaller(instanceExports);
const response = call(0, new Uint8Array([1, 2, 3, 4]));
assert.deepStrictEqual(Array.from(response), [9, 8, 7]);
assert.deepStrictEqual(Array.from(view.subarray(inAddress, inAddress + 4)), [1, 2, 3, 4]);
assert.deepStrictEqual(freed, [[inAddress, 4], [outAddress, 3]]);
console.log('wasm adapter reads addresses above 2 GiB as unsigned');

// A trap discards the instance: the call that trapped still throws, and the next call runs on a fresh one.
let instances = 0;
const recovering = recoveringCaller(() => {
  const generation = ++instances;
  return {
    memory: { buffer: new ArrayBuffer(64) },
    oa_alloc: () => 0,
    oa_call: () => {
      if (generation === 1) throw new WebAssembly.RuntimeError('unreachable');
      return 8;
    },
    oa_result_len: () => 0,
    oa_free: () => {},
  };
});
assert.throws(() => recovering(0, new Uint8Array(1)), WebAssembly.RuntimeError);
assert.strictEqual(instances, 2);
recovering(0, new Uint8Array(1));
assert.strictEqual(instances, 2);
console.log('wasm adapter replaces its instance after a trap');

// Running out of call stack inside wasm, and a failed allocation, reach JavaScript as a RangeError and leave memory held in the instance, so they replace it as a trap does.
let generations = 0;
const stackBound = recoveringCaller(() => {
  const generation = ++generations;
  return {
    memory: { buffer: new ArrayBuffer(64) },
    oa_alloc: () => 0,
    oa_call: () => {
      if (generation === 1) throw new RangeError('Maximum call stack size exceeded');
      return 8;
    },
    oa_result_len: () => 0,
    oa_free: () => {},
  };
});
assert.throws(() => stackBound(0, new Uint8Array(1)), RangeError);
assert.strictEqual(generations, 2);
console.log('wasm adapter replaces its instance after running out of stack');
