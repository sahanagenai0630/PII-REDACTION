# Privacy Gateway component: documentation

Privacy Gateway hides private details in text before the text reaches an LLM, and puts them back in the
answer. It is a component inside your own pipeline, not a firewall and not a hosted service. It ships
no LLM.

Version 0.1.0, pre-1.0. Tested on Linux x86-64; macOS and Windows are untested. Evaluated on synthetic
data only.

## Start here

| Document | What it covers |
|---|---|
| [quickstart.md](quickstart.md) | Five short paths with expected output: rules only, hybrid, service with curl, container, frameworks |
| [../../PACKAGE.md](../../PACKAGE.md) | The readme that ships in the wheel: install, examples, requirements, results, limits |
| [../../examples/README.md](../../examples/README.md) | Runnable examples: rules, hybrid, chat, conversation, holds, vault, policy, streaming, async, the service |

## Reference

| Document | What it covers |
|---|---|
| [python-api.md](python-api.md) | `Gateway` and every argument, `Conversation`, `Policy`, `Event`, `VaultStore`, `StreamRestorer`, `AsyncGateway`, the LLM clients, every exception |
| [http-api.md](http-api.md) | The HTTP service: endpoints, authentication, errors, limits |
| [openapi.yaml](openapi.yaml) | Machine-readable description of the HTTP service |
| [cli.md](cli.md) | The `privacy-gateway` command: demo, redact, guard, restore, pack, doctor, init, serve |
| [configuration.md](configuration.md) | Every environment variable, its default and its effect |
| [entities.md](entities.md) | Every entity type: region, placeholder label, how it is found, checksum, whether it was scored |
| [holds-and-errors.md](holds-and-errors.md) | Why a text is held, what a reviewer should do, the hold profiles, the Python exceptions |
| [chat-profile.md](chat-profile.md) | The opt-in `chat` hold profile for short prompts, with its measurements |
| [glossary.md](glossary.md) | The words used in these documents |

## Running it

| Document | What it covers |
|---|---|
| [model-packs.md](model-packs.md) | What a model pack is, how to install, verify, pin and replace one |
| [container.md](container.md) | The slim and full images, how to run them, what was measured |
| [../../deploy/component/README.md](../../deploy/component/README.md) | Docker compose, Kubernetes (untested) and systemd files |
| [security.md](security.md) | Threat model for the library, the service and the packs; what is not provided |
| [troubleshooting.md](troubleshooting.md) | Symptoms, causes and fixes |

## Knowing the edges

| Document | What it covers |
|---|---|
| [limits.md](limits.md) | What is not detected, what was not measured, size and speed limits |
| [faq.md](faq.md) | Short answers to common questions |
| [versioning.md](versioning.md) | Version rules, what counts as public API, pack compatibility, deprecation |
| [../../CHANGELOG.md](../../CHANGELOG.md) | What changed |
| [../../SECURITY.md](../../SECURITY.md) | How to report a problem, what is in scope |

## Product documents

| Document | What it covers |
|---|---|
| [../product/one_pager.md](../product/one_pager.md) | Who it is for, the use case, verified differentiators, measured limits |
| [../product/delivery.md](../product/delivery.md) | Delivery methods, trade-offs and the release checklist |
| [../product/comparison.md](../product/comparison.md) | A sourced comparison with other tools |
| [../product/security_review_answers.md](../product/security_review_answers.md) | Answers to a security questionnaire, each citing a file or test |
| [../product/evaluation_kit.md](../product/evaluation_kit.md) | How to score the component on your own labelled sample |
| [../product/open_decisions.md](../product/open_decisions.md) | Decisions the owner still has to make |

## The evaluation

The measured results and the proof of concept the component came from are described in
[../poc/README.md](../poc/README.md), [../findings.md](../findings.md) and [../results/](../results/).
These three are in the source repository. The source archive that is delivered with the wheel
carries the test results the component documents quote
([../results/test_results.md](../results/test_results.md)), not the proof of concept.
In those documents the detectors have letters: rules = system A, hybrid = system C, hybrid with
checker = system D.
