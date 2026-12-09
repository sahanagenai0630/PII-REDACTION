# Comparison with other tools

A table of what could be confirmed from each tool's own public documentation on 7 December 2026.

How to read it:

- A filled cell states only what the linked page says, with the page and the date it was checked.
- `not verified` means no source was confirmed in this pass. It does not mean the tool lacks the
  feature.
- "Not described on the page" means the linked page was read and does not mention it. Other pages may.
- The rows for Privacy Gateway cite files in this repository. They are the project's own statements,
  not an outside source.
- No tool was installed or run for this comparison. Nothing here is a benchmark, and no accuracy
  figures of other tools are given, because none were measured.
- Vendor pages change. Check the link before relying on a cell.

The columns: how it is delivered; whether it runs with no connection to the vendor; whether masked
values can be put back; whether an uncertain text is stopped and not sent; which Indian identifiers
it lists; its licence; how it is priced.

| Tool | Delivery | Runs offline | Reversible | Fail-closed hold | India IDs | Licence | Price model |
|---|---|---|---|---|---|---|---|
| **Privacy Gateway, component** | Python wheel, HTTP service, container images built locally. Not on a public index or registry (`PACKAGE.md`, this repository, 2026-12-07) | Yes. Model packs are installed from a file; no network call of its own. Checked with `strace` (`scripts/check_no_egress.sh`, this repository, 2026-12-07) | Yes. Placeholders are restored from an encrypted vault (`privacy_gateway/engine/vault.py`, this repository, 2026-12-07) | Yes. An uncertain text is held and not sent; an outgoing check blocks visible IDs (`privacy_gateway/engine/hold.py`, this repository, 2026-12-07) | PAN, Aadhaar (Verhoeff), IFSC, UPI, mobile numbers. GSTIN, voter ID and passport are not detected (`docs/component/entities.md`, this repository, 2026-12-07) | Not chosen yet (`docs/product/open_decisions.md`, this repository, 2026-12-07) | Not set yet (`docs/product/open_decisions.md`, this repository, 2026-12-07) |
| **Privacy Gateway, demo platform** (the solutions portal; not part of the package) | A demo web application with its own server. Not a deliverable (`PACKAGE.md`, this repository, 2026-12-07) | not verified | Yes, through the component (`PACKAGE.md`, this repository, 2026-12-07) | Adds a review queue, roles and an audit log on top of the component's hold (`PACKAGE.md`, this repository, 2026-12-07) | As the component, plus UK recognisers that the package does not have (`PACKAGE.md`, this repository, 2026-12-07) | Not chosen yet (`docs/product/open_decisions.md`, this repository, 2026-12-07) | Not for sale as a product (`docs/product/open_decisions.md`, this repository, 2026-12-07) |
| Microsoft Presidio | Python packages (pip), Docker, or from source ([source](https://github.com/microsoft/presidio), checked 2026-12-07) | not verified | The `encrypt` operator can be reversed with `decrypt`. Other operators (replace, redact, hash, mask) are not described as reversible ([source](https://presidio.dataprivacystack.org/anonymizer/), checked 2026-12-07) | not verified | IN_PAN, IN_AADHAAR, IN_VEHICLE_REGISTRATION, IN_VOTER, IN_PASSPORT, IN_GSTIN. Checksum listed for Aadhaar and vehicle registration ([source](https://presidio.dataprivacystack.org/supported_entities/), checked 2026-12-07) | MIT ([source](https://github.com/microsoft/presidio), checked 2026-12-07) | not verified |
| LiteLLM proxy with Presidio | A proxy you run (installed as a tool or from Docker images). The PII guardrail needs Presidio analyzer and anonymizer containers deployed next to it ([source](https://docs.litellm.ai/docs/proxy/guardrails/pii_masking_v2), [source](https://github.com/BerriAI/litellm), checked 2026-12-07) | not verified | `output_parse_pii` puts the user-submitted values back in the LLM response for Presidio `replace` operations ([source](https://docs.litellm.ai/docs/proxy/guardrails/pii_masking_v2), checked 2026-12-07) | A `BLOCK` action refuses requests that contain chosen entity types. A hold for uncertain detections is not described on the page ([source](https://docs.litellm.ai/docs/proxy/guardrails/pii_masking_v2), checked 2026-12-07) | not verified | A licence file in the repository; enterprise features are under a separate commercial licence. The licence name was not confirmed ([source](https://github.com/BerriAI/litellm), checked 2026-12-07) | not verified |
| LLM Guard (Protect AI) | Python package (`pip install llm-guard`). The repository was archived on 9 July 2026 and is described as no longer maintained ([source](https://github.com/protectai/llm-guard), checked 2026-12-07) | not verified | An Anonymize prompt scanner and a Deanonymize output scanner are listed ([source](https://github.com/protectai/llm-guard), checked 2026-12-07) | not verified | not verified | MIT ([source](https://github.com/protectai/llm-guard), checked 2026-12-07) | not verified |
| Lakera Guard | Called through an API. Hosting options were not confirmed ([source](https://docs.lakera.ai/docs/data-leakage-prevention), checked 2026-12-07) | not verified | not verified | PII detection can block the interaction or mask the information. A hold for review is not described on the page ([source](https://docs.lakera.ai/docs/data-leakage-prevention), checked 2026-12-07) | None listed on the page. It lists names, US addresses, US phone numbers, email, IP addresses, credit cards, IBAN and US Social Security numbers ([source](https://docs.lakera.ai/docs/data-leakage-prevention), checked 2026-12-07) | not verified | not verified |
| Nightfall | A REST API with keys made in the vendor's dashboard ([source](https://help.nightfall.ai/developer-api/introduction/overview.md), checked 2026-12-07) | not verified | Text can be redacted, substituted or encrypted through the API. Whether this can be reversed was not confirmed ([source](https://help.nightfall.ai/developer-api/introduction/overview.md), checked 2026-12-07) | not verified | not verified | not verified | not verified |
| Protecto | Described as an API-first platform. Hosting options were not confirmed ([source](https://docs.protecto.ai/), checked 2026-12-07) | not verified | Values are replaced with consistent tokens, with optional unmasking under authorisation ([source](https://docs.protecto.ai/), checked 2026-12-07) | not verified | not verified | not verified | not verified |
| Private AI | The documentation covers running a container and a Kubernetes setup ([source](https://docs.private-ai.com/), checked 2026-12-07) | not verified | not verified | not verified | An Aadhaar type is listed, and IFSC codes under routing numbers. PAN is not listed ([source](https://docs.private-ai.com/entities/), checked 2026-12-07) | not verified | not verified |
| Skyflow | A platform used through APIs and SDKs, with a Detect API for PII in text, audio, images and files ([source](https://docs.skyflow.com/), checked 2026-12-07) | not verified | not verified | not verified | not verified | not verified | not verified |
| Amazon Bedrock Guardrails | An AWS service, set up in the console or through the API ([source](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-sensitive-filters.html), checked 2026-12-07) | No. It is a cloud service ([source](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-sensitive-filters.html), checked 2026-12-07) | Mask replaces a value with its type, such as `{NAME}`. Putting the value back is not described on the page ([source](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-sensitive-filters.html), checked 2026-12-07) | Block or mask per PII type. Block returns a configured message. A hold for review is not described. Tool-call arguments and tool results are not evaluated ([source](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-sensitive-filters.html), checked 2026-12-07) | None in the built-in list (country-specific types are US, Canada and UK). Custom regex is offered ([source](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-sensitive-filters.html), checked 2026-12-07) | not verified | USD 0.10 per 1,000 text units for sensitive information filters; regex filters free; a text unit is up to 1,000 characters ([source](https://aws.amazon.com/bedrock/pricing/), checked 2026-12-07) |
| Amazon Comprehend | An AWS service: real-time analysis or asynchronous batch jobs, by console or API. English and Spanish text ([source](https://docs.aws.amazon.com/comprehend/latest/dg/how-pii.html), checked 2026-12-07) | No. It is a cloud service ([source](https://docs.aws.amazon.com/comprehend/latest/dg/how-pii.html), checked 2026-12-07) | Redaction replaces characters in a copy of the text. Reversal is not described on the page ([source](https://docs.aws.amazon.com/comprehend/latest/dg/how-pii.html), checked 2026-12-07) | not verified | IN_AADHAAR, IN_NREGA, IN_PERMANENT_ACCOUNT_NUMBER, IN_VOTER_NUMBER ([source](https://docs.aws.amazon.com/comprehend/latest/dg/how-pii.html), checked 2026-12-07) | not verified | not verified |
| Google Sensitive Data Protection | A Google Cloud service ([source](https://docs.cloud.google.com/sensitive-data-protection/docs/pseudonymization), checked 2026-12-07) | not verified | Two-way tokens (deterministic encryption with AES-SIV, format-preserving encryption) can be re-identified with the key. Cryptographic hashing is one-way ([source](https://docs.cloud.google.com/sensitive-data-protection/docs/pseudonymization), checked 2026-12-07) | not verified | INDIA_AADHAAR_INDIVIDUAL, INDIA_GST_INDIVIDUAL, INDIA_PAN_INDIVIDUAL, INDIA_PASSPORT ([source](https://docs.cloud.google.com/sensitive-data-protection/docs/infotypes-reference), checked 2026-12-07) | not verified | not verified |
| Azure AI Language (PII detection) | A cloud API, and Docker containers for your own infrastructure ([source](https://learn.microsoft.com/en-us/azure/ai-services/language-service/personally-identifiable-information/how-to/redact-text-pii), [source](https://learn.microsoft.com/en-us/azure/ai-services/language-service/personally-identifiable-information/how-to/use-containers), checked 2026-12-07) | Containers must reach Azure for billing. Running disconnected needs an approved application and a commitment plan ([source](https://learn.microsoft.com/en-us/azure/ai-services/language-service/personally-identifiable-information/how-to/use-containers), checked 2026-12-07) | Redaction policies: character mask, entity mask such as `[PERSON_1]`, synthetic replacement (preview), no mask. Putting values back is not described on the page ([source](https://learn.microsoft.com/en-us/azure/ai-services/language-service/personally-identifiable-information/how-to/redact-text-pii), checked 2026-12-07) | not verified | India Permanent Account and India Unique Identification Number are listed ([source](https://learn.microsoft.com/en-us/azure/ai-services/language-service/personally-identifiable-information/concepts/entity-categories-list), checked 2026-12-07) | not verified | Container queries are billed at the pricing tier of the Azure resource. Prices were not checked ([source](https://learn.microsoft.com/en-us/azure/ai-services/language-service/personally-identifiable-information/how-to/use-containers), checked 2026-12-07) |

## What the table does and does not show

- Several tools list more Indian identifier types than this component does. Presidio and Google
  Sensitive Data Protection list GSTIN and passport; Amazon Comprehend lists voter ID and NREGA. This
  component has types for GSTIN, voter ID and passport but no detector for them.
- Reversible masking is not unique. Presidio (encrypt and decrypt), LiteLLM with Presidio
  (`output_parse_pii`), LLM Guard (Anonymize and Deanonymize), Protecto (tokens with unmasking) and
  Google Sensitive Data Protection (two-way tokens) all describe a way back.
- What was not found described on the pages read: holding an uncertain text for a person instead of
  sending it. The tools that describe a stop describe blocking on a detected type. Because most cells
  in that column are `not verified`, this is a gap in this comparison, not a proven difference.
- The cloud services need a connection to the vendor. This component, Presidio and LLM Guard are
  installed software. Whether the installed tools make network calls of their own was not checked for
  any tool but this one.
- Licence and price are `not verified` for most commercial tools, because their public pages were not
  read for it in this pass.

## Sources

Every page below was fetched on 7 December 2026.

| Tool | Pages |
|---|---|
| Microsoft Presidio | <https://github.com/microsoft/presidio><br><https://presidio.dataprivacystack.org/supported_entities/><br><https://presidio.dataprivacystack.org/anonymizer/> |
| LiteLLM | <https://docs.litellm.ai/docs/proxy/guardrails/pii_masking_v2><br><https://github.com/BerriAI/litellm> |
| LLM Guard | <https://github.com/protectai/llm-guard> |
| Lakera Guard | <https://docs.lakera.ai/docs/data-leakage-prevention> |
| Nightfall | <https://help.nightfall.ai/developer-api/introduction/overview.md> |
| Protecto | <https://docs.protecto.ai/> |
| Private AI | <https://docs.private-ai.com/><br><https://docs.private-ai.com/entities/> |
| Skyflow | <https://docs.skyflow.com/> |
| Amazon Bedrock Guardrails | <https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-sensitive-filters.html><br><https://aws.amazon.com/bedrock/pricing/> |
| Amazon Comprehend | <https://docs.aws.amazon.com/comprehend/latest/dg/how-pii.html> |
| Google Sensitive Data Protection | <https://docs.cloud.google.com/sensitive-data-protection/docs/infotypes-reference><br><https://docs.cloud.google.com/sensitive-data-protection/docs/pseudonymization> |
| Azure AI Language | <https://learn.microsoft.com/en-us/azure/ai-services/language-service/personally-identifiable-information/concepts/entity-categories-list><br><https://learn.microsoft.com/en-us/azure/ai-services/language-service/personally-identifiable-information/how-to/redact-text-pii><br><https://learn.microsoft.com/en-us/azure/ai-services/language-service/personally-identifiable-information/how-to/use-containers> |

Pages that could not be read in this pass (the server refused or the page was missing), so the cells
that depend on them stay `not verified`: the Skyflow Detect overview and the Lakera self-hosting page.
