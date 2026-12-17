# Task runner for the repository. Every recipe is a short sequence of commands over scripts that hold the real logic, so the scripts stay usable without `just` and CI exercises this file by running `just gate`. `just` is used rather than `make` because it runs the same on Linux, macOS and Windows, where `make` is not installed by default.

set shell := ["bash", "-cu"]

python := if os() == "windows" { "python" } else { "python3" }

# List the recipes.
default:
    @just --list

# Generate the facades and build the native and wasm modules under dist/.
build:
    {{python}} scripts/build.py

# Format, lint, test, build and run every conformance suite; exits 0 only when all hold.
gate:
    sh scripts/gate.sh

# Run the unit tests of the generator.
test-generator:
    {{python}} gen/test_generate.py

# Format the Rust sources.
fmt:
    cargo fmt --all

# Check formatting and lints without changing anything.
lint:
    cargo fmt --all -- --check
    cargo clippy --workspace --all-targets -- -D warnings

# Run every benchmark against a fresh build.
bench: build
    {{python}} bench/bench.py dist/python
    PYTHON={{python}} OA_BACKEND=native node bench/bench.js dist/node/oa
    PYTHON={{python}} OA_BACKEND=wasm node bench/bench.js dist/node/oa
    node bench/compare_backends.js dist/node/oa
    {{python}} bench/process_boundary.py dist/python
