# Open decisions

Decisions the owner of the project still has to make. Each one lists the options, what each option
changes, and a recommendation. Nothing on this page is decided. Until a decision is made, the
documents say "not chosen yet" and the code sets nothing.

## 1. Licence

The package has no licence today. `pyproject.toml` ships only the third-party notices
(`THIRD_PARTY_LICENSES.md`), and the container images carry no licence label. Without a licence nobody
outside the owner may legally use, copy or change the code.

| Option | Effect |
|---|---|
| A. Proprietary, under a commercial agreement | Full control over who uses it and on what terms. Supports paid pilots and subscriptions. Every evaluation needs a signed agreement first. A security reviewer can read the source only under that agreement |
| B. Source-available (for example the Business Source License, or a licence that forbids offering it as a competing service) | Anyone can read the code and test it, which helps a security review. Production use is tied to conditions you set. Not open source: some buyers' policies treat it as proprietary |
| C. Permissive open source (Apache-2.0 or MIT) | The lowest barrier to adoption and review. Matches the model weights (Apache-2.0) and the main dependencies. Anyone may use, change and resell it. Revenue has to come from support, packs, or features outside the package |

Things to check with a lawyer for any option: the model pack is built from `urchade/gliner_multi_pii-v1`
(Apache-2.0) with an mDeBERTa backbone (MIT), and the notices in `THIRD_PARTY_LICENSES.md` must travel
with it; no trademark or patent review has been done.

**Recommendation:** B for the package while the product is pre-1.0 and has no paying user: a reviewer
can read everything, and the owner keeps the commercial decision open. Move to C later if adoption
matters more than control. Do not ship a wheel to anyone outside the owner before a licence file exists.

## 2. Distribution and product name

Two findings from the audit of this repository:

- The name `privacy-gateway` on the public Python package index belongs to an unrelated project. A
  `pip install` of that name from the public index would install someone else's code. The documents
  therefore install only from a wheel file.
- Cloudflare used the product name "Privacy Gateway" earlier, for a service of its own.

No trademark search was done. Whether the name can be used commercially is unknown.

| Option | Effect |
|---|---|
| A. Keep the name, distribute files only | No change to code or documents. The risk of a mistaken public install stays, and so does the possible conflict over the name |
| B. Keep the product name, change the distribution name (for example a vendor prefix) and publish to a private index | Removes the mistaken-install risk. The import name `privacy_gateway` can stay. The name conflict stays |
| C. Rename the product and the package | Removes both risks. Costs a rename of the package, CLI, images, variables' documentation and the portal. Cheapest now, before anyone depends on the name |

**Recommendation:** C, after a trademark search on the new name, and before the first external
delivery. Until then: A, with the warning that is already in `PACKAGE.md`. Whatever is chosen, do not
publish under the current name on the public index.

## 3. Pricing and packaging

No price exists. The component makes no outbound calls of its own, so **usage metering is not
offered**: the owner cannot count requests, and adding a call home would break the product's main
promise.

| Option | Effect |
|---|---|
| A. Annual subscription per deployment (per environment or per business unit), with updates and support | Simple to buy and to audit. No metering needed. Needs a definition of "deployment" in the contract |
| B. Annual subscription by self-declared volume tier | Scales with use. Relies on the customer's own count from the component's events; cannot be verified by the owner |
| C. Free component, paid model packs and support | Fits an open licence. The pack is the part that needs ongoing work (new languages, re-evaluation). Revenue depends on packs staying better than what a customer can build |
| D. Paid pilot, fixed price, then A | Tests willingness to pay before a price list exists. Fits the evaluation kit |

**Recommendation:** D now, leading to A. Keep metering out. If a customer wants volume tiers, use B
with counts from their own event stream.

## 4. Model pack hosting and signing

A pack is about 600 MB and is not in git. Today it exists as a local folder and archive. Packs carry
SHA-256 values for their files but are not signed, so the hashes show a pack is intact, not who made it.

| Option | Effect |
|---|---|
| A. Deliver packs by hand (secure file transfer per customer), publish the manifest digest in the release notes | Works today. Does not scale past a few customers. The digest must travel by a different channel than the archive |
| B. Host packs and `SHA256SUMS` on a release page or object store the owner controls; customers download and carry the file into their network | Repeatable. Still offline at run time. Needs access control if the licence is not open |
| C. As B, plus a signature on `SHA256SUMS` (for example Sigstore or a GPG key published separately) | Proves origin, which a security reviewer will ask for. Needs key management and a documented verification step |
| D. Publish packs on a public model hub | The easiest download. Ties delivery to a third party and to an open licence for the pack |

**Recommendation:** B now, C before the first production customer. The package must keep installing
packs from a file only; no option should add a download at run time.

## 5. Support and security contact

`SECURITY.md` says the private reporting channel has not been published. No support terms exist.

| Option | Effect |
|---|---|
| A. A security mailbox and a named owner, best effort, no response time | The minimum a reviewer expects. Can be done this week |
| B. As A, plus private vulnerability reporting on the source host | A tracked, private channel. Needs the repository settings and someone to watch it |
| C. A support agreement with response times, per customer | Needed for a production deployment at a bank. Needs people and a process |

**Recommendation:** A and B now, and name them in `SECURITY.md`. C is negotiated with the first
production customer. Do not state a response time before someone is assigned to meet it.

## 6. Default hold profile

Two profiles exist. `letters` is the default and the one that was evaluated. `chat` holds fewer short
prompts and was not part of the sealed test run ([../component/chat-profile.md](../component/chat-profile.md)).

| Option | Effect |
|---|---|
| A. Keep `letters` as the default everywhere | The published numbers apply to the default. Short chat prompts are held often, which a first-time user of the chat endpoint meets at once |
| B. `letters` in the library, `chat` in the HTTP service | A better first experience for chat clients. The service default is then a configuration that was not in the sealed test run |
| C. `chat` as the default everywhere | The friendliest for chat. The published results no longer describe the default |

**Recommendation:** A until the `chat` profile has been scored on a held-out set. Keep the pointer to
the `chat` profile in the hold error hint and the troubleshooting page, so the user finds it in one step.

## 7. Portal-only features: port or drop

The demo platform (the solutions portal) has features the package does not. They were not part of the evaluation. Each one
either moves into the component with tests, or stays a demo and is described as such.

| Feature (portal only) | Port to the component | Drop or leave as a demo |
|---|---|---|
| Answer verification (checking the LLM's reply) | A separate concern from masking; would need its own evaluation | **Recommended: leave as a demo** until it has a measured result |
| Secrets scan (API keys, tokens) | Rule-based, fits the rules detector; closes a documented gap | **Recommended: port**, as an opt-in rule set with unit tests |
| Prompt-injection scan | A different product category; no evaluation exists here | **Recommended: drop from product claims**; leave as a demo |
| UK recognisers (National Insurance, NHS number) | Rule-based with checksums; same pattern as India and EU | **Recommended: port**, unit-tested, marked unscored like the United States rules |
| Client terms (per-customer word lists) | Already possible with `Policy` allow and deny lists | **Recommended: document the `Policy` route**, no new code |
| Roles | Belongs to the host application | **Recommended: leave out**; the service has caller keys only |
| Audit log | Events already carry what an audit needs, without values | **Recommended: document an example sink**, do not build a store |
| Review queue | Customers have their own case tools; a queue needs storage, roles and a screen | **Recommended: leave as a demo**; keep `keep_held_map` as the hook |

**Recommendation overall:** port the two rule-based items (secrets, UK), document the two that the API
already covers (client terms, audit), and keep the rest out of the product description.

## 8. Version number of the first release

Two builds carry the version number 0.1.0. The first packaged build is commit `3eea62d` of 7
December 2026, which is pushed. The current tree has the same number in `pyproject.toml` and adds or
changes a great deal (`CHANGELOG.md`, "Unreleased", with a list headed "read before upgrading"). No
release has been tagged from either. `docs/component/versioning.md` tells users to pin the exact
version and read the changelog, which only works when one number means one build.

| Option | Effect |
|---|---|
| A. Release the current tree as 0.1.0 | No file names change. Correct only if no wheel of the first build ever left the owner's hands. The changelog's "Unreleased" section becomes the 0.1.0 entry and the first build is described as a pre-release build |
| B. Release the current tree as 0.2.0 | One number, one build, whatever happened to the first wheel. Costs a rename of the wheel file name wherever it is quoted: `pyproject.toml`, `privacy_gateway/__init__.py`, `README.md`, `PACKAGE.md`, `docs/component/`, `examples/`, `Dockerfile.component` build argument, the portal's Developers and Get pages. `tests/packaging/` checks that the three places in code agree |

**Recommendation:** B if a wheel built from `3eea62d` was given to anyone, or if that cannot be ruled
out. Otherwise A. Decide before the first tag: `.github/workflows/release.yml` refuses a tag that does
not match `pyproject.toml`. Until then the changelog says at the top of "Unreleased" that both builds
print 0.1.0 and how to tell them apart.

## Summary

| Decision | Recommended |
|---|---|
| Licence | Source-available now; no delivery without a licence file |
| Name and distribution | Rename after a trademark search; never publish under the current name on the public index |
| Pricing | A paid pilot, then an annual subscription per deployment; no metering |
| Pack hosting | Owner-controlled hosting with `SHA256SUMS` now; signed before production |
| Security contact | A mailbox and private reporting now; support terms with the first customer |
| Default hold profile | `letters` until `chat` is scored on a held-out set |
| Portal-only features | Port secrets and UK rules; document client terms and audit; leave the rest as a demo |
| Version number of the first release | 0.2.0 if a wheel of the first build was given to anyone; otherwise 0.1.0 |
