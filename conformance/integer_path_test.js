// Checks the Node facade's integer functions against responses a faulty backend could produce.
//
// Usage: node integer_path_test.js <package dir>
// The real core always answers an integer operation with exactly ten bytes, so the check loads the generated facade with a stand-in native module that answers with chosen bytes. The facade must refuse a truncated response, a response with trailing bytes and a response of another type as Malformed, as the Python facade does, and never read bytes left in its shared buffer by an earlier call.
'use strict';

const { loadWithStub } = require('./stub_native.js');

const dist = process.argv[2];

function load(answer) {
  return loadWithStub(dist, () => answer());
}

function ok(value) {
  const response = Buffer.alloc(10);
  response[0] = 0;
  response[1] = 3;
  // A DataView and not Buffer.writeBigInt64LE, which Node 10.4 lacks.
  new DataView(response.buffer, response.byteOffset, response.byteLength).setBigInt64(2, value, true);
  return response;
}

const int64 = (n) => { const b = Buffer.alloc(9); b[0] = 3; new DataView(b.buffer, b.byteOffset, 9).setBigInt64(1, n, true); return b; };
const text = (s) => Buffer.concat([Buffer.from([5, s.length, 0, 0, 0]), Buffer.from(s)]);
const pair = (first, second) => Buffer.concat([Buffer.from([7, 2, 0, 0, 0]), first, second]);
const cases = [
  ['a status byte alone', () => Buffer.from([0]), 'Malformed'],
  ['an unknown status byte', () => Buffer.concat([Buffer.from([2]), pair(int64(3n), text('abc'))]), 'Malformed'],
  ['an error response whose message is bytes', () => Buffer.concat([Buffer.from([1]), pair(int64(3n), Buffer.from([6, 3, 0, 0, 0, 97, 98, 99]))]), 'Malformed'],
  ['an error response whose code is a string', () => Buffer.concat([Buffer.from([1]), pair(text('x'), text('abc'))]), 'Malformed'],
  ['an error response whose code is exactly 2^53', () => Buffer.concat([Buffer.from([1]), pair(int64(2n ** 53n), text('abc'))]), 'Malformed'],
  ['an error response whose code is past 2^53', () => Buffer.concat([Buffer.from([1]), pair(int64(2n ** 53n + 1n), text('abc'))]), 'Malformed'],
  ['an error response whose code is exactly -2^53', () => Buffer.concat([Buffer.from([1]), pair(int64(-(2n ** 53n)), text('abc'))]), 'Malformed'],
  ['an error response whose code is past -2^53', () => Buffer.concat([Buffer.from([1]), pair(int64(-(2n ** 53n) - 1n), text('abc'))]), 'Malformed'],
  ['a well-formed response', () => ok(5n), 5n],
  ['a truncated response', () => Buffer.from([0, 3, 5]), 'Malformed'],
  ['a response with trailing bytes', () => Buffer.concat([ok(5n), Buffer.from([0])]), 'Malformed'],
  ['a response of another type', () => Buffer.concat([Buffer.from([0, 5]), Buffer.alloc(8)]), 'Malformed'],
  ['an empty response', () => Buffer.alloc(0), 'Malformed'],
  ['an error response whose value is not a code and a message', () => Buffer.from([1, 0]), 'Malformed'],
  ['an error response with trailing bytes', () => Buffer.concat([Buffer.from([1, 7, 2, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0, 5, 0, 0, 0, 0]), Buffer.from([0])]), 'Malformed'],
];

let failed = 0;
for (const [path, call] of [['integer', (oa) => oa.add(2n, 3n)], ['generic', (oa) => oa.echo(null)]]) {
  for (const [label, answer, expected] of cases) {
    // The generic path has no integer to return from the well-formed response.
    if (path === 'generic' && typeof expected !== 'string') continue;
    const oa = load(answer);
    let got;
    try {
      got = call(oa);
    } catch (error) {
      got = error.constructor.name;
    }
    if (got !== expected) {
      failed++;
      console.error('FAIL ' + path + ' path, ' + label + ': expected ' + String(expected) + ', got ' + String(got));
    }
  }
}
// A result of another type than the schema declares for the operation, which a backend from another build would send.
const typed = [
  ['concat answered with an integer', (oa) => oa.concat(['a']), () => ok(7n)],
  ['sum_f64 answered with a string', (oa) => oa.sum_f64([1]), () => Buffer.concat([Buffer.from([0]), text('z')])],
  ['checksum answered with a string', (oa) => oa.checksum(new Uint8Array([1])), () => Buffer.concat([Buffer.from([0]), text('z')])],
  ['concat answered with a list of integers', (oa) => oa.concat(['a']), () => Buffer.concat([Buffer.from([0, 7, 1, 0, 0, 0]), int64(1n)])],
];
for (const [label, call, answer] of typed) {
  let got;
  try {
    got = call(load(answer));
  } catch (error) {
    got = error.constructor.name;
  }
  if (got !== 'Malformed') {
    failed++;
    console.error('FAIL typed path, ' + label + ': expected Malformed, got ' + String(got));
  }
}
if (failed > 0) process.exit(1);
console.log('faulty backend: the integer and generic paths refuse a response that is not what the core would answer');
