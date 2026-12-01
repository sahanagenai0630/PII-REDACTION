# Privacy run, careful count (character by character)

Same saved predictions (`runs/<split>/<system>.jsonl`), same hold logic and outbound check as
`privacy_run.md`. A personal value counts as **reached the LLM** when the letter was sent and none of the
value's characters were masked; **partly visible** when some were. Each occurrence is counted once.
`privacy_run.md` instead searches the outgoing prompt for each value's text, which over-counts repeated
and short values. Computed 1 Dec, after the final run; no detector was re-run or changed. Synthetic data only.

## test split

| system | letters | sent | letters sent with a value showing | values that reached the LLM | distinct values | values partly visible | types reaching the LLM |
|---|---|---|---|---|---|---|---|
| A | 392 | 229 | 187 | **413** | 313 | 9 | NAME 308, ACCOUNT_NO 72, DOB 14, ADDRESS 12, CARD 7 |
| B | 392 | 139 | 29 | **31** | 29 | 4 | ADDRESS 14, NAME 6, CARD 5, ACCOUNT_NO 4, POLICY_NO 2 |
| C | 392 | 216 | 37 | **51** | 48 | 4 | NAME 22, ACCOUNT_NO 17, CARD 9, ADDRESS 3 |
| D | 392 | 263 | 49 | **65** | 60 | 6 | NAME 33, ACCOUNT_NO 20, CARD 9, ADDRESS 3 |

## dev split

| system | letters | sent | letters sent with a value showing | values that reached the LLM | distinct values | values partly visible | types reaching the LLM |
|---|---|---|---|---|---|---|---|
| A | 396 | 237 | 17 | **15** | 15 | 5 | NAME 15 |
| B | 396 | 157 | 30 | **29** | 27 | 8 | ADDRESS 16, ACCOUNT_NO 6, NAME 5, POLICY_NO 2 |
| C | 396 | 224 | 2 | **0** | 0 | 2 | none |
| D | 396 | 256 | 4 | **0** | 0 | 4 | none |

