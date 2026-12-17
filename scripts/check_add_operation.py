#!/usr/bin/env python3
"""Checks requirement R4: adding an operation edits the core and the schema, and nothing else.

Usage: check_add_operation.py

Copies the working tree to a temporary directory, adds an operation there by editing only schema/api.json and crates/core/src/ops.rs, builds, and calls the new operation from the Python facade, from the Node facade on the native module and from the Node facade on the wasm module. The repository itself is never modified. Exits 0 only when all three calls return the expected result.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DISPATCH_ANCHOR = "        5 => divide(args),\n"
DISPATCH_NEW = DISPATCH_ANCHOR + "        6 => negate(args),\n"
FUNCTION = """
fn negate(args: Vec<Value>) -> Result<Value, Error> {
    let [Value::Int(a)] = args.as_slice() else {
        return Err(bad("expected one integer"));
    };
    a.checked_neg().map(Value::Int).ok_or_else(|| Error::new(Code::Domain, "integer overflow"))
}
"""
OPERATION = {
    "id": 6,
    "name": "negate",
    "doc": "Negates an integer. Fails with Domain for the most negative value.",
    "params": [{"name": "a", "type": "i64"}],
    "result": "i64",
}


def tracked_files():
    listing = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, check=True, capture_output=True, text=True
    )
    return [line for line in listing.stdout.splitlines() if (ROOT / line).is_file()]


def run(command, cwd, env=None, stdin_path=None):
    if stdin_path is None:
        subprocess.run(command, cwd=cwd, check=True, env=env)
    else:
        subprocess.run(command, cwd=cwd, check=True, env=env, input=stdin_path.read_bytes())


def main():
    with tempfile.TemporaryDirectory() as work:
        copy = Path(work) / "copy"
        for relative in tracked_files():
            destination = copy / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, destination)

        schema_path = copy / "schema" / "api.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        schema["operations"].append(OPERATION)
        schema_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")

        ops_path = copy / "crates" / "core" / "src" / "ops.rs"
        ops = ops_path.read_text(encoding="utf-8")
        if DISPATCH_ANCHOR not in ops:
            raise SystemExit("check_add_operation: the dispatch table no longer contains the anchor line")
        ops_path.write_text(ops.replace(DISPATCH_ANCHOR, DISPATCH_NEW) + FUNCTION, encoding="utf-8")

        run([sys.executable, "scripts/build.py"], copy)

        run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, 'dist/python'); import oa; assert oa.negate(5) == -5, oa.negate(5)"],
            copy,
        )
        for backend in ("native", "wasm"):
            run(
                ["node", "-e", "const oa = require('./dist/node/oa'); if (oa.negate(5n) !== -5n) throw new Error('negate')"],
                copy,
                {**os.environ, "OA_BACKEND": backend},
            )
        # The browser facade cannot be run here, but it must at least parse and export the new operation.
        web = copy / "dist" / "web" / "oa" / "index.mjs"
        run(["node", "--check", "--input-type=module"], copy, stdin_path=web)
        # Importing the module tests the binding itself, which a search for the name in the text would not: the function could be defined and left out of the export list.
        run(["node", "--input-type=module", "-e", "const m = await import(process.argv[1]); if (typeof m.negate !== 'function') throw new Error('negate is not exported')", web.as_uri()], copy)
        print("check_add_operation: the new operation answers from Python native and from Node native and wasm, and the browser facade exports it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
