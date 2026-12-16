"""Every decoder of the wire format accepts and refuses the same inputs, with the same error.

Usage: decoder_parity.py <dist directory>
The frames of the parity corpus are given to the core's decoder, as the request of an operation that echoes its argument, to the Python facade's response decoder and to the Node facade's, each after a success status byte. A frame the core refuses as Malformed or Limit must be refused by each facade with the same code, and a frame the core decodes must be decoded by each. A facade that raised a host error, or accepted what the core refuses, is reported with the first frame it differs on.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import frames  # noqa: E402


def core_verdict(native_call, frame):
    response = bytes(native_call(4, frame))
    if response[0] == 0:
        return "o"
    code = int.from_bytes(response[7:15], "little", signed=True)
    # Only the decoder's own refusals are compared; an operation's argument errors come after a successful decode.
    return str(code) if code in (1, 5) else "o"


def python_verdict(oa, frame):
    try:
        oa._result(b"\x00" + frame)
        return "o"
    except oa.OaError as error:
        return str(error.code)
    except Exception:  # noqa: BLE001 - any other error is a host error and a defect
        return "x"


def main():
    dist = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(dist / "python"))
    import oa
    from oa import _oa_native

    corpus = frames.corpus()
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "corpus"
        frames.write(str(path))
        node = subprocess.run(["node", str(HERE / "decoder_verdicts.js"), str(dist / "node" / "oa"), str(path)], check=True, capture_output=True, text=True).stdout.strip()
    failures = 0
    for index, (_, frame) in enumerate(corpus):
        expected = core_verdict(_oa_native.call, frame)
        got = {"python": python_verdict(oa, frame), "node": node[index]}
        for name, verdict in got.items():
            if verdict != expected:
                failures += 1
                if failures <= 5:
                    print("FAIL frame %d: the core answers %s and the %s facade %s" % (index, expected, name, verdict))
    if failures:
        print("decoder parity: %d disagreements" % failures)
        return 1
    print("decoder parity: the core, the Python facade and the Node facade accept and refuse every corpus frame in the same way")
    return 0


if __name__ == "__main__":
    sys.exit(main())
