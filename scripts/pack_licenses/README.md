# Licence texts for model packs

`scripts/build_model_pack.py` copies these files into every pack it writes.

| File here | Becomes in the pack | Copied byte for byte from |
|---|---|---|
| `Apache-2.0.txt` | `LICENSE` | `gliner-0.2.30.dist-info/licenses/LICENSE` (gliner 0.2.30 Python distribution) |
| `MIT-Microsoft.txt` | `LICENSE.backbone` | `onnxruntime/LICENSE` (onnxruntime 1.32.0 Python distribution) |
| `NOTICE.template` | `NOTICE` | written for this project; the build script fills in the pack's name, revision and precision |

Do not edit the two licence texts. To replace one, copy the new file over it and update the source
and SHA-256 lines in `NOTICE.template` and the `LICENSE_SHA256` table in `scripts/build_model_pack.py`.

`MIT-Microsoft.txt` is the MIT licence with Microsoft's copyright line, which is what applies to
`microsoft/mdeberta-v3-base`. It was taken from onnxruntime because that file was on the build
machine; it has not been compared with the `LICENSE` file in https://github.com/microsoft/DeBERTa.
