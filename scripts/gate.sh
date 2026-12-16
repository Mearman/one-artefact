#!/bin/sh
# The single decision point for the repository. It exits 0 only when every check below passes, and CI runs this same script on every operating system. Checks are added here as the repository gains code; a check that cannot run on a platform fails loudly instead of being skipped.
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"

fail=0
note() { printf '%s\n' "$*" >&2; }

docs=$(git ls-files '*.md')

# The two banned dash forms are built from their parts so that this file itself contains neither.
spaced_double_hyphen=$(printf ' %s%s ' '-' '-')
em_dash=$(printf '\342\200\224')

# Prose never uses a spaced double hyphen or an em-dash as a dash.
if printf '%s\n' "$docs" | xargs grep -n -F -e "$spaced_double_hyphen" -e "$em_dash"; then
  note "gate: a spaced double hyphen or em-dash appears in prose"
  fail=1
fi

# A public repository carries no local paths, account email addresses or machine identifiers.
if printf '%s\n' "$docs" | xargs grep -n -E '/Users/|/home/[a-z]|@exadev\.io|\.local\b'; then
  note "gate: a private identifier appears in a document"
  fail=1
fi

# Every decision record cites evidence and lists rejected alternatives.
for record in docs/decisions/*.md; do
  [ -e "$record" ] || continue
  grep -q '^## Evidence' "$record" || { note "gate: $record has no Evidence section"; fail=1; }
  grep -q '^## Rejected alternatives' "$record" || { note "gate: $record has no Rejected alternatives section"; fail=1; }
done

if [ "$fail" -ne 0 ]; then
  note "gate: FAILED"
  exit 1
fi

# Code checks. Each tool is required: a missing one fails the gate instead of skipping the check.
py=python3
command -v python3 >/dev/null 2>&1 || py=python

cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
"$py" scripts/build.py

# The experiment behind decision 0001: a run-time-resolved module must load in both hosts.
"$py" experiments/link_time.py

# One conformance suite, run against every backend the build emits. Each run asserts which backend answered.
"$py" conformance/run.py dist/python
node conformance/run.js dist/node/oa native
OA_BACKEND=wasm node conformance/run.js dist/node/oa wasm

# The browser facade, in real engines. Playwright and the engines are only needed where this runs, so the step is opt-in: set OA_BROWSERS to the engines to run (CI does), and the gate says when it did not.
if [ -n "${OA_BROWSERS:-}" ]; then
  # Word splitting is intended: OA_BROWSERS is a space-separated list of engine names.
  # shellcheck disable=SC2086
  node conformance/run_web.js dist/web/oa $OA_BROWSERS
else
  printf 'gate: browser conformance not run (set OA_BROWSERS to the engines to run)\n'
fi

# Requirement R4: a new operation needs an edit to the schema and the core only.
"$py" scripts/check_add_operation.py

# Byte-level parity and robustness: every backend answers one corpus of valid, malformed and mutated frames with identical bytes.
frames=$(mktemp)
"$py" conformance/frames.py write "$frames"
expected=$("$py" conformance/frames.py hash dist/python "$frames")
for backend in native wasm; do
  actual=$(OA_BACKEND=$backend node conformance/frames.js dist/node/oa "$backend" "$frames")
  if [ "$actual" != "$expected" ]; then
    rm -f "$frames"
    note "gate: the $backend backend answered the frame corpus differently from the Python native module"
    exit 1
  fi
done
rm -f "$frames"
printf 'gate: frame corpus digests match (%s)\n' "$expected"

printf 'gate: ok (documents checked: %s)\n' "$(printf '%s\n' "$docs" | grep -c .)"
