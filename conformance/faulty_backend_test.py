"""The Python facade refuses a response the core would never send, as the Node facade does.

Usage: faulty_backend_test.py <dist directory>
The facade is given a stand-in backend that answers with chosen bytes. A truncated response, a response with trailing bytes, a response of another type, an empty response and an error response of the wrong shape must each be Malformed on the integer path and on the generic path, and never a host error such as an IndexError.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "python"))
import oa  # noqa: E402

OK = b"\x00\x03" + struct.pack("<q", 5)
ERROR = b"\x01\x07\x02\x00\x00\x00\x03" + struct.pack("<q", 3) + b"\x05\x03\x00\x00\x00abc"

CASES = [
    ("a truncated response", b"\x00\x03\x05"),
    ("a response with trailing bytes", OK + b"\x00"),
    ("a response of another type", b"\x00\x05" + bytes(8)),
    ("an empty response", b""),
    ("an error response whose value is not a code and a message", b"\x01\x00"),
    ("an error response with trailing bytes", ERROR + b"\x00"),
]


def main():
    real = oa._native_call
    failures = 0
    try:
        for label, response in [("a well-formed response", OK)] + CASES:
            oa._native_call = lambda op, payload, response=response: response
            for path, call in (("integer", lambda: oa.add(2, 3)), ("generic", lambda: oa.echo(None))):
                if path == "generic" and label == "a well-formed response":
                    continue
                try:
                    got = call()
                    verdict = "returned %r" % (got,)
                except oa.OaError as error:
                    verdict = type(error).__name__
                except Exception as error:  # noqa: BLE001 - a host error is the defect under test
                    verdict = "host error " + type(error).__name__
                expected = "returned 5" if label == "a well-formed response" else "Malformed"
                if verdict != expected:
                    failures += 1
                    print("FAIL %s path, %s: expected %s, got %s" % (path, label, expected, verdict))
    finally:
        oa._native_call = real
    if failures:
        return 1
    print("faulty backend: the Python facade refuses a response the core would never send")
    return 0


if __name__ == "__main__":
    sys.exit(main())
