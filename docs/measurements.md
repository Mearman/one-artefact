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

The baseline for a call is an empty Python function call. Each timing runs in a loop compiled with its statement inline, so no harness call is added to the baseline or to the measured call (a lambda around each would add about half as much again to the cost of an empty call and shrink every call ratio). Ratios for a call that moves almost no data vary between runs, by about a tenth for the facade `add` and by more for the smallest payloads, so those rows are ranges. The baseline for a payload is one copy of the same bytes, the least any call that returns them can do, and for a float list it is `sum()` over the same list.

| Measurement | Ratio |
| --- | --- |
| raw native call, request prebuilt | 5.3 to 5.8 |
| generated facade, `add` | 15 to 16 |
| the same `add` through the generic codec | 49 to 52 |
| share of a facade `add` spent outside the native call | 0.65 to 0.67 |
| echo 1 KiB of bytes | 29 to 31 |
| echo 64 KiB of bytes | 31 to 32 |
| echo 4 MiB of bytes | 66 to 69 |
| sum 10 floats through the facade | 21 to 23 |
| sum 1,000 floats through the facade | 7.2 to 7.3 |
| sum 100,000 floats through the facade | 5.5 to 7.6 |
| the same sums with one tagged value per element (10, 1,000, 100,000) | 51 to 56, 74 to 76 and 72 to 74 |

The "generic codec" and "one tagged value per element" rows are the designs that [decision 0004](decisions/0004-generate-facades-and-specialise-the-integer-path.md) and [decision 0005](decisions/0005-pack-lists-of-floats.md) replaced, kept in the benchmark so the comparison can be rerun.

An echo copies its payload several times (into the request, into the core, into the response, back into a Python `bytes`), against one copy in the baseline. The ratio at large payloads depends on the host's allocator and memory system and did not follow the copy count alone, so the table is an observation and no cause is claimed for its shape.

## Node

The baseline for a call is adding two `bigint` values in JavaScript, with operands read from arrays by a moving index so the engine cannot fold the addition away (with constant operands the baseline measured only the timing loop). The baseline addition costs about the same as an empty call with the same operand reads, so the call ratios below are multiples of a plain function call with its argument reads, and they are not comparable with the Python call ratios. The baseline for a payload is copying the same bytes, and for a float list it is a plain loop over the same array. Each timing runs in its own copy of the timing loop, so the order of measurements does not affect a ratio. Ratios of a call that moves almost no data vary between runs, so those rows are ranges.

| Measurement | Native | Wasm |
| --- | --- | --- |
| raw call returning a new Buffer, request prebuilt | 370 to 400 | not applicable |
| raw call into a caller-owned buffer, request prebuilt | 52 to 55 | not applicable |
| generated facade, `add` | 58 to 63 | 97 to 124 |
| the same `add` through the generic codec | 350 to 400 | 670 to 740 |
| echo 1 KiB | 3.6 to 4.1 | 5.6 to 9.7 |
| echo 64 KiB | 4.1 to 5.2 | 22 to 25 |
| echo 4 MiB | 7.3 to 10 | 38 to 46 |
| sum 1,000 floats | 11 to 12 | 16 to 19 |
| the same sum of 1,000 floats with one tagged value per element | 40 to 43 | 48 to 51 |
| sum 100,000 floats | 8.3 to 9.8 | 12 to 14 |
| the same sum of 100,000 floats with one tagged value per element | 37 to 39 | 44 to 46 |

The generated facade `add` costs more than the raw call into a caller-owned buffer in every run, by roughly a tenth to a fifth, because it also checks its argument and frames the call; the two are not level. Each range is the lowest and highest of several runs of the same script on one host (five for the Python and Node tables, ten for the backend comparison, three for the process boundary), taken in one sitting. Figures from another time or host differ in size, so the orderings are the findings: in every run the per-element rows sit above the packed rows at the sizes shown on both backends, and the generic-codec `add` sits above the specialised one. The two backends are compared against each other in the next section and not by dividing these columns, because each column is a ratio to a baseline measured in its own process.

### Native against wasm, in one process

`bench/compare_backends.js` loads both backends side by side and times each pair of calls back to back, so a figure is the cost on wasm divided by the cost on native for the same call. It is the median over the rounds (their number is `ROUNDS` in the script) of the ratio within a round; the range is the spread between rounds. The order of the two timings alternates every round, and the script prints, beside each row, the same call on the same backend timed twice: for two identical backends that figure is the method's own noise, so a row only separates the backends where its ratio stands clear of it.

| Call | Wasm cost over native cost | Range between rounds |
| --- | --- | --- |
| generated facade, `add` | 1.6 to 1.8 | 1.2 to 2.6 |
| echo 1 KiB | 0.6 to 4.0 | 0.3 to 5.5 |
| echo 64 KiB | 1.5 to 4.6 | 1.2 to 9.0 |
| echo 4 MiB | 3.0 to 4.7 | 1.6 to 6.6 |
| sum 1,000 floats | 1.2 to 1.4 | 0.8 to 1.8 |
| sum 100,000 floats | 1.2 to 1.4 | 0.8 to 1.9 |

For a raw call, returning a new Buffer costs about four to six times as much as writing into a caller-owned buffer (3.7 to 6.0 as the median of a run over ten runs, individual rounds 1.3 to 10.2). That is the comparison behind [decision 0006](decisions/0006-let-the-caller-own-the-response-buffer.md). [Decision 0007](decisions/0007-native-first-and-wasm-as-the-fallback.md) records why the native backend is the default: in every run the median over rounds puts wasm above native for the facade `add`, the 64 KiB and 4 MiB echoes and the two float sums, though some individual rounds of the float sums put them level or wasm ahead; the 1 KiB echo does not separate the backends, since its median over rounds ranged from 0.6 to 4.0 between runs and was at or below 1 in some.

A call that moves almost no data costs tens of times its baseline because a call across the boundary is a function call into native code with allocation and framing on both sides, against a function call that returns its argument.

## Process boundary

Multiples of the in-process native call for the same request, with a worker that does no work (`cat`) so the figures are lower bounds. The script needs POSIX `cat` and `true` and prints `skipped` and exits 0 on Windows, so the process-boundary figures come from POSIX runs only.

| Measurement | Ratio |
| --- | --- |
| round trip over a pipe to a long-lived worker | 26 to 28 |
| spawn a process per call | 2,200 |

## Link time against run time

`experiments/link_time.py` is a pass or fail check, not a ratio. See [decision 0001](decisions/0001-one-file-resolving-host-functions-at-run-time.md) for its result.
