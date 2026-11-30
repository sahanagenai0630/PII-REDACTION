# Speed and footprint: dev split

Hardware: Intel64 Family 6 Model 140 Stepping 2, GenuineIntel, 8 threads, Windows. One letter at a time, CPU only, after a warm-up. Time = normalise, detect, placeholders and hold decision (the step before anything can be sent). The LLM reply itself is not included.

| system | letters | median per letter | slowest 5% | mean | letters per second |
|---|---|---|---|---|---|
| A | 100 | 1 ms | 1 ms | 1 ms | 1229.36 |
| B | 100 | 660 ms | 1191 ms | 714 ms | 1.4 |
| C | 100 | 699 ms | 1448 ms | 783 ms | 1.28 |
| D | 25 | 834 ms | 25868 ms | 4059 ms | 0.25 |

| footprint | |
|---|---|
| Peak memory of the detection process (model loaded) | 2230 MB |
| Detector model on disk (urchade/gliner_multi_pii-v1) | 1102 MB |
| Local LLM on disk (qwen3.5:2b) | 2559 MB |

GPU: not measured (none on this machine).
