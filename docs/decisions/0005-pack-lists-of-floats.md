# 0005: Pack lists of floats

## Decision

A `list<f64>` parameter is encoded as one packed block (wire tag 9: a count, then the raw floats) instead of a tagged value per element. A decoder returns it as an ordinary list of floats, so the packed and tagged forms mean the same thing.

Requirements served: R2 (native speed), R10 (identical behaviour).

## Evidence

`bench/bench.py` prints the sum of a list of floats through the facade and the same sum framed with one tagged value per element, both as ratios to `sum()` over the list in Python ([measurements](../measurements.md)). Per-element framing costs more at every size above a handful of elements, and the gap is largest at 1,000 elements and above. `bench/bench.js` measures the same pair in Node on both backends, by generating the facade with the parameter declared a list of any value so that each element is tagged, beside the same native and wasm files. Per-element framing costs a multiple of the packed form at 1,000 and 100,000 elements on both backends, in every run. Through Node, the 100,000-float sum with packing costs a small multiple of a plain loop, since the call crosses the boundary and encodes the array once. The conformance suite passes on all backends with the packed form, and the unit tests cover a packed block whose declared count exceeds its input and NaN canonicalisation inside a packed block.

## Rejected alternatives

- **Tagged elements only.** Measured above: the per-element framing dominated.
- **A separate operation for numeric arrays.** The schema would then describe the same list twice. The wire form is an encoding of the same value, so the schema stays one description.
- **Packed forms for every numeric type now.** Only floats are in the schema's operations. Integer lists would use the same shape and are added when an operation needs them, with a measurement.
