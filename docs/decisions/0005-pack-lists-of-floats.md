# 0005: Pack lists of floats

## Decision

A `list<f64>` parameter is encoded as one packed block (wire tag 9: a count, then the raw floats) instead of a tagged value per element. A decoder returns it as an ordinary list of floats, so the packed and tagged forms mean the same thing.

Requirements served: R2 (native speed), R10 (identical behaviour).

## Evidence

Summing a list of floats through the Python facade cost, relative to `sum()` over the same list in Python, about 48, 72 and 89 times for 10, 1,000 and 100,000 elements before the change, and about 9, 6 and 4 times after. Through the Node native facade, relative to `reduce()` over the same array, the cost at 100,000 elements is about 0.2 of the in-language loop after the change, so the boundary is faster than the loop it replaces once the array is large enough ([measurements](../measurements.md)). The conformance suite passes on all three backends with the packed form, and the unit tests cover a packed block whose declared count exceeds its input and NaN canonicalisation inside a packed block.

## Rejected alternatives

- **Tagged elements only.** Measured above: the per-element framing dominated.
- **A separate operation for numeric arrays.** The schema would then describe the same list twice. The wire form is an encoding of the same value, so the schema stays one description.
- **Packed forms for every numeric type now.** Only floats are in the schema's operations. Integer lists would use the same shape and are added when an operation needs them, with a measurement.
