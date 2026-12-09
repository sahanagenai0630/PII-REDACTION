# Glossary

| Term | Meaning |
|---|---|
| Placeholder | The text that stands in for a private detail, such as `[NAME_1]` or `[PAN_1]`. The label says the kind, the number tells different values apart. The same value gets the same placeholder within one request |
| Mask, redact | To replace private details with placeholders. `Gateway.redact` does it. The documents use both words for the same thing |
| Restore | To put the real values back into text that carries placeholders |
| Placeholder map | The table from placeholder to real value for one request. It is personal data |
| Request id | The key of one placeholder map in the vault. Needed to restore or forget. In the service it belongs to the caller key that created it |
| Vault | Where placeholder maps are kept, encrypted: in memory by default, or an SQLite file |
| Forget | To delete a placeholder map now, before it expires |
| Detector | What finds private details. Two are offered: rules and hybrid |
| Rules | Patterns, checksums and cue words. No model. System A in the evaluation |
| Hybrid | Rules for IDs plus the name model for names, addresses and dates of birth. System C in the evaluation. The default |
| Name model | The NER model inside a model pack (GLiNER multi-PII on ONNX Runtime) |
| Checker | An optional local LLM that takes a second look at uncertain model detections and can unmask them. Hybrid with checker is system D in the evaluation |
| Model pack | A folder or archive with `manifest.json`, `model.onnx` and `tokenizer.json`. Installed from a file, checked by SHA-256, separate from the Python package |
| Manifest digest | The SHA-256 of a pack's `manifest.json`. It identifies one exact pack |
| Hold | The decision that a masked text should not be sent until a person has looked. The text is "held" |
| Hold reason | Why a text is held: `uncertain_band`, `leftover_scan`, `hinglish_low_confidence` or `unvalidated_shape_no_cue` |
| Leftover | Something that still looks private in the masked text, named by kind (for example `long_digit_run`) |
| Hold profile | How cautious the leftover scan is: `letters` (default, evaluated) or `chat` |
| Outgoing check | The last look at text about to leave: if the rules still see an ID, the request stops. Three names for one thing: the outgoing check, `guard` in the API, and `egress_blocked` as the error code (`EgressBlocked` in Python) |
| Fail closed | When unsure, stop. A held text is not sent, an unchecked field is refused, a wrong setting stops the start |
| Policy | Your choices on top of detection: types to mask, values to leave visible, values and detectors to add |
| Allow list | Values a policy leaves visible, such as your own support address |
| Event | A record of one step for metrics and audit: kind, request id, counts, reason names, timing. Never text |
| Answering LLM, upstream | The LLM that receives the masked text. You configure it. The component ships none |
| Caller key | A key a client sends to the service as `Authorization: Bearer` |
| Component | This package. It runs inside your pipeline. It is not a firewall and not a hosted service |
| Sealed test split | 392 synthetic letters in wording the rules were not written against, scored once |
| Dev split | 396 synthetic letters used during development. Its results are an upper bound |
