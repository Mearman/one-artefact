#!/usr/bin/env python3
"""Failure injection for requirement R9: the native file in the wrong host, and an unusable native file.

Usage: host_mismatch.py <dist directory>
Checks, and exits 1 on the first that fails:
1. The file imported as the other host's module: a Python process calls the file's Node entry point, where no Node-API function exists. It must return NULL without crashing.
2. A native file that is not a loadable library (a stand-in for a file built for another platform): the Node facade must fall back to the wasm module and still answer, and a caller who requires the native backend must get an error.
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def wrong_host(dist):
    suffix = ".pyd" if sys.platform == "win32" else ".abi3.so"
    library = ctypes.CDLL(str(Path(dist) / "python" / "oa" / ("_oa_native" + suffix)))
    entry = library.napi_register_module_v1
    entry.restype = ctypes.c_void_p
    entry.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    result = entry(None, None)
    assert result is None, "the Node entry point returned a module in a host with no Node-API"
    print("host_mismatch: the Node entry point refuses a host with no Node-API, without crashing")


def unusable_native_file(dist):
    with tempfile.TemporaryDirectory() as work:
        package = Path(work) / "oa"
        shutil.copytree(Path(dist) / "node" / "oa", package)
        (package / "_oa_native.node").write_bytes(b"this is not a shared library")
        probe = "const oa = require(process.argv[1]); if (oa.backend !== 'wasm' || oa.add(2n, 3n) !== 5n) throw new Error('no fallback');"
        subprocess.run(["node", "-e", probe, str(package)], check=True)
        forced = subprocess.run(
            ["node", "-e", "require(process.argv[1])", str(package)],
            env={**os.environ, "OA_BACKEND": "native"},
            capture_output=True,
        )
        assert forced.returncode != 0, "OA_BACKEND=native accepted an unusable native file"
    print("host_mismatch: an unusable native file falls back to wasm, and is an error when native is required")


def main():
    wrong_host(sys.argv[1])
    unusable_native_file(sys.argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
