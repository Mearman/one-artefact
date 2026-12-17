// Runs conformance/cases.json against the generated Node facade.
//
// Usage: node run.js <directory containing the oa package> [expected backend]
//
// Exits 0 only when every case produced exactly the expected result and the backend is the one expected. The tagged value format is described in run.py.
'use strict';

const fs = require('fs');
const path = require('path');
const Tagged = require('./tagged.js');

const oa = require(path.resolve(process.argv[2]));
const expectedBackend = process.argv[3];
if (expectedBackend !== undefined && oa.backend !== expectedBackend) {
  console.log('FAIL backend is ' + oa.backend + ', expected ' + expectedBackend);
  process.exit(1);
}
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'cases.json'), 'utf8')).cases;
const failures = Tagged.run(oa, cases);
for (const line of failures) console.log(line);
console.log('node (' + oa.backend + ') ' + cases.length + ' cases, ' + failures.length + ' failed');
process.exit(failures.length ? 1 : 0);
