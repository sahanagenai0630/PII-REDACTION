# Review layer: dev split, system D

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 396 | 146 | 36.9% | 1.3% | 1.0% | 146.0 |
| band 0.50-0.70 (default since 26 Nov) | 396 | 146 | 36.9% | 1.3% | 1.0% | 146.0 |
| band 0.35-0.60 | 396 | 170 | 42.9% | 1.3% | 0.8% | 85.0 |
| band off | 396 | 146 | 36.9% | 1.3% | 1.0% | 146.0 |
