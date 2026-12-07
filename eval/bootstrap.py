"""Letter-level bootstrap for scorer v2 (docs/project_brief.md section 9, "Uncertainty").

How it works
------------
1. Every letter is scored on its own with the v1 scorer (`eval.score._score_doc`), for every
   system, giving per-letter counts (gold spans, hits, characters, leaks...).
2. Counts are rolled up per letter into every reporting cell: (type, lang), (type, all),
   (group, lang), (group, all), (all, lang), (all, all). Groups are the pass-mark groups.
   Only MUST types go into groups and "all"; NICE types get their own (type, ...) cells.
3. A resample draws as many letters as there are, with replacement (multinomial weights over
   letters, fixed seed). Summing the per-letter counts with those weights gives the resample's
   counts, and every metric is a ratio of two counts. 1,000 resamples; the 95% interval is the
   2.5th and 97.5th percentile of the resampled ratios (resamples where the denominator is 0
   are left out).
4. All systems are resampled with the SAME weights, so a difference between two systems
   (C - A, D - A) is a paired bootstrap: the interval on the difference comes from the
   per-resample differences.

The point estimate is the ratio on the full sample, identical to `eval.score.score`.
Nothing here reads or keeps letter text or values beyond what `_score_doc` already sees.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields
from typing import Any

import numpy as np
from numpy.typing import NDArray

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.entities import ENTITY_CLASS, EntityClass, EntityType
from privacy_gateway.contracts.span import Span
from eval.score import ALL, DocTally, Key, PredictionError, Tally, _check_preds, _score_doc

RESAMPLES = 1000
SEED = 20261125
GROUP = "group:"

GROUPS: dict[str, frozenset[EntityType]] = {
    "checksum_ids": frozenset(
        {
            EntityType.PAN,
            EntityType.AADHAAR,
            EntityType.IBAN,
            EntityType.CARD,
            EntityType.DE_TAXID,
            EntityType.FR_NIR,
            EntityType.ES_DNI,
        }
    ),
    "other_structured": frozenset(
        {
            EntityType.PHONE_IN,
            EntityType.PHONE_EU,
            EntityType.EMAIL,
            EntityType.IFSC,
            EntityType.UPI,
            EntityType.ACCOUNT_NO,
            EntityType.POLICY_NO,
            EntityType.CLAIM_NO,
        }
    ),
    "dob": frozenset({EntityType.DOB}),
    "name": frozenset({EntityType.NAME}),
    "address": frozenset({EntityType.ADDRESS}),
}
"""The pass-mark groups of docs/project_brief.md section 9. Together they cover every MUST type exactly once."""

_GROUP_OF: dict[EntityType, str] = {t: g for g, ts in GROUPS.items() for t in ts}

CELL_FIELDS: tuple[str, ...] = tuple(f.name for f in fields(Tally))
DOC_FIELDS: tuple[str, ...] = ("n_docs", "leaked", "false_masked_chars", "non_pii_chars")

CELL_METRICS: dict[str, tuple[str, str]] = {
    "recall_strict": ("strict_gold_hit", "n_gold"),
    "precision_strict": ("strict_pred_hit", "n_pred"),
    "recall_lenient": ("lenient_gold_hit", "n_gold"),
    "precision_lenient": ("lenient_pred_hit", "n_pred"),
    "char_recall": ("covered_chars", "gold_chars"),
}
DOC_METRICS: dict[str, tuple[str, str]] = {
    "leak_rate": ("leaked", "n_docs"),
    "false_masking_rate": ("false_masked_chars", "non_pii_chars"),
}


def group_key(name: str) -> str:
    return GROUP + name


def cell_keys_for(etype: EntityType, lang: str) -> list[Key]:
    """Every reporting cell one (type, lang) count contributes to."""
    t = etype.value
    keys: list[Key] = [(t, lang), (t, ALL)]
    if ENTITY_CLASS[etype] is EntityClass.MUST:
        g = group_key(_GROUP_OF[etype])
        keys += [(g, lang), (g, ALL), (ALL, lang), (ALL, ALL)]
    return keys


# ---------------------------------------------------------------------------- results


@dataclass(frozen=True)
class Interval:
    lo: float | None
    hi: float | None

    @property
    def excludes_zero(self) -> bool:
        return self.lo is not None and self.hi is not None and (self.lo > 0 or self.hi < 0)

    def to_dict(self) -> dict[str, float | None]:
        return {"lo": self.lo, "hi": self.hi}


@dataclass(frozen=True)
class Estimate:
    value: float | None
    ci: Interval
    num: int
    den: int

    def to_dict(self) -> dict[str, Any]:
        return {"value": self.value, "ci": self.ci.to_dict(), "num": self.num, "den": self.den}


@dataclass(frozen=True)
class Delta:
    value: float | None
    ci: Interval

    @property
    def excludes_zero(self) -> bool:
        return self.ci.excludes_zero

    def to_dict(self) -> dict[str, Any]:
        return {"value": self.value, "ci": self.ci.to_dict(), "ci_excludes_zero": self.excludes_zero}


# ---------------------------------------------------------------------------- tables


@dataclass
class Tables:
    """Per-letter counts for several systems on the same gold letters, in gold order."""

    doc_ids: list[str]
    cell_keys: list[Key]
    doc_keys: list[str]
    cells: dict[str, NDArray[np.int64]]  # system -> (letters, cell keys, CELL_FIELDS)
    docs: dict[str, NDArray[np.int64]]  # system -> (letters, doc keys, DOC_FIELDS)

    def cell_index(self, key: Key) -> int:
        return self.cell_keys.index(key)


def tabulate(gold: Sequence[DatasetRecord], systems: Mapping[str, Mapping[str, Sequence[Span]]]) -> Tables:
    """Score every letter for every system and lay the counts out for resampling."""
    doc_ids = [r.doc_id for r in gold]
    if len(set(doc_ids)) != len(doc_ids):
        raise PredictionError("gold set has duplicate doc_ids")
    known = set(doc_ids)
    per_sys: dict[str, list[tuple[dict[Key, Tally], dict[str, DocTally]]]] = {}
    cell_keys: dict[Key, None] = {}
    doc_keys: dict[str, None] = {}
    for name, preds in systems.items():
        unknown = set(preds) - known
        if unknown:
            raise PredictionError(f"system {name}: {len(unknown)} predicted doc_ids are not in the gold set")
        rows = []
        for rec in gold:
            p = preds.get(rec.doc_id, [])
            _check_preds(rec, p)
            tallies: dict[Key, Tally] = defaultdict(Tally)
            dtally: dict[str, DocTally] = defaultdict(DocTally)
            _score_doc(rec, p, tallies, dtally)
            rolled: dict[Key, Tally] = defaultdict(Tally)
            for (t, lang), tally in tallies.items():
                for k in cell_keys_for(EntityType(t), lang):
                    rolled[k].add(tally)
            rolled_docs: dict[str, DocTally] = defaultdict(DocTally)
            for lang, d in dtally.items():
                rolled_docs[lang].add(d)
                rolled_docs[ALL].add(d)
            cell_keys.update(dict.fromkeys(rolled))
            doc_keys.update(dict.fromkeys(rolled_docs))
            rows.append((dict(rolled), dict(rolled_docs)))
        per_sys[name] = rows
    # the must-mask overall always exists, even with no gold or predictions at all
    cell_keys.setdefault((ALL, ALL), None)
    doc_keys.setdefault(ALL, None)

    ck, dk = list(cell_keys), list(doc_keys)
    cidx = {k: i for i, k in enumerate(ck)}
    didx = {k: i for i, k in enumerate(dk)}
    cells: dict[str, NDArray[np.int64]] = {}
    docs: dict[str, NDArray[np.int64]] = {}
    for name, rows in per_sys.items():
        cell_arr = np.zeros((len(gold), len(ck), len(CELL_FIELDS)), dtype=np.int64)
        doc_arr = np.zeros((len(gold), len(dk), len(DOC_FIELDS)), dtype=np.int64)
        for i, (cell_rows, doc_rows) in enumerate(rows):
            for cell_key, cell_tally in cell_rows.items():
                cell_arr[i, cidx[cell_key]] = [getattr(cell_tally, f) for f in CELL_FIELDS]
            for doc_key, doc_tally in doc_rows.items():
                doc_arr[i, didx[doc_key]] = [getattr(doc_tally, f) for f in DOC_FIELDS]
        cells[name], docs[name] = cell_arr, doc_arr
    return Tables(doc_ids=doc_ids, cell_keys=ck, doc_keys=dk, cells=cells, docs=docs)


# ---------------------------------------------------------------------------- resampling


def resample_weights(n_docs: int, resamples: int = RESAMPLES, seed: int = SEED) -> NDArray[np.int64]:
    """(resamples, letters): how many times each letter is drawn in each resample."""
    if n_docs == 0:
        return np.zeros((resamples, 0), dtype=np.int64)
    rng = np.random.default_rng(seed)
    w: NDArray[np.int64] = rng.multinomial(n_docs, np.full(n_docs, 1.0 / n_docs), size=resamples)
    return w


def _weighted(w: NDArray[np.float64], counts: NDArray[np.int64]) -> NDArray[np.float64]:
    d, k, f = counts.shape
    out: NDArray[np.float64] = (w @ counts.reshape(d, k * f).astype(np.float64)).reshape(-1, k, f)
    return out


def _ratios(num: NDArray[np.float64], den: NDArray[np.float64]) -> NDArray[np.float64]:
    out = np.full(num.shape, np.nan, dtype=np.float64)
    np.divide(num, den, out=out, where=den > 0)
    return out


def _interval(samples: NDArray[np.float64]) -> Interval:
    finite = samples[~np.isnan(samples)]
    if finite.size == 0:
        return Interval(None, None)
    lo, hi = np.percentile(finite, [2.5, 97.5])
    return Interval(float(lo), float(hi))


@dataclass
class Bootstrap:
    """Point estimates and 95% intervals for every cell and system, from one shared set of weights."""

    tables: Tables
    resamples: int = RESAMPLES
    seed: int = SEED

    def __post_init__(self) -> None:
        self.weights = resample_weights(len(self.tables.doc_ids), self.resamples, self.seed)
        # resampled sums: system -> (resamples, keys, fields). Float matmul is exact for counts below 2**53.
        w = self.weights.astype(np.float64)
        self._cell_sums = {s: _weighted(w, a) for s, a in self.tables.cells.items()}
        self._doc_sums = {s: _weighted(w, a) for s, a in self.tables.docs.items()}
        self._cell_totals = {s: a.sum(axis=0) for s, a in self.tables.cells.items()}
        self._doc_totals = {s: a.sum(axis=0) for s, a in self.tables.docs.items()}

    @property
    def systems(self) -> list[str]:
        return list(self.tables.cells)

    # -- raw counts

    def count(self, system: str, key: Key, field_name: str) -> int:
        if key not in self.tables.cell_keys:
            return 0
        return int(self._cell_totals[system][self.tables.cell_index(key), CELL_FIELDS.index(field_name)])

    def doc_count(self, system: str, lang: str, field_name: str) -> int:
        if lang not in self.tables.doc_keys:
            return 0
        return int(self._doc_totals[system][self.tables.doc_keys.index(lang), DOC_FIELDS.index(field_name)])

    # -- estimates

    def _cell_samples(self, system: str, key: Key, metric: str) -> tuple[NDArray[np.float64], int, int]:
        num_f, den_f = CELL_METRICS[metric]
        if key not in self.tables.cell_keys:
            return np.full(self.resamples, np.nan), 0, 0
        k = self.tables.cell_index(key)
        sums = self._cell_sums[system][:, k]
        num, den = sums[:, CELL_FIELDS.index(num_f)], sums[:, CELL_FIELDS.index(den_f)]
        return _ratios(num, den), self.count(system, key, num_f), self.count(system, key, den_f)

    def cell(self, system: str, key: Key, metric: str) -> Estimate:
        samples, num, den = self._cell_samples(system, key, metric)
        return Estimate(value=None if den == 0 else num / den, ci=_interval(samples), num=num, den=den)

    def doc(self, system: str, lang: str, metric: str) -> Estimate:
        num_f, den_f = DOC_METRICS[metric]
        num, den = self.doc_count(system, lang, num_f), self.doc_count(system, lang, den_f)
        if lang not in self.tables.doc_keys:
            return Estimate(None, Interval(None, None), 0, 0)
        k = self.tables.doc_keys.index(lang)
        sums = self._doc_sums[system][:, k]
        samples = _ratios(sums[:, DOC_FIELDS.index(num_f)], sums[:, DOC_FIELDS.index(den_f)])
        return Estimate(value=None if den == 0 else num / den, ci=_interval(samples), num=num, den=den)

    def delta(self, base: str, other: str, key: Key, metric: str) -> Delta:
        """other - base on one cell, paired over the same resampled letters."""
        a, _, _ = self._cell_samples(base, key, metric)
        b, _, _ = self._cell_samples(other, key, metric)
        pa, pb = self.cell(base, key, metric).value, self.cell(other, key, metric).value
        value = None if pa is None or pb is None else pb - pa
        return Delta(value=value, ci=_interval(b - a))
