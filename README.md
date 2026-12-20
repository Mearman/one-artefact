# one-artefact

One Rust core and one schema, shipped to Python and Node from a single compiled file, with a wasm build of the same core and typed facades generated for each language. The repository holds the architecture, a working reference implementation and the measurements that justify each design decision.

The aim is that a library author writes the core once, in one language, and every ecosystem imports it with that ecosystem's own import statement (a browser adds one `await load()` to fetch the wasm module): no loader code in the consumer beyond that, no third-party runtime dependency in the consumer, no hand-written binding per language.

## Who it is for

Library authors who ship a native-speed core to more than one language ecosystem and want to see what that costs, what it needs and where it stops working. It is a reference and an evaluation, not a published package.

## Prerequisites

- Rust (stable, installed with [rustup](https://rustup.rs)) with the `wasm32-unknown-unknown` target: `rustup target add wasm32-unknown-unknown`
- Python 3.8 or later, and Node 10.4 or later (the oldest release the CI version matrix runs, with `BigInt` used by the facades), to run the built packages
- [Binaryen](https://github.com/WebAssembly/binaryen) on the path (`wasm-opt`), which lowers the wasm module to the instruction set older engines accept; the build accepts release 132 only, because a newer release can emit an encoding that the oldest supported engine refuses (decision 0003): `npm install --global binaryen@132.0.0`
- [TypeScript](https://www.typescriptlang.org/) on the path (`tsc`, version 5.0 or later, for `--moduleResolution bundler`, which TypeScript 5.0 introduced: https://devblogs.microsoft.com/typescript/announcing-typescript-5-0/, snapshot http://web.archive.org/web/20261111135646/https://devblogs.microsoft.com/typescript/announcing-typescript-5-0/), which the gate uses to compile the generated declarations: `npm install --global typescript`
- [mypy](https://mypy-lang.org/) installed for the same `python3` the gate runs, which runs it in strict mode over the generated Python facade: `python3 -m pip install mypy`
- `rustfmt` and `clippy`, which the gate runs: `rustup component add rustfmt clippy`
- Optional, for the browser conformance step: [Playwright](https://playwright.dev) with its engines (`npm install --global playwright`, then `playwright install --with-deps chromium firefox webkit` (`--with-deps` installs the system libraries the engines need on Linux), with `NODE_PATH` set to the global modules directory, `export NODE_PATH="$(npm root --global)"`), used only when `OA_BROWSERS` names the engines to run
- A C compiler (`cc`, `gcc` or `clang`), which `experiments/link_time.py` uses to build its probe
- Git, because the gate lists the tracked files, so it runs only in a checkout
- A Node recent enough to run every check of the gate: 20.10 or later, because the current `tsc` cannot start on an earlier 20 (it is an ES module with no file extension), with the gate job using the latest release (an older Node fails the gate at the first check it cannot run; the version matrix runs the rest of the checks on the older versions)
- A POSIX shell for `scripts/gate.sh` (Git Bash on Windows)
- [`just`](https://github.com/casey/just), optional: the `justfile` runs its recipes with `bash` and names the commands below (`just build`, `just gate`, `just bench`, `just lint`, `just fmt`, `just test-generator`; `just` alone lists them). Each recipe is a short sequence of the commands the scripts and tools already take, so everything also runs without it. `just` is used rather than `make` because it runs the same on Windows, where `make` is not installed by default.

## Build and use

```sh
just build
```

That is `python3 scripts/build.py` (`python` on Windows, which is what the justfile runs there). Run it from the repository root. It writes three packages under `dist/`: `dist/python/oa`, `dist/node/oa` and `dist/web/oa` (an ES module for browsers: `await load()` once, then call the same functions). Use them straight from there.

```sh
PYTHONPATH=dist/python python3 -c "import oa; print(oa.add(2, 3))"
node -e "const oa = require('./dist/node/oa'); console.log(oa.add(2n, 3n), oa.backend)"
```

Python prints `5`. Node prints `5n native`: the result is a `bigint`, which `console.log` shows with an `n`, followed by the backend that answered (`wasm` when the native file cannot be loaded or `OA_BACKEND=wasm` is set). Integers are Python `int` and Node `bigint`, so every 64-bit value survives the boundary exactly. The build ends with a line naming the three packages it wrote.

The operations come from `schema/api.json`. Add an entry there, implement it in `crates/core/src/ops.rs`, add a case for it to `conformance/cases.json` (the gate fails until every operation has one), rebuild, and all three facades gain a typed function for it.

## Check it

```sh
just gate
```

That is `sh scripts/gate.sh`. The gate checks the documents, formats and lints the Rust, runs its unit tests, builds everything and runs one conformance suite against every backend. Its first experiment prints a line `resolved at link time FAILED` for Python (on Windows it prints `link_time: not run on Windows` instead): that is the expected result, which [decision 0001](docs/decisions/0001-one-file-resolving-host-functions-at-run-time.md) explains, and the gate still exits 0. Browser conformance runs only where `OA_BROWSERS` names the engines. CI runs the same script on Linux, macOS and Windows, then runs the conformance suite on a matrix of older and newer Python and Node releases.

```sh
just bench
```

That builds, then runs `bench/bench.py`, `bench/bench.js` once per backend, `bench/compare_backends.js` and `bench/process_boundary.py`; [measurements](docs/measurements.md) lists the exact commands.

The benchmarks print every cost as a ratio to a baseline measured in the same process, which cancels the clock speed of the machine. Expect the orderings the decision records cite to hold on another machine, not the digits.

## Where to go next

- [docs/requirements.md](docs/requirements.md): what the architecture must achieve, and how each requirement is evaluated
- [docs/architecture.md](docs/architecture.md): how the pieces fit, and what is not evaluated
- [docs/decisions](docs/decisions): each decision with its evidence and the alternatives rejected
- [docs/measurements.md](docs/measurements.md): the benchmark results and how to reproduce them
- [docs/wire-format.md](docs/wire-format.md): the byte format every backend speaks

## Getting help

Open an issue on the repository.

## Licence

The repository is licensed under the MIT licence, in [LICENSE](LICENSE).
