# 0008: A browser facade over the same wasm module

## Decision

The generator emits a third facade, an ES module for browsers, from the same codec as the Node facade. It instantiates the same lowered wasm module, which has no imports. The caller awaits `load()` once, then calls the same typed functions. No bundler, polyfill or runtime package is needed. This is the one place requirement R3 has an exception: the consumer writes `await load()`, because fetching the module is asynchronous in a browser. A top-level `await` in a module script is the whole of it.

Requirements served: R6 (browsers and restricted hosts), R4 (no hand-written per-API glue), R10 (identical behaviour).

## Evidence

- The browser facade is generated, not written: the Node and browser facades are built from one codec template, and each adds only its own loader and call adapter around that shared text: the Node facade chooses between the native file and the wasm module, and the browser facade instantiates the wasm module once the caller awaits `load()`.
- `conformance/run_web.js` serves the built package and the shared case file over HTTP and runs every case in real engines through Playwright. CI runs it in Chromium, Firefox and WebKit, and every case passes in each. The gate fails if any case fails or the facade fails to load.
- The same cases pass on the native module from Python and Node, and on the wasm module from Node, so the browser is a fourth backend that the one suite covers.
- Native code cannot load in a browser, so wasm is the only in-process route there. A hosted service over HTTP or a WebSocket is the other route, which this repository does not evaluate (see "What is not evaluated" in the [architecture](../architecture.md)).

## Rejected alternatives

- **wasm-bindgen for the browser.** Its guide describes a tool for interactions between Wasm modules and JavaScript (https://rustwasm.github.io/docs/wasm-bindgen/, snapshot http://web.archive.org/web/20260924042053/https://rustwasm.github.io/docs/wasm-bindgen/), so it would add JavaScript glue as a second facade to keep equal to the generated ones.
- **A hosted service called over the network.** It adds a network round trip to every call, and it is a deployment the consumer must run. It remains the route for a core that cannot be built to wasm.
- **Bundling the wasm into the JavaScript as text.** The module would travel as base64 text, a third larger than the binary (four characters for every three bytes), and the script that is now much smaller than the module would grow many times over. A separate file can be fetched with `WebAssembly.instantiateStreaming`, which compiles it as it downloads (https://developer.mozilla.org/en-US/docs/WebAssembly/Reference/JavaScript_interface/instantiateStreaming_static, snapshot http://web.archive.org/web/20261212161719/https://developer.mozilla.org/en-US/docs/WebAssembly/Reference/JavaScript_interface/instantiateStreaming_static), and it is a separate HTTP resource that the cache rules of RFC 9111 apply to (https://www.rfc-editor.org/rfc/rfc9111, snapshot http://web.archive.org/web/20260430063305/https://www.rfc-editor.org/rfc/rfc9111). Neither effect was measured here.
