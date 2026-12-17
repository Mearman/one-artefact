"""Prints, for each typed call of conformance/cases.json, the bytes the Python facade sends to the backend, or `none` when it refuses the call before sending.

Usage: encoder_bytes.py <package dir> [cases file]

The same lines as encoder_bytes.js prints for the Node facade; encoder_parity.py compares them.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import oa  # noqa: E402
from run import to_value  # noqa: E402

sent = []


def stand_in(op, payload):
    sent.append(bytes(payload).hex())
    return b"\x00\x00"


oa._native_call = stand_in
for case in json.loads(Path(sys.argv[2] if len(sys.argv) > 2 else HERE / "cases.json").read_text(encoding="utf-8"))["cases"]:
    if "op" not in case:
        continue
    del sent[:]
    try:
        getattr(oa, case["op"])(*[to_value(a) for a in case["args"]])
    except Exception:  # noqa: BLE001 - the stand-in answers null, which an integer function refuses; only what was sent matters here
        pass
    print(case["name"] + " " + (sent[0] if sent else "none"))
