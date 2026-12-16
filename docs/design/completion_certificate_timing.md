# Completion certificate Lean timing, phase 0

Measured on 2026-12-08, Windows 11 build 10.0.26300, AMD64;
processor identification: Intel64 Family 6 Model 198 Stepping 2, GenuineIntel.
Lean 4.32.0, `x86_64-w64-windows-gnu`, Release,
commit `8c9756b28d64dab099da31a4c09229a9e6a2ef35`.

| Obligations | Source bytes | Source lines | Three wall times (seconds) | Median (seconds) |
|---|---|---|---|---|
| 10 | 4,732 | 126 | 0.584168, 0.558888, 0.571029 | 0.571029 |
| 100 | 23,992 | 666 | 0.934659, 0.934744, 0.941548 | 0.934744 |
| 1,000 | 226,492 | 6,066 | 21.651564, 23.246711, 23.011269 | 23.011269 |

Run from the repository root with `PYTHONPATH=src` and the locally installed
pinned Lean selected by `G6_LEAN` or PATH:

```text
python tools/certificate_timing.py --repeats 3
```

The tool finds Lean through `g6.lean.runner.find_lean`, requires exactly
4.32.0, and generates sources and `timing.json` under
`.build/certificate-timing/`. Each source includes the exact prelude,
one opaque-observation tested receipt and evidence declaration per
obligation, the total status function, a tier theorem, and per-obligation
and aggregate axiom output. All nine Lean invocations exited 0. Each size
uses a new Lean process three times, sequentially; OS file caches were
not flushed. There is no separate warm-up, and Lean had already checked
the small golden example on this machine.

Times include process startup, elaboration, kernel checking and axiom output
captured by Python. They exclude source generation, version discovery and
receipt resolution. This is trusted synthetic input run directly as
`lean --json`, not a timing of the confined production runner or an issued
certificate. It does not measure replay, minter, model proof-writing,
calibration or end-to-end patch review. The 1,000-obligation file stays
below the existing 20,000-line limit; this is not a general resource guarantee.

Linux: **not run in phase 0**.
