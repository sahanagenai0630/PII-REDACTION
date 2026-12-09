# Evaluation kit: score the component on your own sample

The published results are on synthetic letters. They say nothing certain about your text. This page
describes how a prospect scores the component on their own labelled sample, inside their own network,
with the scoring code that produced the published results.

Your text never leaves your network, and neither do the predictions. **Only counts and rates are
reported back**, and only if you choose to share them.

Status of this procedure: the scoring code is the one in this repository and was run on the synthetic
splits. The procedure below has not yet been carried out with a prospect, and the scorer has never
been run on real data. Treat the first run as a pilot of the kit as well as of the component.

## What you need

| Item | Detail |
|---|---|
| A machine inside your network | Linux x86-64, 8 cores and 8 GB of memory are enough. No internet access is needed after the files are copied in |
| The repository (source archive) | The scorer is in `evaluation/` and `eval/`. It is not in the wheel |
| The Python environment | `uv sync --locked` on a machine with access to a package mirror, or a copy of a prepared environment |
| The model pack | The same archive a deployment would use, with its manifest digest |
| A labelled sample | 200 to 500 texts of the kind you would send to an LLM, with every private detail marked. See below |
| A person who may see the sample | The labelling and the run happen under your own data rules |

## The sample format

One JSON object per line, in the format the scorer reads (`privacy_gateway/contracts/dataset.py`).
The scorer checks that every offset points at its value and refuses a record where it does not.

```json
{"doc_id": "d000001", "template_id": "own:en:complaint", "split": "dev", "lang": "en",
 "doc_type": "complaint", "group_id": null, "hard_case_tags": [],
 "text": "I am Priya Nair, PAN ABCPN1234F.",
 "entities": [
   {"start": 5, "end": 15, "type": "NAME", "value": "Priya Nair", "canonical": "Priya Nair"},
   {"start": 21, "end": 31, "type": "PAN", "value": "ABCPN1234F", "canonical": "ABCPN1234F"}
 ],
 "meta": {"seed": 0, "generator_version": "own-sample-1"}}
```

(The example is made up and is shown on several lines for reading; the file has one object per line.)

- `doc_id` is `d` and six digits. `split` must be `dev`. The scorer refuses anything marked `test`.
- `lang` is one of `en`, `hi`, `hi-Latn`, `de`, `fr`, `es`. Other languages are untested.
- `doc_type` is one of `complaint`, `claim_email`, `detail_update`, `charge_dispute`, `mail_thread`,
  `chat_message`, `forwarded_signature`. Pick the closest.
- `type` is an entity type from [../component/entities.md](../component/entities.md). `start` and
  `end` are character offsets into `text`.
- Label every private detail, including the ones you expect the component to miss. A detail that is
  not labelled counts against precision when it is masked.

## Labelling advice

- Two people label the same 50 texts first and compare. Disagreement on what counts as a name or an
  address is the largest source of noise.
- Decide before labelling whether organisation names and bare city names count. The component leaves
  them visible on purpose.
- Keep the sample representative: the real mix of languages, lengths and channels, not the tidy cases.
- Rows with fewer than 50 examples of a type are marked low confidence in the report. Plan the sample
  size around the types you care about.

## The run

Work in a private copy of the repository. The scorer reads its input from `data/splits/dev.jsonl`,
so your sample takes the place of the synthetic dev split in that copy. A separate input option does
not exist yet; it is planned.

```bash
# in a private copy of the repository, inside your network
cp /secure/path/own_sample.jsonl data/splits/dev.jsonl

export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export PII_MODEL_PACK=/path/to/gliner-multi-pii-v1-fp16     # the model pack to score

.venv/bin/python -m evaluation.run --split dev --systems AC   # rules (A) and hybrid (C)
.venv/bin/python -m eval.report --split dev --out /secure/path/report
.venv/bin/python -m eval.privacy_run --split dev --systems A,C --out /secure/path/report
```

- System A is the rules detector, C is the hybrid. Leave out D unless you run a local checker LLM.
- `evaluation.run` writes one prediction file per system to `runs/dev/`. These files contain the
  detected values. They stay inside your network and are deleted after the run.
- `eval.report` writes recall (strict, lenient, by character), precision and 95% intervals by entity
  type and by language.
- `eval.privacy_run` applies the hold logic and the outgoing check and counts the labelled values
  that would have left in the texts that were sent.

On the synthetic dev split (396 letters) the hybrid took about 2.4 seconds per letter on an 8-thread
laptop CPU, so about a quarter of an hour for the run. The time grows with the length of your texts.
`evaluation.run` also rewrites `docs/results/dev_results.*` in the private copy.

## What to read in the report

| Question | Where |
|---|---|
| How much was masked, per type and language? | The recall tables, "details masked" and character recall |
| What was masked by mistake? | Precision and false masking |
| How much would a person have to review? | The share of texts held, in the privacy run |
| What would have reached the LLM? | "Personal values observed outbound" in the privacy run, and the careful count by type |
| Is a difference real? | The 95% intervals. A row with fewer than 50 examples is marked |

Compare with the published sealed-test results in [../results/test_results.md](../results/test_results.md)
only loosely: the data differ.

## What is reported back

If you choose to share results with the owner of the component, share:

- the report tables: counts, rates and intervals by entity type and language;
- the share of texts held;
- the count of values that would have been sent, by entity type;
- the package version, the pack name and its manifest digest, and the number of texts.

Do not share: the sample, the prediction files in `runs/`, any text, any value, or a screenshot of
either. The report files written by `eval.report` and `eval.privacy_run` for the synthetic splits
contain no letter text and no values; read your own report before it leaves, because that property
has only been checked on synthetic data.

## Afterwards

```bash
rm -rf runs/dev data/splits/dev.jsonl
```

Delete the private copy when the pilot ends. If the component is also being trialled as a service,
its vault holds real values for as long as the maps live: see
[../component/security.md](../component/security.md).

## What this kit does not do

- It does not label your data.
- It does not score answer quality after masking. A round-trip study exists in `eval/roundtrip.py`
  and was run once on 40 synthetic letters, without human scoring.
- It does not test the HTTP service, throughput or failure handling.
- It does not produce a certificate or a pass mark. The pass marks in the repository were set for the
  synthetic evaluation and are not changed for a pilot.
