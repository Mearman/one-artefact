"""Every decoder of the wire format accepts and refuses the same inputs, with the same error.

Usage: decoder_parity.py <dist directory>
The frames of the parity corpus are given to the core's decoder, as the request of an operation that echoes its argument, to the Python facade's response decoder and to the Node facade's, each after a success status byte. A frame the core refuses as Malformed or Limit must be refused by each facade with the same code, and a frame the core decodes must be decoded by each. A facade that raised a host error, or accepted what the core refuses, is reported with the first frame it differs on.
"""
import hashlib
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import frames  # noqa: E402

# Frames whose decoded value is written out by hand, so a decoder that accepts a frame but decodes it wrongly is caught, which comparing accept and refuse alone cannot do. Each canonical form is defined by `canon` below.
KNOWN = {
    "09" "03000000" "000000000000f03f" "0000000000000040" "0000000000000840": "[d3ff0000000000000;d4000000000000000;d4008000000000000;]",
    "03" "ffffffffffffffff": "i-1;",
    "05" "03000000" "616263": "s616263;",
    "06" "02000000" "0102": "b0102;",
    "08" "01000000" "01000000" "61" "00": "{s61;n}",
    "07" "02000000" "02" "01": "[tf]",
    "04" "000000000000f87f": "d7ff8000000000000;",
}


def canon(value, out):
    """The canonical form of a decoded value: one string per value, the same in every language."""
    if value is None:
        out.append("n")
    elif value is False:
        out.append("f")
    elif value is True:
        out.append("t")
    elif type(value) is int:
        out.append("i%d;" % value)
    elif type(value) is float:
        bits = 0x7FF8000000000000 if value != value else struct.unpack("<Q", struct.pack("<d", value))[0]
        out.append("d%016x;" % bits)
    elif type(value) is str:
        out.append("s" + value.encode("utf-8").hex() + ";")
    elif type(value) is bytes:
        out.append("b" + value.hex() + ";")
    elif type(value) is list:
        out.append("[")
        for item in value:
            canon(item, out)
        out.append("]")
    elif type(value) is dict:
        out.append("{")
        for key, item in value.items():
            out.append("s" + key.encode("utf-8").hex() + ";")
            canon(item, out)
        out.append("}")
    else:
        raise AssertionError("a value the facade should not produce")


def core_verdict(native_call, frame):
    response = bytes(native_call(4, frame))
    if response[0] == 0:
        return "o"
    code = int.from_bytes(response[7:15], "little", signed=True)
    # Only the decoder's own refusals are compared; an operation's argument errors come after a successful decode.
    return str(code) if code in (1, 5) else "o"


def python_verdict(oa, frame):
    try:
        out = []
        canon(oa._result(b"\x00" + frame), out)
        return "o " + hashlib.sha256("".join(out).encode()).hexdigest()
    except oa.OaError as error:
        return str(error.code)
    except Exception:  # noqa: BLE001 - any other error is a host error and a defect
        return "x"


def write_frames(path, corpus):
    with open(path, "wb") as handle:
        for op, request in corpus:
            handle.write(struct.pack("<II", op, len(request)) + request)


def main():
    dist = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(dist / "python"))
    import oa
    from oa import _oa_native

    known = [(4, bytes.fromhex(frame)) for frame in KNOWN]
    corpus = frames.corpus() + known
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "corpus"
        write_frames(str(path), corpus)
        node = subprocess.run(["node", str(HERE / "decoder_verdicts.js"), str(dist / "node" / "oa"), str(path)], check=True, capture_output=True, text=True).stdout.splitlines()
    if len(node) != len(corpus):
        print("decoder parity: the Node facade answered %d frames of %d" % (len(node), len(corpus)))
        return 1
    failures = 0
    for index, (_, frame) in enumerate(corpus):
        expected = core_verdict(_oa_native.call, frame)
        got = {"python": python_verdict(oa, frame), "node": node[index]}
        for name, verdict in got.items():
            if verdict.split(" ")[0] != expected:
                failures += 1
                if failures <= 5:
                    print("FAIL frame %d: the core answers %s and the %s facade %s" % (index, expected, name, verdict[:40]))
        if got["python"] != got["node"]:
            failures += 1
            if failures <= 5:
                print("FAIL frame %d: the Python facade decoded %s and the Node facade %s" % (index, got["python"][:40], got["node"][:40]))
    for offset, (frame, form) in enumerate(KNOWN.items()):
        index = len(corpus) - len(KNOWN) + offset
        want = "o " + hashlib.sha256(form.encode()).hexdigest()
        for name, verdict in (("python", python_verdict(oa, bytes.fromhex(frame))), ("node", node[index])):
            if verdict != want:
                failures += 1
                print("FAIL the %s facade decoded the frame %s as something other than %s" % (name, frame[:30], form))
    if failures:
        print("decoder parity: %d disagreements" % failures)
        return 1
    print("decoder parity: the core, the Python facade and the Node facade accept, refuse and decode every corpus frame in the same way")
    return 0


if __name__ == "__main__":
    sys.exit(main())
