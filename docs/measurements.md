# Measurements

Every figure here is a ratio of two timings taken in one process on one machine, so the speed of the machine cancels. Each timing is the minimum of several repeats of a fixed number of calls. A figure is an observation from one run on one Linux x86_64 host, rounded to the precision that survives a rerun; reproduce it with the commands below and expect the order of magnitude and the ordering to hold, not the digits.

```sh
python3 scripts/build.py
python3 bench/bench.py dist/python
OA_BACKEND=native node bench/bench.js dist/node/oa
OA_BACKEND=wasm node bench/bench.js dist/node/oa
python3 bench/process_boundary.py dist/python
python3 experiments/link_time.py
```

## Python

The baseline for a call is an empty Python function call. The baseline for a payload is a plain copy of the same bytes, and for a float list it is `sum()` over the same list.

| Measurement | Ratio |
| --- | --- |
| raw native call, request prebuilt | 3.4 |
| generated facade, `add` | 9 |
| share of a facade `add` spent outside the native call | 0.6 |
| echo 1 KiB of bytes | 9 |
| echo 64 KiB of bytes | 15 |
| echo 4 MiB of bytes | 2.5 |
| sum 10 floats | 11 |
| sum 1,000 floats | 4 |
| sum 100,000 floats | 3.8 |

Before the integer path was specialised and floats were packed ([decision 0004](decisions/0004-generate-facades-and-specialise-the-integer-path.md), [decision 0005](decisions/0005-pack-lists-of-floats.md)), the facade `add` was 35, the share outside the native call 0.88, and summing 10, 1,000 and 100,000 floats was 48, 72 and 89.

The echo ratios are higher for mid-sized payloads than for large ones because a payload crosses the boundary in several copies (into the request, into the core, into the response, back into a Python `bytes`), and a copy that fits in cache is cheap to the baseline too.

## Node

The baseline for a call is adding two `bigint` values in JavaScript. The baseline for a payload is copying the same bytes, and for a float list it is `reduce()` over the same array.

| Measurement | Native | Wasm |
| --- | --- | --- |
| raw call returning a new Buffer, request prebuilt | 650 | not applicable |
| raw call into a caller-owned buffer, request prebuilt | 84 | not applicable |
| generated facade, `add` | 92 | 160 |
| echo 1 KiB | 5 | 5 |
| echo 64 KiB | 4.4 | 25 |
| echo 4 MiB | 9 | 15 |
| sum 10 floats | 240 | 370 |
| sum 1,000 floats | 8.4 | 9 |
| sum 100,000 floats | 0.36 | 0.66 |

Before the response buffer was owned by the caller ([decision 0006](decisions/0006-let-the-caller-own-the-response-buffer.md)), the native facade `add` was about 890. Before a 64-bit integer was read through a reused scratch array, the wasm facade `add` was about 630.

[Decision 0007](decisions/0007-native-first-and-wasm-as-the-fallback.md) records why the native backend is the default: it costs no more than wasm for any measured call.

## Process boundary

Multiples of the in-process native call for the same request, with a worker that does no work (`cat`) so the figures are lower bounds.

| Measurement | Ratio |
| --- | --- |
| round trip over a pipe to a long-lived worker | 35 |
| spawn a process per call | 2,700 |

## Link time against run time

`experiments/link_time.py` is a pass or fail check, not a ratio. See [decision 0001](decisions/0001-one-file-resolving-host-functions-at-run-time.md) for its result.
