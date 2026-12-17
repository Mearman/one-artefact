# 0007: Native first, wasm as the fallback, chosen once at load

## Decision

The Node facade loads the native file with `require`. Only if that throws does it instantiate the wasm module, and it keeps that choice for the life of the process. A native file that loads but was built from another schema than the facade is a packaging error and fails the load; it is never replaced by wasm silently. `OA_BACKEND=native` or `OA_BACKEND=wasm` forces one, any other value is refused at load, and the facade exports `backend` so a caller can see which answered. The Python facade has the native backend only.

Requirements served: R2 (native speed), R5 (version reach), R6 (restricted hosts), R10 (identical behaviour).

## Evidence

`bench/compare_backends.js` loads both backends in one process and times each pair of calls back to back ([measurements](../measurements.md)): the median cost of wasm over native is about 1.7 to 1.9 for a facade `add`, about 4 for a 64 KiB and a 4 MiB echo, about 1.5 for a 1 KiB echo and between 1.4 and 2.1 for summing floats. Three comparisons had rounds at or below 1, where wasm was as cheap as native or cheaper: the 1 KiB echo, the sum over 1,000 floats and the sum over 100,000 floats. For those three the native advantage is within the spread; for the facade `add` and the two larger echoes it is not.

An earlier measurement had the order reversed for a call that moves almost no data, before the facade read integers through a reused scratch array and before the Node response buffer was caller-owned ([decision 0006](0006-let-the-caller-own-the-response-buffer.md)). Both costs were facade costs, not backend costs, and the decision was rechecked after removing them.

The conformance suite passes on both backends, so the choice never changes a result.

## Rejected alternatives

- **Choosing per call by payload size.** It keeps both backends loaded, adds a branch to every call and makes timing depend on the argument, and the measurement above shows no call where wasm wins by more than the spread. Revisit if a measurement finds one.
- **Wasm first.** Slower in the median of every measured call, about four times for a 64 KiB echo, and level with native in some rounds of the 1 KiB echo.
- **A wasm backend for Python.** It needs a third-party engine in the consumer, which R8 forbids. See [architecture](../architecture.md) for what that leaves unsupported.
