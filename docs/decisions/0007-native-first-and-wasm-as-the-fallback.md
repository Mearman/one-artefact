# 0007: Native first, wasm as the fallback, chosen once at load

## Decision

The Node facade loads the native file with `require`. Only if that throws does it instantiate the wasm module, and it keeps that choice for the life of the process. `OA_BACKEND=native` or `OA_BACKEND=wasm` forces one, and the facade exports `backend` so a caller can see which answered. The Python facade has the native backend only.

Requirements served: R2 (native speed), R5 (version reach), R6 (restricted hosts), R10 (identical behaviour).

## Evidence

`bench/bench.js` run once per backend ([measurements](../measurements.md)): across every measured call the native backend costs no more than the wasm backend, within the run-to-run spread only for a 1 KiB echo. Wasm costs about twice native for a call that moves almost no data, about five times for a 64 KiB echo, two to four times for a 4 MiB echo and about two times for summing 1,000 or 100,000 floats. The generated `add` costs about 80 times its in-language baseline on native and about 165 on wasm.

An earlier measurement had the order reversed for a call that moves almost no data, before the facade read integers through a reused scratch array and before the Node response buffer was caller-owned ([decision 0006](0006-let-the-caller-own-the-response-buffer.md)). Both costs were facade costs, not backend costs, and the decision was rechecked after removing them.

The conformance suite passes on both backends, so the choice never changes a result.

## Rejected alternatives

- **Choosing per call by payload size.** It keeps both backends loaded, adds a branch to every call and makes timing depend on the argument, and the measurement above shows no call where wasm wins by more than the spread. Revisit if a measurement finds one.
- **Wasm first.** Slower or equal in every measured call, and several times slower for a 64 KiB echo.
- **A wasm backend for Python.** It needs a third-party engine in the consumer, which R8 forbids. See [architecture](../architecture.md) for what that leaves unsupported.
