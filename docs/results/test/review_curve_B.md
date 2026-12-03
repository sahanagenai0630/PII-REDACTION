# Review layer: test split, system B

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 392 | 305 | 77.8% | 38.8% | 5.4% | 2.3 |
| band 0.50-0.70 (default since 26 Nov) | 392 | 246 | 62.8% | 38.8% | 9.2% | 2.1 |
| band 0.35-0.60 | 392 | 265 | 67.6% | 38.8% | 7.1% | 2.1 |
| band off | 392 | 177 | 45.2% | 38.8% | 15.8% | 2.0 |
