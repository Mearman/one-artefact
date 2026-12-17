"""The Python and Node facades write the same request bytes for the same call, and refuse the same calls.

Usage: encoder_parity.py <dist directory>
Each typed case of conformance/cases.json is given to both facades with a stand-in backend that records what it was sent. The bytes must match case by case, which the shared cases cannot show on their own: they compare results, and a facade that wrote a different but equally decodable request would pass them. The schema the repository ships uses only some of the parameter types the generator supports, so a second schema, conformance/extra_schema.json, is generated into a temporary directory and held to the same comparison on conformance/extra_cases.json.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "gen"))
import generate  # noqa: E402


def lines(command):
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.splitlines()


def compare(label, dist, cases):
    python = lines([sys.executable, str(HERE / "encoder_bytes.py"), str(dist / "python"), str(cases)])
    node = lines(["node", str(HERE / "encoder_bytes.js"), str(dist / "node" / "oa"), str(cases)])
    if len(python) != len(node) or not python:
        print("encoder parity (%s): the facades reported different numbers of cases (%d and %d)" % (label, len(python), len(node)))
        return 0, 1
    failures = 0
    for left, right in zip(python, node):
        if left != right:
            failures += 1
            print("FAIL (%s) the Python facade sent %s, the Node facade %s" % (label, left[:160], right[:160]))
    return len(python), failures


def main():
    dist = Path(sys.argv[1]).resolve()
    total, failures = compare("shipped schema", dist, HERE / "cases.json")
    with tempfile.TemporaryDirectory() as work:
        extra = Path(work) / "dist"
        schema_text = (HERE / "extra_schema.json").read_text(encoding="utf-8")
        digest = generate.schema_digest(schema_text.encode("utf-8"))
        generate.generate(json.loads(schema_text), str(extra), digest)
        # The Python facade checks the native module's schema when it is imported, so a stand-in module that answers the reserved operation with this schema's fingerprint replaces the compiled one; the encoder check then replaces its calls.
        (extra / "python" / "oa" / "_oa_native.py").write_text(
            "import struct\n\n\ndef call(op, payload):\n    return b'\\x00\\x03' + struct.pack('<q', %d)\n" % digest,
            encoding="utf-8",
        )
        more, trouble = compare("extra schema", extra, HERE / "extra_cases.json")
    total += more
    failures += trouble
    if failures:
        return 1
    print("encoder parity: both facades write the same request bytes for all %d typed cases, including parameter types the shipped schema does not use" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
