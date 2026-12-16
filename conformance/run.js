// Runs conformance/cases.json against the generated Node facade.
//
// Usage: node run.js <directory containing the oa package> [expected backend] Exits 0 only when every case produced exactly the expected result and the backend is the one expected. The tagged value format is described in run.py.
'use strict';

const fs = require('fs');
const path = require('path');

function toValue(tagged) {
  if (tagged === null || typeof tagged === 'boolean') return tagged;
  const tag = Object.keys(tagged)[0];
  const body = tagged[tag];
  switch (tag) {
    case 'i': return BigInt(body);
    case 'f': return typeof body === 'string' ? { nan: NaN, inf: Infinity, '-inf': -Infinity, '-0': -0 }[body] : body;
    case 's': return body;
    case 'b': return new Uint8Array(Buffer.from(body, 'hex'));
    case 'l': return body.map(toValue);
    case 'm': {
      const result = {};
      for (const key of Object.keys(body)) result[key] = toValue(body[key]);
      return result;
    }
    case 'repeat_bytes': return new Uint8Array(Buffer.from(body.hex.repeat(body.count), 'hex'));
    case 'range_ints': return Array.from({ length: body }, (_, i) => BigInt(i));
    default: throw new Error('unknown tag ' + tag);
  }
}

function toTagged(value) {
  if (value === null || typeof value === 'boolean') return value;
  if (typeof value === 'bigint') return { i: value.toString() };
  if (typeof value === 'number') {
    if (Number.isNaN(value)) return { f: 'nan' };
    if (!Number.isFinite(value)) return { f: value > 0 ? 'inf' : '-inf' };
    if (Object.is(value, -0)) return { f: '-0' };
    return { f: value };
  }
  if (typeof value === 'string') return { s: value };
  if (value instanceof Uint8Array) return { b: Buffer.from(value).toString('hex') };
  if (Array.isArray(value)) return { l: value.map(toTagged) };
  const result = {};
  for (const key of Object.keys(value)) result[key] = toTagged(value[key]);
  return { m: result };
}

function same(expected, actual) {
  return JSON.stringify(expected) === JSON.stringify(actual);
}

const oa = require(path.resolve(process.argv[2]));
const expectedBackend = process.argv[3];
if (expectedBackend !== undefined && oa.backend !== expectedBackend) {
  console.log('FAIL backend is ' + oa.backend + ', expected ' + expectedBackend);
  process.exit(1);
}
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'cases.json'), 'utf8')).cases;
let failures = 0;
for (const testCase of cases) {
  let actual;
  try {
    actual = { ok: toTagged(oa[testCase.op](...testCase.args.map(toValue))) };
  } catch (error) {
    if (!(error instanceof oa.OaError)) throw error;
    actual = { error: error.name };
  }
  const expected = 'ok' in testCase.expect ? { ok: toTagged(toValue(testCase.expect.ok)) } : testCase.expect;
  if (!same(expected, actual)) {
    failures++;
    console.log('FAIL', testCase.name, 'expected', JSON.stringify(expected).slice(0, 120), 'got', JSON.stringify(actual).slice(0, 120));
  }
}
console.log('node (' + oa.backend + ') ' + cases.length + ' cases, ' + failures + ' failed');
process.exit(failures ? 1 : 0);
