# Review layer: dev split, system D

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 396 | 125 | 31.6% | 1.3% | 1.0% | 125.0 |
| band 0.50-0.70 (default since 26 Nov) | 396 | 122 | 30.8% | 1.3% | 1.0% | 122.0 |
| band 0.35-0.60 | 396 | 155 | 39.1% | 1.3% | 0.8% | 77.5 |
| band off | 396 | 115 | 29.0% | 1.3% | 1.0% | 115.0 |
