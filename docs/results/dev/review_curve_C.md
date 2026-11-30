# Review layer: dev split, system C

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 396 | 206 | 52.0% | 1.3% | 0.5% | 68.7 |
| band 0.50-0.70 (default since 26 Nov) | 396 | 178 | 44.9% | 1.3% | 0.5% | 59.3 |
| band 0.35-0.60 | 396 | 182 | 46.0% | 1.3% | 0.5% | 60.7 |
| band off | 396 | 150 | 37.9% | 1.3% | 1.0% | 150.0 |
