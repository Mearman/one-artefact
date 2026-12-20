# 0007: Native first, wasm as the fallback, chosen once at load

## Decision

The Node facade loads the native file with `require`. Only if loading it fails (the file cannot be loaded, or it loads but registers no `call` function) does it instantiate the wasm module, and it keeps that choice for the life of the process. A native file that loads but was built from another schema than the facade is a packaging error and fails the load; it is never replaced by wasm silently. `OA_BACKEND=native` or `OA_BACKEND=wasm` forces one, any other value is refused at load, and the facade exports `backend` so a caller can see which answered. The Python facade has the native backend only.

Requirements served: R2 (native speed), R5 (version reach), R6 (restricted hosts), R10 (identical behaviour).

## Evidence

`bench/compare_backends.js` loads both backends in one process and times each pair of calls back to back ([measurements](../measurements.md)): in every run the median cost of wasm over native is above 1 for the facade `add`, the 4 MiB echo and the two float sums, widest for the 4 MiB echo. Some individual rounds of the float sums were at or below 1, where wasm was as cheap as native or cheaper, and the 1 KiB and 64 KiB echoes do not separate the backends (their medians over rounds were at or below 1 in some runs, or within the spread of timing one backend twice); for those rows the native advantage is within the spread, while for the facade `add` and the 4 MiB echo the median was above 1 in every run. The measurements file holds the ratios.

Both backends are timed through the same generated facade, so the argument checks, the encoding and the result decoding sit on both sides of every ratio. What differs is what each backend costs as shipped: native writes into a caller-owned response buffer ([decision 0006](0006-let-the-caller-own-the-response-buffer.md)) and reads integers through a `DataView` over it, while wasm copies each response and reads integers through a reused scratch array. Those differences belong to the backends, so the ratios compare the backends as they ship.

The conformance suite passes on both backends, so the choice never changes a result.

## Rejected alternatives

- **Choosing per call by payload size.** It keeps both backends loaded, adds a branch to every call and makes timing depend on the argument, and the measurement above shows no call where wasm wins by more than the spread. Revisit if a measurement finds one.
- **Wasm first.** Slower in the median of every run for the facade `add`, the 4 MiB echo and the two float sums, most for the 4 MiB echo. The 1 KiB and 64 KiB echoes do not separate the two backends, so wasm first would gain nothing measurable there and would cost the rows above.
- **A wasm backend for Python.** It needs a WebAssembly engine in the consumer, and the Python standard library index lists none (https://docs.python.org/3/library/index.html, snapshot http://web.archive.org/web/20261217190809/https://docs.python.org/3/library/index.html), so it would be a third-party dependency, which R8 forbids. See [architecture](../architecture.md) for what that leaves unsupported.
