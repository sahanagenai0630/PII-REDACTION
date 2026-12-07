"""Long synthetic case files for the MVP document tests and the long-document evaluation.

    pages, gold = long_case_file(n_pages=30, seed=1)

A US or UK insurance or bank case file: a cover page with the customer's details, then pages of notes,
call logs and correspondence that repeat some of those details and add new people. `gold` lists every
personal value planted, with its type, so recall can be checked per page. Every value is made up
(fiction phone ranges, example.com emails, generated IDs).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from privacy_gateway.idformats import global_ids as g

FIRST = [
    "Rebecca",
    "Oliver",
    "Marcus",
    "Hannah",
    "Sofia",
    "Daniel",
    "Grace",
    "James",
    "Aisha",
    "Liam",
    "Chloe",
    "Ethan",
]
LAST = ["Stone", "Bennett", "Delgado", "Clarke", "Marquez", "Okafor", "Thompson", "Whitfield", "Rahman", "Fraser"]
STREETS = ["Pine Street", "Cedar Court", "Harbour Lane", "Elm Street", "Maple Avenue", "Wellington Road", "Oak Drive"]
CITIES = ["Austin", "Denver", "Leeds", "Bristol", "Portland", "Manchester", "Springfield"]
FILLER = [
    "The adjuster reviewed the photographs and the plumber's report and agreed the damage was sudden.",
    "No previous claims were found on this policy in the last five years.",
    "The customer said the leak started overnight and was noticed in the morning.",
    "A second quote was requested from an approved contractor before approving the repair.",
    "The settlement amount was checked against the policy limit and the excess.",
    "The customer asked how long the payment would take and was told five to seven working days.",
    "Notes were updated after the call and the file was passed to the claims team.",
    "The customer was unhappy with the delay and asked for the complaint to be logged.",
]


@dataclass
class Gold:
    page: int
    type: str
    value: str


def _person(r: random.Random) -> tuple[str, str]:
    first, last = r.choice(FIRST), r.choice(LAST)
    return f"{first} {last}", f"{first.lower()}.{last.lower()}@example.com"


def long_case_file(n_pages: int, seed: int = 1) -> tuple[list[str], list[Gold]]:
    r = random.Random(seed)
    uk = r.random() < 0.5
    name, email = _person(r)
    phone = g.generate_phone_uk(r) if uk else g.generate_phone_us(r)
    address = f"{r.randint(2, 980)} {r.choice(STREETS)}, {r.choice(CITIES)}"
    gold: list[Gold] = []
    pages: list[str] = []

    def plant(page: int, kind: str, value: str) -> str:
        gold.append(Gold(page, kind, value))
        return value

    ident = g.generate_nino(r) if uk else g.generate_ssn(r)
    id_type = "UK_NINO" if uk else "SSN"
    cover = (
        f"CASE FILE - home insurance claim\n"
        f"Policy holder: {plant(0, 'NAME', name)}\n"
        f"Address: {plant(0, 'ADDRESS', address)}\n"
        f"Phone: {plant(0, 'PHONE_INTL', phone)}    Email: {plant(0, 'EMAIL', email)}\n"
        f"{'National Insurance number' if uk else 'SSN'}: {plant(0, id_type, ident)}\n"
        f"Claim reported for water damage in the kitchen. Amount claimed: {r.randint(800, 9000)}.\n"
    )
    pages.append(cover)
    for p in range(1, n_pages):
        lines = [f"Page {p + 1} - notes"]
        for _ in range(r.randint(5, 8)):
            lines.append(r.choice(FILLER))
        roll = r.random()
        if roll < 0.35:
            lines.append(f"Call with {plant(p, 'NAME', name)} on {plant(p, 'PHONE_INTL', phone)}: asked for an update.")
        elif roll < 0.6:
            other, other_email = _person(r)
            lines.append(
                f"Spoke to the contractor, {plant(p, 'NAME', other)}, who will email {plant(p, 'EMAIL', other_email)}."
            )
        elif roll < 0.75:
            if uk:
                lines.append(
                    f"Refund to sort code {plant(p, 'SORT_CODE', g.generate_sort_code(r))}, account ending "
                    f"{plant(p, 'ACCOUNT_NO', str(r.randint(1000, 9999)))}."
                )
            else:
                lines.append(
                    f"Refund to routing number {plant(p, 'ROUTING_NO', g.generate_routing(r))}, account ending "
                    f"{plant(p, 'ACCOUNT_NO', str(r.randint(1000, 9999)))}."
                )
        elif roll < 0.85:
            lines.append(f"Letter sent to {plant(p, 'ADDRESS', address)} confirming the next steps.")
        lines.append(r.choice(FILLER))
        pages.append("\n".join(lines))
    return pages, gold
