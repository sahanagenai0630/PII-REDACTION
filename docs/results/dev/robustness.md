# Robustness: dev split (120 letters)

Share of structured identifiers fully masked after rewriting them one way at a time.
Names, addresses and dates are untouched. Synthetic letters only.

| Perturbation | A | B | C |
|---|---|---|---|
| Unchanged (baseline) | 100.0% | 91.2% | 100.0% |
| Zero-width characters inside | 100.0% | 91.2% | 100.0% |
| Full-width digits | 100.0% | 91.2% | 100.0% |
| Devanagari digits | 100.0% | 91.2% | 100.0% |
| Extra hyphens | 23.8% | 92.2% | 85.5% |
| Split over two lines | 2.6% | 90.3% | 62.9% |
| Lowercase letters | 67.9% | 91.7% | 94.8% |
| Look-alike letters (Cyrillic) | 24.5% | 92.4% | 79.3% |

421 identifiers per perturbation.
