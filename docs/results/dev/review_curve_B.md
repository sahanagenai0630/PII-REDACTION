# Review layer: dev split, system B

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 396 | 304 | 76.8% | 33.6% | 3.8% | 2.6 |
| band 0.50-0.70 (default since 26 Nov) | 396 | 239 | 60.4% | 33.6% | 7.6% | 2.3 |
| band 0.35-0.60 | 396 | 239 | 60.4% | 33.6% | 7.1% | 2.3 |
| band off | 396 | 162 | 40.9% | 33.6% | 12.4% | 1.9 |
