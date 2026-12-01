# Privacy run: test split, redacted path

Every must-mask gold value is treated as a canary. A letter is sent only if the hold logic passes it and the outbound check does not block it. Synthetic data only.

| system | letters | held for review | blocked at the boundary | sent | sent with a personal value | personal values observed outbound | values partly visible |
|---|---|---|---|---|---|---|---|
| A | 392 | 163 | 0 | 229 | 186 | **511** | -89 |
| B | 392 | 246 | 7 | 139 | 25 | **32** | 3 |
| C | 392 | 176 | 0 | 216 | 36 | **60** | -5 |
| D | 392 | 129 | 0 | 263 | 46 | **81** | -10 |

Types seen outbound (sent letters only):

- A: NAME 404, ACCOUNT_NO 72, DOB 15, ADDRESS 13, CARD 7
- B: ADDRESS 15, NAME 6, CARD 5, ACCOUNT_NO 4, POLICY_NO 2
- C: NAME 30, ACCOUNT_NO 17, CARD 9, ADDRESS 4
- D: NAME 48, ACCOUNT_NO 20, CARD 9, ADDRESS 4
