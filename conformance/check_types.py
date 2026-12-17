"""The generated Python facade type-checks under mypy --strict, and its annotations say what the schema says.

Usage: check_types.py <dist directory>
mypy runs over the facade and a file of correct uses, which must pass, and over a file of misuses, where the lines marked `# error` must each be refused and no other line may be. mypy comes from `pip install mypy`, like tsc and wasm-opt for the other facades.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def mypy(*targets, dist):
    # A minimal environment keeps the caller's PYTHONPATH and settings out of the check. SYSTEMROOT is the one variable passed through: Windows interpreters before 3.12 cannot seed their hash randomisation without it and abort at start-up.
    env = {"MYPYPATH": str(dist / "python"), "PATH": "/usr/bin:/bin"}
    if "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    return subprocess.run(
        [sys.executable, "-m", "mypy", "--strict", "--no-incremental", "--python-executable", sys.executable, *map(str, targets)],
        capture_output=True,
        text=True,
        env=env,
    )


def main():
    dist = Path(sys.argv[1]).resolve()
    good = mypy(dist / "python" / "oa", HERE / "py_types_use.py", dist=dist)
    if good.returncode != 0:
        print("FAIL the generated facade or a correct use does not pass mypy --strict:\n" + good.stdout[-1500:] + good.stderr[-500:])
        return 1
    misuse = HERE / "py_types_misuse.py"
    marked = {number for number, line in enumerate(misuse.read_text(encoding="utf-8").splitlines(), 1) if line.rstrip().endswith("# error")}
    bad = mypy(misuse, dist=dist)
    refused = {int(match.group(1)) for match in re.finditer(r"py_types_misuse\.py:(\d+): error", bad.stdout)}
    if refused != marked:
        print("FAIL mypy refused lines %s of py_types_misuse.py where %s were marked:\n%s" % (sorted(refused), sorted(marked), bad.stdout[-1500:]))
        return 1
    print("types: the Python facade passes mypy --strict and its annotations refuse every marked misuse")
    return 0


if __name__ == "__main__":
    sys.exit(main())
