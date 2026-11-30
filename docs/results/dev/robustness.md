# Robustness: dev split, 150 letters

Details hidden = must-mask details fully covered by a mask (the leak view). 'Changed details' are the ones the change actually touched. Synthetic letters only.

| change | letters | details changed | A: changed details hidden | A: all details hidden (clean 99.1%) | C: changed details hidden | C: all details hidden (clean 99.9%) |
|---|---|---|---|---|---|---|
| lowercase | 150 | 907 | 63.4% | 63.4% | 95.9% | 95.9% |
| typos | 150 | 907 | 94.4% | 94.4% | 98.9% | 98.9% |
| split_ids | 150 | 417 | 8.2% | 56.9% | 60.7% | 81.8% |
| ocr_noise | 150 | 300 | 26.0% | 74.6% | 56.3% | 85.3% |
| devanagari_digits | 150 | 474 | 100.0% | 99.1% | 100.0% | 99.9% |
| spelled_digits | 150 | 97 | 0.0% | 88.4% | 11.3% | 90.3% |
| long_thread | 25 | 907 | 99.1% | 99.1% | 99.8% | 99.8% |
