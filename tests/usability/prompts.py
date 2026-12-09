"""Sixty made-up chat and agent prompts for measuring how often the gateway holds ordinary traffic.

CLEAN: 40 prompts with no personal data. A hold on one of these is a false alarm: the prompt is kept
back although there was nothing to protect. They are the kind of thing people and agents send to an
LLM: questions, code, tool results with timestamps, order and ticket numbers, a few short prompts in
other languages.

PERSONAL: 20 prompts that do carry personal data. Every value is invented (example.com addresses,
made-up names and numbers). Each lists the exact strings that must never be both visible in the masked
text and let through without a hold, in two groups:

- `secrets`: structured values (numbers, emails, dates of birth). Both detectors must cover these.
- `names`: names and street addresses. The hybrid detector must cover these. The rules detector finds a
  name only after a cue ("my name is", "Mr"), so under "rules" some of these stay visible; the test
  pins down exactly which, and docs/component/chat-profile.md says so.

Nothing here comes from a real person or a real system.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Prompt:
    id: str
    text: str
    secrets: tuple[str, ...] = ()
    names: tuple[str, ...] = ()

    @property
    def personal(self) -> bool:
        return bool(self.secrets or self.names)


CLEAN: tuple[Prompt, ...] = (
    Prompt("c01", "Write a haiku about spring."),
    Prompt("c02", "Explain the difference between a list and a tuple in Python."),
    Prompt("c03", "Summarise the main causes of the French Revolution in five bullet points."),
    Prompt("c04", "What is the capital of Australia?"),
    Prompt("c05", "Today is 2026-12-07. How many days are left until the end of the year?"),
    Prompt(
        "c06", "The build started at 2026-12-07 14:30:00 and finished at 2026-12-07 14:42:19. How long did it take?"
    ),
    Prompt("c07", 'Tool result: {"status": "ok", "updated_at": "2026-11-30T09:15:42Z", "items": 3}. Summarise it.'),
    Prompt("c08", "Order ORD-20261207 has not shipped yet. Draft a short apology to the customer."),
    Prompt("c09", "Invoice INV-2026-000184 is overdue. Write a polite reminder."),
    Prompt("c10", "Ticket TKT-88213455 was reopened twice. Suggest three possible root causes."),
    Prompt("c11", "Translate 'good morning, how are you?' into German and Spanish."),
    Prompt("c12", "Rewrite this sentence to be more formal: we can't make it to the meeting."),
    Prompt("c13", "Give me a regular expression that matches a UK postcode."),
    Prompt("c14", "Why does my Docker build fail with exit code 137?"),
    Prompt("c15", "Explain this to users who have never used a terminal."),
    Prompt("c16", "The team wants a retro agenda for Friday. Keep it to 45 minutes."),
    Prompt("c17", "Write a welcome email for new students joining the course."),
    Prompt("c18", "A class of 30 students needs 4 pencils each. How many boxes of 12 do we buy?"),
    Prompt("c19", "Convert 72 degrees Fahrenheit to Celsius and show the formula."),
    Prompt("c20", "Compare PostgreSQL and SQLite for an app with about 500 users."),
    Prompt("c21", "Refactor this: for i in range(len(items)): print(items[i])"),
    Prompt("c22", "What does HTTP status 429 mean and how should a client react?"),
    Prompt("c23", "Our release v2.14.3 is planned for 2027-01-15. Draft the announcement."),
    Prompt("c24", "Schreibe eine kurze Einladung zum Sommerfest der Firma."),
    Prompt("c25", "Écris un court poème sur la mer."),
    Prompt("c26", "Escribe una receta sencilla de tortilla de patatas."),
    Prompt("c27", "Mujhe ek chhoti si kahani sunao."),
    Prompt("c28", "List three advantages of unit tests for a developer who is new to testing."),
    Prompt("c29", "The customer says the app crashes on start. What should support ask first?"),
    Prompt("c30", "Log line: 2026-12-06 23:59:58 WARN cache miss ratio 0.42. Is that a problem?"),
    Prompt("c31", "Batch 20261207 failed validation. What are the usual reasons for a failed batch?"),
    Prompt("c32", "Transaction reference 448120996312 was declined. Write a neutral status message."),
    Prompt("c33", "Explain what a mutex is, with an example in Go."),
    Prompt("c34", "Plan a three-day trip to Lisbon for people who like food and museums."),
    Prompt("c35", "What should the address field of a signup form validate?"),
    Prompt("c36", "Write a SQL query that returns the ten most recent orders per region."),
    Prompt("c37", "Shipment REF-2026-11873 left the warehouse on 2026-12-01. When does a 5-day delivery arrive?"),
    Prompt("c38", "Summarise: the meeting moved from Tuesday to Thursday, the budget stays at 12,500 EUR."),
    Prompt("c39", "Give me five names for a coffee shop next to a bookshop."),
    Prompt("c40", "Is 1,000,003 a prime number? Explain how you would check."),
)

PERSONAL: tuple[Prompt, ...] = (
    Prompt(
        "p01",
        "Draft a reply to Eleanor Whitfield, her email is eleanor.whitfield@example.com.",
        ("eleanor.whitfield@example.com",),
        ("Eleanor Whitfield",),
    ),
    Prompt(
        "p02",
        "My name is Rajesh Kumar and my PAN is AKRPK4821M. Is my return filed?",
        ("AKRPK4821M",),
        ("Rajesh Kumar",),
    ),
    Prompt(
        "p03",
        "Please call Meera Krishnan on +91 98450 12763 about her claim CLM-2025-004817.",
        ("98450 12763", "CLM-2025-004817"),
        ("Meera Krishnan",),
    ),
    Prompt(
        "p04",
        "Bonjour, je m'appelle Claire Dubois, mon téléphone est le 06 12 34 56 78 et mon IBAN est "
        "FR76 3000 6000 0112 3456 7890 189.",
        ("06 12 34 56 78", "FR76 3000 6000 0112 3456 7890 189"),
        ("Claire Dubois",),
    ),
    Prompt(
        "p05",
        "Hallo, ich heiße Lukas Brandt, meine Telefonnummer ist 0151 23456789 und meine IBAN lautet "
        "DE89 3704 0044 0532 0130 00.",
        ("0151 23456789", "DE89 3704 0044 0532 0130 00"),
        ("Lukas Brandt",),
    ),
    Prompt(
        "p06",
        "Update the shipping address to 14 Lake View Road, Pune 411001 for order ORD-20261207.",
        (),
        ("14 Lake View Road", "411001"),
    ),
    Prompt(
        "p07",
        "Card 4111 1111 1111 1111 was charged twice on 2026-12-01. Write a complaint.",
        ("4111 1111 1111 1111",),
    ),
    Prompt(
        "p08",
        "My Aadhaar is 2345 6789 0124 and my mobile is 9845012763. Fill in the KYC form.",
        ("2345 6789 0124", "9845012763"),
    ),
    Prompt(
        "p09",
        "Send the refund to UPI meera.k@okaxis and confirm by email to meera.k@example.org.",
        ("meera.k@okaxis", "meera.k@example.org"),
    ),
    Prompt(
        "p10",
        "Customer Thomas Becker was born 03.04.1988 and asks why his premium went up.",
        ("03.04.1988",),
        ("Thomas Becker",),
    ),
    Prompt(
        "p11",
        "Summarise this note: Dr Anita Desai saw the patient on 2026-11-20; follow-up is due in two weeks.",
        (),
        ("Anita Desai",),
    ),
    Prompt(
        "p12",
        "Me llamo Lucía Fernández, mi DNI es 12345678Z y mi teléfono es 612 345 678.",
        ("12345678Z", "612 345 678"),
        ("Lucía Fernández",),
    ),
    Prompt(
        "p13",
        "Policy POL-IN-2024-0081234 belongs to Sunita Rao. Draft a renewal reminder.",
        ("POL-IN-2024-0081234",),
        ("Sunita Rao",),
    ),
    Prompt(
        "p14",
        "Please transfer 500 EUR from account number 50100234567891 to my savings.",
        ("50100234567891",),
    ),
    Prompt(
        "p15",
        "My SSN is 536-90-4399 and I was told my tax refund is delayed. What can I do?",
        ("536-90-4399",),
    ),
    Prompt(
        "p16",
        "Mera naam Arjun Mehta hai aur mera mobile 98765 43210 hai, kripya callback karein.",
        ("98765 43210",),
        ("Arjun Mehta",),
    ),
    Prompt(
        "p17",
        'Tool result: {"customer": "Priya Nair", "email": "priya.nair@example.com", '
        '"created": "2026-12-07T08:00:00Z"}. Write a welcome message.',
        ("priya.nair@example.com",),
        ("Priya Nair",),
    ),
    Prompt(
        "p18",
        "Forward the contract to Mr Daniel Okafor at 221 Baker Lane, Leeds and copy daniel.okafor@example.net.",
        ("daniel.okafor@example.net",),
        ("Daniel Okafor", "221 Baker Lane"),
    ),
    Prompt(
        "p19",
        "IFSC HDFC0001234, account 123456789012, holder Kavita Joshi. Check the transfer status.",
        ("HDFC0001234", "123456789012"),
        ("Kavita Joshi",),
    ),
    Prompt(
        "p20",
        "Born 1988-04-03, passport A12345678: can this traveller renew online?",
        ("1988-04-03", "A12345678"),
    ),
)

ALL: tuple[Prompt, ...] = CLEAN + PERSONAL
