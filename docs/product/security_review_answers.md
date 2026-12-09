# Security review: answer sheet

Answers to the questions a security reviewer or a data protection officer usually asks about a
component like this. Each answer cites the file or test in this repository that shows it. Where
something is not provided, the answer says so.

Scope: the packaged component (`privacy_gateway/`), version 0.1.0. The proof-of-concept code around it
and the demo platform (the solutions portal) are out of scope. Nothing here has been checked by an outside party.

## 1. Product and deployment

| # | Question | Answer | Evidence |
|---|---|---|---|
| 1.1 | What is it? | A Python package that masks private details in text before an LLM call and restores them in the reply. Optional HTTP service and container. It is a component, not a firewall | `PACKAGE.md`, `privacy_gateway/gateway.py` |
| 1.2 | Where does it run? | Inside the customer's own process, host or cluster. There is no hosted service | `docs/product/delivery.md` |
| 1.3 | Does it include or choose an LLM? | No. The customer configures the answering LLM | `privacy_gateway/llm_client.py` |
| 1.4 | Which platforms are tested? | Linux x86-64. macOS, Windows and arm64 are untested | `PACKAGE.md`, `docs/component/container.md` |
| 1.5 | Is there a multi-tenant mode? | No. One deployment serves one organisation. In the service, placeholder maps are scoped to the caller key | `docs/component/http-api.md` |
| 1.6 | Is it in production anywhere? | No production use is claimed. It is version 0.1.0, pre-1.0; it came out of a proof of concept and has been evaluated on synthetic data only | `README.md` |

## 2. Data handling

| # | Question | Answer | Evidence |
|---|---|---|---|
| 2.1 | What personal data does it process? | The text it is given, the values it detects, and the placeholder maps | `docs/component/security.md` |
| 2.2 | What is stored? | Only placeholder maps, in the vault. Original text is not stored | `privacy_gateway/engine/vault.py` |
| 2.3 | How long? | `chat` and the chat endpoint delete the map when the reply is restored. Otherwise until `forget` or expiry, 24 hours by default | `privacy_gateway/gateway.py` (`chat`, `forget`), `tests/unit/test_gateway_safety.py` |
| 2.4 | Can data be deleted on request? | Yes, per request id: `Gateway.forget`, `POST /v1/forget`, `DELETE /v1/requests/{id}` | `docs/component/http-api.md`, `tests/unit/test_server_hardening.py` |
| 2.5 | Is there a cap on stored data? | Yes. 100,000 live maps by default; beyond it a request fails and is not sent | `privacy_gateway/engine/vault.py`, `tests/unit/test_vault.py` |
| 2.6 | Does data leave the deployment? | Only the masked text, to the LLM the customer configured, and original excerpts to the checker LLM if it is switched on and local | `privacy_gateway/engine/guard.py`, `privacy_gateway/engine/escalate.py` |
| 2.7 | Does the vendor receive any data or telemetry? | No. The component makes no call of its own. ONNX Runtime telemetry is switched off | `privacy_gateway/engine/onnx_ner.py`, `scripts/check_no_egress.sh`, `tests/security/test_no_native_egress.py` |
| 2.8 | Are masked texts anonymous? | No. Placeholders are reversible while the map exists, so the masked text is pseudonymised personal data | `docs/component/limits.md` |
| 2.9 | Is real personal data in the repository or tests? | No. All data is synthetic | `docs/dataset_card.md` |

## 3. Encryption and keys

| # | Question | Answer | Evidence |
|---|---|---|---|
| 3.1 | Encryption at rest? | Placeholder maps: AES-256-GCM per request, the request id as associated data, in memory and in the SQLite file. The file is owner-only on POSIX | `privacy_gateway/engine/vault.py`, `tests/security/test_vault_at_rest.py` |
| 3.2 | Encryption in transit? | Not provided by default. The service listens on loopback without TLS; it can serve HTTPS with a certificate, or sit behind the customer's TLS termination | `docs/component/security.md`, `docs/component/cli.md` |
| 3.3 | Where is the vault key kept? | Wherever the customer puts it: an environment variable or a mounted key file. The component does not store it | `privacy_gateway/engine/vault.py` |
| 3.4 | What if the key is missing? | A file vault without a key is refused at start. No throwaway key is invented | `privacy_gateway/engine/vault.py` (`open_vault`), `tests/security/test_vault_at_rest.py` |
| 3.5 | KMS or HSM support? | Not provided | `docs/component/security.md` |
| 3.6 | Key rotation? | Not provided. A new key needs a new vault file | `docs/component/security.md` |
| 3.7 | Are keys ever logged or printed? | No. Error messages name the variable, never the value | `privacy_gateway/config.py`, `tests/unit/test_config.py`, `tests/unit/test_cli.py` |

## 4. Access control

| # | Question | Answer | Evidence |
|---|---|---|---|
| 4.1 | How do callers authenticate to the service? | A bearer key from `PG_API_KEYS`, compared in constant time. The service refuses to start without keys unless `PG_NO_AUTH=true` is set on purpose | `privacy_gateway/server.py`, `tests/unit/test_server_hardening.py` |
| 4.2 | Can one caller restore another's data? | No. A map belongs to the key that created it; another key gets 404 | `docs/component/http-api.md`, `tests/unit/test_server_hardening.py` |
| 4.3 | Users, roles, single sign-on? | Not provided. Caller keys only | `docs/component/security.md` |
| 4.4 | Access control in the library? | None. Whoever holds the `Gateway` object and a request id can restore. The host application must scope it | `docs/component/security.md` |
| 4.5 | Is the upstream LLM key exposed to callers? | No. Caller keys are never forwarded, and the upstream key is never returned | `privacy_gateway/server.py` |

## 5. Logging and audit

| # | Question | Answer | Evidence |
|---|---|---|---|
| 5.1 | What is logged? | Event kind, request id, counts per entity type, hold reason names, leftover kinds, timings. The service adds method, path and status | `privacy_gateway/gateway.py` (`_emit`), `tests/unit/test_events.py` |
| 5.2 | Is request or reply text ever logged? | No. Not in logs, events or error messages | `tests/unit/test_gateway_safety.py`, `tests/unit/test_server.py` |
| 5.3 | Is there an audit trail of restores? | A `restored` event per restore, with counts. Storing events is the customer's job; no audit store is provided | `privacy_gateway/gateway.py` |
| 5.4 | Can logs be exported to our SIEM? | Through the standard Python logger `privacy_gateway` or the `on_event` callback. No connector is provided | `docs/component/python-api.md` |

## 6. Failure behaviour

| # | Question | Answer | Evidence |
|---|---|---|---|
| 6.1 | What happens when detection is uncertain? | The text is held and not sent, unless the caller allows the named reason on purpose | `privacy_gateway/engine/hold.py`, `tests/unit/test_gateway_safety.py` |
| 6.2 | What if an ID survives masking? | The outgoing check blocks the request | `privacy_gateway/engine/guard.py` |
| 6.3 | What about content that cannot be checked? | Images, audio, files and unknown fields are refused, not passed through | `privacy_gateway/messages.py`, `tests/unit/test_messages.py`, `tests/unit/test_server_hardening.py` |
| 6.4 | What if the model is missing? | The hybrid detector refuses to start. It does not drop to rules | `privacy_gateway/engine/model.py`, `tests/unit/test_model_backend.py` |
| 6.5 | What if the checker LLM is down or remote? | The detail stays masked. A checker that is not local is refused | `privacy_gateway/engine/escalate.py`, `tests/unit/test_checker_locality.py` |
| 6.6 | What if a setting is wrong? | The service stops at start and names the variable | `privacy_gateway/config.py`, `tests/unit/test_config.py` |
| 6.7 | What if the LLM invents a placeholder? | It is left as written and reported. Nothing is guessed | `privacy_gateway/engine/tokenise.py`, `tests/unit/test_package_api.py` |
| 6.8 | What if the vault is full? | The request fails. It is not sent without a map | `privacy_gateway/engine/vault.py`, `tests/unit/test_vault.py` |

## 7. Detection quality

| # | Question | Answer | Evidence |
|---|---|---|---|
| 7.1 | How was it tested? | On 2,000 synthetic letters in six languages. A sealed test split of 392 letters was scored once | `docs/poc/README.md`, `docs/dataset_card.md`, `eval/guard.py` |
| 7.2 | What are the results? | Hybrid detector, sealed test split: 93.1% of labelled details fully masked, 95.6% of characters, precision 96.1%. Names 90.7% of characters against a 92% target: missed | `docs/results/test_results.md`, `docs/results/test/report.md` |
| 7.3 | What got through? | 51 personal values in the test letters that were sent; 45% of letters were held | `docs/results/test/privacy_run_careful.md` |
| 7.4 | Tested on real data? | No | `docs/component/limits.md` |
| 7.5 | Is every private detail found? | No, and no guarantee is given | `docs/component/limits.md` |
| 7.6 | What is not detected? | Passwords, keys, card expiry and CVV, IP and MAC addresses, driver's licence and medical record numbers, health details, UK formats, and more | `docs/component/limits.md` |
| 7.7 | Can we test it on our data? | Yes, inside your network, with the scorer in the repository | `docs/product/evaluation_kit.md` |

## 8. Supply chain

| # | Question | Answer | Evidence |
|---|---|---|---|
| 8.1 | What are the dependencies? | Core: pydantic, cryptography, httpx. `[ner]`: numpy, onnxruntime, tokenizers. `[server]`: fastapi, uvicorn. Versions are locked | `pyproject.toml`, `uv.lock` |
| 8.2 | Third-party licences? | Listed, with the licences of the model weights | `THIRD_PARTY_LICENSES.md` |
| 8.3 | Is there a software bill of materials? | Not provided as a file. The lock file lists every version | `uv.lock` |
| 8.4 | Are dependencies scanned? | `make audit` runs `pip-audit` on what the component installs; CI is set up to run it | `Makefile`, `.github/workflows/ci.yml` |
| 8.5 | How is the model verified? | SHA-256 of every pack file against the manifest at install and at load. An optional pinned manifest digest refuses any other pack | `privacy_gateway/engine/pack_format.py`, `tests/unit/test_packs.py` |
| 8.6 | Are artefacts signed? | No. A release carries `SHA256SUMS`. Signing is an open decision | `docs/product/open_decisions.md` |
| 8.7 | Where does the model come from? | `urchade/gliner_multi_pii-v1` (Apache-2.0) with an mDeBERTa-v3 backbone (MIT), converted to ONNX. Its training data was not audited by this project | `THIRD_PARTY_LICENSES.md`, `scripts/build_model_pack.py` |
| 8.8 | Does it download anything at run time? | No | `privacy_gateway/packs.py`, `scripts/check_no_egress.sh` |
| 8.9 | Does the container run as root? | No. A non-root user (uid 10001); the documented run command is read-only with all capabilities dropped | `Dockerfile.component`, `docs/component/container.md` |

## 9. Assurance

| # | Question | Answer | Evidence |
|---|---|---|---|
| 9.1 | Certifications (ISO 27001, SOC 2, PCI DSS)? | None | `SECURITY.md` |
| 9.2 | Compliance statements (GDPR, DPDP Act)? | None. Using the component does not by itself make a system compliant. Reversible placeholders are personal data. A vault holding card numbers stays in PCI DSS scope | `PACKAGE.md`, `docs/component/limits.md` |
| 9.3 | Penetration test or independent audit? | Not done | `SECURITY.md` |
| 9.4 | Threat model? | Yes, for the component and for the original proof of concept | `docs/component/security.md`, `docs/security.md` |
| 9.5 | Automated security tests? | Yes: vault at rest, no network egress, service hardening, checker locality, message checks | `tests/security/`, `tests/unit/test_server_hardening.py`, `tests/unit/test_checker_locality.py` |
| 9.6 | How do we report a vulnerability? | A private channel is described but not yet published; contact whoever supplied the package | `SECURITY.md`, `docs/product/open_decisions.md` |
| 9.7 | Support and response times? | None promised | `SECURITY.md` |
| 9.8 | High availability and disaster recovery? | Not provided. The in-memory vault is lost on restart; the file vault is one SQLite file to back up, with its key kept elsewhere | `docs/component/security.md`, `docs/component/container.md` |
| 9.9 | Licence? | Not chosen yet | `docs/product/open_decisions.md` |
