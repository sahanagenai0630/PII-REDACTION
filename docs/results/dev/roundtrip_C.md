# Round-trip utility: dev split, system C

Same LLM for both versions: `ollama:qwen3.5:2b`. Synthetic letters only. The original letters went out only through the labelled baseline mode, which is reported here on its own line and is never a leak.

| | |
|---|---|
| Letters eligible | 379 (held for review, so not sent: 173; canary letters excluded: 17) |
| **Same request type from original and masked letter** | **90.0% (36/40)** |
| Request type right, original letter | 25.0% (6/24) |
| Request type right, masked letter | 33.3% (8/24) |
| **Personal details kept in the reply** (mentioned in the original-letter reply and also, exactly, in the restored reply) | **71.1% (32/45)** |
| Placeholders the AI used / restored | 67 / 59 |
| Placeholders the AI made up (flagged, never filled) | 5 in 4 of 20 replies |
| Placeholders without a number (flagged) | 0 |
| Real values in the raw reply on the masked path | 0 (must be 0) |
| Median time per call, original / masked | 14.9 s / 13.6 s |
| Baseline-mode calls (reported separately) | 60 |

Wrong-person restores across multi-letter groups: not measured (the dataset has no groups). Human and LLM-judge quality scores: not yet done; a rating sheet is written to data/scratch/roundtrip/.
