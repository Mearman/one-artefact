# Requirements

Each requirement has an identifier, the statement, and the evaluation that decides whether it holds. A decision record names the requirements it serves.

## Product requirements

- **R1 One source.** The behaviour of the core and the description of its interface are written once. Every artefact for every ecosystem is derived from them. Evaluation: a change to the core or the schema reaches every backend with no per-backend edit, and the conformance suite fails when a backend drifts.
- **R2 Native speed in-process.** A call from Python or Node into the core costs about what a native call costs. Evaluation: benchmarks report the cost of a call as a ratio to a same-machine in-process baseline, across call count and payload size.
- **R3 No loader in the consumer.** The consumer imports the artefact with the host's own import mechanism and writes no loading code. Evaluation: the consumer example is an `import` or `require` statement and nothing else. The one exception is the browser: a page cannot compile wasm synchronously on the main thread for a module of this size, so the browser facade has one asynchronous `load()` call, which takes no configuration and is the only thing the consumer writes besides the import ([decision 0008](decisions/0008-a-browser-facade-over-the-same-wasm-module.md)).
- **R4 No hand-written per-API glue.** Adding or changing an operation edits the core and the schema only. Evaluation: a scripted change adding an operation produces a working call in every backend with no other file edited by hand.
- **R5 Version reach.** The artefact works across the supported range of Python and Node versions without a build per version. Evaluation: a version matrix in CI imports the same built file on a sample of versions across the range, including both ends. The matrix is in `.github/workflows/ci.yml`; versions between the sampled ones are not run.
- **R6 Browsers and restricted hosts.** A host that cannot load native code gets the same behaviour from a portable build of the same source. Evaluation: the conformance suite runs against the portable build in three browser engines, and in Node with native loading switched off or the native file unusable. Not evaluated: a host that is neither a browser nor Node, such as a server-side worker runtime, because the Node facade needs `require`, `fs` and `path` and the browser facade needs `fetch`; the portable module itself imports nothing, so such a host needs only a small adapter, which is not built here.
- **R7 Other ecosystems later.** Supporting a new ecosystem costs one small generic adapter, not work per operation. Evaluation: a second adapter is written for an ecosystem not yet supported and its size and the files touched are recorded. Not evaluated here: no third host adapter exists, so the claim rests on the description in the [architecture](architecture.md) alone.
- **R8 No third-party runtime dependency for the consumer.** Loading and calling needs only what the host ships with. Evaluation: the consumer's import closure contains no third-party package.
- **R9 Safety.** Native code validates every input it decodes and fails with an explicit error; a mismatched host fails at load time with a clear message. Evaluation: failure-injection tests (the native file in the wrong host, an unusable native file, malformed input, truncated buffers and hostile length counts) all produce the documented error and never crash the process. A host whose symbols are missing cannot be built in CI, so the error raised in that case is read from the code and not exercised.
- **R10 Identical behaviour.** Every backend returns the same result for the same input. Evaluation: one shared set of vectors runs through every backend and the results are compared byte for byte.
- **R11 Cross-platform.** The artefact builds and passes the gate on Linux, macOS and Windows. Evaluation: CI on all three runners runs the same gate.

## Process requirements

- **P1 Evidence over assertion.** Every architectural decision cites a measurement run in this repository or a primary source.
- **P2 Evaluated, not argued.** Each rejected alternative is listed with the reason and, where a measurement could change the verdict, that measurement.
- **P3 Refined until stable.** Independent review rounds continue until a fresh reviewer, given only the repository, reports nothing unaddressed.
