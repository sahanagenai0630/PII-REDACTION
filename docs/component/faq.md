# Questions and answers

**Is this a separate appliance or a hosted product?**
No. It is a component, not a firewall: a Python package you call inside your own pipeline. The HTTP
service is the same component behind an OpenAI-compatible endpoint, for systems not written in Python.
You run it; nothing is hosted for you.

**Does it include an LLM?**
No. You configure the answering LLM. The optional checker is also your own local LLM.

**Does it call home?**
No. It makes no network call of its own: no update check, no usage reporting, no model download. ONNX
Runtime telemetry is switched off by the package. `scripts/check_no_egress.sh` checks this with
`strace`. See [security.md](security.md).

**Can I install it with pip from the public index?**
No. The package is not published there, and the name on the public index belongs to an unrelated
project. Install from the wheel file. See [../product/open_decisions.md](../product/open_decisions.md).

**What is the difference between rules and hybrid?**
`Gateway("rules")` uses patterns and checksums. It finds IDs and contact details and needs no model.
`Gateway()` (hybrid) adds a name model for names, addresses and dates of birth. It needs the `[ner]`
extra and a model pack of about 600 MB. In the evaluation, rules are system A and hybrid is system C.

**Why is the model not in the package?**
It is about 600 MB and is replaced on its own schedule. A model pack is installed from a file and
checked against SHA-256 values, so nothing is downloaded at run time.

**Does it need a GPU or PyTorch?**
No. The pack runs on ONNX Runtime, on CPU.

**How good is it?**
On the sealed test split of synthetic letters, the hybrid detector fully masked 93.1% of labelled
details, and 90.7% of the characters of names against a 92% target, which it missed. 45% of letters
were held for a person. Among the letters sent, 51 personal values would have reached the LLM. These
are results on synthetic data; they are not evidence about real traffic. See
[../results/test_results.md](../results/test_results.md) and [limits.md](limits.md).

**Does it guarantee that no personal data reaches the LLM?**
No. No guarantee is given. It reduces what is sent, holds what it is unsure about and blocks visible
IDs. Names and addresses can be missed.

**Does using it make my system compliant with GDPR, the DPDP Act or PCI DSS?**
No. The component has no certification and makes no compliance statement. Reversible placeholders are
still personal data, and a vault that holds card numbers stays in PCI DSS scope.

**What is a held text?**
A text that was masked, but where the gateway is not sure everything private is hidden. It is not sent
unless a person or your own rule decides. See [holds-and-errors.md](holds-and-errors.md).

**So many of my chat prompts are held. Why?**
The default profile was built for letters and holds any run of eight or more digits. Try
`hold_profile="chat"` and read [chat-profile.md](chat-profile.md), which states what was measured.

**What does the LLM see?**
The masked text with placeholders such as `[NAME_1]`. `ChatReply.sent` holds exactly what was sent.

**What if the LLM changes or invents a placeholder?**
Common variants (`NAME_1`, `[name 1]`) are restored. An invented placeholder or one without a number
is left as written and listed in `invented` or `ambiguous`. Nothing is guessed.

**How long are the real values kept?**
`chat` deletes the placeholder map as soon as the reply is restored. On the manual path the map stays
until you call `forget` or it expires, 24 hours by default.

**Where are the real values kept?**
In the vault, encrypted with AES-256-GCM: in memory by default, or in an SQLite file when you set a
path and a key.

**Does it work with LangChain, LlamaIndex or agent frameworks?**
Through two patterns: point the framework's OpenAI-compatible client at the service, or wrap the
framework's model call in a function and give it to `Gateway.chat`. A LangChain wrapper is included
and has unit tests. Other frameworks are untested.

**Does it mask tool calls?**
Yes. Tool-call arguments and tool results are masked and restored in `chat` and in the service. The
LangChain wrapper refuses tool messages.

**Does it handle images, audio or files?**
No. They are refused, because they cannot be checked.

**Does the service stream?**
It accepts `"stream": true` and returns the reply as one event. In the library, `StreamRestorer`
restores a stream you read yourself.

**Which languages?**
Evaluated: English, Hindi, Hinglish, German, French and Spanish. Hindi in Devanagari is the weakest.
Other languages are untested.

**Which operating systems?**
Tested on Linux x86-64. macOS and Windows are untested. The container was built and run on linux/amd64
only.

**Can I add my own identifiers?**
Yes, with a `Policy`: a deny pattern with a type, or an extra detector. See
[python-api.md](python-api.md#policy).

**Can I stop it masking my own company name or support address?**
Yes: the `Policy` allow list, or `PG_ALLOW_VALUES` for the service.

**How do I test it on my own data?**
[../product/evaluation_kit.md](../product/evaluation_kit.md) describes how to score it on a labelled
sample inside your network.

**What licence is it under?**
Not chosen yet. See [../product/open_decisions.md](../product/open_decisions.md). The licences of the
dependencies and the model are in `THIRD_PARTY_LICENSES.md`.
