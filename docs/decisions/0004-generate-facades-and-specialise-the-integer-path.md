# 0004: Generate the facades, and specialise the integer path

## Decision

`gen/generate.py` emits each facade from `schema/api.json`. A generic codec in `gen/templates` serves every operation. An operation with at least one parameter, whose parameters and result are all 64-bit integers, is instead framed with one precompiled `struct` in Python and one reused `DataView` in Node.

Requirements served: R2 (native speed), R4 (no hand-written per-API glue), R10 (identical behaviour).

## Evidence

`bench/bench.py` prints the facade `add` and the same operation through the generic codec as ratios to an empty Python call, and the raw native call with a prebuilt request. `bench/bench.js` does the same in Node on both backends: it runs the generator with the specialisation switched off, places the result beside the same native and wasm files, and prints the generic `add` next to the specialised one as ratios to adding two bigints in JavaScript ([measurements](../measurements.md)). In both hosts the generic path costs a multiple of the specialised one, and most of the generic call is outside the native call, so the codec and not the boundary was the cost. The Python conformance run compares the specialised `add` with the same operation through the generic codec on boundary values and requires equal results, and every conformance case passes on every backend.

## Rejected alternatives

- **Hand-written facades.** Drift between languages, and every new operation costs two edits.
- **A generic codec only.** Measured above: most of a small call.
- **Specialising every operation.** Strings, bytes and lists need length-dependent framing, so one precompiled `struct` cannot describe them: the format of a precompiled struct is fixed when it is built, and these values change length from call to call. That is a reason by construction and no cost comparison is claimed. The generic path stays the single implementation for them, so the specialisation is a small, separate branch.
