#!/usr/bin/env python3
"""Measures the cost of crossing the boundary from Python, as ratios to baselines run in the same process.

Usage: bench.py <directory containing the oa package>

Every figure is a ratio of two timings taken in one process on one machine, so the absolute speed of the machine cancels. A ratio of 1 means the boundary adds nothing over its baseline. Each timing is the minimum of several repeats of a fixed number of calls.
"""
import struct
import sys
import time

REPEATS = 7


def per_call(function, calls):
    best = None
    for _ in range(REPEATS):
        start = time.perf_counter_ns()
        for _ in range(calls):
            function()
        elapsed = time.perf_counter_ns() - start
        best = elapsed if best is None else min(best, elapsed)
    return best / calls


def report(name, ratio, baseline):
    print("%-58s %10.2f x %s" % (name, ratio, baseline))


def main():
    sys.path.insert(0, sys.argv[1])
    import oa
    from oa import _oa_native

    # Per-call overhead: how much a call that does almost no work costs.
    def noop(a, b):
        return a

    def add(a, b):
        return a + b

    base = per_call(lambda: noop(2, 3), 200000)
    report("add in Python", per_call(lambda: add(2, 3), 200000) / base, "empty Python function call")
    frame = bytes([7, 2, 0, 0, 0, 3, 2, 0, 0, 0, 0, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0])
    report("raw native call, frame prebuilt", per_call(lambda: _oa_native.call(0, frame), 200000) / base, "empty Python function call")
    report("generated facade add", per_call(lambda: oa.add(2, 3), 50000) / base, "empty Python function call")

    # Payload cost: bytes crossing the boundary in both directions, against a plain copy of the same bytes.
    for size in (1 << 10, 1 << 16, 1 << 22):
        data = bytes(range(256)) * (size // 256)
        # One copy of the bytes, which is the least any call that returns them can do.
        copy = per_call(lambda: bytearray(data), 200 if size < (1 << 20) else 20)
        echo = per_call(lambda: oa.echo(data), 200 if size < (1 << 20) else 20)
        report("echo %d bytes through the facade" % size, echo / copy, "copying the same bytes in Python")

    # The design before the integer path was specialised: the same operation through the generic codec.
    generic = per_call(lambda: oa._call(0, (("i64",), ("i64",)), (2, 3)), 50000)
    report("add through the generic codec", generic / base, "empty Python function call")

    # A list of floats: boundary against summing in place.
    for count in (10, 1000, 100000):
        values = [float(i) for i in range(count)]
        local = per_call(lambda: sum(values), max(5, 200000 // count))
        crossing = per_call(lambda: oa.sum_f64(values), max(5, 200000 // count))
        report("sum %d floats through the facade" % count, crossing / local, "sum() of the same list in Python")

    # The design before floats were packed: one tagged value per element, framed per call and sent through the raw call.
    def per_element(values):
        out = bytearray([7, 1, 0, 0, 0, 7])
        out += struct.pack("<I", len(values))
        for x in values:
            out.append(4)
            out += struct.pack("<d", x)
        return _oa_native.call(1, bytes(out))

    for count in (10, 1000, 100000):
        values = [float(i) for i in range(count)]
        local = per_call(lambda: sum(values), max(5, 200000 // count))
        tagged = per_call(lambda: per_element(values), max(5, 200000 // count))
        report("sum %d floats framed per element" % count, tagged / local, "sum() of the same list in Python")

    # Where the specialised facade's time goes: the facade `add` against the raw native call it wraps.
    framed = bytes([7, 2, 0, 0, 0, 3, 2, 0, 0, 0, 0, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0])
    native = per_call(lambda: _oa_native.call(0, framed), 200000)
    facade = per_call(lambda: oa.add(2, 3), 50000)
    report("share of the facade call spent outside the native call", (facade - native) / facade, "facade call (a fraction, not a multiple)")


if __name__ == "__main__":
    main()
