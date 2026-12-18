# 0003: Wasm built with a plain ABI and lowered to the 1.0 instruction set

## Decision

The portable build is the same core compiled to wasm behind four C-ABI functions over linear memory (`oa_alloc`, `oa_call`, `oa_result_len`, `oa_free`), with no imports. The build then rewrites it with Binaryen's lowering passes and `--mvp-features`, so it validates against the original wasm feature set.

Requirements served: R5 (version reach), R6 (restricted hosts), R10 (identical behaviour).

## Evidence

- Without the lowering, the raw module fails to compile on Node 10 and on Node 14. The message names the first instruction the engine does not know, so it depends on the engine release and the module: an invalid opcode for an instruction such as sign extension, or `expected table index 0, found <n>` for the reference-types encoding of `call_indirect`. `experiments/unlowered_wasm.js` loads the unlowered output (`cargo build --release --target wasm32-unknown-unknown -p oa-wasm`) and the lowered one with `new WebAssembly.Module`; the version-pair job on Node 10.4 runs it with `--expect-refusal`, which fails unless the unlowered module is refused and the lowered one compiles. With the lowering, the module compiles and passes every case in `conformance/cases.json` across the Node versions of the CI compatibility matrix.
- The compiler's output uses bulk memory, sign extension and the reference-types encoding of `call_indirect`, all later than the original feature set. The lowering passes `--llvm-memory-copy-fill-lowering` and `--signext-lowering` replace the first two. `experiments/lowering_passes.js` lowers the module with each pass and flag left out in turn (in the build job) and compiles each result (in every version-pair job); the version-pair job on Node 10.4 runs the check with `--expect-required` and fails unless exactly those two passes are required. The same experiment shows the other two are not: the compiler's output contains no non-trapping float-to-integer instruction, and the module compiles without `--mvp-features` on the engines tried. `--llvm-nontrapping-fptoint-lowering` and `--mvp-features` stay as guards that keep the output inside the original feature set if the compiler's output changes, and the experiment shows either as required if an engine then needs it (https://github.com/WebAssembly/binaryen, snapshot http://web.archive.org/web/20261204180501/https://github.com/WebAssembly/binaryen).
- A module with no imports needs no glue in the host: the facade instantiates it with an empty import object.

## Rejected alternatives

- **The Component Model.** It needs a host runtime that understands components, which Node and CPython do not provide, so each consumer would depend on a transpiler or an embedded engine (https://component-model.bytecodealliance.org/, snapshot http://web.archive.org/web/20261207082917/https://component-model.bytecodealliance.org/). No source found shows one component running through both a JavaScript and a Python host.
- **A wasm-bindgen style generated binding.** Its guide describes it as a tool that facilitates interactions between Wasm modules and JavaScript (https://rustwasm.github.io/docs/wasm-bindgen/, snapshot http://web.archive.org/web/20260924042053/https://rustwasm.github.io/docs/wasm-bindgen/), so its glue is for JavaScript only. A second facade would have to be kept equal to the generated one, and this module needs no glue because it has no imports.
- **Shipping the compiler's output unlowered.** Fails on the engines above.
- **Compiling the wasm to JavaScript for engines without wasm.** Not evaluated: every Node release in the matrix has a wasm engine.
