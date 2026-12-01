# Speed and footprint: dev split

Hardware: Intel64 Family 6 Model 140 Stepping 2, GenuineIntel, 8 threads, Windows. One letter at a time, CPU only, after a warm-up. Time = normalise, detect, placeholders and hold decision (the step before anything can be sent). The LLM reply itself is not included.

| system | letters | median per letter | slowest 5% | mean | letters per second |
|---|---|---|---|---|---|
| A | 100 | 1 ms | 2 ms | 1 ms | 780.65 |
| B | 100 | 987 ms | 1725 ms | 1020 ms | 0.98 |
| C | 100 | 942 ms | 1609 ms | 986 ms | 1.01 |
| D | 25 | 1064 ms | 2015 ms | 1399 ms | 0.71 |

| footprint | |
|---|---|
| Peak memory of the detection process (model loaded) | 2222 MB |
| Detector model on disk (urchade/gliner_multi_pii-v1) | 1102 MB |
| Local LLM on disk (qwen3.5:2b) | 2559 MB |

GPU: not measured (none on this machine).
