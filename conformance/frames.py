#!/usr/bin/env python3
"""Byte-level parity and robustness check for the backends.

Usage:
  frames.py write <corpus file>           writes a deterministic corpus of request frames
  frames.py hash <package dir> <corpus>   answers every frame with the Python native module and prints a digest of the responses

A frame is an operation identifier and request bytes. The corpus holds well-formed requests for every operation, requests with wrong argument shapes, and mutations of both (flipped bytes, truncation, appended bytes and pure noise). Every backend must answer every frame with a well-formed response and without crashing, and every backend must produce the same bytes, so the digests of all backends must be equal. conformance/frames.js prints the digest for the Node backends, and conformance/parity.sh compares them.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

MASK = (1 << 64) - 1
SCHEMA = json.loads((Path(__file__).resolve().parent.parent / "schema" / "api.json").read_text(encoding="utf-8"))
# Every operation the schema defines, plus two identifiers it does not, so the unknown-operation path is exercised.
OPERATIONS = max(op["id"] for op in SCHEMA["operations"]) + 3
FRAMES = 6000
# The parity checks compare backends with one another, so an empty random corpus would pass them; the corpus writer asserts this floor on the random part.
MINIMUM_FRAMES = 1000


class Rng:
    """xorshift64*, so the corpus is identical on every platform and in every language that implements it."""

    def __init__(self, seed):
        self.state = seed

    def next(self):
        x = self.state
        x ^= x >> 12
        x ^= (x << 25) & MASK
        x ^= x >> 27
        self.state = x
        return (x * 0x2545F4914F6CDD1D) & MASK

    def below(self, n):
        return self.next() % n


EDGE_INTS = [0, 1, -1, 2, -2, (1 << 63) - 1, -(1 << 63), 1 << 53, (1 << 53) + 1]
TEXT = ["", "a", "héllo", "こん", "\U0001f600", "a\u0000b"]


def put_len(out, n):
    out += struct.pack("<I", n)


def encode(value, out):
    kind = value[0]
    if kind == "null":
        out.append(0)
    elif kind == "bool":
        out.append(2 if value[1] else 1)
    elif kind == "int":
        out.append(3)
        out += struct.pack("<q", value[1])
    elif kind == "float":
        out.append(4)
        out += struct.pack("<Q", value[1])
    elif kind == "str":
        raw = value[1].encode("utf-8")
        out.append(5)
        put_len(out, len(raw))
        out += raw
    elif kind == "bytes":
        out.append(6)
        put_len(out, len(value[1]))
        out += value[1]
    elif kind == "list":
        out.append(7)
        put_len(out, len(value[1]))
        for item in value[1]:
            encode(item, out)
    elif kind == "floats":
        out.append(9)
        put_len(out, len(value[1]))
        for bits in value[1]:
            out += struct.pack("<Q", bits)
    else:
        out.append(8)
        put_len(out, len(value[1]))
        for key, item in value[1]:
            raw = key.encode("utf-8")
            put_len(out, len(raw))
            out += raw
            encode(item, out)


def random_value(rng, depth):
    choices = 6 if depth >= 3 else 10
    pick = rng.below(choices)
    if pick == 0:
        return ("null",)
    if pick == 1:
        return ("bool", rng.below(2) == 1)
    if pick == 2:
        n = EDGE_INTS[rng.below(len(EDGE_INTS))] if rng.below(2) else (rng.next() ^ (rng.next() << 17)) % (1 << 64) - (1 << 63)
        return ("int", n)
    if pick == 3:
        return ("float", rng.next())
    if pick == 4:
        return ("str", TEXT[rng.below(len(TEXT))])
    if pick == 5:
        return ("bytes", bytes(rng.below(256) for _ in range(rng.below(40))))
    if pick == 6:
        return ("list", [random_value(rng, depth + 1) for _ in range(rng.below(5))])
    if pick == 7:
        return ("floats", [rng.next() for _ in range(rng.below(8))])
    if pick == 8:
        return ("map", [("k%d" % i, random_value(rng, depth + 1)) for i in range(rng.below(4))])
    return ("list", [("int", EDGE_INTS[rng.below(len(EDGE_INTS))]) for _ in range(rng.below(4))])


def request_for(rng, op):
    """A request that usually has the argument shape the operation expects."""
    ints = lambda: ("int", EDGE_INTS[rng.below(len(EDGE_INTS))])
    if op in (0, 5) and rng.below(4):
        args = [ints(), ints()]
    elif op == 1 and rng.below(4):
        args = [("floats", [rng.next() for _ in range(rng.below(20))])]
    elif op == 2 and rng.below(4):
        args = [("list", [("str", TEXT[rng.below(len(TEXT))]) for _ in range(rng.below(6))])]
    elif op == 3 and rng.below(4):
        args = [("bytes", bytes(rng.below(256) for _ in range(rng.below(100))))]
    else:
        args = [random_value(rng, 0) for _ in range(rng.below(4))]
    out = bytearray()
    encode(("list", args), out)
    return bytes(out)


def mutate(rng, data):
    data = bytearray(data)
    for _ in range(1 + rng.below(3)):
        action = rng.below(5)
        if action == 0 and data:
            data[rng.below(len(data))] ^= 1 << rng.below(8)
        elif action == 1 and data:
            del data[rng.below(len(data)) :]
        elif action == 2:
            data += bytes(rng.below(256) for _ in range(1 + rng.below(8)))
        elif action == 3 and data:
            data[rng.below(len(data))] = rng.below(256)
        else:
            data = bytearray(rng.below(256) for _ in range(rng.below(32)))
    return bytes(data)


def corpus():
    assert FRAMES >= MINIMUM_FRAMES, "the random part of the corpus is below its floor"
    rng = Rng(0x9E3779B97F4A7C15)
    frames = []
    for _ in range(FRAMES):
        op = rng.below(OPERATIONS)
        request = request_for(rng, op)
        if rng.below(3) == 0:
            request = mutate(rng, request)
        frames.append((op, request))
    # Frames that random generation does not reach: nesting past the decoder's limit, and counts that exceed the input.
    nested = bytes([7, 1, 0, 0, 0] * 200 + [0])
    frames.append((4, nested))
    frames.append((4, bytes([7, 1, 0, 0, 0, 7, 0xFF, 0xFF, 0xFF, 0xFF])))
    frames.append((1, bytes([7, 1, 0, 0, 0, 9, 0xFF, 0xFF, 0xFF, 0x7F])))
    # Frames at the edges of every decoder check: an empty body, a tag nobody defines, truncation inside each fixed-size and counted value, and nesting at and just past the limit.
    frames.append((4, b""))
    frames.append((4, bytes([0xFF])))
    for truncated in ([3, 1, 2, 3], [4, 1], [5, 3, 0, 0, 0, 97], [6, 9, 0, 0, 0], [7, 5, 0, 0, 0, 0], [8, 1, 0, 0, 0, 1, 0, 0, 0, 97], [9, 1, 0, 0, 0, 0, 0, 0]):
        frames.append((4, bytes(truncated)))
    for levels in (63, 64, 65):
        frames.append((4, bytes([7, 1, 0, 0, 0] * levels + [0])))
    # Maps count towards the depth limit as lists do.
    for levels in (63, 64, 65):
        frames.append((4, bytes.fromhex("08010000000100000061") * levels + bytes([0])))
    # A list counts as one value and each item as another, so a list of 2^22 - 1 nulls holds exactly the value limit, which is decoded, and one more item is past it.
    for items in ((1 << 22) - 1, 1 << 22, (1 << 22) + 1):
        frames.append((4, bytes([7]) + struct.pack("<I", items) + bytes(items)))
    # A count one above the bytes that remain is malformed even where the value limit would answer first, and a count that fits is decoded.
    frames.append((4, bytes([7]) + struct.pack("<I", (1 << 22) + 1) + bytes(1 << 22)))
    # A large input for each operation, so a backend that differs only above a size (a chunked loop, a 32-bit length) is compared on it, and a packed list holding a non-canonical NaN and a negative NaN, which every backend must write back as the same bytes.
    big = bytearray()
    encode(("list", [("bytes", bytes((i * 7) & 255 for i in range(1 << 20)))]), big)
    frames.append((3, bytes(big)))
    mixed = [struct.unpack("<Q", struct.pack("<d", ((i % 7) + 1) * 2.0 ** ((i % 61) - 30)))[0] for i in range(10000)]
    big = bytearray()
    encode(("list", [("floats", mixed)]), big)
    frames.append((1, bytes(big)))
    big = bytearray()
    encode(("list", [("list", [("str", "ab%d" % i) for i in range(100000)])]), big)
    frames.append((2, bytes(big)))
    frames.append((4, bytes.fromhex("0701000000" "09" "02000000" "010000000000f87f" "000000000000f8ff")))
    # Each counted value at the edge of its bound: the count that exactly fits the remaining bytes and the count one past it, for a list, a map and packed floats.
    frames.append((4, bytes([7]) + struct.pack("<I", 3) + bytes(3)))
    frames.append((4, bytes([7]) + struct.pack("<I", 4) + bytes(3)))
    frames.append((4, bytes([8]) + struct.pack("<I", 1) + bytes(5)))
    frames.append((4, bytes([8]) + struct.pack("<I", 1) + bytes(4)))
    frames.append((4, bytes([8]) + struct.pack("<I", 2) + bytes(5) + bytes([1, 0, 0, 0, 97])))
    frames.append((4, bytes([8]) + struct.pack("<I", 2) + bytes(9)))
    frames.append((4, bytes([9]) + struct.pack("<I", 1) + bytes(8)))
    frames.append((4, bytes([9]) + struct.pack("<I", 2) + bytes(8)))
    # A map with a repeated key, which the decoder refuses.
    frames.append((4, bytes.fromhex("0701000000080200000001000000610301000000000000000100000061030200000000000000")))
    # A string or bytes length near 2^32: adding it to the read position overflows a 32-bit address and not a 64-bit one, so a decoder that adds before comparing answers differently on wasm32 and on a 64-bit host.
    frames.append((4, bytes([7, 1, 0, 0, 0, 5, 0xFF, 0xFF, 0xFF, 0xFF])))
    frames.append((4, bytes([7, 1, 0, 0, 0, 6, 0xFF, 0xFF, 0xFF, 0xFF])))
    frames.append((4, bytes([7, 1, 0, 0, 0, 5, 0xFF, 0xFF, 0xFF, 0x7F])))
    # Every nesting level declares nearly all of the remaining bytes as its count. A decoder that reserves memory from declared counts needs gigabytes for this, which traps a wasm instance.
    total = 4 << 20
    hostile = bytearray()
    for level in range(66):
        hostile += bytes([7]) + struct.pack("<I", total - 5 * (level + 1))
    hostile += bytes(total - len(hostile))
    frames.append((4, bytes(hostile)))
    return frames


def write(path):
    with open(path, "wb") as handle:
        for op, request in corpus():
            handle.write(struct.pack("<II", op, len(request)) + request)


def read(path):
    with open(path, "rb") as handle:
        data = handle.read()
    frames = []
    pos = 0
    while pos < len(data):
        op, length = struct.unpack_from("<II", data, pos)
        pos += 8
        frames.append((op, data[pos : pos + length]))
        pos += length
    return frames


def check_response(response):
    """Only the status byte is checked here. That every backend returns the same bytes, which the digests compare, is what shows the rest of the response is right."""
    if len(response) < 1 or response[0] not in (0, 1):
        raise AssertionError("response does not start with a status byte")


def digest(answer, frames):
    hasher = hashlib.sha256()
    for op, request in frames:
        response = bytes(answer(op, request))
        check_response(response)
        hasher.update(struct.pack("<I", len(response)) + response)
    return hasher.hexdigest()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "write":
        write(sys.argv[2])
        return 0
    if len(sys.argv) == 4 and sys.argv[1] == "hash":
        sys.path.insert(0, sys.argv[2])
        from oa import _oa_native

        print(digest(_oa_native.call, read(sys.argv[3])))
        return 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
