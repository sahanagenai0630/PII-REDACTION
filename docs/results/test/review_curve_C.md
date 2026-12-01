# Review layer: test split, system C

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 392 | 213 | 54.3% | 25.3% | 8.2% | 3.2 |
| band 0.50-0.70 (default since 26 Nov) | 392 | 176 | 44.9% | 25.3% | 9.4% | 2.8 |
| band 0.35-0.60 | 392 | 186 | 47.4% | 25.3% | 10.5% | 3.2 |
| band off | 392 | 134 | 34.2% | 25.3% | 12.2% | 2.6 |
