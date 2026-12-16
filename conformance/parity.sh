#!/bin/sh
# Byte-level parity and robustness: every backend answers one corpus of valid, mistyped, malformed and mutated request frames with identical bytes.
# Usage: parity.sh <python executable> <dist directory>
# Exits 0 only when the Python native module, the Node native module and the wasm module all produce the same digest. A backend that crashes, or is unusable after a hostile frame, fails the run.
set -eu

py=$1
dist=$2
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

frames=$(mktemp)
trap 'rm -f "$frames"' EXIT

"$py" "$here/frames.py" write "$frames"
expected=$("$py" "$here/frames.py" hash "$dist/python" "$frames")
for backend in native wasm; do
  actual=$(OA_BACKEND=$backend node "$here/frames.js" "$dist/node/oa" "$backend" "$frames")
  if [ "$actual" != "$expected" ]; then
    echo "parity: the $backend backend answered the frame corpus differently from the Python native module" >&2
    exit 1
  fi
done
echo "parity: frame corpus digests match ($expected)"
