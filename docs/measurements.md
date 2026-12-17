# Measurements

Every figure here is a ratio of two timings taken in one process on one machine, so the speed of the clock cancels. It does not cancel the allocator, the operating system or the memory system, so a figure belongs to the host it was measured on, and only the orderings the decision records cite are expected to carry over to another; the magnitudes are expected to differ, widely on a loaded host. Each timing is the minimum of several repeats of a fixed number of calls, except in the native against wasm comparison, where each figure is the median over paired rounds. A figure is an observation from runs on one Linux x86_64 host, rounded to the precision that survives a rerun and given as a range where runs differ; reproduce it with the commands below and expect the order of magnitude and the ordering to hold, not the digits.

```sh
python3 scripts/build.py
python3 bench/bench.py dist/python
OA_BACKEND=native node bench/bench.js dist/node/oa
OA_BACKEND=wasm node bench/bench.js dist/node/oa
node bench/compare_backends.js dist/node/oa
python3 bench/process_boundary.py dist/python
python3 experiments/link_time.py
```

## Python

The baseline for a call is an empty Python function call. Each timing runs in a loop compiled with its statement inline, so no harness call is added to the baseline or to the measured call (a lambda around each would roughly double the cost of an empty call and shrink every call ratio). Ratios for a call that moves almost no data vary by a factor of two or three between runs, so those rows are ranges. The baseline for a payload is one copy of the same bytes, the least any call that returns them can do, and for a float list it is `sum()` over the same list.

| Measurement | Ratio |
| --- | --- |
| raw native call, request prebuilt | 2.5 to 5.5 |
| generated facade, `add` | 8 to 22 |
| the same `add` through the generic codec | 23 to 51 |
| share of a facade `add` spent outside the native call | 0.56 to 0.70 |
| echo 1 KiB of bytes | 25 |
| echo 64 KiB of bytes | 62 to 64 |
| echo 4 MiB of bytes | 52 to 64 |
| sum 10 floats through the facade | 18 to 20 |
| sum 1,000 floats through the facade | 6 to 7 |
| sum 100,000 floats through the facade | 6 to 7 |
| the same sums with one tagged value per element (10, 1,000, 100,000) | 17 to 24, 18 to 32 and 17 to 23 |

The "generic codec" and "one tagged value per element" rows are the designs that [decision 0004](decisions/0004-generate-facades-and-specialise-the-integer-path.md) and [decision 0005](decisions/0005-pack-lists-of-floats.md) replaced, kept in the benchmark so the comparison can be rerun.

An echo copies its payload several times (into the request, into the core, into the response, back into a Python `bytes`), against one copy in the baseline. The ratio at large payloads depends on the host's allocator and memory system and did not follow the copy count alone, so the table is an observation and no cause is claimed for its shape.

## Node

The baseline for a call is adding two `bigint` values in JavaScript, with operands read from arrays by a moving index so the engine cannot fold the addition away (with constant operands the baseline measured only the timing loop). The baseline addition costs about the same as an empty call with the same operand reads, so the call ratios below are multiples of a plain function call with its argument reads, and they are not comparable with the Python call ratios. The baseline for a payload is copying the same bytes, and for a float list it is a plain loop over the same array. Each timing runs in its own copy of the timing loop, so the order of measurements does not affect a ratio. Ratios of a call that moves almost no data vary by a factor of two between runs, so those rows are ranges.

| Measurement | Native | Wasm |
| --- | --- | --- |
| raw call returning a new Buffer, request prebuilt | 250 to 440 | not applicable |
| raw call into a caller-owned buffer, request prebuilt | 32 to 63 | not applicable |
| generated facade, `add` | 36 to 63 | 60 to 135 |
| the same `add` through the generic codec | 340 to 390 | 680 to 750 |
| echo 1 KiB | 9 to 14 | 7 to 9 |
| echo 64 KiB | 5 to 6 | 27 to 33 |
| echo 4 MiB | 7 to 8 | 30 to 35 |
| sum 1,000 floats | 3.8 to 21 | 5 to 17 |
| sum 100,000 floats | 2.7 to 9.1 | 6 to 12 |
| the same sum of 1,000 floats with one tagged value per element | 32 to 42 | 51 to 67 |
| the same sum of 100,000 floats with one tagged value per element | 37 to 42 | 44 to 45 |

The runs behind these rows were taken at different times under different load, so the ranges are wide and only orderings are findings: in every run the per-element rows sit above the packed rows at both sizes on both backends, and the generic-codec `add` sits above the specialised one. The two backends are compared against each other in the next section and not by dividing these columns, because each column is a ratio to a baseline measured in its own process.

### Native against wasm, in one process

`bench/compare_backends.js` loads both backends side by side and times each pair of calls back to back, so a figure is the cost on wasm divided by the cost on native for the same call. It is the median over the rounds (their number is `ROUNDS` in the script) of the ratio within a round; the range is the spread between rounds. The order of the two timings alternates every round, and the script prints, beside each row, the same call on the same backend timed twice: for two identical backends that figure is the method's own noise, so a row only separates the backends where its ratio stands clear of it.

| Call | Wasm cost over native cost | Range between rounds |
| --- | --- | --- |
| generated facade, `add` | 1.7 to 1.9 | 1.2 to 3.0 |
| echo 1 KiB | 1.5 to 1.7 | 0.6 to 4.9 |
| echo 64 KiB | 4.1 to 4.8 | 1.1 to 7.0 |
| echo 4 MiB | 3.6 to 3.9 | 2.7 to 5.5 |
| sum 1,000 floats | 1.4 | 0.8 to 2.0 |
| sum 100,000 floats | 1.9 to 2.1 | 0.7 to 4.2 |

For a raw call, returning a new Buffer costs about six times as much as writing into a caller-owned buffer (5.8 and 6.8 in two runs, individual rounds 5.2 to 9.9). That is the comparison behind [decision 0006](decisions/0006-let-the-caller-own-the-response-buffer.md). [Decision 0007](decisions/0007-native-first-and-wasm-as-the-fallback.md) records why the native backend is the default: wasm costs more than native in the median of every row, and for the 1 KiB echo and the two float sums some rounds put them level or wasm ahead.

A call that moves almost no data costs tens of times its baseline because a call across the boundary is a function call into native code with allocation and framing on both sides, against a function call that returns its argument.

## Process boundary

Multiples of the in-process native call for the same request, with a worker that does no work (`cat`) so the figures are lower bounds.

| Measurement | Ratio |
| --- | --- |
| round trip over a pipe to a long-lived worker | 35 to 45 |
| spawn a process per call | 2,700 |

## Link time against run time

`experiments/link_time.py` is a pass or fail check, not a ratio. See [decision 0001](decisions/0001-one-file-resolving-host-functions-at-run-time.md) for its result.
