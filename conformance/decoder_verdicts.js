// Prints one character per frame of a corpus: `o` when the Node facade's response decoder accepts the frame as a value, otherwise the code of the error it raises.
//
// Usage: node decoder_verdicts.js <package dir> <corpus file> The frames are those of conformance/frames.py, each given to the decoder after a success status byte, which is how the facade reads a successful response.
'use strict';

const fs = require('fs');
const path = require('path');

const oa = require(path.resolve(process.argv[2]));
const data = fs.readFileSync(process.argv[3]);
let pos = 0;
let verdicts = '';
while (pos < data.length) {
  const length = data.readUInt32LE(pos + 4);
  pos += 8;
  const body = Buffer.concat([Buffer.from([0]), data.subarray(pos, pos + length)]);
  pos += length;
  try {
    oa.decodeResponse(new Uint8Array(body));
    verdicts += 'o';
  } catch (error) {
    verdicts += typeof error.code === 'number' ? String(error.code) : 'x';
  }
}
console.log(verdicts);
