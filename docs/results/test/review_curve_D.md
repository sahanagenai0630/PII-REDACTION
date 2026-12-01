# Review layer: test split, system D

Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.

| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |
|---|---|---|---|---|---|---|
| band 0.50-0.85 (CLAUDE.md start) | 392 | 130 | 33.2% | 25.3% | 12.5% | 2.6 |
| band 0.50-0.70 (default since 26 Nov) | 392 | 129 | 32.9% | 25.3% | 12.5% | 2.6 |
| band 0.35-0.60 | 392 | 162 | 41.3% | 25.3% | 11.5% | 3.0 |
| band off | 392 | 128 | 32.7% | 25.3% | 12.8% | 2.6 |
