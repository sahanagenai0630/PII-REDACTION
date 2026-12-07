"""Synthetic global customer texts with gold spans and gold sentiment, for the MVP evaluation.

    records = make_set(n=300, seed=11)

Templates are written for this evaluation only (not used to build any rule); slots are filled with made-up
values and their exact offsets recorded. Each template carries its gold mood and signals. Kinds: store and
product reviews, bank and insurance complaints, claim emails, detail updates, praise, chats, internal notes.

Honest limit: the same team wrote these templates and the rules, so the numbers are an upper bound on
real traffic (see docs/results/mvp/README.md).
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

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
    "Maya",
    "Noah",
    "Isla",
    "Lucas",
    "Amara",
    "Theo",
    "Zoe",
    "Ravi",
    "Elena",
    "Kwame",
    "Mei",
    "Jonah",
]
LAST = [
    "Stone",
    "Bennett",
    "Delgado",
    "Clarke",
    "Marquez",
    "Okafor",
    "Thompson",
    "Whitfield",
    "Rahman",
    "Fraser",
    "Novak",
    "Hughes",
    "Lindqvist",
    "Mensah",
    "Castillo",
    "O'Brien",
    "Kowalski",
    "Tanaka",
    "Ferreira",
    "Adeyemi",
]
US_STREETS = ["Pine Street", "Cedar Court", "Elm Street", "Oak Drive", "Sunset Boulevard", "Lake Road", "Birch Lane"]
US_CITIES = ["Austin", "Denver", "Portland", "Columbus", "Raleigh", "Tucson", "Madison"]
UK_STREETS = ["Wellington Road", "Harbour Lane", "Church Street", "Victoria Avenue", "Mill Lane", "Station Road"]
UK_TOWNS = [
    ("Leeds", "LS1 4AP"),
    ("Bristol", "BS1 5TR"),
    ("Manchester", "M1 2AB"),
    ("York", "YO1 7HH"),
    ("Bath", "BA1 1LZ"),
    ("Cardiff", "CF10 1AA"),
]
TERMS = [
    "Platinum Plus Savings",
    "Wealth Elite Current",
    "Privilege Salary Account",
    "Project Falcon",
    "Project Kestrel",
]

# (template, mood, signals). Slots: {NAME} {NAME2} {FIRST} {EMAIL} {PHONE_US} {PHONE_UK} {SSN} {ROUTING}
# {NINO} {SORT} {CARD4} {ACCT4} {ADDR_US} {ADDR_UK} {TERM} {EMP}
TEMPLATES: list[tuple[str, str, list[str]]] = [
    (
        "My name is {NAME} and the blender I bought last week stopped working after two days. I want my money back. "
        "You can reach me on {PHONE_US}.",
        "negative",
        ["refund_request"],
    ),
    (
        "Honestly the best service I've had in years. {FIRST} at the counter was patient and helpful. Thank you! "
        "- {NAME}",
        "positive",
        ["praise"],
    ),
    (
        "Hi, this is {NAME}. My card ending {CARD4} was charged twice for the same order. Please fix this today or I "
        "will cancel my card.",
        "negative",
        ["refund_request", "churn_risk"],
    ),
    ("Please update my address to {ADDR_US}. My SSN is {SSN} if you need to verify. Thanks, {NAME}", "neutral", []),
    (
        "I have written three times about the unauthorised payment on account ending {ACCT4}. Nobody replies. "
        "If this is not resolved I will go to the ombudsman. {NAME}, {EMAIL}",
        "negative",
        ["repeat_issue", "fraud_concern", "escalation_threat"],
    ),
    (
        "The delivery came early and the courier was friendly, but the box was damaged and one glass was broken. "
        "Order for {NAME}, {PHONE_UK}.",
        "mixed",
        [],
    ),
    (
        "Dear team, my National Insurance number is {NINO} and I need a copy of my policy documents sent to "
        "{ADDR_UK}. Kind regards, {NAME}",
        "neutral",
        [],
    ),
    (
        "For the refund please use routing number {ROUTING} and account ending {ACCT4}. The claim was approved last "
        "week. {NAME}",
        "neutral",
        ["refund_request"],
    ),
    (
        "Your agent {FIRST} was rude to me on the phone and hung up. I have been a customer for ten years and I am "
        "now looking to switch to another bank. {NAME}",
        "negative",
        ["staff_complaint", "churn_risk"],
    ),
    (
        "Sort code {SORT}, account ending {ACCT4}. A payment of 450 pounds left my account that I did not make. "
        "Call me on {PHONE_UK}. {NAME}",
        "negative",
        ["fraud_concern"],
    ),
    (
        "Loved the new app, so easy to use. The login is quick and the statements are clear. Great work!",
        "positive",
        ["praise"],
    ),
    (
        "Customer {NAME} asked to move from {TERM} to a cheaper plan. Staff code {EMP} handled the call. Follow up "
        "by email at {EMAIL}.",
        "neutral",
        [],
    ),
    (
        "The price went up again this year and nobody told me. The product is fine but I am not happy about the "
        "cost. {NAME}",
        "negative",
        ["repeat_issue"],
    ),
    (
        "I am writing about the water damage claim at {ADDR_US}. The adjuster was kind and the payout was fair. "
        "Thank you. {NAME}, {PHONE_US}",
        "positive",
        ["praise"],
    ),
    (
        "Still waiting for my replacement card. Second time I'm asking. My email is {EMAIL} and my mobile is "
        "{PHONE_US}.",
        "negative",
        ["repeat_issue"],
    ),
    (
        "If my complaint is not sorted by Friday my lawyer will take this to court. {NAME}, SSN {SSN}.",
        "negative",
        ["legal_threat"],
    ),
    ("Thanks {FIRST}, the issue is resolved and I really appreciate the quick follow-up call.", "positive", ["praise"]),
    (
        "Quick question: can {NAME2} be added as a joint holder on account ending {ACCT4}? Her email is {EMAIL}. "
        "Best,\n{FIRST}",
        "neutral",
        [],
    ),
    (
        "The staff at the branch were lovely but I waited 45 minutes and the queue system was a mess. "
        "{NAME}, {PHONE_UK}",
        "mixed",
        [],
    ),
    (
        "Terrible experience. The website kept failing at checkout and support never answered. Contact me at "
        "{EMAIL}. {NAME}",
        "negative",
        [],
    ),
]

SLOT_TYPE = {
    "NAME": "NAME",
    "NAME2": "NAME",
    "FIRST": "NAME",
    "EMAIL": "EMAIL",
    "PHONE_US": "PHONE_INTL",
    "PHONE_UK": "PHONE_INTL",
    "SSN": "SSN",
    "ROUTING": "ROUTING_NO",
    "NINO": "UK_NINO",
    "SORT": "SORT_CODE",
    "CARD4": "CARD",
    "ACCT4": "ACCOUNT_NO",
    "ADDR_US": "ADDRESS",
    "ADDR_UK": "ADDRESS",
    "TERM": "CUSTOM",
    "EMP": "CUSTOM",
}


@dataclass
class Entity:
    start: int
    end: int
    type: str
    value: str


@dataclass
class Record:
    id: str
    template: int
    text: str
    mood: str
    signals: list[str]
    entities: list[Entity] = field(default_factory=list)


def _values(r: random.Random) -> dict[str, str]:
    first, last = r.choice(FIRST), r.choice(LAST)
    first2, last2 = r.choice(FIRST), r.choice(LAST)
    town, pc = r.choice(UK_TOWNS)
    email_name = r.choice([f"{first}.{last}", f"{first[0]}{last}", f"{first}{r.randint(1, 99)}"])
    return {
        "NAME": f"{first} {last}",
        "NAME2": f"{first2} {last2}",
        "FIRST": first,
        "EMAIL": re.sub(r"[^a-z0-9.]", "", email_name.lower()) + "@example.com",
        "PHONE_US": g.generate_phone_us(r),
        "PHONE_UK": g.generate_phone_uk(r),
        "SSN": g.generate_ssn(r),
        "ROUTING": g.generate_routing(r),
        "NINO": g.generate_nino(r),
        "SORT": g.generate_sort_code(r),
        "CARD4": f"{r.randint(1000, 9999)}",
        "ACCT4": f"{r.randint(1000, 9999)}",
        "ADDR_US": f"{r.randint(10, 9800)} {r.choice(US_STREETS)}, {r.choice(US_CITIES)}",
        "ADDR_UK": f"{r.randint(1, 220)} {r.choice(UK_STREETS)}, {town} {pc}",
        "TERM": r.choice(TERMS),
        "EMP": f"EMP-{r.randint(0, 999999):06d}",
    }


def fill(template: str, values: dict[str, str]) -> tuple[str, list[Entity]]:
    out, ents, pos = [], [], 0
    for m in re.finditer(r"\{([A-Z_0-9]+)\}", template):
        out.append(template[pos : m.start()])
        start = sum(len(x) for x in out)
        v = values[m.group(1)]
        out.append(v)
        ents.append(Entity(start, start + len(v), SLOT_TYPE[m.group(1)], v))
        pos = m.end()
    out.append(template[pos:])
    return "".join(out), ents


def make_set(n: int = 300, seed: int = 11) -> list[Record]:
    r = random.Random(seed)
    recs = []
    for i in range(n):
        t = i % len(TEMPLATES)
        tpl, mood, signals = TEMPLATES[t]
        text, ents = fill(tpl, _values(r))
        recs.append(Record(f"m{i:04d}", t, text, mood, list(signals), ents))
    return recs
