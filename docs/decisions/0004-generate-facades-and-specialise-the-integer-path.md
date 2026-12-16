# 0004: Generate the facades, and specialise the integer path

## Decision

`gen/generate.py` emits each facade from `schema/api.json`. A generic codec in `gen/templates` serves every operation. An operation whose parameters and result are all 64-bit integers is instead framed with one precompiled `struct` in Python and one reused `DataView` in Node.

Requirements served: R2 (native speed), R4 (no hand-written per-API glue), R10 (identical behaviour).

## Evidence

`bench/bench.py` and `bench/bench.js` print ratios to a baseline measured in the same process. Before the change, a Python facade call to `add` cost about 35 times an empty Python call, and the raw native call with a prebuilt frame cost about 4 times, so the generic codec was most of the cost (88 per cent of the facade call was outside the native call). After the change the facade call costs about 11 times and 60 per cent of it is outside the native call. The conformance suite passes on both facades before and after, so the specialised path returns identical results.

Figures and method are in [measurements](../measurements.md); the earlier figures come from the commit before the change, with the same benchmark.

## Rejected alternatives

- **Hand-written facades.** Drift between languages, and every new operation costs two edits.
- **A generic codec only.** Measured above: most of a small call.
- **Specialising every operation.** Strings, bytes and lists need length-dependent framing, and a precompiled struct gains little there. The generic path stays the single implementation for them, so the specialisation is a small, separate branch.
