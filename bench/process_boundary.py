#!/usr/bin/env python3
"""Measures a lower bound on a process boundary against the in-process native call, as ratios.

Usage: process_boundary.py <directory containing the oa package>

A design that keeps the core in a separate executable pays for every call with a round trip over a pipe, or with a process spawn when no worker is kept. The worker here is the system's `cat`, which does no work, so each figure is a lower bound: a real worker also decodes and answers. Both are reported as multiples of the in-process call for the same request. Each timing is the minimum of several repeats.
"""
import subprocess
import sys
import time

FRAME = bytes([7, 2, 0, 0, 0, 3, 2, 0, 0, 0, 0, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0])
REPEATS = 5


def per_call(function, calls):
    best = None
    for _ in range(REPEATS):
        start = time.perf_counter_ns()
        for _ in range(calls):
            function()
        elapsed = time.perf_counter_ns() - start
        best = elapsed if best is None else min(best, elapsed)
    return best / calls


def main():
    if sys.platform == "win32":
        print("process_boundary: skipped: needs POSIX cat and true")
        return
    sys.path.insert(0, sys.argv[1])
    from oa import _oa_native

    in_process = per_call(lambda: _oa_native.call(0, FRAME), 100000)

    worker = subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def round_trip():
        worker.stdin.write(FRAME)
        worker.stdin.flush()
        worker.stdout.read(len(FRAME))

    round_trip()
    pipe = per_call(round_trip, 5000)
    worker.stdin.close()
    worker.wait()

    spawn = per_call(lambda: subprocess.run(["true"], check=True), 200)

    print("%-58s %10.2f x %s" % ("round trip over a pipe to a worker that does no work", pipe / in_process, "in-process native call"))
    print("%-58s %10.2f x %s" % ("spawn a process that does no work, per call", spawn / in_process, "in-process native call"))


if __name__ == "__main__":
    main()
