# Command line

`privacy-gateway` is installed with the Python package. It is for a first look, for operating model
packs and for starting the HTTP service. Inside your own code, use the Python API instead.

```
privacy-gateway demo                                   built-in made-up samples: mask, reply, restore
privacy-gateway redact "text" | --file PATH | < file   masked text on standard output
privacy-gateway guard "text"                           exit 4 if an ID is still visible
privacy-gateway restore --request-id ID "text"         real values back (needs a file vault)
privacy-gateway pack install|list|use|verify|remove    model packs
privacy-gateway doctor [--verify] [--self-test]        what is installed and what would load
privacy-gateway init --env-file PATH                   new gateway key and vault key in a private file
privacy-gateway serve [--env-file PATH] [--check]      the HTTP service
privacy-gateway --version                              privacy-gateway 0.1.0
```

Every value in the examples below is made up.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Ok. |
| 1 | Not ready. `doctor` only: the hybrid detector cannot load, or the self-test failed. |
| 2 | Usage or configuration error. One line starting `error:` is written to standard error. |
| 3 | Held. `redact` masked the text, but a person should look before it is sent. |
| 4 | Blocked. `guard` still sees an ID in the text. |

Expected failures never print a traceback. Error lines name a setting, a file or a pack. They do not
contain keys, the value of an environment variable or text from the input.

## What is printed and what is not

- `redact` writes the masked text to standard output and every notice to standard error, so
  `privacy-gateway redact < in.txt > out.txt` gives a clean file.
- `redact --json` and `redact --show-spans` give the type, the placeholder and the position of each
  masked detail. They never give the value.
- `guard` names the ID types it still sees, never the IDs.
- `doctor` lists the names of the settings that are set, never their values.
- `init` writes keys to a file and never shows them.
- `restore` prints the real values. That is its purpose. `demo` prints its own made-up values.

## demo

Runs three built-in samples (India, EU, US) through masking, a stand-in reply and restoring. No LLM
is called and nothing is stored. Without a model pack, or with `--rules`, it uses the rules only.

```
$ privacy-gateway demo --rules
Privacy Gateway 0.1.0 demo. Every value below is made up.
Detector: rules only (asked for with --rules).
The rules find IDs, phone numbers and emails. Names and addresses need a model pack,
so these samples carry none.

--- India
original   Please update my KYC. My PAN is ABCPN1234F and my mobile is +91 98765 43210. Write to priya.nair@example.com.
masked     Please update my KYC. My PAN is [PAN_1] and my mobile is [PHONE_1]. Write to [EMAIL_1].
LLM reply  Noted. On file: [PAN_1], [PHONE_1], [EMAIL_1].   (a stand-in: this demo calls no LLM)
restored   Noted. On file: ABCPN1234F, +91 98765 43210, priya.nair@example.com.

--- EU
original   Bitte die Lastschrift ändern. IBAN DE89 3704 0044 0532 0130 00, E-Mail anna.schmidt@example.de, Telefon +49 30 901820.
masked     Bitte die Lastschrift ändern. IBAN [IBAN_1], E-Mail [EMAIL_1], Telefon [PHONE_1].
LLM reply  Noted. On file: [IBAN_1], [EMAIL_1], [PHONE_1].   (a stand-in: this demo calls no LLM)
restored   Noted. On file: DE89 3704 0044 0532 0130 00, anna.schmidt@example.de, +49 30 901820.

--- US
original   Please reissue my card. SSN 536-90-4399, phone (415) 555-0132, email sam.carter@example.com.
masked     Please reissue my card. SSN [SSN_1], phone [PHONE_1], email [EMAIL_1].
LLM reply  Noted. On file: [SSN_1], [PHONE_1], [EMAIL_1].   (a stand-in: this demo calls no LLM)
restored   Noted. On file: 536-90-4399, (415) 555-0132, sam.carter@example.com.

Next: privacy-gateway redact --rules "your text"   or   privacy-gateway doctor
```

With a model pack installed, `privacy-gateway demo` uses the hybrid detector and the samples also
carry a name, which is masked as `[NAME_1]`.

## redact

```
privacy-gateway redact [TEXT] [--file PATH] [--rules] [--lang {en,hi,hi-Latn,de,fr,es}] [--json] [--show-spans]
```

The text comes from the argument, from `--file`, or from standard input when neither is given.
Input must be UTF-8. The masked text is written exactly, with no line break added.

| Option | Effect |
|---|---|
| `--rules` | Rules only: no model is needed. Names and addresses are found only next to a cue phrase such as "Dear" or "Name:", which is not reliable. |
| `--lang` | Language of the text. Guessed when left out. |
| `--json` | One JSON object instead of the text (see below). |
| `--show-spans` | Also list type, placeholder and position on standard error. |

Without `--rules` the hybrid detector is used. It needs a model pack and stops with an `error:` line
when none is installed. It never drops to the rules on its own.

```
$ privacy-gateway redact --rules "PAN ABCPN1234F"
PAN [PAN_1]
$ echo "Call Eleanor Whitfield on 07700 900123." | privacy-gateway redact
Call [NAME_1] on [PHONE_1].
```

```
$ privacy-gateway redact --rules --json "PAN ABCPN1234F"
{
  "text": "PAN [PAN_1]",
  "request_id": "b1b3ab34-44d7-446b-9ebe-97574ea6ae8e",
  "held": false,
  "hold_reasons": [],
  "leftovers": [],
  "lang": "en",
  "counts": {
    "PAN": 1
  },
  "spans": [
    {
      "type": "PAN",
      "placeholder": "[PAN_1]",
      "start": 4,
      "end": 14
    }
  ]
}
```

`start` and `end` are positions in the original text, counted in characters, end not included.

```
$ privacy-gateway redact --rules --show-spans "PAN ABCPN1234F"
PAN [PAN_1]
PAN              [PAN_1]                 4-14
```

### A held text (exit 3)

The text is still masked and printed. The notice on standard error says why a person should look.
The reasons are explained in [holds-and-errors.md](holds-and-errors.md).

```
$ privacy-gateway redact --rules "Order 12345678 is late."
Order 12345678 is late.
held for review: leftover_scan: something that still looks private is visible after masking (still visible: long_digit_run). A person should look before this text is sent. See docs/component/holds-and-errors.md
$ echo $?
3
```

### Errors (exit 2)

```
$ privacy-gateway redact --lang xx "hello"
error: argument --lang: invalid choice: 'xx' (choose from 'en', 'hi', 'hi-Latn', 'de', 'fr', 'es') (try `privacy-gateway redact --help`)
$ privacy-gateway redact --rules < photo.jpg
error: the input is not UTF-8 text
```

## guard

```
privacy-gateway guard [TEXT] [--file PATH]
```

The last check before text leaves. It uses the rules only and looks for IDs. It does not look for
names.

```
$ privacy-gateway guard "my PAN is ABCPN1234F"
blocked: an ID is still visible (PAN). Mask the text with `redact` first.
$ echo $?
4
$ privacy-gateway guard "my PAN is [PAN_1]"
ok: the rules see no ID in this text
```

## restore

```
privacy-gateway restore --request-id ID [TEXT] [--file PATH]
```

Puts the real values back into a text that carries placeholders. The placeholder map must still
exist, so this needs a file vault: `PG_VAULT_PATH` and `PG_VAULT_KEY` set to the same values as when the
text was masked. With the default in-memory vault the map ends with the `redact` process.

When a file vault is set, `redact` reports the request id on standard error (and in `--json`).

```
$ export PG_VAULT_PATH=./vault.db PG_VAULT_KEY=<64 hex characters>
$ privacy-gateway redact --rules "PAN ABCPN1234F"
PAN [PAN_1]
request id: 3d024c18-9fe4-4b6c-a823-4d870a34cf9f
$ privacy-gateway restore --request-id 3d024c18-9fe4-4b6c-a823-4d870a34cf9f "We hold [PAN_1] and [PAN_9]."
We hold ABCPN1234F and [PAN_9].
left unchanged (not in this request's map, left as written): [PAN_9]
```

A placeholder that is not in the request's map is left as written. It is never guessed.

```
$ privacy-gateway restore --request-id nope "x"
error: no placeholder map for this request id: never stored here, forgotten or expired
```

## pack

Model packs are described in [model-packs.md](model-packs.md).

```
privacy-gateway pack install SOURCE [--sha256 HEX] [--no-activate]
privacy-gateway pack list [--json]
privacy-gateway pack use NAME
privacy-gateway pack verify [NAME]
privacy-gateway pack remove NAME [--force]
```

`install` takes a folder, a `.tar.gz` or a `.zip` that is already on this machine. Nothing is
downloaded. Every file is checked against the manifest before the pack is put in place.
`--sha256` is the manifest digest you were given for the pack; a pack with any other manifest is
refused.

```
$ privacy-gateway pack install gliner-multi-pii-v1-fp16-1.0.0.tar.gz --sha256 686a7bc47f5a696f72eee8d4ed1b87174781f1da5e2adfb2b633c120735ec749
installed and in use: gliner-multi-pii-v1-fp16-1.0.0
/home/you/.local/share/privacy-gateway/packs/gliner-multi-pii-v1-fp16-1.0.0
manifest sha256: 686a7bc47f5a696f72eee8d4ed1b87174781f1da5e2adfb2b633c120735ec749
$ privacy-gateway pack list
* gliner-multi-pii-v1-fp16-1.0.0  596 MB  from urchade/gliner_multi_pii-v1
$ privacy-gateway pack verify
ok: gliner-multi-pii-v1-fp16-1.0.0 (every file matches its manifest)
manifest sha256: 686a7bc47f5a696f72eee8d4ed1b87174781f1da5e2adfb2b633c120735ec749
$ privacy-gateway pack use gliner-multi-pii-v1-fp16-1.0.0
in use: gliner-multi-pii-v1-fp16-1.0.0
```

`pack list --json` gives name, active, version, precision, bytes, source and manifest_sha256 for
each installed pack.

`verify` reads the whole pack again and compares each file with the manifest. Without a name it
checks the pack that would load.

`remove` deletes an installed pack. The pack in use is refused unless `--force` is given.

```
$ privacy-gateway pack remove gliner-multi-pii-v1-fp16-1.0.0
error: gliner-multi-pii-v1-fp16-1.0.0 is the model pack in use: switch with `privacy-gateway pack use <name>` first, or remove it anyway with --force
$ privacy-gateway pack remove gliner-multi-pii-v1-fp16-1.0.0 --force
removed: gliner-multi-pii-v1-fp16-1.0.0
```

## doctor

```
privacy-gateway doctor [--json] [--verify] [--self-test]
```

Shows the version, the Python version and platform, which optional libraries are installed, the
model pack that would load, the vault mode, the checker status, and which settings are set. It
exits 1 when the hybrid detector is not ready, so it can be used as a start-up check.

| Option | Effect |
|---|---|
| `--json` | The same report as one JSON object. |
| `--verify` | Also re-hash the model pack. Reads the whole pack (a few seconds). |
| `--self-test` | Mask one made-up sentence with the rules, and with the hybrid detector when it is ready. This loads the model. |

The shape of the pack (manifest fields, both files present, stated sizes) is always checked.

```
$ privacy-gateway doctor
privacy-gateway 0.1.0
python 3.11.15 on Linux x86_64
libraries:
  onnxruntime  installed
  tokenizers   installed
  numpy        installed
  gliner       not installed
  torch        not installed
  [server]     installed
pack folder: /home/you/.local/share/privacy-gateway/packs
model pack: gliner-multi-pii-v1-fp16-1.0.0  (installed, in use)
  path        /home/you/.local/share/privacy-gateway/packs/gliner-multi-pii-v1-fp16-1.0.0
  version     1.0.0   precision fp16
  manifest    sha256 686a7bc47f5a696f72eee8d4ed1b87174781f1da5e2adfb2b633c120735ec749
  structure   ok
  hashes      not checked (run doctor --verify)
rules detector: ready
hybrid detector: ready (model pack gliner-multi-pii-v1-fp16-1.0.0)
vault: memory, key not set
checker: not asked (PG_CHECKER is not set)
variables set: none
next: privacy-gateway demo   then, for the service: privacy-gateway init --env-file gateway.env
```

The checker status is asked only when `PG_CHECKER` is on. `variables set` lists every `PG_` variable
that is set, and the older names the component still reads (`VAULT_PATH`, `VAULT_KEY`,
`PII_MODEL_PACK` and similar).

## init

```
privacy-gateway init --env-file PATH
```

Writes a new caller key (`PG_API_KEYS`) and a new vault key (`PG_VAULT_KEY`) to a new file that only
you can read (mode 0600 on Linux and macOS). It refuses to overwrite a file, because that file may
hold the only copy of a vault key. The keys are not shown on screen.

```
$ privacy-gateway init --env-file gateway.env
wrote gateway.env (readable by you only) with new values for: PG_API_KEYS, PG_VAULT_KEY
The values are not shown here. Open the file to copy the key your callers need.
Next: privacy-gateway serve --env-file gateway.env --check
$ privacy-gateway init --env-file gateway.env
error: gateway.env already exists: not overwritten (it may hold the only copy of a vault key)
```

The file also holds commented lines for `PG_VAULT_PATH` and the upstream LLM. Edit them before you
start the service.

## serve

```
privacy-gateway serve [--host HOST] [--port PORT] [--ssl-certfile PATH --ssl-keyfile PATH] [--env-file PATH] [--check]
```

Runs the HTTP service. It needs the wheel's `[server]` extra
(`pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner,server]"`). The defaults are host
127.0.0.1 and port 8000. The HTTP API is described in [http-api.md](http-api.md) and the settings in
[configuration.md](configuration.md). `privacy-gateway serve --help` lists the names of the settings.

| Option | Effect |
|---|---|
| `--env-file PATH` | Read `KEY=VALUE` lines into the environment before the service starts. |
| `--check` | Validate the settings and build the gateway, then exit 0 or 2. The model is not loaded and no port is opened. |
| `--ssl-certfile`, `--ssl-keyfile` | Serve HTTPS with this certificate and key. Both or neither. |

```
$ privacy-gateway serve --env-file gateway.env --check
ok: the settings are valid (detector: hybrid). Nothing was started.
$ PG_DETECTOR=magic privacy-gateway serve --env-file gateway.env --check
error: PG_DETECTOR must be one of: hybrid, rules
$ privacy-gateway serve --check
error: set PG_API_KEYS (keys callers must send), or PG_NO_AUTH=true to run without them on purpose
```

The exact wording of a settings error comes from the service.

### The env file

- One `KEY=VALUE` per line. Blank lines and lines starting with `#` are skipped.
- A leading `export ` is allowed. One pair of matching quotes around the value is removed.
- Nothing is expanded: `$HOME` stays `$HOME`.
- A variable that is already set in the environment keeps its value. The file does not override it.
- A bad line is reported by its line number only, because the line may hold a key.
- A few settings are read when the program starts, which is before the file is read:
  `PG_MODEL_BACKEND`, `PII_MODEL_BACKEND`, `PII_MODEL_ID`, `PII_MODEL_THRESHOLD`, `HOLD_LOW`,
  `HOLD_HIGH`, `HINGLISH_NAME_MIN`, `ESCALATE_LOW`, `ESCALATE_HIGH` and `ESCALATE_TIMEOUT`. An env
  file that sets one of them is refused with an `error:` line. Set those in the real environment.

`--check` does not load the model, so it does not prove the model file is intact. Run
`privacy-gateway doctor --verify` for that. If the settings name a vault file, `--check` opens it,
which creates the file when it does not exist.
