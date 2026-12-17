// Answers every frame of a corpus written by conformance/frames.py and prints a digest of the responses.
//
// Usage: node frames.js <package dir> <expected backend> <corpus file>
//
// The digest is computed exactly as frames.py computes it, so the digests of the Python native module, the Node native module and the wasm module must all be equal. A frame that makes a backend throw, or return a response that does not start with a status byte, fails the run.
'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const oa = require(path.resolve(process.argv[2]));
if (oa.backend !== process.argv[3]) {
  console.error('backend is ' + oa.backend + ', expected ' + process.argv[3]);
  process.exit(1);
}

const data = fs.readFileSync(process.argv[4]);
const hasher = crypto.createHash('sha256');
let pos = 0;
let frames = 0;
while (pos < data.length) {
  const op = data.readUInt32LE(pos);
  const length = data.readUInt32LE(pos + 4);
  pos += 8;
  const request = Buffer.from(data.slice(pos, pos + length));
  pos += length;
  const response = Buffer.from(oa.rawCall(op, request));
  if (response.length < 1 || (response[0] !== 0 && response[0] !== 1)) {
    console.error('frame ' + frames + ': response does not start with a status byte');
    process.exit(1);
  }
  const prefix = Buffer.alloc(4);
  prefix.writeUInt32LE(response.length, 0);
  hasher.update(prefix);
  hasher.update(response);
  frames++;
}
console.log(hasher.digest('hex'));
