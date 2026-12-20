#!/bin/sh
# The single decision point for the repository. It exits 0 only when every check below passes, and CI runs this same script on every operating system. A check that cannot run fails the gate instead of being skipped (on a Node too old for one of the failure-injection checks it fails, and only the version matrix sets OA_ALLOW_SKIPS=1 to skip them), with named exceptions: the generator tests skip the cases that need FIFOs, sockets or directory permissions on Windows, the permission case when run as root, the parent-step-after-a-link case on Windows (which reads '..' lexically, so there is nothing to refuse), and the two symbolic-link generator tests where links cannot be created, the browser conformance step runs only where OA_BROWSERS names the engines (CI sets it on Linux and the gate fails there if it is unset), and the link-time experiment needs a POSIX C compiler, so it is reported as not run on Windows. The matrix of Python and Node versions is a separate CI job, which runs the conformance cases and the frame corpus against the files this script builds.
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"

fail=0
note() { printf '%s\n' "$*" >&2; }

docs=$(git ls-files '*.md')

# The two banned dash forms are built from their parts so that this file itself contains neither.
spaced_double_hyphen=$(printf ' %s%s ' '-' '-')
em_dash=$(printf '\342\200\224')

# A file the index lists but the working tree lacks would make grep exit 2 for the whole batch, which a bare `if grep` reads as "no match", so a missing file is refused first and grep's own failure is told apart from a match below.
for listed in $(git ls-files); do
  [ -e "$listed" ] || { note "gate: $listed is tracked but missing from the working tree"; fail=1; }
done

# Prints whatever a grep run over a list of files says and fails the gate when it says anything: a match is printed, and so is a grep failure (an unreadable file), while a run with no match prints nothing. The exit status is not used, because xargs folds grep's "no match" and "error" statuses into one.
refuse_matches() {
  message=$1
  shift
  found=$(printf '%s\n' "$files" | xargs grep "$@" 2>&1) || true
  if [ -n "$found" ]; then
    printf '%s\n' "$found"
    note "$message"
    fail=1
  fi
}

# Prose never uses a spaced double hyphen or an em-dash as a dash.
files=$docs
refuse_matches "gate: a spaced double hyphen or em-dash appears in prose, or the check could not run" -n -F -e "$spaced_double_hyphen" -e "$em_dash"

# A public repository carries no local paths, email addresses or machine identifiers, in any tracked text file. This file is left out because it holds the patterns, and lock files because they hold registry addresses and checksums.
tracked=$(git ls-files | grep -v -e '^scripts/gate\.sh$' -e 'Cargo\.lock$' -e 'package-lock\.json$')
files=$tracked
refuse_matches "gate: a private identifier appears in a tracked file, or the check could not run" -I -n -E '/Users/|/home/[a-z]|[A-Za-z0-9._-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}|\.local\b'

# Every decision record cites evidence and lists rejected alternatives.
for record in docs/decisions/*.md; do
  [ -e "$record" ] || continue
  grep -q '^## Evidence' "$record" || { note "gate: $record has no Evidence section"; fail=1; }
  grep -q '^## Rejected alternatives' "$record" || { note "gate: $record has no Rejected alternatives section"; fail=1; }
done

# The frame-corpus parity run must keep covering both backends, because a loop that quietly lost the wasm module would still pass.
grep -q -F 'for backend in native wasm; do' conformance/parity.sh || { note "gate: conformance/parity.sh no longer runs both the native and the wasm backend"; fail=1; }
grep -q -F 'if [ "$actual" != "$expected" ]; then' conformance/parity.sh || { note "gate: conformance/parity.sh no longer compares each backend's digest with the Python one"; fail=1; }

# The Binaryen release the build accepts, the one CI installs and the one the README names are the same number.
binaryen=$(sed -n 's/^BINARYEN_VERSION = "\([0-9]*\)"$/\1/p' scripts/build.py)
[ -n "$binaryen" ] || { note "gate: scripts/build.py states no BINARYEN_VERSION"; fail=1; }
for file in .github/workflows/ci.yml README.md; do
  grep -q -F "binaryen@${binaryen}.0.0" "$file" || { note "gate: $file does not install binaryen@${binaryen}.0.0, the release scripts/build.py accepts"; fail=1; }
done

# The workflow is where R5 and R6 are enforced, so the gate checks that it still names every engine and the oldest version pair.
for needle in 'OA_BROWSERS=chromium firefox webkit' 'os: [ubuntu-22.04, macos-latest, windows-latest]' "{ os: windows-latest, python: '3.8', node: '10.4.0' }" "{ os: ubuntu-22.04, python: '3.8', node: '10.4.0' }" 'run: just gate' '--expect-refusal' 'python -W error conformance/run.py dist/python' 'OA_ALLOW_SKIPS: "1"' '--expect-required memory-copy-fill,signext --expect-rewrite-only refused' '--expect-rewrite-only compiles' 'OA_BACKEND=wasm node conformance/run.js dist/node/oa wasm' '[ "${{ matrix.node }}" = "14" ]' 'python conformance/encoder_parity.py dist' 'npm install --global binaryen@132.0.0 typescript' 'python conformance/decoder_parity.py dist' 'node conformance/integer_path_test.js dist/node/oa' 'python conformance/faulty_backend_test.py dist' 'python conformance/result_types_test.py' "{ os: macos-latest, python: '3.8', node: '16' }" '[ "${{ matrix.node }}" = "10.4.0" ] || [ "${{ matrix.node }}" = "14" ]'; do
  if ! grep -q -F -e "$needle" .github/workflows/ci.yml; then
    note "gate: the CI workflow no longer contains: $needle"
    fail=1
  fi
done
if [ "$fail" -ne 0 ]; then
  note "gate: FAILED"
  exit 1
fi

# Code checks. Each tool is required: a missing one fails the gate instead of skipping the check.
py=python3
# A python3 that does not run (the Microsoft Store stub that Windows puts on the path) is passed over for python.
command -v python3 >/dev/null 2>&1 && python3 -c 'import sys' >/dev/null 2>&1 || py=python

# CI runs the browser step on Linux: a missing OA_BROWSERS there would silently drop it.
if [ -n "${CI:-}" ] && [ "${RUNNER_OS:-}" = "Linux" ] && [ -z "${OA_BROWSERS:-}" ]; then
  note "gate: OA_BROWSERS is unset on a Linux CI runner"
  exit 1
fi

cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
"$py" scripts/build.py

# The facade generator rejects what would shadow the facades' own names, and every valid schema shape yields code that parses.
"$py" gen/test_generate.py

# The experiment behind decision 0001: a run-time-resolved module must load in both hosts.
"$py" experiments/link_time.py

# One conformance suite, run against every backend the build emits. Each run asserts which backend answered.
# A warning is a failure: an import that prints one (the C API version the module declares, say) is not a clean import.
"$py" -W error conformance/run.py dist/python
node conformance/run.js dist/node/oa native
OA_BACKEND=wasm node conformance/run.js dist/node/oa wasm

# The generated TypeScript declarations compile, with a use of each export shape. tsc comes from `npm install --global typescript`, like wasm-opt from Binaryen.
command -v tsc >/dev/null 2>&1 || { note "gate: tsc is not on the path (npm install --global typescript)"; exit 1; }
tsc --noEmit --strict --target es2020 --lib es2020,dom --module esnext --moduleResolution bundler conformance/types_use.ts

# The generated Python facade type-checks and its annotations say what the schema says. mypy comes from `pip install mypy`.
"$py" -m mypy --version >/dev/null 2>&1 || { note "gate: mypy is not installed (pip install mypy)"; exit 1; }
"$py" conformance/check_types.py dist

# The browser facade, in real engines. Playwright and the engines are only needed where this runs, so the step is opt-in: set OA_BROWSERS to the engines to run (CI does), and the gate says when it did not.
if [ -n "${OA_BROWSERS:-}" ]; then
  # Word splitting is intended: OA_BROWSERS is a space-separated list of engine names.
  # shellcheck disable=SC2086
  node conformance/run_web.js dist/web/oa $OA_BROWSERS
else
  printf 'gate: browser conformance not run (set OA_BROWSERS to the engines to run)\n'
fi

# The lowered module compiles here; whether the compiler's own output does depends on the engine, which the version matrix pins.
node experiments/unlowered_wasm.js dist/unlowered/oa_wasm.wasm dist/node/oa/oa.wasm
# The modules for the per-pass check are produced here, where wasm-opt is, and compiled by the version-pair jobs on their own Node.
node experiments/lowering_passes.js produce dist/unlowered/oa_wasm.wasm dist/lowering-passes
node experiments/lowering_passes.js check dist/lowering-passes

# Requirement R4: a new operation needs an edit to the schema and the core only.
"$py" scripts/check_add_operation.py

# Byte-level parity and robustness: every backend answers one corpus of valid, malformed and mutated frames with identical bytes.
sh conformance/parity.sh "$py" dist
"$py" conformance/decoder_parity.py dist
"$py" conformance/encoder_parity.py dist
node conformance/integer_path_test.js dist/node/oa
"$py" conformance/faulty_backend_test.py dist
"$py" conformance/result_types_test.py

# The wasm adapter reads addresses above 2 GiB as unsigned, and a file in the wrong host or an unusable native file fails safely (requirement R9).
node conformance/wasm_caller_test.js
"$py" conformance/host_mismatch.py dist

printf 'gate: ok (documents checked: %s)\n' "$(printf '%s\n' "$docs" | grep -c .)"
