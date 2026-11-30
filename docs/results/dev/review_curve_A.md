# Review layer: dev split, system A

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 396 | 159 | 40.2% | 4.8% | 4.3% | 79.5 |
| band 0.50-0.70 (default since 26 Nov) | 396 | 159 | 40.2% | 4.8% | 4.3% | 79.5 |
| band 0.35-0.60 | 396 | 159 | 40.2% | 4.8% | 4.3% | 79.5 |
| band off | 396 | 159 | 40.2% | 4.8% | 4.3% | 79.5 |
