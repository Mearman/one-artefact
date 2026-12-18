# Wire format

Every backend (the native module and the wasm module) speaks the same byte format, and every facade encodes and decodes it. The format is defined here and implemented in `crates/core/src/wire.rs`. All integers and floats are little-endian.

## Values

Each value is one tag byte followed by its payload.

| Tag | Value | Payload |
| --- | --- | --- |
| 0 | null | none |
| 1 | false | none |
| 2 | true | none |
| 3 | integer | 8 bytes, signed two's complement |
| 4 | float | 8 bytes, IEEE 754 binary64 |
| 5 | string | `u32` byte length, then UTF-8 bytes |
| 6 | bytes | `u32` byte length, then the bytes |
| 7 | list | `u32` count, then that many values |
| 8 | map | `u32` count, then per entry a `u32` key length, the UTF-8 key and a value |
| 9 | floats | `u32` count, then that many 8-byte floats with no tags |

Tag 9 is the packed form of a list of floats. A facade uses it for a `list<f64>` parameter so that a numeric array is written as one block with no per-element framing. A decoder returns it as a list of floats, so a packed list and a tagged list of floats mean the same thing.

A map keeps its entries in insertion order, which keeps encoding deterministic.

Where a value of any type is expected, the JavaScript facades write `undefined`, and a hole in an array, as null (a typed parameter or list element refuses them), since JavaScript has both and the wire format has one absent value; the Python facade has no such value.

An integer and a float are different values on the wire, so a facade writes an integer where the schema says `i64` and a float where it says `f64`, and refuses the other kind. Python's typing rules treat an `int` as acceptable where `float` is declared (https://peps.python.org/pep-0484/ "The numeric tower", snapshot http://web.archive.org/web/20261215123938/https://peps.python.org/pep-0484/), so the generated annotation of an `f64` parameter does not catch an `int`; the facade refuses it when it is called.

## Requests and responses

A request is an encoded list of arguments, sent with an operation identifier from `schema/api.json`. A response is one status byte followed by an encoded value. Status `0` carries the result. An operation identifier is an integer from 0 to 2147483647 (`0x7fffffff`), and a native or raw call refuses any other value, never reading it modulo a smaller range. The largest, `0x7fffffff`, is reserved for the build itself and belongs to no schema operation: it takes no arguments and answers with an integer fingerprint of the schema file the core was built from, the 64-bit FNV-1a hash (offset basis `0xcbf29ce484222325`, prime `0x100000001b3`) of the file's bytes, read as a signed integer. Each generated facade compares it with the fingerprint of the schema it was generated from when it loads a backend. Status `1` carries a two-element list of an error code and a message; the codes are the `errors` table in the schema.

## Rules a decoder enforces

- Input is rejected, never read past its end: a truncated value, trailing bytes after the top-level value, an unknown tag and invalid UTF-8 are all `Malformed`.
- A declared count is checked against the bytes that remain before anything is allocated, so a four-byte input cannot request gigabytes.
- A map with a repeated key is `Malformed`, because every facade holds one entry per key and would drop one silently.
- A request that would decode into more than a fixed number of values is `Limit`, because a one-byte element decodes into a value many times its size.
- Nesting deeper than a fixed limit is `Limit`, so recursion cannot exhaust the stack. The facades apply the same limit to a value they encode and raise the same error before sending, so a host's own recursion limit is never what refuses a deep value.
- The core's encoder writes every NaN as one bit pattern, so two backends produce identical response bytes for the same value. A facade's tagged float does the same; its packed list of floats copies the bits it is given, which the core reads as the same value, and no result depends on them because every result is encoded by the core.
