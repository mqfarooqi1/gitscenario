# Benchmarks

All numbers below were measured on 2026-12-13 with `benchmarks/run.py`; the raw output is
[`benchmarks/results-2026-12-13.json`](../../benchmarks/results-2026-12-13.json). Nothing here
is projected or estimated. Re-run with:

```
python benchmarks/run.py --repo https://github.com/pallets/itsdangerous \
  --repo https://github.com/unjs/ufo --repo https://github.com/pallets/click \
  --runs 3 --out benchmarks/results-<date>.json
```

Machine: Windows 11 (10.0.26300), Intel64 Family 6 Model 186, Python 3.14.10,
gitscenario 0.1.0.dev0. One machine, one day: treat timings as indicative.

## Extraction accuracy (labelled examples)

Labels in `benchmarks/labels.json` were written by reading the example test files, one row per
case a test runner would collect, with the number of assertions and expected failures in it.

| Metric | Value |
|---|---|
| Scenario precision (identity: file, qualname, parameter id) | 1.0 (26/26) |
| Scenario recall | 1.0 (26/26) |
| Assertion and expected-failure counts exactly right per scenario | 1.0 (26/26) |

Caveats:

- 26 labelled scenarios across three small examples is a smoke test, not evidence of accuracy
  on real code. The examples were written alongside the extractors.
- One label was wrong on the first run and was corrected: Jest formats `$items` for `[1, 2, 3]`
  as `[1, 2, 3]` (with spaces), and the label had `[1,2,3]`. The extractor was right. Vitest's
  formatting of non-primitive `$` values was not verified.
- Titles of JS scenarios are matched as the runner would display them (`suite > title`).

## Scan time on real repositories

Clone time is measured once; scan time is the scan alone, three runs on the same checkout
(the first run includes cold-start effects such as grammar loading).

| Repository @ commit | Clone (s) | Scan median (s) | Runs (s) | Files | Test files | Scenarios | Assertions | Uncertainties | Diagnostics |
|---|---|---|---|---|---|---|---|---|---|
| pallets/itsdangerous @ 672971d | 1.38 | 0.023 | 0.049, 0.023, 0.023 | 16 | 5 | 55 | 81 | 1 | 0 |
| unjs/ufo @ f06c800 | 1.08 | 0.031 | 0.173, 0.031, 0.028 | 23 | 13 | 62 | 66 | 82 | 1 |
| pallets/click @ 656c391 | 1.34 | 0.719 | 1.092, 0.664, 0.719 | 102 | 44 | 2114 | 4183 | 132 | 13 |

What the uncertainty counts mean: in ufo, 41 tests are generated in loops with names computed
at run time; each gets `dynamic-name` and `generated-in-loop` (82 total). That is the tool
declining to guess, not an error.

## A performance fix found by measuring

The first click run took a median of 6.89 s. Profiling showed 7.1 of 9.1 s inside
`ast.get_source_segment`, which re-splits the whole file on every call, making large test
files quadratic. The extractor now splits each file once. Same commit, same counts (2114
scenarios, 4183 assertions), median 0.72 s. The fix also aligned line splitting with the
`ast` module (`\r\n`, `\r`, `\n` only), which corrects spans in files containing form feeds or
U+2028; a regression test covers both.

## Not measured yet

- Accuracy on real repositories (needs labelled samples from them).
- Memory use; very large monorepos; Windows vs Linux differences.
