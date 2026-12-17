// Prints one line per frame of a corpus: `o <digest>` when the Node facade's response decoder accepts the frame, where the digest is of the canonical form of the value it decoded, otherwise the code of the error it raises.
//
// Usage: node decoder_verdicts.js <package dir> <corpus file>
//
// The frames are those of conformance/frames.py, each given to the decoder after a success status byte, which is how the facade reads a successful response. conformance/decoder_parity.py computes the same lines for the Python facade; the canonical form is defined there.
'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const oa = require(path.resolve(process.argv[2]));

const scratch = new DataView(new ArrayBuffer(8));
function hex(bytes) {
  return Buffer.from(bytes).toString('hex');
}

function canon(value, out) {
  if (value === null) out.push('n');
  else if (value === false) out.push('f');
  else if (value === true) out.push('t');
  else if (typeof value === 'bigint') out.push('i' + value.toString() + ';');
  else if (typeof value === 'number') {
    if (Number.isNaN(value)) scratch.setUint32(0, 0x7ff80000), scratch.setUint32(4, 0);
    else scratch.setFloat64(0, value);
    out.push('d' + hex(new Uint8Array(scratch.buffer)) + ';');
  } else if (typeof value === 'string') out.push('s' + hex(Buffer.from(value, 'utf8')) + ';');
  else if (value instanceof Uint8Array) out.push('b' + hex(value) + ';');
  else if (Array.isArray(value)) {
    out.push('[');
    for (const item of value) canon(item, out);
    out.push(']');
  } else if (value instanceof Map) {
    out.push('{');
    for (const [key, item] of value) {
      out.push('s' + hex(Buffer.from(key, 'utf8')) + ';');
      canon(item, out);
    }
    out.push('}');
  } else throw new Error('a value the facade should not produce');
}

const data = fs.readFileSync(process.argv[3]);
let pos = 0;
const lines = [];
while (pos < data.length) {
  const length = data.readUInt32LE(pos + 4);
  pos += 8;
  const body = Buffer.concat([Buffer.from([0]), data.subarray(pos, pos + length)]);
  pos += length;
  try {
    const out = [];
    canon(oa.decodeResponse(new Uint8Array(body)), out);
    lines.push('o ' + crypto.createHash('sha256').update(out.join('')).digest('hex'));
  } catch (error) {
    lines.push(typeof error.code === 'number' ? String(error.code) : 'x');
  }
}
console.log(lines.join('\n'));
