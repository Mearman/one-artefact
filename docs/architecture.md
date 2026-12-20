# Architecture

## Shape

```
schema/api.json -> gen/generate.py -> Python facade   (dist/python/oa)
                                   -> Node facade     (dist/node/oa)
                                   -> browser facade  (dist/web/oa)

crates/core   the operations, the value model and the codec (Rust)
crates/native one shared library: Python extension and Node addon at once
crates/wasm   the same core behind a four-function ABI, built to wasm
```

The core knows nothing about any host. It exposes one function: it takes an operation identifier and an encoded request and returns an encoded response ([wire format](wire-format.md)). Everything else is an adapter around that function.

## The native module

One compiled file exports the entry point each host looks for, `PyInit__oa_native` for CPython and `napi_register_module_v1` for Node. The package copies that file under the name each runtime imports (`_oa_native.abi3.so` or `.pyd`, and `_oa_native.node`). The runtime's own import statement is therefore the loader.

The file links against neither host. Each host function it needs is looked up by name in the process that imported it, when the module is initialised. A conventional extension references those functions as undefined symbols, and a loader that binds eagerly refuses the file in the host that does not provide them ([decision 0001](decisions/0001-one-file-resolving-host-functions-at-run-time.md)).

## The wasm module

The same core is built to wasm with a plain C ABI over linear memory: allocate, call, read the result length, free. The compiler's output is rejected by older engines, so the build rewrites it with Binaryen and lowers it to the 1.0 instruction set ([decision 0003](decisions/0003-wasm-lowered-to-the-1-0-instruction-set.md)). The Node facade uses it when the native file cannot be loaded, and the browser facade always uses it ([decision 0008](decisions/0008-a-browser-facade-over-the-same-wasm-module.md)).

## The facades

`gen/generate.py` reads `schema/api.json` and emits, for each of Python, Node and the browser, one typed function per operation, one error class per schema error, and type declarations. The codec and the error mapping are written once, in `gen/templates`, and do not change when an operation is added. Operations whose parameters and result are all integers are framed without the generic codec ([decision 0004](decisions/0004-generate-facades-and-specialise-the-integer-path.md)).

## What is not evaluated

- **Browsers beyond Chromium, Firefox and WebKit,** and browsers older than the ones CI installs. Workers, service workers and bundlers are not exercised; the facade is loaded from a page as an ES module.
- **A hosted service.** A core that cannot be built to wasm or native could be reached over HTTP or a WebSocket. Nothing here builds or measures that route.
- **Values near the limits of the wire format and of 32-bit wasm memory.** A length is 32 bits, and a value longer than that is refused before it is written: with a `Limit` error by the core, and with `OverflowError` in Python and `RangeError` in JavaScript by the facades, which is the refusal an out-of-range integer gets. The decoder also bounds how many values one request may decode into (`MAX_VALUES` in `crates/core/src/wire.rs`), so a long list of one-byte elements is a `Limit` error on every backend and the number of decoded values is fixed whatever the input length (the memory is that count times the size of the largest value, plus the bytes of strings and byte arrays, which the input length bounds); the conformance suite sends such a request. A wasm instance has 32-bit linear memory, so a request whose own bytes, the core's copy and the response together approach the 4 GiB address space of 32-bit wasm memory can still exhaust it, which traps and surfaces in JavaScript as a `WebAssembly.RuntimeError` and not as the library's own error; the request buffer is released and the facade replaces its instance with a fresh one, so the memory the aborted call held does not stay. That recovery is tested against a stand-in instance and not a real one, because a real trap needs a payload of that size. The size at which a call traps depends on the engine and the allocator, so the repository states the 4 GiB bound by construction and does not measure a trap size. The native backend has no such limit.
- **A Windows host with more than one Python installation.** The native module resolves the Python functions from the interpreter library already loaded in the process (never from the search path), and the CI runs one interpreter per job.
- **Python without a native file.** There is no wasm backend for Python, because the Python standard library index lists no WebAssembly engine, so running wasm from Python needs a third-party runtime, which the architecture rules out for the consumer. A platform with no built file has no Python backend.
- **The oldest Python and Node on macOS.** The macOS runners are arm64, and Node's release index lists no darwin arm64 build before v16.0.0 (https://nodejs.org/dist/index.json, snapshot http://web.archive.org/web/20261201050518/https://nodejs.org/dist/index.json), so there is no Node 10 build for them. The Node 10.4 floor is therefore run on Linux and Windows only, and the macOS samples run Python 3.8 with Node 16 (the earliest Apple Silicon Node build), Python 3.10 with Node 18 and Python 3.14 with Node 24.
- **Platforms outside the CI matrix.** Linux on 32-bit and on ARM, musl, and Alpine are not built or run. macOS runs on the architecture of the CI runner only.
- **Python without the GIL, and Python subinterpreters.** The module is written for the stable ABI of a GIL build.
- **Threads and asynchronous calls.** Every call is synchronous and runs on the caller's thread.
- **Callbacks into the host, streaming, and handles that outlive a call.** The boundary carries values only.
- **Publishing.** Nothing here is published to a registry.
- **Other source languages.** The architecture needs a C-ABI shared library with two named exports and a wasm build, which several languages can produce. Only Rust is built and measured.
