// The Node half of result_types_test.py: a stand-in backend answers chosen bytes, and the facade must decode a response of the declared type and refuse one of another type as Malformed.
//
// Usage: node result_types_test.js <generated Node package directory> <JSON of the responses, as hex>
'use strict';

const { loadWithStub } = require('./stub_native');

const responses = JSON.parse(process.argv[3]);
let failed = 0;

function run(label, call, hex, expect) {
  let got;
  try {
    got = call(loadWithStub(process.argv[2], () => Buffer.from(hex, 'hex')));
  } catch (error) {
    got = error.constructor.name;
  }
  const same = JSON.stringify(Array.isArray(got) || got instanceof Uint8Array ? Array.from(got) : got) === JSON.stringify(expect);
  if (!same) {
    failed++;
    console.error('FAIL node ' + label + ': expected ' + JSON.stringify(expect) + ', got ' + JSON.stringify(got instanceof Uint8Array ? Array.from(got) : got));
  }
}

run('bytes result', (oa) => oa.bytes_back(new Uint8Array([1])), responses.ok.bytes_back, [1, 2]);
run('list result', (oa) => oa.strings_back(['x']), responses.ok.strings_back, ['a', 'bc']);
for (const hex of responses.wrong.bytes_back) run('bytes_back answered with another type', (oa) => oa.bytes_back(new Uint8Array([1])), hex, 'Malformed');
for (const hex of responses.wrong.strings_back) run('strings_back answered with another type', (oa) => oa.strings_back(['x']), hex, 'Malformed');
// The facades word each refusal the same way, and a bound of the facade's own (a map declaring more entries than the bytes left could hold) names the count, not a truncation partway through.
for (const [label, hex, message] of responses.messages) {
  try {
    loadWithStub(process.argv[2], () => Buffer.from(hex, 'hex')).chunks([new Uint8Array([1])], 'y');
    failed++;
    console.error('FAIL node ' + label + ': the response was accepted');
  } catch (error) {
    if (!String(error.message).includes(message)) {
      failed++;
      console.error('FAIL node ' + label + ': expected a message containing ' + JSON.stringify(message) + ', got ' + JSON.stringify(String(error.message)));
    }
  }
}
process.exit(failed > 0 ? 1 : 0);
