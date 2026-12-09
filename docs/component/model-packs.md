# Model packs

The hybrid detector uses a model to find names, addresses and dates of birth. The model is not part
of the Python package. It ships as a **model pack**: a folder, or one archive of that folder, that
you install once per machine or mount into a container.

The rules detector (`Gateway("rules")`, `--rules`) needs no pack. With it, names and addresses are
found only next to a cue phrase such as "Dear" or "Name:", which is not reliable.

## What a pack is

| File | Purpose | Checked against the manifest |
|---|---|---|
| `manifest.json` | Name, version, precision, model settings, and the SHA-256 and size of the two files below. | It is the reference. |
| `model.onnx` | The network, run with ONNX Runtime. | Yes |
| `tokenizer.json` | The tokenizer. | Yes |
| `LICENSE` | Licence of the source model (Apache-2.0). | No |
| `LICENSE.backbone` | Licence of the backbone model (MIT). | No |
| `NOTICE` | What the pack contains and where the licence texts were copied from. | No |

The three licence files are optional for the loader. They are copied on install and included in the
archive when present. They are not listed in the manifest, so adding them to a pack does not change
its manifest digest.

A manifest is read strictly. It must have a name and version made of letters, digits, `.`, `_` and
`-`, a `model` section, and a `files` section that lists exactly `model.onnx` and `tokenizer.json`
with a SHA-256 each. Anything else is refused: no files listed, an extra file, a file name with a
path in it, a wrong size, a wrong hash, or a manifest that is not valid JSON. The refusal is one
`error:` line, and the detector does not start.

One exception: the name and version are required by `pack install`, `pack list`, `pack verify` and
by the archive step, which need them to name the installed folder. A pack folder that you point at
directly with `PG_MODEL_PACK` or `model_pack=` is loaded without them. Every other check above,
including the SHA-256 of both files, applies on that path too.

A pack's id is `<name>-<precision>-<version>`. It is the folder name the pack is installed under.

## The current pack

Read from `models/packs/gliner-multi-pii-v1-fp16` in this repository's working copy (the folder is
not in git).

| | |
|---|---|
| Id | `gliner-multi-pii-v1-fp16-1.0.0` |
| Name, version, precision | `gliner-multi-pii-v1`, `1.0.0`, `fp16` |
| Built on | 2026-12-06 |
| Source model | `urchade/gliner_multi_pii-v1`, revision `1fcf13e85f4eef5394e1fcd406cf2ca9ea82351d`, converted to ONNX |
| Backbone | `microsoft/mdeberta-v3-base` |
| Size | 595,841,085 bytes (596 MB): `model.onnx` 579,489,614 and `tokenizer.json` 16,351,471 |
| Manifest digest (SHA-256 of `manifest.json`) | `686a7bc47f5a696f72eee8d4ed1b87174781f1da5e2adfb2b633c120735ec749` |
| `model.onnx` SHA-256 | `3a4c2341a433212bea14cc8b7efee7be1058a89995082c021b1a00c25b90c1e7` |
| `tokenizer.json` SHA-256 | `17662b53c286b4e0f8cdebf2ed10c6cac7132aa329880890e247e6cedf7c90fc` |
| Archive `gliner-multi-pii-v1-fp16-1.0.0.tar.gz` | 539,911,003 bytes (540 MB), SHA-256 `141e1cfded4aa18183fd24940d660cff1a09b41c97c2d641cf2371f3af163e78` |

`fp16` means the weights are stored as 16-bit floats and widened to 32-bit when the model loads.

The archive was re-created on 7 December 2026 with `LICENSE`, `LICENSE.backbone` and `NOTICE` added.
`model.onnx`, `tokenizer.json` and `manifest.json` are byte for byte the files built on 6 December,
so the manifest digest did not change. The archive's own SHA-256 did change, because the archive now
holds three more files; it is also in `gliner-multi-pii-v1-fp16-1.0.0.tar.gz.sha256` next to the
archive. Installing this archive into an empty pack folder with `--sha256` set to the manifest
digest, followed by `pack verify`, was run on that day and passed.

## Where to get a pack

There is no public download location yet. Where packs are published is a decision for the product
owner and has not been made. Until then a pack is handed over as an archive, or built from source
(see below). The component never downloads a pack itself: `pack install` only reads a folder or
archive that is already on the machine.

## Install

```
privacy-gateway pack install gliner-multi-pii-v1-fp16-1.0.0.tar.gz
privacy-gateway doctor --verify
```

The source may be a folder, a `.tar.gz` or a `.zip`. Running the model afterwards needs the
wheel's `[ner]` extra (`pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner]"`); installing the
pack does not.

What install does:

1. Reads the manifest first and checks its shape.
2. Copies only the six known file names. Paths inside an archive are never used.
3. Copies each file only up to the size the manifest states, and at most 4 GB for the whole pack.
   An archive that unpacks to more is refused part way, so it cannot fill the disk.
4. Checks the SHA-256 of `model.onnx` and `tokenizer.json` in a staging folder.
5. Moves the pack into place and makes it the pack in use (unless `--no-activate`).

If a pack with the same id is already installed, the old folder is moved aside, the new one is moved
in, and only then is the old one deleted. If the install fails, the old pack stays in place.

Packs are kept in the user's data folder:

| System | Folder |
|---|---|
| Linux | `$XDG_DATA_HOME/privacy-gateway/packs` (default `~/.local/share/privacy-gateway/packs`) |
| macOS | `~/Library/Application Support/privacy-gateway/packs` |
| Windows | `%LOCALAPPDATA%\privacy-gateway\packs` |

Installing has been run on Linux only. macOS and Windows are untested.

Settings:

| Variable | Effect |
|---|---|
| `PG_HOME` | Use this folder instead of the user's data folder. `PRIVACY_GATEWAY_HOME` is the older name and is still read. |
| `PG_MODEL_PACK` | Load this pack folder directly, whatever is installed. `PII_MODEL_PACK` is the older name and is still read. Use this in containers: mount the pack and point at it. |
| `PG_MODEL_PACK_SHA256` | Accept only the pack whose manifest digest is this value (see below). |

## Verify

```
privacy-gateway pack verify            # the pack that would load
privacy-gateway pack verify NAME       # one installed pack
privacy-gateway doctor --verify        # the same check inside the full report
```

`verify` reads the whole pack and compares each file with the manifest. It takes a few seconds for
the current pack. The same check runs every time the model is loaded.

## What the hashes prove, and pinning

The SHA-256 values in the manifest prove **integrity**: the files are the ones the manifest was
written for. A truncated download, a damaged disk or a half-copied folder is caught.

They do not prove **origin**. The manifest travels with the files, so someone who can replace the
model can replace the manifest too, and the pack will verify.

To tie a deployment to one exact pack, use the manifest digest. It is the SHA-256 of
`manifest.json`, and because the manifest holds the hash of both files, it identifies the whole
pack. It only proves origin if you obtain it separately from the pack, from a source you trust, for
example from the person who built the pack or from this page in a checkout you trust.

Two ways to use it:

```
# at install time: refuse any other pack
privacy-gateway pack install pack.tar.gz --sha256 686a7bc47f5a696f72eee8d4ed1b87174781f1da5e2adfb2b633c120735ec749

# at run time: every load checks it
export PG_MODEL_PACK_SHA256=686a7bc47f5a696f72eee8d4ed1b87174781f1da5e2adfb2b633c120735ec749
```

With `PG_MODEL_PACK_SHA256` set, a pack with another manifest is refused when the detector starts
and when a pack is installed. A value that is not 64 hex characters refuses every pack. `pack list`
still lists all installed packs.

`pack install`, `pack verify`, `pack list --json` and `doctor` print the manifest digest of the pack
they handled.

Packs are not signed. There is no signature check in this version.

## Upgrade and roll back

Several packs can be installed side by side. One is in use.

```
privacy-gateway pack install new-pack.tar.gz     # installs and switches to it
privacy-gateway pack list                        # * marks the pack in use
privacy-gateway pack use OLD-NAME                # roll back
privacy-gateway pack remove OLD-NAME             # when it is no longer needed
```

- A running process keeps the model it loaded. Restart it after `install` or `use`.
- If `PG_MODEL_PACK_SHA256` is set, change it together with the pack.
- `--no-activate` installs a pack without switching to it, so the switch can be a separate step.
- `remove` refuses the pack in use. `--force` removes it anyway; the hybrid detector then refuses to
  start until another pack is installed or chosen.
- A different pack can change what the detector finds. Run your own acceptance texts after an
  upgrade. The repository's release check is `scripts/compare_model_packs.py`.

## Build a pack from source

Building needs the development environment of this repository (PyTorch, gliner, onnx,
onnxruntime). Running a pack needs only numpy, onnxruntime and tokenizers.

```
uv run python scripts/build_model_pack.py --precision fp16 --archive
```

This exports the source model to ONNX, writes `models/packs/gliner-multi-pii-v1-fp16/` with the
manifest and the licence files, and with `--archive` also writes
`models/packs/gliner-multi-pii-v1-fp16-1.0.0.tar.gz` and a `.tar.gz.sha256` file next to it.
Other precisions are `fp32` (the exported network unchanged, about 1.2 GB) and `compact` (smallest;
scores move slightly). The script's own help text explains them.

The archive is reproducible from a pack folder: the same folder always gives the same bytes (fixed
file order, no owner, group or time). The `.sha256` file holds the archive's SHA-256 in the format
`sha256sum -c` reads. That is the archive's hash, which is a different value from the manifest
digest.

Before handing out a new pack, compare it with the PyTorch model on the dev split:

```
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 uv run python scripts/compare_model_packs.py --packs fp16
```

To add the licence files to a pack that was built before they existed, without touching
`model.onnx`, `tokenizer.json` or the manifest:

```
python scripts/build_model_pack.py --add-licenses models/packs/gliner-multi-pii-v1-fp16
```

## Licences of the weights

| What | Licence | In the pack as |
|---|---|---|
| Source model `urchade/gliner_multi_pii-v1` | Apache-2.0 (declared on its model card) | `LICENSE` |
| Backbone `microsoft/mdeberta-v3-base` | MIT | `LICENSE.backbone` |

The weights in a pack are the source model's weights in another file format. They were not trained
or fine-tuned again. `NOTICE` in the pack records the source model, its revision, the conversion to
ONNX and the precision, and where each licence text was copied from.

The licence texts are kept in `scripts/pack_licenses/` and are copied byte for byte from upstream
files: the Apache-2.0 text from the gliner 0.2.30 Python distribution, and the MIT text with
Microsoft's copyright line from the onnxruntime 1.32.0 Python distribution. The MIT text was not
taken from the backbone's own repository; `NOTICE` says so.

The licence of Privacy Gateway itself is separate from the licences of the weights.
