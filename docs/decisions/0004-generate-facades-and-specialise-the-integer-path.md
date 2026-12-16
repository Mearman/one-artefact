# 0004: Generate the facades, and specialise the integer path

## Decision

`gen/generate.py` emits each facade from `schema/api.json`. A generic codec in `gen/templates` serves every operation. An operation whose parameters and result are all 64-bit integers is instead framed with one precompiled `struct` in Python and one reused `DataView` in Node.

Requirements served: R2 (native speed), R4 (no hand-written per-API glue), R10 (identical behaviour).

## Evidence

`bench/bench.py` prints the facade `add` and the same operation through the generic codec as ratios to an empty Python call, and the raw native call with a prebuilt request ([measurements](../measurements.md)). The generic path costs a multiple of the specialised one, and most of the generic call is outside the native call, so the codec and not the boundary was the cost. The conformance suite and the frame corpus pass on every backend, so the specialised path returns the same bytes as the generic one.

## Rejected alternatives

- **Hand-written facades.** Drift between languages, and every new operation costs two edits.
- **A generic codec only.** Measured above: most of a small call.
- **Specialising every operation.** Strings, bytes and lists need length-dependent framing, and a precompiled struct gains little there. The generic path stays the single implementation for them, so the specialisation is a small, separate branch.
