// Loads the generated Node facade with a stand-in native module, so a check can choose the bytes the backend answers with and see the bytes the facade sent.
//
// loadWithStub(dist, call) where `call(op, payload)` returns the response bytes; the stand-in writes them into the facade's output buffer.
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

function loadWithStub(dist, call) {
  const source = fs.readFileSync(path.join(path.resolve(dist), 'index.js'), 'utf8');
  const standIn = {
    call(op, payload, out) {
      const response = call(op, payload);
      out.set(response);
      return response.length;
    },
  };
  const module = { exports: {} };
  const localRequire = (name) => (name === './_oa_native.node' ? standIn : require(name));
  const run = vm.runInThisContext('(function (exports, require, module, __dirname) {' + source + '\n})', { filename: path.join(path.resolve(dist), 'index.js') });
  const previous = process.env.OA_BACKEND;
  process.env.OA_BACKEND = 'native';
  try {
    run(module.exports, localRequire, module, path.resolve(dist));
  } finally {
    if (previous === undefined) delete process.env.OA_BACKEND;
    else process.env.OA_BACKEND = previous;
  }
  return module.exports;
}

module.exports = { loadWithStub };
