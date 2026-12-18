# 0002: One schema and one wire format

## Decision

Operations are described once, in `schema/api.json`. Every backend implements one function from an operation identifier and request bytes to response bytes, and the facades are generated from the schema. The bytes follow one format ([wire format](../wire-format.md)): tagged values, little-endian, with a packed form for lists of floats.

Requirements served: R1 (one source), R4 (no hand-written per-API glue), R10 (identical behaviour).

## Evidence

- `conformance/cases.json` holds one set of cases, and `conformance/run.py` and `conformance/run.js` run it against the generated facades. The same cases pass on the native module from Python, the native module from Node and the wasm module from Node, which shows the three backends return identical results, including for integers beyond 2^53, signed zero, infinities, NaN, multibyte text, embedded NUL and a megabyte of bytes.
- The codec's unit tests in `crates/core/src/wire.rs` cover round trips of every value kind, a declared count far larger than the input, nesting deep enough to overflow a recursive decoder, invalid UTF-8, truncation and trailing bytes.
- Both registries that would supply a schema library show a runtime package per consumer language: `flatbuffers` on npm (https://www.npmjs.com/package/flatbuffers, snapshot http://web.archive.org/web/20250618002439/https://www.npmjs.com/package/flatbuffers) and on PyPI (https://pypi.org/project/flatbuffers/, snapshot http://web.archive.org/web/20261214023437/https://pypi.org/project/flatbuffers/), and `pycapnp` on PyPI (https://pypi.org/project/pycapnp/, snapshot http://web.archive.org/web/20261211122454/https://pypi.org/project/pycapnp/). Protocol Buffers has the same shape: `protobufjs` on npm (https://www.npmjs.com/package/protobufjs, snapshot http://web.archive.org/web/20260423020550/https://www.npmjs.com/package/protobufjs) and `protobuf` on PyPI (https://pypi.org/project/protobuf/, snapshot http://web.archive.org/web/20261214023314/https://pypi.org/project/protobuf/), and Cap'n Proto on npm is `capnp-es` (https://www.npmjs.com/package/capnp-es, snapshot http://web.archive.org/web/20250128232407/https://www.npmjs.com/package/capnp-es).

## Rejected alternatives

- **Hand-written marshalling per language.** Every operation is then written once per language and the two drift. The conformance suite exists to catch exactly that drift, and with generated facades there is none to catch.
- **FlatBuffers, Cap'n Proto or Protocol Buffers.** Each needs its runtime library in the consumer's dependency tree, which R8 rules out, and each would be a second thing to keep in step with the schema. The wire format here is about a page long and its decoder is tested against hostile input.
- **JSON.** Its grammar has no NaN or infinity ("Numeric values that cannot be represented in the grammar below (such as Infinity and NaN) are not permitted") and no byte string, and it leaves the range and precision of numbers to the implementation, advising no more than IEEE 754 binary64 for interoperability, which holds 64-bit integers exactly only up to 2^53 (https://www.rfc-editor.org/rfc/rfc8259 section 6, snapshot http://web.archive.org/web/20260519155835/https://www.rfc-editor.org/rfc/rfc8259). The conformance cases assert all of these values, and an encoding of signed zero would need a convention outside the format.
