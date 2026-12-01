# Review layer: test split, system A

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 392 | 163 | 41.6% | 83.7% | 47.7% | 1.2 |
| band 0.50-0.70 (default since 26 Nov) | 392 | 163 | 41.6% | 83.7% | 47.7% | 1.2 |
| band 0.35-0.60 | 392 | 163 | 41.6% | 83.7% | 47.7% | 1.2 |
| band off | 392 | 163 | 41.6% | 83.7% | 47.7% | 1.2 |
