"""StreamRestorer: a reply fed in pieces restores to the same text as the reply restored whole."""

from __future__ import annotations

import random

import pytest

from privacy_gateway.gateway import Gateway
from privacy_gateway.streaming import StreamRestorer

# Made-up values. The map is stored directly so the test controls every placeholder.
MAP = {
    "[NAME_1]": "Asha Verma",
    "[NAME_2]": "Rohit Nair",
    "[PHONE_1]": "+91 98450 12763",
    "[EMAIL_1]": "asha.verma@example.test",
    "[ACCT_1]": "000111222333",
}

REPLIES = [
    "Dear [NAME_1], we will call [PHONE_1] today. Regards, [NAME_2]",
    "Hello NAME_1, your email EMAIL_1 is on file, and so is ACCT_1.",
    "Lower case [name_1] and (NAME-1) and { PHONE 1 } and <EMAIL_1> and [ NAME_2 ].",
    "Markdown: Dear \\[NAME\\_1\\], call [PHONE\\_1] or write to EMAIL\\_1.",
    "Hi [NAME], the items [NAME_7] and [ORDER_2] were noted for [NAME_1].",
    "x[NAME_1]y NAME_12345 ANAME_1 NAME_1a [NAME_1 [PHONE_1] (see NAME_1) a < b and c > d [ NAME_1 ]",
    "नमस्ते [NAME_1] जी, फ़ोन [PHONE_1] पर बात होगी। 中NAME_1文 NAME_1。",
    "Path C:\\Users\\NAME_1\\Documents\\letters and a hash 0123456789abcdef_NAME_1 end.",
    "[NAME_1][NAME_2](PHONE_1){EMAIL_1}NAME_1 NAME_2",
    "",
]

LONG_RUNS = [
    "A" * 150 + "NAME_1 then " + "b" * 90 + "NAME_1" + "7" * 80 + " NAME_1",
    "C:\\Users\\NAME_1\\" + "dir\\" * 30 + "NAME\\_1\\" + "x" * 120 + "\\NAME_2\\end [NAME_1]",
    "NAME_1" + "Z" * 200 + " " + "q" * 70 + "\\[NAME_1] " + "_" * 100 + "NAME_1",
]


@pytest.fixture(scope="module")
def gw() -> Gateway:
    return Gateway("rules")


@pytest.fixture()
def rid(gw: Gateway) -> str:
    return gw.vault.put(dict(MAP))


def _stream(gw: Gateway, rid: str, chunks: list[str]) -> tuple[str, StreamRestorer]:
    restorer = StreamRestorer(gw, rid)
    out = "".join(restorer.feed(c) for c in chunks)
    return out + restorer.flush(), restorer


@pytest.mark.parametrize("reply", REPLIES)
def test_every_split_position_gives_the_whole_restore(gw: Gateway, rid: str, reply: str) -> None:
    whole = gw.restore(rid, reply)
    for cut in range(len(reply) + 1):
        text, restorer = _stream(gw, rid, [reply[:cut], reply[cut:]])
        assert text == whole.text, f"split at {cut}"
        assert restorer.restored == sorted(whole.restored), f"split at {cut}"


@pytest.mark.parametrize("reply", REPLIES + LONG_RUNS)
def test_one_character_at_a_time_and_random_chunks(gw: Gateway, rid: str, reply: str) -> None:
    whole = gw.restore(rid, reply).text
    assert _stream(gw, rid, list(reply))[0] == whole
    rng = random.Random(20261207)
    for _ in range(60):
        chunks, pos = [], 0
        while pos < len(reply):
            step = rng.choice((1, 2, 3, 5, 8, 13, 40, 90))
            chunks.append(reply[pos : pos + step])
            pos += step
        assert _stream(gw, rid, chunks)[0] == whole, chunks


@pytest.mark.parametrize("reply", LONG_RUNS)
def test_long_unbroken_runs_split_anywhere(gw: Gateway, rid: str, reply: str) -> None:
    whole = gw.restore(rid, reply).text
    for cut in range(0, len(reply) + 1):
        assert _stream(gw, rid, [reply[:cut], reply[cut:]])[0] == whole, f"split at {cut}"


def test_invented_and_ambiguous_are_collected(gw: Gateway, rid: str) -> None:
    reply = "Hi [NAME], the items [NAME_7] and [ORDER_2] were noted for [NAME_1]."
    whole = gw.restore(rid, reply)
    text, restorer = _stream(gw, rid, list(reply))
    assert text == whole.text
    assert restorer.restored == ["[NAME_1]"]
    assert restorer.invented == sorted(whole.invented) and "[NAME_7]" in restorer.invented
    assert restorer.ambiguous == ["[NAME]"]


def test_a_placeholder_is_held_until_it_is_complete(gw: Gateway, rid: str) -> None:
    restorer = StreamRestorer(gw, rid)
    assert restorer.feed("Dear [NA") == "Dear "
    assert restorer.pending == 3
    assert restorer.feed("ME_") == ""
    assert restorer.feed("1], hello") == "Asha Verma, "  # "hello" may still grow into a placeholder
    assert restorer.flush() == "hello"
    # the real value never appears before the placeholder is whole, and no half placeholder is emitted
    restorer = StreamRestorer(gw, rid)
    seen = [restorer.feed(c) for c in "Call PHONE_1 now"]
    assert "".join(seen) + restorer.flush() == "Call +91 98450 12763 now"
    assert all("PHONE" not in piece for piece in seen)


def test_an_unclosed_bracket_is_released_after_max_pending(gw: Gateway, rid: str) -> None:
    restorer = StreamRestorer(gw, rid, max_pending=64)
    assert restorer.feed("[") == ""
    emitted = ""
    fed = "["
    for _ in range(30):
        emitted += restorer.feed("word ")
        fed += "word "
        assert restorer.pending <= 64 + 1
    assert emitted.startswith("[word word ")  # the bracket was let go once it could not be a placeholder
    assert len(fed) - len(emitted) <= 64
    assert emitted + restorer.flush() == fed


def test_pending_never_grows_without_limit(gw: Gateway, rid: str) -> None:
    restorer = StreamRestorer(gw, rid)
    for piece in ("A" * 500, "\\" * 500, "[" * 500, "[ " * 300, "NAME_" * 200, "a\\_" * 300):
        restorer.feed(piece)
        assert restorer.pending <= 64 + 2


def test_small_max_pending_and_use_after_flush_are_refused(gw: Gateway, rid: str) -> None:
    with pytest.raises(ValueError, match="max_pending"):
        StreamRestorer(gw, rid, max_pending=8)
    restorer = StreamRestorer(gw, rid)
    restorer.flush()
    with pytest.raises(RuntimeError):
        restorer.feed("more")


def test_unknown_request_is_reported(gw: Gateway) -> None:
    restorer = StreamRestorer(gw, "no-such-request")
    with pytest.raises(KeyError):
        restorer.feed("Dear [NAME_1], hello. ")
