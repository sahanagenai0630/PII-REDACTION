# Privacy run: dev split, redacted path

Every must-mask gold value is treated as a canary. A letter is sent only if the hold logic passes it and the outbound check does not block it. Synthetic data only.

| system | letters | held for review | blocked at the boundary | sent | sent with a personal value | personal values observed outbound | values partly visible |
|---|---|---|---|---|---|---|---|
| A | 396 | 159 | 0 | 237 | 13 | **15** | 5 |
| B | 396 | 239 | 0 | 157 | 24 | **29** | 8 |
| C | 396 | 172 | 0 | 224 | 0 | **0** | 2 |
| D | 396 | 140 | 0 | 256 | 0 | **0** | 4 |

Types seen outbound (sent letters only):

- A: NAME 15
- B: ADDRESS 16, ACCOUNT_NO 6, NAME 5, POLICY_NO 2
- C: none
- D: none
