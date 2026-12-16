"""The Python and Node facades write the same request bytes for the same call, and refuse the same calls.

Usage: encoder_parity.py <dist directory>
Each typed case of conformance/cases.json is given to both facades with a stand-in backend that records what it was sent. The bytes must match case by case, which the shared cases cannot show on their own: they compare results, and a facade that wrote a different but equally decodable request would pass them.
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def lines(command):
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.splitlines()


def main():
    dist = Path(sys.argv[1]).resolve()
    python = lines([sys.executable, str(HERE / "encoder_bytes.py"), str(dist / "python")])
    node = lines(["node", str(HERE / "encoder_bytes.js"), str(dist / "node" / "oa")])
    if len(python) != len(node) or not python:
        print("encoder parity: the facades reported different numbers of cases (%d and %d)" % (len(python), len(node)))
        return 1
    failures = 0
    for left, right in zip(python, node):
        if left != right:
            failures += 1
            print("FAIL the Python facade sent %s, the Node facade %s" % (left[:160], right[:160]))
    if failures:
        return 1
    print("encoder parity: both facades write the same request bytes for all %d typed cases" % len(python))
    return 0


if __name__ == "__main__":
    sys.exit(main())
