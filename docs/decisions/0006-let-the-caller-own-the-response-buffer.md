# 0006: Let the caller own the response buffer in Node

## Decision

The Node native call accepts an optional third argument, a buffer owned by the caller. The response is written into it and the call returns its length as a number. A response longer than the buffer is returned as a new ArrayBuffer, so any size is handled. The facade keeps one buffer for the module's lifetime. The two-argument form, which returns a new Buffer, remains and is what the benchmark compares against.

Requirements served: R2 (native speed).

## Evidence

`bench/bench.js` times the raw native call with a prebuilt request. Returning a new Buffer cost about 790 times the in-language addition it stands for, and writing into a caller-owned buffer cost about 130 times, so allocating the response was about five sixths of the call. The facade call to `add` fell from about 890 times to about 180 times. The conformance suite passes with the new path on Node 10 to 24 ([measurements](../measurements.md)).

## Rejected alternatives

- **Always return a new Buffer.** Measured above.
- **A fixed-size output with no overflow path.** Responses larger than any chosen size are legitimate, and a silent truncation would be wrong.
- **Retrying with a larger buffer when the response does not fit.** It would run the operation twice, which is wrong for any operation with effects and wasteful for the rest. Returning the large response as an ArrayBuffer costs one allocation only when it is needed.
