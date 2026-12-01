# Adversarial robustness: dev split (120 letters)

Share of structured identifiers fully masked after rewriting them one way at a time.
Names, addresses and dates are untouched. Synthetic letters only.

| Perturbation | A | B | C |
|---|---|---|---|
| Unchanged (baseline) | 100.0% | 91.2% | 100.0% |
| Zero-width characters inside | 100.0% | 91.2% | 100.0% |
| Full-width digits | 100.0% | 91.2% | 100.0% |
| Devanagari digits | 100.0% | 91.2% | 100.0% |
| Extra hyphens | 23.8% | 92.2% | 89.8% |
| Split over two lines | 2.6% | 90.3% | 85.7% |
| Lowercase letters | 67.9% | 91.7% | 97.6% |
| Look-alike letters (Cyrillic) | 24.5% | 92.4% | 86.7% |

421 identifiers per perturbation.
