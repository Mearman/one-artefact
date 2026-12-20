#!/usr/bin/env python3
"""Builds every artefact and assembles dist/ from the sources.

dist/python/oa, dist/node/oa and dist/web/oa are the consumer packages. The native module is one compiled file copied under the two names the runtimes import; the wasm module is copied beside the Node and browser facades. Nothing under dist/ is committed.

Usage: build.py
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
# The Binaryen release the lowering was checked against (decision 0003). A newer release can emit an encoding that the oldest supported engine refuses while `--mvp-features` still validates it, so the build accepts only this one; moving to another release means rerunning `experiments/lowering_passes.js` and the Node 10.4 jobs with it, then changing this number, the README and the CI install together.
BINARYEN_VERSION = "132"


def run(*command):
    subprocess.run(command, cwd=ROOT, check=True)


def target_directory():
    """Cargo's target directory, wherever CARGO_TARGET_DIR or the cargo configuration put it."""
    metadata = subprocess.run(["cargo", "metadata", "--format-version", "1", "--no-deps"], cwd=ROOT, check=True, capture_output=True, text=True)
    return Path(json.loads(metadata.stdout)["target_directory"])


def native_library():
    names = {"linux": "liboa_native.so", "darwin": "liboa_native.dylib", "win32": "oa_native.dll"}
    return target_directory() / "release" / names[sys.platform]


def lower_wasm(source, destination):
    """Rewrites the compiler's wasm to the original feature set.

    The compiler emits post-1.0 instructions (bulk memory and sign extension), which the oldest supported engine rejects at compile time, and an encoding of indirect calls that a later engine rejects (see decision 0003 and `experiments/lowering_passes.js` for which engine needs what). Rewriting the module with Binaryen re-encodes the calls, the two lowering passes replace the instructions with 1.0 equivalents, and `--mvp-features` disables the later features Binaryen itself knows. That last flag is not a proof that an engine accepts the output (a later Binaryen release emits an encoding the oldest supported engine refuses although it validates), which is why the release is pinned.
    """
    tool = shutil.which("wasm-opt")
    if tool is None:
        raise SystemExit("build: wasm-opt (Binaryen) is required on PATH to lower the wasm module")
    reported = subprocess.run([tool, "--version"], check=True, capture_output=True, text=True).stdout
    found = re.search(r"version (\d+)", reported)
    if found is None or found.group(1) != BINARYEN_VERSION:
        raise SystemExit("build: wasm-opt reports %r but the lowering is checked against Binaryen %s only: npm install --global binaryen@%s.0.0" % (reported.strip(), BINARYEN_VERSION, BINARYEN_VERSION))
    run(
        tool,
        str(source),
        "-O3",
        "--llvm-memory-copy-fill-lowering",
        "--signext-lowering",
        "--llvm-nontrapping-fptoint-lowering",
        "--mvp-features",
        "-o",
        str(destination),
    )


def main():
    run("cargo", "build", "--release", "-p", "oa-native")
    run("cargo", "build", "--release", "-p", "oa-wasm", "--target", "wasm32-unknown-unknown")
    shutil.rmtree(DIST, ignore_errors=True)
    run(sys.executable, "gen/generate.py", "schema/api.json", str(DIST))
    python_name = "_oa_native.pyd" if sys.platform == "win32" else "_oa_native.abi3.so"
    shutil.copyfile(native_library(), DIST / "python" / "oa" / python_name)
    shutil.copyfile(native_library(), DIST / "node" / "oa" / "_oa_native.node")
    lower_wasm(
        target_directory() / "wasm32-unknown-unknown" / "release" / "oa_wasm.wasm",
        DIST / "node" / "oa" / "oa.wasm",
    )
    shutil.copyfile(DIST / "node" / "oa" / "oa.wasm", DIST / "web" / "oa" / "oa.wasm")
    # The compiler's own output, kept beside the packages (not inside one) so the lowering's purpose can be shown on the oldest engines.
    (DIST / "unlowered").mkdir()
    shutil.copyfile(target_directory() / "wasm32-unknown-unknown" / "release" / "oa_wasm.wasm", DIST / "unlowered" / "oa_wasm.wasm")
    print("build: wrote dist/python/oa, dist/node/oa and dist/web/oa")


if __name__ == "__main__":
    main()
