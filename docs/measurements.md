# Measurements

Every figure here is a ratio of two timings taken in one process on one machine, so the speed of the clock cancels. It does not cancel the allocator, the operating system or the memory system, so a figure belongs to the host it was measured on and only the orderings the decision records cite are expected to carry over to another. Each timing is the minimum of several repeats of a fixed number of calls. A figure is an observation from one run on one Linux x86_64 host, rounded to the precision that survives a rerun; reproduce it with the commands below and expect the order of magnitude and the ordering to hold, not the digits.

```sh
python3 scripts/build.py
python3 bench/bench.py dist/python
OA_BACKEND=native node bench/bench.js dist/node/oa
OA_BACKEND=wasm node bench/bench.js dist/node/oa
python3 bench/process_boundary.py dist/python
python3 experiments/link_time.py
```

## Python

The baseline for a call is an empty Python function call. The baseline for a payload is one copy of the same bytes, the least any call that returns them can do, and for a float list it is `sum()` over the same list.

| Measurement | Ratio |
| --- | --- |
| raw native call, request prebuilt | 3.5 |
| generated facade, `add` | 9 |
| the same `add` through the generic codec | 26 |
| share of a facade `add` spent outside the native call | 0.65 |
| echo 1 KiB of bytes | 19 |
| echo 64 KiB of bytes | 30 to 60 |
| echo 4 MiB of bytes | 60 to 70 |
| sum 10, 1,000 and 100,000 floats through the facade | 14, 6.7 and 6.5 |
| the same sums with one tagged value per element | 14 to 16, 22 and 22 |

The "generic codec" and "one tagged value per element" rows are the designs that [decision 0004](decisions/0004-generate-facades-and-specialise-the-integer-path.md) and [decision 0005](decisions/0005-pack-lists-of-floats.md) replaced, kept in the benchmark so the comparison can be rerun.

An echo copies its payload several times (into the request, into the core, into the response, back into a Python `bytes`), against one copy in the baseline, so its ratio grows with the payload until memory bandwidth dominates.

## Node

The baseline for a call is adding two `bigint` values in JavaScript, with operands read from arrays by a moving index so the engine cannot fold the addition away (with constant operands the baseline measured only the timing loop). The baseline addition costs about the same as an empty call with the same operand reads, so the call ratios below are multiples of a plain function call with its argument reads, and they are not comparable with the Python call ratios. The baseline for a payload is copying the same bytes, and for a float list it is a plain loop over the same array. Each timing runs in its own copy of the timing loop, so the order of measurements does not affect a ratio. Ratios of a call that moves almost no data vary by a factor of two between runs, so those rows are ranges.

| Measurement | Native | Wasm |
| --- | --- | --- |
| raw call returning a new Buffer, request prebuilt | 250 to 440 | not applicable |
| raw call into a caller-owned buffer, request prebuilt | 32 to 63 | not applicable |
| generated facade, `add` | 36 to 63 | 60 to 135 |
| echo 1 KiB | 9 to 14 | 7 to 9 |
| echo 64 KiB | 5 to 6 | 27 to 33 |
| echo 4 MiB | 7 to 8 | 30 to 35 |
| sum 1,000 floats | 3.8 to 6.7 | 5 to 9 |
| sum 100,000 floats | 2.7 to 2.9 | 6 to 8 |

The two raw-call rows are the comparison behind [decision 0006](decisions/0006-let-the-caller-own-the-response-buffer.md). [Decision 0007](decisions/0007-native-first-and-wasm-as-the-fallback.md) records why the native backend is the default: it costs less than wasm in every row except the 1 KiB echo, where wasm is as cheap or cheaper.

A call that moves almost no data costs tens of times its baseline because a call across the boundary is a function call into native code with allocation and framing on both sides, against a function call that returns its argument.

## Process boundary

Multiples of the in-process native call for the same request, with a worker that does no work (`cat`) so the figures are lower bounds.

| Measurement | Ratio |
| --- | --- |
| round trip over a pipe to a long-lived worker | 35 to 45 |
| spawn a process per call | 2,700 |

## Link time against run time

`experiments/link_time.py` is a pass or fail check, not a ratio. See [decision 0001](decisions/0001-one-file-resolving-host-functions-at-run-time.md) for its result.
