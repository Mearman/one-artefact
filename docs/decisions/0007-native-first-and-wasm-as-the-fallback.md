# 0007: Native first, wasm as the fallback, chosen once at load

## Decision

The Node facade loads the native file with `require`. Only if that throws does it instantiate the wasm module, and it keeps that choice for the life of the process. `OA_BACKEND=native` or `OA_BACKEND=wasm` forces one, and the facade exports `backend` so a caller can see which answered. The Python facade has the native backend only.

Requirements served: R2 (native speed), R5 (version reach), R6 (restricted hosts), R10 (identical behaviour).

## Evidence

`bench/bench.js` run once per backend ([measurements](../measurements.md)): for an echo of one kilobyte or more, and for summing a thousand floats or more, the native backend costs less than the wasm backend, by a factor that grows with the payload (about 7 to 8 times at 64 KiB and 4 MiB for echo). For a call that moves almost no data the order reverses: wasm cost about 100 times the in-language addition and native about 180 times, and the raw native call alone (about 130) already costs more than the whole wasm facade call, so the Node-API crossing is what a tiny call pays for.

The conformance suite passes on both backends, so the choice never changes a result.

## Rejected alternatives

- **Choosing per call by payload size.** It would win for tiny calls, but it keeps both backends loaded, adds a branch to every call and makes timing depend on the argument. Not built: the measured gain is on calls that are already the cheapest. Revisit if an operation is both tiny and called in a hot loop.
- **Wasm first.** Slower for every payload of a kilobyte or more.
- **A wasm backend for Python.** It needs a third-party engine in the consumer, which R8 forbids. See [architecture](../architecture.md) for what that leaves unsupported.
