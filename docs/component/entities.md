# Entity types

Every entity type the component knows, taken from `privacy_gateway/contracts/entities.py`. The
placeholder the LLM sees is `[LABEL_n]`, for example `[PAN_1]`. The same value gets the same
placeholder within one request.

"Scored" means the type was part of the evaluation on synthetic letters (dev and sealed test split).
The per-type results are in [../results/test_results.md](../results/test_results.md).

## Masked types

| Entity type | Region | Placeholder label | Found by | Checksum or validation | Scored |
|---|---|---|---|---|---|
| `NAME` | any | `NAME` | Model (hybrid). The rules find a name only next to a cue phrase | none | yes |
| `ADDRESS` | any | `ADDRESS` | Model (hybrid). The rules find an address only next to a cue phrase | none | yes |
| `DOB` | any | `DOB` | Rules (date next to a birth cue) and model | date shape | yes |
| `PAN` | India | `PAN` | Rules, model | shape and holder-type letter; PAN has no check digit | yes |
| `AADHAAR` | India | `AADHAAR` | Rules, model | Verhoeff | yes |
| `IFSC` | India | `IFSC` | Rules, model | shape (four letters, a zero, six characters) and a list of known bank codes | yes, fewer than 50 examples |
| `PHONE_IN` | India | `PHONE` | Rules, model | number plan (10 digits starting 6 to 9, optional +91) | yes |
| `UPI` | India | `UPI` | Rules, model | shape and a list of known handles after the `@` | yes, fewer than 50 examples |
| `IBAN` | EU | `IBAN` | Rules, model | mod-97 | yes |
| `DE_TAXID` | Germany | `TAXID` | Rules, model | ISO 7064 check digit | yes, fewer than 50 examples |
| `FR_NIR` | France | `NIR` | Rules, model | control key | yes, fewer than 50 examples |
| `ES_DNI` | Spain | `DNI` | Rules, model | mod-23 letter (DNI and NIE) | yes, fewer than 50 examples |
| `PHONE_EU` | Germany, France, Spain | `PHONE` | Rules, model | number plan per country | yes |
| `CARD` | any | `CARD` | Rules, model | Luhn | yes |
| `EMAIL` | any | `EMAIL` | Rules, model | address shape | yes |
| `ACCOUNT_NO` | any | `ACCT` | Rules (next to a cue word, including partial numbers such as "account ending 4521"), model | none | yes |
| `POLICY_NO` | any | `POLICY` | Rules, model | shape | yes |
| `CLAIM_NO` | any | `CLAIM` | Rules, model | shape | yes |
| `US_SSN` | United States | `SSN` | Rules | area, group and serial rules; SSN has no check digit | no, unit tests only |
| `US_ITIN` | United States | `ITIN` | Rules | starts with 9, group range | no, unit tests only |
| `US_EIN` | United States | `EIN` | Rules (next to a cue word) | shape; EIN has no check digit | no, unit tests only |
| `US_ROUTING` | United States | `ROUTING` | Rules | ABA checksum | no, unit tests only |
| `US_PASSPORT` | United States | `PASSPORT` | Rules (next to a cue word) | shape | no, unit tests only |
| `PHONE_US` | United States | `PHONE` | Rules | North American number plan | no, unit tests only |

Notes:

- An ID that fails its checksum is still masked when its shape is distinctive or a cue word is near.
  A 12-digit or card-length number that fails its checksum and has no cue word is left visible and the
  text is held, so a person decides. See [holds-and-errors.md](holds-and-errors.md).
- `PHONE_IN`, `PHONE_EU` and `PHONE_US` share the label `PHONE`. The numbering is shared too:
  `[PHONE_1]` and `[PHONE_2]` are two different numbers, whatever their region.
- The model's detections of the ID types are kept only when they have the shape of that ID.
- The rules detector alone found 35.3% of names on the sealed test split. Use the hybrid detector when
  names and addresses matter.

## Defined but not detected

These types exist in the contract and have a placeholder label, but no built-in detector produces
them. You can produce them with a `Policy` deny entry or an extra detector.

| Entity type | Region | Placeholder label |
|---|---|---|
| `GSTIN` | India | `GSTIN` |
| `VOTER_ID` | India | `VOTER_ID` |
| `PASSPORT_IN` | India | `PASSPORT_IN` |
| `DL_IN` | India | `DL_IN` |
| `VAT_ID` | EU | `VAT_ID` |

## Recorded, never masked

| Entity type | Meaning |
|---|---|
| `ORG` | An organisation name |
| `LOCATION` | A place that is not an address |

These have no placeholder. They cannot be used as a deny type.

## What the outgoing check looks for

`guard` blocks on these types when the rules still see them in outgoing text: `PAN`, `AADHAAR`,
`CARD`, `IBAN`, `EMAIL`, `PHONE_IN`, `PHONE_EU`, `PHONE_US`, `DE_TAXID`, `FR_NIR`, `ES_DNI`, `UPI`,
`IFSC`, `US_SSN`, `US_ITIN`, `US_EIN`, `US_ROUTING`, `US_PASSPORT`.

It does not block on `NAME`, `ADDRESS`, `DOB`, `ACCOUNT_NO`, `POLICY_NO` or `CLAIM_NO`.

## Not covered at all

Passwords, API keys and tokens, card expiry and CVV, IP and MAC addresses, driver's licence numbers,
medical record numbers, health details, UK identifiers, and identifiers of other countries. The full
list is in [limits.md](limits.md).
