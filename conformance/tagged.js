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
      case 'm': return new Map(body.map(function (pair) { return [pair[0], toValue(pair[1])]; }));
      case 'repeat_bytes': return fromHex(body.hex.repeat(body.count));
      case 'repeat_string': return body.s.repeat(body.count);
      case 'repeat_list': return Array.from({ length: body.count }, function () { return toValue(body.item); });
      case 'mixed_floats': return Array.from({ length: body }, function (_, i) { return ((i % 7) + 1) * Math.pow(2, (i % 61) - 30); });
      case 'range_ints': return Array.from({ length: body }, function (_, i) { return BigInt(i); });
      case 'nested_map': { let value = new Map(); for (let i = 1; i < body; i++) value = new Map([['k', value]]); return value; }
      case 'nested': { let value = []; for (let i = 1; i < body; i++) value = [value]; return value; }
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
    if (value instanceof Map) return { m: Array.from(value, function (pair) { return [pair[0], toTagged(pair[1])]; }) };
    throw new TypeError('unsupported result');
  }

  // Runs every case against a facade, returning one line per failure.
  function run(oa, cases) {
    const failures = [];
    // Every result is kept with its tagged form and tagged again once all cases have run, so a result that still points into a buffer a later call overwrote (the native module's shared response buffer) shows as a change.
    const kept = [];
    for (const testCase of cases) {
      if (testCase.raw) {
        // A request sent as bytes: the error code in the response must be the code the schema gives the named error, which ties the core's codes to the schema.
        const head = (testCase.raw.hex.match(/../g) || []).map(function (pair) { return parseInt(pair, 16); });
        // A frame may end in a byte repeated `count` times, so a frame too large to write out stays small in the corpus.
        const fill = ((testCase.raw.fill || '').match(/../g) || []).map(function (pair) { return parseInt(pair, 16); });
        const repeated = (testCase.raw.count || 0) * fill.length;
        const bytes = new Uint8Array(head.length + repeated);
        bytes.set(head);
        for (let at = head.length; at < bytes.length; at += fill.length) bytes.set(fill, at);
        const reply = oa.rawCall(testCase.raw.op, bytes);
        if ('ok' in testCase.expect) {
          // A successful raw call is decoded with the facade's own decoder, which reaches wire forms no typed operation returns.
          // Decoded from a Buffer where there is one, which is then overwritten: a result that still pointed into it would change.
          const source = typeof Buffer !== 'undefined' ? Buffer.from(reply) : reply;
          const decoded = reply[0] === 0 ? oa.decodeResponse(source) : undefined;
          const first = decoded === undefined ? { unexpected: Array.from(reply.slice(0, 20)) } : { ok: toTagged(decoded) };
          source.fill(0);
          const got = decoded === undefined ? first : { ok: toTagged(decoded) };
          if (JSON.stringify(got) !== JSON.stringify(first)) failures.push('FAIL ' + testCase.name + ': the decoded result changed when its source buffer was overwritten');
          const want = { ok: toTagged(toValue(testCase.expect.ok)) };
          if (JSON.stringify(got) !== JSON.stringify(want)) failures.push('FAIL ' + testCase.name + ' got ' + JSON.stringify(got).slice(0, 120));
          continue;
        }
        // The whole 64-bit code is compared, so a code that differs from a schema code only above its low byte is not mistaken for it.
        const wellFormed = reply.length >= 15 && reply[0] === 1 && reply[1] === 7 && reply[6] === 3;
        const code = wellFormed ? new DataView(reply.buffer, reply.byteOffset, reply.length).getBigInt64(7, true).toString() : undefined;
        const got = code !== undefined && Object.prototype.hasOwnProperty.call(oa.errorNames, code) ? { error: oa.errorNames[code] } : { unexpected: Array.from(reply.slice(0, 20)) };
        if (JSON.stringify(got) !== JSON.stringify(testCase.expect)) {
          failures.push('FAIL ' + testCase.name + ' expected ' + JSON.stringify(testCase.expect) + ' got ' + JSON.stringify(got));
        }
        continue;
      }
      let actual;
      try {
        const value = oa[testCase.op].apply(null, testCase.args.map(toValue));
        actual = { ok: toTagged(value) };
        kept.push({ name: testCase.name, value: value, tagged: JSON.stringify(actual) });
      } catch (error) {
        // Only the two refusals a facade makes before the call count as a rejection; any other error is a defect and fails the run.
        if (error instanceof oa.OaError) actual = { error: error.name };
        else if (error instanceof TypeError) actual = { rejected: 'type' };
        else if (error instanceof RangeError) actual = { rejected: 'range' };
        else throw error;
      }
      const expected = 'ok' in testCase.expect ? { ok: toTagged(toValue(testCase.expect.ok)) } : testCase.expect;
      if (JSON.stringify(expected) !== JSON.stringify(actual)) {
        failures.push('FAIL ' + testCase.name + ' expected ' + JSON.stringify(expected).slice(0, 120) + ' got ' + JSON.stringify(actual).slice(0, 120));
      }
    }
    for (const item of kept) {
      if (JSON.stringify({ ok: toTagged(item.value) }) !== item.tagged) failures.push('FAIL ' + item.name + ': the result changed after a later call');
    }
    // An array whose iteration disagrees with its length is encoded as what it yields, so the count and the items on the wire always agree.
    const disagrees = [0n];
    disagrees[Symbol.iterator] = function* () { yield 1n; yield 2n; };
    if (JSON.stringify(toTagged(oa.echo(disagrees))) !== JSON.stringify(toTagged([1n, 2n]))) {
      failures.push('FAIL an array whose iteration disagrees with its length was not encoded consistently');
    }
    // An array whose iterator was removed has no items to read, as it has none for any other list.
    const noIterator = [1.5, 2.5];
    noIterator[Symbol.iterator] = undefined;
    for (const [label, call] of [['sum_f64', () => oa.sum_f64(noIterator)], ['echo', () => oa.echo(noIterator)]]) {
      let refused = false;
      try { call(); } catch (error) { refused = error instanceof TypeError; }
      if (!refused) failures.push('FAIL ' + label + ' accepted an array with no iterator');
    }
    // A Map is read through its iteration and counted from the items written, as an array is.
    class LyingMap extends Map {
      [Symbol.iterator]() { return [['x', 1n], ['y', 2n]][Symbol.iterator](); }
    }
    const lyingMap = new LyingMap([['a', 2n]]);
    if (JSON.stringify(toTagged(oa.echo(lyingMap))) !== JSON.stringify(toTagged(new Map([['x', 1n], ['y', 2n]])))) {
      failures.push('FAIL a Map whose iteration disagrees with its contents was not encoded consistently');
    }
    // JavaScript has values Python has not: undefined and an array hole are written as null, as docs/wire-format.md says.
    if (oa.echo(undefined) !== null) failures.push('FAIL undefined was not written as null');
    // eslint-disable-next-line no-sparse-arrays
    const holey = oa.echo([1n, , 2n]);
    if (holey.length !== 3 || holey[0] !== 1n || holey[1] !== null || holey[2] !== 2n) failures.push('FAIL an array hole was not written as null');
    // A typed list is counted from the items written, and a typed byte parameter takes only a Uint8Array.
    class LyingList extends Array {
      get length() { return 1; }
      set length(_) {}
      [Symbol.iterator]() { return ['a', 'b', 'c'][Symbol.iterator](); }
    }
    const lyingList = new LyingList();
    if (oa.concat(lyingList) !== 'abc') failures.push('FAIL a list whose iteration disagrees with its length was not encoded consistently');
    for (const [label, view] of [['an Int8Array', new Int8Array(1)], ['a Uint8ClampedArray', new Uint8ClampedArray(1)]]) {
      let refused = false;
      try { oa.checksum(view); } catch (error) { refused = error instanceof TypeError; }
      if (!refused) failures.push('FAIL ' + label + ' was accepted as bytes');
    }
    // A byte parameter that is a view with a non-zero offset is sent as the bytes the view covers, not the bytes at the start of its buffer, and a typed list takes only an array, as the Python facade takes only a list or tuple.
    if (oa.checksum(new Uint8Array([9, 9, 1, 2]).subarray(2)) !== oa.checksum(new Uint8Array([1, 2]))) {
      failures.push('FAIL a byte view with a non-zero offset was not sent as the bytes it covers');
    }
    let setRefused = false;
    try { oa.concat(new Set(['a', 'b'])); } catch (error) { setRefused = error instanceof TypeError; }
    if (!setRefused) failures.push('FAIL a Set was accepted as a typed list');
    // A typed array whose own `length` disagrees with its bytes is encoded as the bytes it holds, and a float array whose indices disagree with its iterator is checked and written as the same items.
    class Lying extends Uint8Array {
      get length() { return 2; }
    }
    const lying = new Lying(5);
    lying.set([1, 2, 3, 4, 5]);
    if (JSON.stringify(toTagged(oa.echo(lying))) !== JSON.stringify(toTagged(new Uint8Array([1, 2, 3, 4, 5])))) {
      failures.push('FAIL a typed array with its own length was not encoded as the bytes it holds');
    }
    const floats = [1.5, 2.5];
    floats[Symbol.iterator] = function* () { yield 100; };
    if (oa.sum_f64(floats) !== 100 || JSON.stringify(toTagged(oa.echo(floats))) !== JSON.stringify(toTagged([100]))) {
      failures.push('FAIL a float array whose indices disagree with its iterator was not read as one list of items');
    }
    return failures;
  }

  return { toValue: toValue, toTagged: toTagged, run: run };
});
