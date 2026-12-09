# Privacy Gateway: one page

Privacy Gateway is a component that hides private details in text before the text reaches an LLM,
and puts them back in the answer. It runs inside your own pipeline and network. It is not a firewall,
not a hosted service, and it ships no LLM.

Status: version 0.1.0, pre-1.0. It came out of a proof of concept and has been evaluated on synthetic
data only. No production use and no customer is claimed.

## Who it is for

**The buyer:** the platform or AI engineering lead at a bank or insurer in India or the EU, who has
to let teams use an external or shared LLM on customer text.

**The approver:** the CISO or the data protection officer, who decides whether customer details may
leave the network at all.

## The use case

A service team wants an LLM to summarise, classify or draft a reply to customer letters and messages.
The letters carry names, addresses, PAN, Aadhaar, IBAN, account and card numbers.

1. The application calls the component with the letter.
2. The component replaces each private detail with a placeholder such as `[NAME_1]` or `[PAN_1]`.
3. If it is not sure the text is clean, it holds the text for a person. Nothing is sent.
4. Before sending, it checks the outgoing text once more for visible IDs.
5. The LLM answers using placeholders. The component puts the real values back.

The engineering lead gets one call in code, or one base-URL change for an existing OpenAI client. The
approver gets a control that fails closed and can be read, tested and run without internet access.

## What is different, and verified in the code

| Differentiator | Where to check it |
|---|---|
| India and EU identifiers validated by checksum: Aadhaar (Verhoeff), cards (Luhn), IBAN (mod-97), German tax ID (ISO 7064), French NIR (control key), Spanish DNI/NIE (mod-23); PAN, IFSC and UPI by shape and known codes | `privacy_gateway/idformats/`, `tests/unit/test_india_idformats.py`, `tests/unit/test_eu_idformats.py` |
| Fail closed: an uncertain text is held, and an outgoing check blocks any ID still visible. Unknown fields, images and files are refused, not passed through | `privacy_gateway/engine/hold.py`, `privacy_gateway/engine/guard.py`, `tests/unit/test_gateway_safety.py`, `tests/unit/test_server_hardening.py` |
| Offline model packs: the name model is installed from a file, every file is checked by SHA-256, it runs on ONNX Runtime without PyTorch, and nothing is downloaded at run time | `privacy_gateway/packs.py`, `privacy_gateway/engine/pack_format.py`, `tests/unit/test_packs.py` |
| Encrypted vault: placeholder maps are encrypted with AES-256-GCM per request, bound to the request id, with expiry and deletion | `privacy_gateway/engine/vault.py`, `tests/security/test_vault_at_rest.py` |
| A published test method: a sealed test split in wording the rules were not written against, scored once, with every result broken down by identifier type and language, including the failures | `docs/results/test/`, `docs/poc/README.md`, `eval/guard.py` |

## What was measured

Hybrid detector, synthetic letters, CPU only.

| Measure | Sealed test split (392 letters) |
|---|---|
| Labelled details fully masked | 93.1% |
| Characters of labelled details masked | 95.6% |
| Precision | 96.1% |
| Names, characters masked | 90.7% (target 92%: missed) |
| Letters held for a person | 45% |
| Personal values that would have reached the LLM, in letters that were sent | 51 |

On the dev split (396 letters, an upper bound because the rules were written against its templates):
99.8% of details masked and 0 values observed outbound.

## The limits, stated plainly

- All evidence is synthetic. There is no result on real traffic.
- Names missed the 92% target. Hindi in Devanagari is the weakest language: 68.3% of details masked.
- Close to half of the synthetic letters were held. A review step is part of the design, and the
  component has no review screen.
- United States identifiers are unit-tested only. UK formats are not covered.
- Passwords, API keys, card expiry and CVV, IP addresses and health details are not detected.
- No certification, no compliance statement, no penetration test.
- Reversible placeholders are still personal data. A vault that holds card numbers stays in PCI DSS scope.

Full list: [../component/limits.md](../component/limits.md).

## How it is delivered

| Form | For |
|---|---|
| Python wheel | Python pipelines and agents |
| Wheel plus a model pack archive | Names and addresses, offline |
| HTTP service with an OpenAI-compatible endpoint | Systems not written in Python |
| Container image, slim (515 MB, pack mounted) or full (1.65 GB, pack inside) | Platform teams |

The package is delivered as files, with checksums. It is not on a public package index and no image is
in a public registry. Details: [delivery.md](delivery.md).

Measured on one 8-core machine under load in December 2026: about 250 ms for a one-line prompt and
about 1.9 GB of memory with the name model; about 45 MB of memory with rules only.

## What a pilot looks like

1. Run the rules-only quickstart ([../component/quickstart.md](../component/quickstart.md)).
2. Score the component on your own labelled sample, inside your network
   ([evaluation_kit.md](evaluation_kit.md)). Only counts are reported back.
3. Answer the security questions from [security_review_answers.md](security_review_answers.md).
4. Decide the hold policy: who reviews held texts, and which reasons you accept.

Pricing, licence and support terms are not set yet: [open_decisions.md](open_decisions.md).
