# Speed and footprint: dev split

Hardware: Intel64 Family 6 Model 140 Stepping 2, GenuineIntel, 8 threads, Windows. One letter at a time, CPU only, after a warm-up. Time = normalise, detect, placeholders and hold decision (the step before anything can be sent). The LLM reply itself is not included.

| system | letters | median per letter | slowest 5% | mean | letters per second |
|---|---|---|---|---|---|
| A | 100 | 1 ms | 2 ms | 1 ms | 1026.39 |
| B | 100 | 540 ms | 904 ms | 564 ms | 1.77 |
| C | 100 | 534 ms | 930 ms | 551 ms | 1.82 |
| D | 25 | 540 ms | 1144 ms | 1483 ms | 0.67 |

| footprint | |
|---|---|
| Peak memory of the detection process (model loaded) | 2331 MB |
| Detector model on disk (urchade/gliner_multi_pii-v1) | 1102 MB |
| Local LLM on disk (qwen3.5:2b) | 2559 MB |

GPU: not measured (none on this machine).
