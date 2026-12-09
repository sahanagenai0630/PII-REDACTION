# Quickstart

Five short paths. Each shows the command or code and the output to expect. All values are made up.

The package is not published on a public index. Every install below uses the wheel file you were
given, or the one `uv build` writes to `dist/` in the repository.

## 1. Rules only (no model)

```bash
pip install privacy_gateway-0.1.0-py3-none-any.whl
privacy-gateway redact --rules "PAN ABCPN1234F, email priya.nair@example.com."
```

```text
PAN [PAN_1], email [EMAIL_1].
```

The same in Python. The rules detector finds IDs and contact details. It does not find names and
addresses reliably; use the hybrid detector for those.

<!-- runnable: rules -->
```python
from privacy_gateway import EgressBlocked, Gateway, Held

gw = Gateway("rules")

masked = gw.redact("PAN ABCPN1234F, email priya.nair@example.com, mobile +91 98765 43210.")
print(masked.text)

try:
    gw.guard(masked)  # raises Held or EgressBlocked: do not send then
    print("may be sent")
except (Held, EgressBlocked) as stop:
    print("not sent:", type(stop).__name__)

reply = "We wrote to [EMAIL_1] and will call [PHONE_1]."  # what your LLM answered
print(gw.restore(masked.request_id, reply).text)
gw.forget(masked.request_id)
```

<!-- output -->
```text
PAN [PAN_1], email [EMAIL_1], mobile [PHONE_1].
may be sent
We wrote to priya.nair@example.com and will call +91 98765 43210.
```

A text the gateway is not sure about is held. Here a 16-digit number fails the card checksum and has no
cue word, so a person should decide what it is:

<!-- runnable: rules -->
```python
from privacy_gateway import Gateway, Held

gw = Gateway("rules")
masked = gw.redact("Order 4111 1111 1111 1112 for priya.nair@example.com")
print(masked.text)
print(masked.held, masked.hold_reasons, masked.leftovers)

try:
    gw.guard(masked)
except Held as held:
    print("held:", held.reasons)
```

<!-- output -->
```text
Order 4111 1111 1111 1112 for [EMAIL_1]
True ['unvalidated_shape_no_cue'] ['card_shape_checksum_failed']
held: ['unvalidated_shape_no_cue']
```

What each reason means and what to do: [holds-and-errors.md](holds-and-errors.md).

## 2. Hybrid (rules plus the name model)

Needs the `[ner]` extra and a model pack (about 600 MB, a separate file).

```bash
pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner]"
privacy-gateway pack install gliner-multi-pii-v1-fp16-1.0.0.tar.gz --sha256 <manifest digest>
privacy-gateway doctor
```

`doctor` then reports the pack and `hybrid detector: ready`. Its exit code is 1 when the hybrid
detector cannot load. See [cli.md](cli.md) for the full output and [model-packs.md](model-packs.md)
for the digest.

```python
from privacy_gateway import Gateway

gw = Gateway()  # hybrid. Raises ModelUnavailable when no model pack is found
print(gw.redact("Call Eleanor Whitfield on 07700 900123.").text)
```

```text
Call [NAME_1] on [PHONE_1].
```

The first call loads the model: 13 to 26 seconds on the one machine it was measured on. Pass
`preload=True` to load at start instead. This snippet is not run by the documentation tests, because
it needs the pack.

## 3. The service, with curl

```bash
pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner,server]"
privacy-gateway init --env-file gateway.env      # writes a new caller key and vault key, mode 0600
# edit gateway.env: set PG_UPSTREAM_URL and PG_UPSTREAM_API_KEY, and PG_DETECTOR=rules if you have no pack
privacy-gateway serve --env-file gateway.env --check   # validates the settings and exits
privacy-gateway serve --env-file gateway.env           # listens on 127.0.0.1:8000
```

```bash
curl -s http://127.0.0.1:8000/health
```

```json
{"status":"ok"}
```

```bash
curl -s http://127.0.0.1:8000/v1/redact \
  -H "Authorization: Bearer $PG_KEY" -H "Content-Type: application/json" \
  -d '{"text": "PAN ABCPN1234F, email priya.nair@example.com."}'
```

```json
{"text":"PAN [PAN_1], email [EMAIL_1].","request_id":"56045501-6831-4b9b-bbc3-2c6045a6fd3a","held":false,"hold_reasons":[],"leftovers":[],"lang":"en","spans":[{"start":4,"end":14,"type":"PAN","placeholder":"[PAN_1]","source":"rule"},{"start":22,"end":44,"type":"EMAIL","placeholder":"[EMAIL_1]","source":"rule"}]}
```

The request id differs on every call. `$PG_KEY` is one of the keys in `PG_API_KEYS`.

```bash
curl -s http://127.0.0.1:8000/v1/guard \
  -H "Authorization: Bearer $PG_KEY" -H "Content-Type: application/json" \
  -d '{"text": "PAN ABCPN1234F"}'
```

```json
{"error":{"message":"not sent: an ID is still visible after masking","type":"privacy_gateway_error","code":"egress_blocked","types":["PAN"]}}
```

The chat endpoint masks the request, checks it, forwards it to `PG_UPSTREAM_URL` and restores the
reply. Its response has the upstream's chat-completions shape. All endpoints and errors:
[http-api.md](http-api.md).

The service listens on loopback by default. Before opening it wider, put TLS in front of it or start
it with `--ssl-certfile` and `--ssl-keyfile`.

## 4. The container

No image is published to a registry. Build it from the repository root.

```bash
make component-slim            # the image privacy-gateway-component:slim, 515 MB, no model inside
docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp \
  --memory 3g -p 127.0.0.1:8200:8000 \
  -v "$PWD/models/packs/gliner-multi-pii-v1-fp16:/pack:ro" \
  -e PG_API_KEYS -e PG_UPSTREAM_URL=https://llm.example/v1 privacy-gateway-component:slim
```

`-e PG_API_KEYS` with no value passes the variable from your shell, so the key is not in the command.

```bash
curl -s http://127.0.0.1:8200/health
```

```json
{"status":"ok"}
```

While the model is loading, the port does not answer yet (connection refused): the service loads
the model before it opens the port. Wait for `/health` to answer 200. The full image
(`make component-full PACK=<pack folder>`, 1.65 GB) has the pack inside and needs no mount. Details,
compose and Kubernetes files: [container.md](container.md) and `deploy/component/`.

## 5. Frameworks

Two patterns cover most frameworks. Neither needs an adapter from this package.

**The base-URL swap.** Run the service (path 3 or 4) and point an existing OpenAI-compatible client at
it. Only the base URL and the key change. This sketch uses the `openai` package, which is not
installed with privacy-gateway; it is not run by the documentation tests.

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="<one of PG_API_KEYS>")
answer = client.chat.completions.create(
    model="your-model",
    messages=[{"role": "user", "content": "My PAN is ABCPN1234F. What do I do next?"}],
)
print(answer.choices[0].message.content)  # real values are back in the reply
```

Your LLM receives `My PAN is [PAN_1]. What do I do next?`. A held request comes back as HTTP 422 with
code `held`, which the client raises as an error. `"stream": true` is accepted, but the reply arrives
as one event.

**The callable pattern.** In Python, give `Gateway.chat` any function that takes the message list and
returns the reply text. Wrap your framework's model call in such a function.

<!-- runnable: rules -->
```python
from privacy_gateway import Gateway

gw = Gateway("rules")


def my_llm(messages: list[dict]) -> str:
    # call your SDK or framework here; `messages` holds placeholders only
    return "I will email [EMAIL_1] about [PAN_1]."


reply = gw.chat(
    [
        {"role": "system", "content": "You are a helpful bank assistant."},
        {"role": "user", "content": "My PAN is ABCPN1234F and my email is priya.nair@example.com."},
    ],
    my_llm,
)
print(reply.sent[1]["content"])
print(reply.text)
print(reply.complete)
```

<!-- output -->
```text
My PAN is [PAN_1] and my email is [EMAIL_1].
I will email priya.nair@example.com about ABCPN1234F.
True
```

`chat` raises `Held` or `EgressBlocked` and sends nothing when the conversation may not go out. For
asyncio code use `AsyncGateway`; for streamed replies use `StreamRestorer`; a LangChain wrapper is in
`privacy_gateway.integrations.langchain` (needs `langchain-core`). All three are described in
[python-api.md](python-api.md).

## Next

- Settings: [configuration.md](configuration.md)
- Why something was held or refused: [holds-and-errors.md](holds-and-errors.md)
- What is not detected: [limits.md](limits.md)
