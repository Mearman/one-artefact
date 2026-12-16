// Converts between the tagged JSON of conformance/cases.json (described in run.py) and JavaScript values. It runs unchanged in Node and in a browser.
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Tagged = factory();
})(this, function () {
  'use strict';

  function fromHex(hex) {
    const bytes = new Uint8Array(hex.length / 2);
    for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(hex.slice(2 * i, 2 * i + 2), 16);
    return bytes;
  }

  function toHex(bytes) {
    let hex = '';
    for (let i = 0; i < bytes.length; i++) hex += (bytes[i] < 16 ? '0' : '') + bytes[i].toString(16);
    return hex;
  }

  function toValue(tagged) {
    if (tagged === null || typeof tagged === 'boolean') return tagged;
    const tag = Object.keys(tagged)[0];
    const body = tagged[tag];
    switch (tag) {
      case 'i': return BigInt(body);
      case 'f': return typeof body === 'string' ? { nan: NaN, inf: Infinity, '-inf': -Infinity, '-0': -0 }[body] : body;
      case 's': return body;
      case 'b': return fromHex(body);
      case 'l': return body.map(toValue);
      case 'm': {
        const result = {};
        for (const key of Object.keys(body)) result[key] = toValue(body[key]);
        return result;
      }
      case 'repeat_bytes': return fromHex(body.hex.repeat(body.count));
      case 'range_ints': return Array.from({ length: body }, function (_, i) { return BigInt(i); });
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
    if (value instanceof Uint8Array) return { b: toHex(value) };
    if (Array.isArray(value)) return { l: value.map(toTagged) };
    const result = {};
    for (const key of Object.keys(value)) result[key] = toTagged(value[key]);
    return { m: result };
  }

  // Runs every case against a facade, returning one line per failure.
  function run(oa, cases) {
    const failures = [];
    for (const testCase of cases) {
      let actual;
      try {
        actual = { ok: toTagged(oa[testCase.op].apply(null, testCase.args.map(toValue))) };
      } catch (error) {
        if (!(error instanceof oa.OaError)) throw error;
        actual = { error: error.name };
      }
      const expected = 'ok' in testCase.expect ? { ok: toTagged(toValue(testCase.expect.ok)) } : testCase.expect;
      if (JSON.stringify(expected) !== JSON.stringify(actual)) {
        failures.push('FAIL ' + testCase.name + ' expected ' + JSON.stringify(expected).slice(0, 120) + ' got ' + JSON.stringify(actual).slice(0, 120));
      }
    }
    return failures;
  }

  return { toValue: toValue, toTagged: toTagged, run: run };
});
