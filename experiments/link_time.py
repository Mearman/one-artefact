#!/usr/bin/env python3
"""Compares referencing host functions at link time with resolving them at run time.

Usage: link_time.py Builds experiments/probe.c twice, once with the host functions as ordinary undefined symbols and once with every host function looked up by name when it is first needed, and imports each build from Python and from Node. It prints one line per build and host, and exits 1 unless every run-time-resolved import succeeds. The link-time build's results are reported, not asserted, because they differ by platform and loader.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

PYTHON_IMPORT = "import sys; sys.path.insert(0, sys.argv[1]); import probe; assert probe.ping() == 1; print('ok')"
NODE_IMPORT = "const m = require(process.argv[1]); if (m.ping() !== 1) throw new Error('bad'); console.log('ok');"


def last_line(text):
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return lines[-1][:140] if lines else "(no output)"


def build(compiler, directory, name, extra):
    flags = ["-shared", "-fPIC", "-O1"]
    if sys.platform == "darwin":
        flags += ["-undefined", "dynamic_lookup"]
    output = directory / name
    subprocess.run([compiler, *flags, *extra, "-o", str(output), str(HERE / "probe.c")], check=True)
    return output


def main():
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if sys.platform == "win32" or compiler is None:
        print("link_time: skipped: needs a POSIX C compiler")
        return 0
    failures = 0
    with tempfile.TemporaryDirectory() as work:
        directory = Path(work)
        for variant, extra in (("link time", ["-DDIRECT"]), ("run time", [])):
            python_dir = directory / ("py-" + variant.replace(" ", "-"))
            python_dir.mkdir()
            shared = build(compiler, python_dir, "probe.so", extra)
            node_file = python_dir / "probe.node"
            shutil.copyfile(shared, node_file)
            python = subprocess.run([sys.executable, "-c", PYTHON_IMPORT, str(python_dir)], capture_output=True, text=True)
            node = subprocess.run(["node", "-e", NODE_IMPORT, str(node_file)], capture_output=True, text=True)
            for host, result in (("python", python), ("node", node)):
                outcome = "ok" if result.returncode == 0 else "FAILED: " + last_line(result.stderr)
                print("%-9s resolved at %-9s %s" % (host, variant, outcome))
                if variant == "run time" and result.returncode != 0:
                    failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
