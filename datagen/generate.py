"""Synthetic letter generator with exact gold offsets.

    uv run python -m datagen.generate --n 1500 --seed 42

Writes data/splits/{train,dev,test}.jsonl (60/20/20) and data/splits/test.sha256.
Every value is fake: Faker names/addresses plus checksum-valid synthetic IDs.
About 35% of letters carry at least one hard case (split IDs, OCR noise,
honorifics/initials, third parties, common-word names, addresses without
postcodes, look-alike decoy numbers).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from pathlib import Path

from faker import Faker

from privacy_gateway.contracts.dataset import DatasetRecord
from datagen.templates import HONORIFICS, POOLS, WORD_NAMES_EU, WORD_NAMES_IN
from datagen.templates_test import TEST_POOLS
from privacy_gateway.idformats import eu, india, internal

GENERATOR_VERSION = "1.0"
LANGS = ["en", "hi", "hi-Latn", "de", "fr", "es"]
LANG_WEIGHTS = [0.24, 0.14, 0.18, 0.15, 0.15, 0.14]
FAKER_LOCALE = {"en": "en_IN", "hi": "hi_IN", "hi-Latn": "en_IN", "de": "de_DE", "fr": "fr_FR", "es": "es_ES"}
COUNTRY = {"de": "DE", "fr": "FR", "es": "ES"}

SLOT_TYPE = {
    "NAME": "NAME",
    "NAME2": "NAME",
    "ADDRESS": "ADDRESS",
    "DOB": "DOB",
    "PAN": "PAN",
    "AADHAAR": "AADHAAR",
    "IFSC": "IFSC",
    "PHONE": None,  # PHONE_IN or PHONE_EU by language
    "UPI": "UPI",
    "IBAN": "IBAN",
    "TAXID": "DE_TAXID",
    "NIR": "FR_NIR",
    "DNI": "ES_DNI",
    "CARD": "CARD",
    "CARD4": "CARD",
    "EMAIL": "EMAIL",
    "ACCT": "ACCOUNT_NO",
    "ACCT4": "ACCOUNT_NO",
    "POLICY": "POLICY_NO",
    "CLAIM": "CLAIM_NO",
}
DECOYS = {"AMOUNT", "DATE", "ORDER", "REF", "TXN"}

# Doc type -> ordered list of (pool, min, max) sections
DOC_LAYOUT = {
    "complaint": [
        ("open", 1, 1),
        ("intro", 1, 1),
        ("complaint", 1, 2),
        ("ids", 1, 3),
        ("contact", 0, 1),
        ("close", 1, 1),
    ],
    "claim_email": [("open", 1, 1), ("intro", 1, 1), ("claim", 1, 2), ("ids", 1, 2), ("third", 0, 1), ("close", 1, 1)],
    "detail_update": [("open", 1, 1), ("intro", 1, 1), ("update", 1, 3), ("ids", 1, 2), ("close", 1, 1)],
    "charge_dispute": [
        ("open", 1, 1),
        ("intro", 1, 1),
        ("dispute", 1, 1),
        ("ids", 0, 2),
        ("contact", 1, 1),
        ("close", 1, 1),
    ],
    "mail_thread": [
        ("open", 1, 1),
        ("intro", 1, 1),
        ("complaint", 1, 1),
        ("ids", 1, 2),
        ("close", 1, 1),
        ("quote", 1, 1),
    ],
    "chat_message": [("chat", 1, 2)],
    "forwarded_signature": [
        ("fwd", 1, 1),
        ("open", 1, 1),
        ("intro", 1, 1),
        ("update", 0, 1),
        ("ids", 1, 2),
        ("third", 0, 1),
        ("close", 1, 1),
    ],
}
DOC_TYPES = list(DOC_LAYOUT)

_LATIN_IN = Faker("en_IN")
_SLOT_RE = re.compile(r"\{([A-Z0-9]+)\}")


class Letter:
    """Builds one letter: picks sentences, fills slots, records gold offsets."""

    def __init__(self, lang: str, rng: random.Random, fake: Faker, hard: bool):
        self.lang = lang
        self.rng = rng
        self.fake = fake
        self.hard = hard
        self.tags: set[str] = set()
        self.values: dict[str, str] = {}  # one value per slot key per letter (same person twice -> same value)
        self.honorific: str | None = None
        self.text = ""
        self.entities: list[dict] = []

    # ---------------------------------------------------------- slot values
    def _maybe(self, p: float) -> bool:
        return self.hard and self.rng.random() < p

    def name(self) -> str:
        r, f = self.rng, self.fake
        if self._maybe(0.2):
            self.tags.add("common_word_name")
            first = r.choice(WORD_NAMES_EU if self.lang in COUNTRY else WORD_NAMES_IN)
            return f"{first} {f.last_name()}"
        if self._maybe(0.2) and self.lang != "hi":
            self.tags.add("initials")
            return f"{f.first_name()[0]}. {f.first_name()[0]}. {f.last_name()}"
        if self.lang == "hi" and self._maybe(0.25):
            self.tags.add("mixed_script")
            return f"{_LATIN_IN.first_name()} {_LATIN_IN.last_name()}"
        return f"{f.first_name()} {f.last_name()}"

    def address(self) -> str:
        r, f = self.rng, self.fake
        no_post = self._maybe(0.35)
        if no_post:
            self.tags.add("address_no_postcode")
        if self.lang in ("en", "hi-Latn"):
            street = f"{r.randint(1, 450)}, {f.last_name()} {r.choice(['Marg', 'Road', 'Nagar', 'Colony', 'Lane'])}"
            city = f.city()
            return f"{street}, {city}" + ("" if no_post else f" - {r.randint(110001, 855999)}")
        if self.lang == "hi":
            street = f"मकान नं. {r.randint(1, 450)}, {f.last_name()} {r.choice(['मार्ग', 'नगर', 'कॉलोनी'])}"
            return f"{street}, {f.city()}" + ("" if no_post else f" - {r.randint(110001, 855999)}")
        if self.lang == "de":
            street = f"{f.street_name()} {f.building_number()}"
            return (
                street + ("" if no_post else f", {f.postcode()} {f.city()}")
                if not no_post
                else f"{street} in {f.city()}"
            )
        if self.lang == "fr":
            street = f"{f.building_number()} {f.street_name()}"
            return street + (f", {f.postcode()} {f.city()}" if not no_post else f" à {f.city()}")
        street = f"{f.street_name()} {f.building_number()}"
        return street + (f", {f.postcode()} {f.city()}" if not no_post else f", {f.city()}")

    def dob(self) -> str:
        d = self.fake.date_of_birth(minimum_age=20, maximum_age=80)
        if self.lang == "de":
            return d.strftime("%d.%m.%Y")
        if self.lang in ("fr", "es"):
            return d.strftime("%d/%m/%Y")
        return self.rng.choice([d.strftime("%d/%m/%Y"), d.strftime("%d-%m-%Y"), d.strftime("%d %B %Y")])

    def pan(self) -> str:
        v = india.generate_pan(self.rng)
        if self._maybe(0.2):
            self.tags.add("ocr_noise")
            i = 5 + self.rng.randrange(4)
            v = v[:i] + {"0": "O", "1": "l", "5": "S", "8": "B"}.get(v[i], "O") + v[i + 1 :]
        elif self._maybe(0.15):
            self.tags.add("lowercase_id")
            v = v.lower()
        return v

    def aadhaar(self) -> str:
        v = india.generate_aadhaar(self.rng)
        style = self.rng.random()
        if self._maybe(0.3):
            self.tags.add("split_id")
            sep = self.rng.choice(["-", "\n", "  "])
            return f"{v[:4]}{sep}{v[4:8]}{sep if sep != chr(10) else ' '}{v[8:]}"
        return f"{v[:4]} {v[4:8]} {v[8:]}" if style < 0.7 else v

    def phone(self) -> str:
        if self.lang in COUNTRY:
            return eu.generate_phone_eu(COUNTRY[self.lang], self.rng, international=self.rng.random() < 0.6)
        v = india.generate_phone_in(self.rng, prefix=self.rng.choice(["+91", "", "0", "+91"]))
        if v.startswith("+91") and self.rng.random() < 0.6:
            v = f"+91 {v[3:8]} {v[8:]}"
        if self._maybe(0.2):
            self.tags.add("split_id")
            digits = v.replace(" ", "")[-10:]
            v = f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
        return v

    def card(self) -> str:
        v = india.generate_card(self.rng)
        if self.rng.random() < 0.7:
            sep = "-" if self._maybe(0.3) else " "
            v = sep.join(v[i : i + 4] for i in range(0, 16, 4))
        return v

    def iban(self) -> str:
        country = COUNTRY.get(self.lang) or self.rng.choice(["DE", "FR", "ES", "NL"])
        v = eu.generate_iban(country, self.rng, grouped=self.rng.random() < 0.7)
        if self._maybe(0.2) and " " in v:
            self.tags.add("split_id")
            parts = v.split(" ")
            v = " ".join(parts[:3]) + "\n" + " ".join(parts[3:])
        return v

    def email(self) -> str:
        first = self.fake.first_name().lower()
        first = re.sub(r"[^a-z]", "", first.encode("ascii", "ignore").decode()) or "user"
        return f"{first}.{self.rng.randint(10, 9999)}@{self.rng.choice(['example.com', 'mail.example', 'example.org'])}"

    def slot_value(self, key: str) -> str:
        r = self.rng
        if key in self.values:
            return self.values[key]
        country = COUNTRY.get(self.lang, "IN")
        gen = {
            "NAME": self.name,
            "NAME2": self.name,
            "ADDRESS": self.address,
            "DOB": self.dob,
            "PAN": self.pan,
            "AADHAAR": self.aadhaar,
            "IFSC": lambda: india.generate_ifsc(r),
            "PHONE": self.phone,
            "UPI": lambda: india.generate_upi(r),
            "IBAN": self.iban,
            "TAXID": lambda: eu.generate_de_taxid(r, grouped=r.random() < 0.6),
            "NIR": lambda: eu.generate_fr_nir(r, grouped=r.random() < 0.7),
            "DNI": lambda: eu.generate_es_dni(r, nie=r.random() < 0.3),
            "CARD": self.card,
            "CARD4": lambda: f"{r.randint(0, 9999):04d}",
            "EMAIL": self.email,
            "ACCT": lambda: internal.generate_account_no(r),
            "ACCT4": lambda: internal.generate_partial_account(r),
            "POLICY": lambda: internal.generate_policy_no(r, country=country),
            "CLAIM": lambda: internal.generate_claim_no(r),
            # decoys: realistic look-alikes that are NOT personal data
            "AMOUNT": lambda: r.choice([f"{r.randint(500, 99999):,}", f"{r.randint(10, 9999)}.{r.randint(0, 99):02d}"]),
            "DATE": lambda: self.fake.date_between(start_date="-2y").strftime(
                r.choice(["%d/%m/%Y", "%d %b %Y", "%d.%m.%Y"])
            ),
            "ORDER": lambda: f"OD{r.randint(10**11, 10**12 - 1)}",
            "REF": lambda: f"SR{r.randint(10**7, 10**8 - 1)}",
            "TXN": lambda: str(r.randint(10**11, 10**12 - 1)),  # 12 digits: Aadhaar-shaped decoy
        }[key]
        value = gen()
        self.values[key] = value
        return value

    # ---------------------------------------------------------- assembly
    def append(self, template: str) -> None:
        pos = 0
        for m in _SLOT_RE.finditer(template):
            self.text += template[pos : m.start()]
            key = m.group(1)
            pos = m.end()
            if key == "HON":
                if self.honorific is None:
                    self.honorific = self.rng.choice(HONORIFICS[self.lang]) if self.rng.random() < 0.5 else ""
                    if self.honorific:
                        self.tags.add("honorific")
                self.text += self.honorific
                continue
            value = self.slot_value(key)
            start = len(self.text)
            self.text += value
            if key in DECOYS:
                if key == "TXN":
                    self.tags.add("decoy_number")
                continue
            etype = SLOT_TYPE[key] or ("PHONE_EU" if self.lang in COUNTRY else "PHONE_IN")
            if key == "NAME2":
                self.tags.add("third_party")
            self.entities.append(
                {
                    "start": start,
                    "end": len(self.text),
                    "type": etype,
                    "value": value,
                    "canonical": _canon(etype, value),
                }
            )
        self.text += template[pos:]


def _canon(etype: str, value: str) -> str:
    if etype in ("NAME", "ADDRESS", "EMAIL", "DOB"):
        return " ".join(value.split())
    return re.sub(r"[\s\-]", "", value).upper()


NEWLINE_BEFORE = {"close", "quote", "fwd"}
NEWLINE_AFTER = {"open", "fwd", "close", "quote"}


def build_letter(lang: str, doc_type: str, rng: random.Random, fake: Faker, hard: bool, pools: dict) -> Letter:
    pools = pools[lang]
    letter = Letter(lang, rng, fake, hard)
    pieces: list[tuple[str, str]] = []
    for pool, lo, hi in DOC_LAYOUT[doc_type]:
        options = pools[pool]
        k = rng.randint(lo, hi)
        pieces.extend((pool, p) for p in rng.sample(options, min(k, len(options))))
    if hard and rng.random() < 0.5 and doc_type != "chat_message":
        # extra decoy sentence: Aadhaar-shaped transaction id / order number, no PII
        decoys = [p for p in pools["complaint"] if "{TXN}" in p or "{ORDER}" in p] or pools["complaint"]
        pieces.insert(min(3, len(pieces)), ("complaint", rng.choice(decoys)))
    for i, (pool, piece) in enumerate(pieces):
        if i:
            prev_pool, prev = pieces[i - 1]
            if (
                doc_type == "chat_message"
                or pool in NEWLINE_BEFORE
                or prev_pool in NEWLINE_AFTER
                or prev.endswith((":", "\n"))
            ):
                letter.text += "\n"
            else:
                letter.text += " "
        letter.append(piece)
    return letter


def generate(n: int, seed: int) -> list[DatasetRecord]:
    rng = random.Random(seed)
    fakers = {lang: Faker(loc) for lang, loc in FAKER_LOCALE.items()}
    for i, f in enumerate(fakers.values()):
        f.seed_instance(seed + i)
    Faker.seed(seed)
    records = []
    for i in range(n):
        lang = rng.choices(LANGS, LANG_WEIGHTS)[0]
        doc_type = rng.choice(DOC_TYPES)
        hard = rng.random() < 0.35
        u = rng.random()
        split = "train" if u < 0.6 else "dev" if u < 0.8 else "test"
        # Template-level split: test letters come ONLY from the sealed test pools
        # (different wording, never used to write or tune the rules).
        pools = TEST_POOLS if split == "test" else POOLS
        letter = build_letter(lang, doc_type, rng, fakers[lang], hard, pools)
        if not letter.entities:
            letter.append(" " + pools[lang]["contact"][-1])
        canary = rng.random() < 0.02
        rec = DatasetRecord(
            doc_id=f"d{i:06d}",
            template_id=f"{'test' if split == 'test' else 'main'}:{lang}:{doc_type}",
            split=split,
            lang=lang,
            doc_type=doc_type,
            hard_case_tags=sorted(letter.tags) + (["hard"] if hard else []),
            text=letter.text,
            entities=letter.entities,
            meta={"seed": seed, "generator_version": GENERATOR_VERSION, "canary": canary},
        )
        records.append(rec)
    return records


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="data/splits")
    ap.add_argument("--overwrite-sealed-test", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    out = Path(args.out)
    if (out / "test.jsonl").exists() and not args.overwrite_sealed_test:
        # The committed splits are the dataset of record and the test split is sealed (hard rule 2).
        # Regenerating would replace it with different letters and break data/splits/test.sha256.
        raise SystemExit(f"{out / 'test.jsonl'} exists: refusing to overwrite the sealed test split (use --out)")
    out.mkdir(parents=True, exist_ok=True)
    records = generate(args.n, args.seed)
    for split in ("train", "dev", "test"):
        path = out / f"{split}.jsonl"
        with path.open("w", encoding="utf-8", newline="\n") as fh:  # LF on every OS, so the hash is stable
            for r in records:
                if r.split == split:
                    fh.write(json.dumps(r.model_dump(mode="json"), ensure_ascii=False) + "\n")
    digest = hashlib.sha256((out / "test.jsonl").read_bytes()).hexdigest()
    (out / "test.sha256").write_bytes(f"{digest}  test.jsonl\n".encode())
    counts: dict[str, int] = {}
    for r in records:
        for e in r.entities:
            counts[e.type] = counts.get(e.type, 0) + 1
    print(f"wrote {len(records)} letters to {out}; test sha256 {digest[:12]}")
    print(json.dumps(dict(sorted(counts.items())), indent=0))


if __name__ == "__main__":
    main()
