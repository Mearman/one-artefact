"""The facades check a decoded result against the type the schema declares, for the result types the shipped schema never returns.

Usage: result_types_test.py
The extra schema declares an operation returning bytes and one returning a list of strings. Each facade, given a stand-in backend, decodes a response of the declared type and refuses one of another type as malformed.
"""
import copy
import json
import pickle
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "gen"))
import generate  # noqa: E402


def text(value):
    raw = value.encode()
    return b"\x05" + struct.pack("<I", len(raw)) + raw


BYTES_OK = b"\x00\x06" + struct.pack("<I", 2) + b"\x01\x02"
LIST_OK = b"\x00\x07" + struct.pack("<I", 2) + text("a") + text("bc")
# A map that declares two entries with nine bytes left, where each entry needs at least five: the facade's own bound refuses it before any entry is read, so the message names the count and not a truncation partway through.
MAP_COUNT = b"\x00\x08" + struct.pack("<I", 2) + bytes(9)
# Both facades word each refusal the same way, so a message names the same fault in either language.
MESSAGES = [("map count", MAP_COUNT, "map count exceeds input"), ("empty response", b"", "empty response")]
WRONG = {
    "bytes_back": [b"\x00" + text("z"), b"\x00\x03" + struct.pack("<q", 1), b"\x00\x07" + struct.pack("<I", 0)],
    "strings_back": [b"\x00\x06" + struct.pack("<I", 0), b"\x00\x07" + struct.pack("<I", 1) + b"\x03" + struct.pack("<q", 1), b"\x00" + text("z")],
}


def main():
    schema_text = (HERE / "extra_schema.json").read_text(encoding="utf-8")
    digest = generate.schema_digest(schema_text.encode("utf-8"))
    failures = 0
    with tempfile.TemporaryDirectory() as work:
        dist = Path(work) / "dist"
        generate.generate(json.loads(schema_text), str(dist), digest)
        (dist / "python" / "oa" / "_oa_native.py").write_text("import struct\n\n\ndef call(op, payload):\n    return b'\\x00\\x03' + struct.pack('<q', %d)\n" % digest, encoding="utf-8")
        sys.path.insert(0, str(dist / "python"))
        import oa

        def run(label, call, response, expect):
            nonlocal failures
            oa._native_call = lambda op, payload: response
            try:
                got = call()
            except oa.OaError as error:
                got = type(error).__name__
            if got != expect:
                failures += 1
                print("FAIL python %s: expected %r, got %r" % (label, expect, got))

        run("bytes result", lambda: oa.bytes_back(b"x"), BYTES_OK, b"\x01\x02")
        run("list result", lambda: oa.strings_back(["x"]), LIST_OK, ["a", "bc"])
        for label, call in (("bytes_back", lambda: oa.bytes_back(b"x")), ("strings_back", lambda: oa.strings_back(["x"]))):
            for response in WRONG[label]:
                run(label + " answered with another type", call, response, "Malformed")
        # A scalar float parameter refuses an int by its own check, and the message says so; without the check the refusal would still happen, but from deep inside the encoder.
        try:
            oa.scale(2, 1)
            failures += 1
            print("FAIL python scalar float: an int was accepted")
        except TypeError as error:
            if "expected float" not in str(error):
                failures += 1
                print("FAIL python scalar float: expected the facade's own message, got %r" % str(error))
        for label, response, message in MESSAGES:
            oa._native_call = lambda op, payload, response=response: response
            try:
                oa.chunks([b"x"], "y")
                failures += 1
                print("FAIL python %s: the response was accepted" % label)
            except oa.OaError as error:
                if message not in str(error):
                    failures += 1
                    print("FAIL python %s: expected a message containing %r, got %r" % (label, message, str(error)))
        # An error survives copy and pickle with its class, code and message, which a process pool needs to re-raise it in the parent.
        annotated = oa.Domain(4, "overflow")
        annotated.row = 7
        for error in (oa.Domain(4, "overflow"), oa.OaError(99, "unknown code"), annotated):
            for label, clone in (("copy", copy.copy(error)), ("deepcopy", copy.deepcopy(error)), ("pickle", pickle.loads(pickle.dumps(error)))):
                if (type(clone), clone.code, str(clone), vars(clone)) != (type(error), error.code, str(error), vars(error)):
                    failures += 1
                    print("FAIL python %s of %s: got %r" % (label, type(error).__name__, (type(clone).__name__, clone.code, str(clone))))
        node = subprocess.run(["node", str(HERE / "result_types_test.js"), str(dist / "node" / "oa"), json.dumps({"ok": {"bytes_back": BYTES_OK.hex(), "strings_back": LIST_OK.hex()}, "wrong": {k: [r.hex() for r in v] for k, v in WRONG.items()}, "messages": [[label, response.hex(), message] for label, response, message in MESSAGES]})], capture_output=True, text=True)
        sys.stdout.write(node.stdout)
        sys.stderr.write(node.stderr)
        failures += node.returncode != 0
    if failures:
        return 1
    print("result types: both facades decode a bytes and a list result and refuse a result of another type")
    return 0


if __name__ == "__main__":
    sys.exit(main())
