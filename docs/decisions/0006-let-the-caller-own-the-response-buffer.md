# 0006: Let the caller own the response buffer in Node

## Decision

The Node native call accepts an optional third argument, a buffer owned by the caller. The response is written into it and the call returns its length as a number. A response longer than the buffer is returned as a new ArrayBuffer, so any size is handled. The facade keeps one buffer for the module's lifetime. The two-argument form, which returns a new Buffer, remains and is what the benchmark compares against.

Requirements served: R2 (native speed).

## Evidence

`bench/bench.js` times the raw native call with a prebuilt request in both forms ([measurements](../measurements.md)): returning a new Buffer costs several times as much (about seven to nine in the runs) as writing into a caller-owned buffer, so allocating the response is most of the call. That factor was measured on one Linux host and is smaller on another, but the order holds. The facade `add` uses the caller-owned form. The conformance suite passes with the new path on every Node version of the CI compatibility matrix.

## Rejected alternatives

- **Always return a new Buffer.** Measured above.
- **A fixed-size output with no overflow path.** Responses larger than any chosen size are legitimate, and a silent truncation would be wrong.
- **Retrying with a larger buffer when the response does not fit.** It would run the operation twice, which is wrong for any operation with effects and wasteful for the rest. Returning the large response as an ArrayBuffer costs one allocation only when it is needed.
