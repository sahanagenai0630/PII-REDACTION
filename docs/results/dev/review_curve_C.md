# Review layer: dev split, system C

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 396 | 197 | 49.7% | 1.3% | 0.5% | 65.7 |
| band 0.50-0.70 (default since 26 Nov) | 396 | 165 | 41.7% | 1.3% | 0.5% | 55.0 |
| band 0.35-0.60 | 396 | 174 | 43.9% | 1.3% | 0.5% | 58.0 |
| band off | 396 | 120 | 30.3% | 1.3% | 1.0% | 120.0 |
