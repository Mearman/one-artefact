# 0001: One file that resolves host functions at run time

## Decision

The native module is one shared library that exports both host entry points, `PyInit__oa_native` and `napi_register_module_v1`, and looks up every host function it calls by name when first needed. It is copied under the two names the runtimes import, so each runtime's own import statement is the loader.

Requirements served: R1 (one source), R2 (native speed in process), R3 (no loader), R8 (no third-party runtime dependency), R5 (version reach).

## Evidence

- `experiments/link_time.py` builds one small module two ways and imports each build from Python and from Node. With host functions referenced as undefined symbols, Python refuses the file on Linux (`undefined symbol: napi_create_int32`) and on macOS (`symbol not found in flat namespace '_napi_create_function'`), because it binds eagerly and the file names functions that only the other host provides. Resolved at run time, both builds load in both hosts on both platforms. The gate runs the experiment on every POSIX platform and fails unless each build loads or fails as described here.
- The CI compatibility matrix imports the built file, unchanged, from Python 3.8, 3.10, 3.12 and 3.14 and from Node 10, 16, 20 and 24 on Windows, and from Python 3.8 to 3.14 with Node 10 to 22 on Linux, and from two Python and Node pairs on macOS. All pass the conformance suite.
- The stable interfaces this relies on are documented: Node-API is ABI stable across Node versions (https://nodejs.org/api/n-api.html, snapshot http://web.archive.org/web/20261213180657/https://nodejs.org/api/n-api.html) and CPython's stable ABI is a documented subset that extensions should bind to `python3.dll` on Windows (https://docs.python.org/3/c-api/stable.html, snapshot http://web.archive.org/web/20261205182728/https://docs.python.org/3/c-api/stable.html).
- `bench/process_boundary.py` measures the cost of keeping the core out of process, as multiples of the in-process call (see [measurements](../measurements.md)).

## Rejected alternatives

- **A binding generator per ecosystem (PyO3 with maturin, napi-rs).** Each produces its own compiled artefact per platform and needs its own binding macros in the source, so there are two builds and two sets of glue to keep equal. The dual-import file is one artefact with one adapter per host, and the adapters hold no operation logic. Reasoned from how the tools work; not benchmarked, because both are mature and fast.
- **A loader library in the consumer (ctypes, koffi, `node:ffi`).** Each puts loader code or a third-party dependency in the consumer, which R3 and R8 forbid. `node:ffi` is also marked experimental in its own documentation (https://nodejs.org/api/ffi.html, snapshot http://web.archive.org/web/20261208221502/https://nodejs.org/api/ffi.html).
- **A process boundary (a bundled executable, as esbuild and ruff ship).** A round trip over a pipe to a worker that does no work costs a large multiple of an in-process call, and a spawn per call costs orders of magnitude more (measured in [measurements](../measurements.md)). The cost is a lower bound, since a real worker also decodes and answers.
- **Wasm only.** It works everywhere an engine does, but it cost more than the native module in every measured call except the 1 KiB echo, where the two are within the spread (see [measurements](../measurements.md)), so it is the fallback and not the default.
- **Referencing host functions at link time.** Shown above to fail in Python on both Linux and macOS.
