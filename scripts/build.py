#!/usr/bin/env python3
"""Builds every artefact and assembles dist/ from the sources.

dist/python/oa and dist/node/oa are the two consumer packages. The native module is one compiled file copied under the two names the runtimes import; the wasm module is copied beside the Node facade. Nothing under dist/ is committed.

Usage: build.py
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def run(*command):
    subprocess.run(command, cwd=ROOT, check=True)


def native_library():
    names = {"linux": "liboa_native.so", "darwin": "liboa_native.dylib", "win32": "oa_native.dll"}
    return ROOT / "target" / "release" / names[sys.platform]


def main():
    run("cargo", "build", "--release", "-p", "oa-native")
    run("cargo", "build", "--release", "-p", "oa-wasm", "--target", "wasm32-unknown-unknown")
    shutil.rmtree(DIST, ignore_errors=True)
    run(sys.executable, "gen/generate.py", "schema/api.json", str(DIST))
    python_name = "_oa_native.pyd" if sys.platform == "win32" else "_oa_native.abi3.so"
    shutil.copyfile(native_library(), DIST / "python" / "oa" / python_name)
    shutil.copyfile(native_library(), DIST / "node" / "oa" / "_oa_native.node")
    wasm = ROOT / "target" / "wasm32-unknown-unknown" / "release" / "oa_wasm.wasm"
    shutil.copyfile(wasm, DIST / "node" / "oa" / "oa.wasm")


if __name__ == "__main__":
    main()
