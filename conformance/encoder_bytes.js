// Prints, for each typed call of conformance/cases.json, the bytes the Node facade sends to the backend, or `none` when it refuses the call before sending.
//
// Usage: node encoder_bytes.js <package dir> [cases file]
//
// One line per case, in the order of the file. conformance/encoder_bytes.py prints the same lines for the Python facade, and encoder_parity.py compares them.
'use strict';

const fs = require('fs');
const path = require('path');
const Tagged = require('./tagged.js');
const { loadWithStub } = require('./stub_native.js');

let sent = null;
const oa = loadWithStub(process.argv[2], (op, payload) => {
  sent = Buffer.from(payload).toString('hex');
  return Buffer.from([0, 0]);
});
const cases = JSON.parse(fs.readFileSync(process.argv[3] || path.join(__dirname, 'cases.json'), 'utf8')).cases;
for (const testCase of cases) {
  if (!('op' in testCase)) continue;
  sent = null;
  try {
    oa[testCase.op](...testCase.args.map(Tagged.toValue));
  } catch (error) {
    // The stand-in answers null, which an integer function refuses; only what was sent matters here.
  }
  console.log(testCase.name + ' ' + (sent === null ? 'none' : sent));
}
