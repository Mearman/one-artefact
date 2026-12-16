// Checks the Node facade's integer functions against responses a faulty backend could produce.
//
// Usage: node integer_path_test.js <package dir>
// The real core always answers an integer operation with exactly ten bytes, so the check loads the generated facade with a stand-in native module that answers with chosen bytes. The facade must refuse a truncated response, a response with trailing bytes and a response of another type as Malformed, as the Python facade does, and never read bytes left in its shared buffer by an earlier call.
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const dist = path.resolve(process.argv[2]);
const source = fs.readFileSync(path.join(dist, 'index.js'), 'utf8');

function load(answer) {
  const stand_in = {
    call(op, payload, out) {
      const response = answer();
      out.set(response);
      return response.length;
    },
  };
  const module = { exports: {} };
  const localRequire = (name) => (name === './_oa_native.node' ? stand_in : require(name));
  const run = vm.runInThisContext('(function (exports, require, module, __dirname) {' + source + '\n})', { filename: path.join(dist, 'index.js') });
  const previous = process.env.OA_BACKEND;
  process.env.OA_BACKEND = 'native';
  try {
    run(module.exports, localRequire, module, dist);
  } finally {
    if (previous === undefined) delete process.env.OA_BACKEND;
    else process.env.OA_BACKEND = previous;
  }
  return module.exports;
}

function ok(value) {
  const response = Buffer.alloc(10);
  response[0] = 0;
  response[1] = 3;
  response.writeBigInt64LE(value, 2);
  return response;
}

const cases = [
  ['a well-formed response', () => ok(5n), 5n],
  ['a truncated response', () => Buffer.from([0, 3, 5]), 'Malformed'],
  ['a response with trailing bytes', () => Buffer.concat([ok(5n), Buffer.from([0])]), 'Malformed'],
  ['a response of another type', () => Buffer.concat([Buffer.from([0, 5]), Buffer.alloc(8)]), 'Malformed'],
  ['an error response with trailing bytes', () => Buffer.concat([Buffer.from([1, 7, 2, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0, 5, 0, 0, 0, 0]), Buffer.from([0])]), 'Malformed'],
];

let failed = 0;
for (const [label, answer, expected] of cases) {
  const oa = load(answer);
  let got;
  try {
    got = oa.add(2n, 3n);
  } catch (error) {
    got = error.constructor.name;
  }
  if (got !== expected) {
    failed++;
    console.error('FAIL ' + label + ': expected ' + String(expected) + ', got ' + String(got));
  }
}
if (failed > 0) process.exit(1);
console.log('integer path: refuses responses that are not exactly an integer');
