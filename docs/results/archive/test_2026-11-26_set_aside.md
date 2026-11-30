> **Set aside, not the final result.** This test-split run was made on 26 Nov with earlier code (A, B and C only),
> before the pass marks and thresholds were frozen. The leads agreed on 30 Nov that it does not count as G3.
> It is kept only as a record. The final, single test run is in `docs/results/test/`.

# Results: test split (392 synthetic letters)

Dataset sha256 `efe84a67e9d55c4d…` · model `urchade/gliner_multi_pii-v1` (threshold 0.35) · Intel(R) Core(TM) i7-8665U CPU @ 1.90GHz, 8 threads, CPU only

**Masked recall** = the gold value is fully covered by a placeholder (any type), i.e. it did not leak. Typed recall also requires the right entity type. Synthetic data only: not representative of real traffic.

## Overall

| Metric | A · Rules | B · Model | C · Hybrid |
|---|---|---|---|
| Masked recall (all entities) | 68.7% | 87.9% | 93.4% |
| Must-mask recall | 68.7% | 87.9% | 93.4% |
| Character recall | 76.8% | 89.4% | 95.7% |
| Precision | 97.9% | 94.5% | 96.5% |
| Letters with a leak | 83.7% | 38.8% | 23.7% |
| Hard-case recall | 68.7% | 88.1% | 92.8% |
| Latency per letter (CPU) | 1 ms | 470 ms | 471 ms |

## Masked recall by identifier type (95% bootstrap CI)

| Type | n | A · Rules | B · Model | C · Hybrid | Typed recall (C) | Precision (C) |
|---|---|---|---|---|---|---|
| AADHAAR | 60 | 100.0% (100–100) | 93.3% (87–100) | 100.0% (100–100) | 100.0% | 90.1% |
| ACCOUNT_NO | 218 | 41.3% (35–48) | 82.6% (78–88) | 78.9% (73–84) | 76.1% | 100.0% |
| ADDRESS | 149 | 85.9% (79–91) | 83.2% (77–89) | 93.3% (90–97) | 97.3% | 100.0% |
| CARD | 141 | 85.1% (79–91) | 84.4% (78–90) | 90.1% (85–95) | 87.9% | 96.9% |
| CLAIM_NO | 79 | 100.0% (100–100) | 82.3% (73–90) | 100.0% (100–100) | 96.2% | 81.7% |
| DE_TAXID ⚠ | 15 | 100.0% (100–100) | 100.0% (100–100) | 100.0% (100–100) | 100.0% | 100.0% |
| DOB | 115 | 81.7% (74–88) | 99.1% (97–100) | 100.0% (100–100) | 99.1% | 100.0% |
| EMAIL | 138 | 100.0% (100–100) | 94.2% (90–98) | 100.0% (100–100) | 99.3% | 100.0% |
| ES_DNI ⚠ | 19 | 100.0% (100–100) | 68.4% (44–89) | 100.0% (100–100) | 100.0% | 100.0% |
| FR_NIR ⚠ | 26 | 100.0% (100–100) | 88.5% (74–100) | 100.0% (100–100) | 92.3% | 100.0% |
| IBAN | 91 | 100.0% (100–100) | 91.2% (85–96) | 100.0% (100–100) | 100.0% | 100.0% |
| IFSC ⚠ | 42 | 100.0% (100–100) | 61.9% (48–76) | 100.0% (100–100) | 100.0% | 100.0% |
| NAME | 841 | 35.3% (32–39) | 88.9% (86–92) | 89.9% (87–92) | 89.8% | 95.0% |
| PAN | 62 | 100.0% (100–100) | 88.7% (82–95) | 100.0% (100–100) | 100.0% | 93.9% |
| PHONE_EU | 108 | 100.0% (100–100) | 100.0% (100–100) | 100.0% (100–100) | 95.4% | 100.0% |
| PHONE_IN | 139 | 100.0% (100–100) | 92.1% (87–96) | 100.0% (100–100) | 98.6% | 99.3% |
| POLICY_NO | 68 | 100.0% (100–100) | 77.9% (66–88) | 100.0% (100–100) | 98.5% | 100.0% |
| UPI ⚠ | 40 | 100.0% (100–100) | 67.5% (52–80) | 100.0% (100–100) | 100.0% | 88.9% |

⚠ fewer than 50 entities: low confidence.

## By language

| Language | Letters | A · Rules recall / names / leak | B · Model recall / names / leak | C · Hybrid recall / names / leak |
|---|---|---|---|---|
| de | 47 | 69.7% / 48.5% / 74.5% | 96.4% / 100.0% / 21.3% | 98.9% / 100.0% / 6.4% |
| en | 116 | 73.9% / 39.0% / 75.9% | 94.7% / 98.3% / 27.6% | 98.6% / 97.8% / 6.9% |
| es | 56 | 67.6% / 33.1% / 87.5% | 94.8% / 99.2% / 25.0% | 98.8% / 99.2% / 7.1% |
| fr | 54 | 71.5% / 33.3% / 87.0% | 94.6% / 98.4% / 35.2% | 97.6% / 98.4% / 16.7% |
| hi | 60 | 55.9% / 19.7% / 93.3% | 49.2% / 37.2% / 96.7% | 68.3% / 51.1% / 86.7% |
| hi-Latn | 59 | 69.4% / 39.2% / 89.8% | 94.1% / 100.0% / 32.2% | 95.0% / 92.3% / 28.8% |
