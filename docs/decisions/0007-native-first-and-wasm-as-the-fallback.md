# 0007: Native first, wasm as the fallback, chosen once at load

## Decision

The Node facade loads the native file with `require`. Only if that throws does it instantiate the wasm module, and it keeps that choice for the life of the process. `OA_BACKEND=native` or `OA_BACKEND=wasm` forces one, and the facade exports `backend` so a caller can see which answered. The Python facade has the native backend only.

Requirements served: R2 (native speed), R5 (version reach), R6 (restricted hosts), R10 (identical behaviour).

## Evidence

`bench/bench.js` run once per backend ([measurements](../measurements.md)): native costs less than wasm for a call that moves almost no data (a facade `add` at about 36 to 63 times its baseline against 60 to 135), for echoes of 64 KiB and 4 MiB (several times less) and for summing floats (up to about two to three times less at 100,000 elements). For a 1 KiB echo wasm is as cheap or cheaper, by less than the spread between runs.

An earlier measurement had the order reversed for a call that moves almost no data, before the facade read integers through a reused scratch array and before the Node response buffer was caller-owned ([decision 0006](0006-let-the-caller-own-the-response-buffer.md)). Both costs were facade costs, not backend costs, and the decision was rechecked after removing them.

The conformance suite passes on both backends, so the choice never changes a result.

## Rejected alternatives

- **Choosing per call by payload size.** It keeps both backends loaded, adds a branch to every call and makes timing depend on the argument, and the measurement above shows no call where wasm wins by more than the spread, and the one call where it is not slower is the cheapest to move. Revisit if a measurement finds one.
- **Wasm first.** Slower in every measured call except a 1 KiB echo, and several times slower for a 64 KiB echo.
- **A wasm backend for Python.** It needs a third-party engine in the consumer, which R8 forbids. See [architecture](../architecture.md) for what that leaves unsupported.
