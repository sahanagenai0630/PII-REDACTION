"""The checker LLM is sent original text, so it is only ever called on a local endpoint."""

from __future__ import annotations

import hashlib
import warnings
from typing import Any

import httpx
import pytest

from privacy_gateway.engine import escalate as esc
from privacy_gateway.engine.rules import RawSpan

EXCERPT = "I am <<<Asha Verma>>> and my order was late."
_VARS = ("PG_CHECKER_URL", "PG_CHECKER_MODEL", "PG_CHECKER_ALLOW_REMOTE", "OLLAMA_URL", "OLLAMA_MODEL")


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(esc, "OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(esc, "OLLAMA_MODEL", "qwen3.5:4b")
    monkeypatch.setattr(esc, "_LAST_OLLAMA", None)
    monkeypatch.setattr(esc, "_warned_remote", False)
    esc._cache.clear()


def _no_http(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("an HTTP call was made to an endpoint that should have been refused")

    monkeypatch.setattr(esc.httpx, "get", fail)
    monkeypatch.setattr(esc.httpx, "post", fail)


class _FakeOllama:
    """Stands in for httpx.get / httpx.post and records where the calls went."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, models: list[str], verdict: bool = True) -> None:
        self.urls: list[str] = []
        self.bodies: list[dict[str, Any]] = []
        self.models = models
        self.verdict = verdict
        monkeypatch.setattr(esc.httpx, "get", self.get)
        monkeypatch.setattr(esc.httpx, "post", self.post)

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        self.urls.append(url)
        assert kwargs.get("trust_env") is False
        return httpx.Response(200, json={"models": [{"name": m} for m in self.models]})

    def post(self, url: str, **kwargs: Any) -> httpx.Response:
        self.urls.append(url)
        self.bodies.append(kwargs["json"])
        assert kwargs.get("trust_env") is False  # no proxy from the environment
        content = '{"is_pii": %s, "type": "NAME"}' % ("true" if self.verdict else "false")
        return httpx.Response(200, json={"message": {"content": content}}, request=httpx.Request("POST", url))


# ---------------------------------------------------------------- the refusal
def test_a_remote_endpoint_is_refused_without_any_http_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PG_CHECKER_URL", "https://llm.example.com")
    _no_http(monkeypatch)
    with pytest.warns(RuntimeWarning, match="PG_CHECKER_URL") as caught:
        assert esc.ollama_judge(EXCERPT) is None
    assert esc.checker_status() == "refused_remote"
    message = str(caught[0].message)
    assert "Asha" not in message and "llm.example.com" not in message
    assert "PG_CHECKER_ALLOW_REMOTE" in message


def test_the_warning_is_given_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PG_CHECKER_URL", "https://llm.example.com")
    _no_http(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        for _ in range(5):
            assert esc.ollama_judge(EXCERPT) is None
            assert esc.checker_status() == "refused_remote"
    assert len(caught) == 1


def test_a_refused_endpoint_keeps_the_detail_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_URL", "https://llm.example.com")  # the legacy name is checked too
    monkeypatch.setattr(esc, "OLLAMA_URL", "https://llm.example.com")
    _no_http(monkeypatch)
    text = "Dear Customer Care team, I am Asha Verma."
    start = text.index("Customer Care")
    span = RawSpan(start, start + len("Customer Care"), "NAME", 0.6, "model")
    with pytest.warns(RuntimeWarning):
        assert esc.escalate(text, [span]) == [span]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434",
        "http://localhost:11434/",
        "http://[::1]:11434",
        "http://10.0.0.5:11434",
        "http://172.16.4.2:11434",
        "http://192.168.1.20:11434",
        "http://169.254.10.10:11434",
        "http://[fd12:3456::1]:11434",
        "http://ollama:11434",
        "http://ollama.internal:11434",
        "http://gpu-box.local:11434",
        "https://OLLAMA.Internal.",
    ],
)
def test_local_endpoints_are_allowed(url: str) -> None:
    assert esc.endpoint_is_local(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://llm.example.com",
        "https://api.example.com/v1",
        "http://8.8.8.8:11434",
        "http://172.32.0.1:11434",
        "http://[2001:db8::1]:11434",
        "http://[::ffff:8.8.8.8]:11434",
        "http://134744072",  # 8.8.8.8 written as one number
        "http://0x08080808",
        "http://127.1",  # short forms are not trusted
        "http://localhost.example.com",
        "http://ollama.internal.example.com",
        "http://user:pw@example.com@localhost",
        "http://example.com\\@localhost",
        "ftp://localhost",
        "localhost:11434",  # no scheme: httpx could not call it either
        "",
        "not a url",
    ],
)
def test_everything_else_is_refused(url: str) -> None:
    assert not esc.endpoint_is_local(url)


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:11434", "http://10.0.0.5:11434", "http://ollama", "http://ollama.internal"]
)
def test_the_judge_calls_a_local_endpoint(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("PG_CHECKER_URL", url)
    fake = _FakeOllama(monkeypatch, models=["qwen3.5:4b"])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert esc.ollama_judge(EXCERPT) is True
        assert esc.checker_status() == "ready"
    assert fake.urls[:2] == [f"{url}/api/tags", f"{url}/api/chat"]
    assert EXCERPT in fake.bodies[0]["messages"][0]["content"]


def test_allow_remote_lets_a_remote_host_through(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PG_CHECKER_URL", "https://llm.example.com")
    monkeypatch.setenv("PG_CHECKER_ALLOW_REMOTE", "true")
    fake = _FakeOllama(monkeypatch, models=["qwen3.5:4b"], verdict=False)
    assert esc.ollama_judge(EXCERPT) is False
    assert esc.checker_status() == "ready"
    assert all(u.startswith("https://llm.example.com/") for u in fake.urls)
    monkeypatch.setenv("PG_CHECKER_ALLOW_REMOTE", "yes")  # only the word true counts
    _no_http(monkeypatch)
    with pytest.warns(RuntimeWarning):
        assert esc.ollama_judge(EXCERPT) is None


# ---------------------------------------------------------------- settings and status
def test_pg_checker_names_win_over_the_ollama_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(esc, "OLLAMA_URL", "http://10.9.9.9:11434")
    monkeypatch.setattr(esc, "OLLAMA_MODEL", "qwen3.5:2b")
    fake = _FakeOllama(monkeypatch, models=["qwen3.5:2b", "local-checker:1"])
    assert esc.ollama_judge(EXCERPT) is True
    assert fake.urls[-1] == "http://10.9.9.9:11434/api/chat" and fake.bodies[-1]["model"] == "qwen3.5:2b"
    monkeypatch.setenv("PG_CHECKER_URL", "http://ollama:11434/")
    monkeypatch.setenv("PG_CHECKER_MODEL", "local-checker:1")
    assert esc.ollama_judge(EXCERPT) is True
    assert fake.urls[-1] == "http://ollama:11434/api/chat" and fake.bodies[-1]["model"] == "local-checker:1"


def test_checker_status_words(monkeypatch: pytest.MonkeyPatch) -> None:
    _FakeOllama(monkeypatch, models=["qwen3.5:2b"])  # not the configured model, but an allowed fallback
    assert esc.checker_status() == "ready"
    _FakeOllama(monkeypatch, models=["another-family:7b"])
    assert esc.checker_status() == "no_model"

    def down(url: str, **kwargs: Any) -> httpx.Response:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(esc.httpx, "get", down)
    assert esc.checker_status() == "unreachable"
    assert esc.ollama_judge(EXCERPT) is None


def test_a_broken_answer_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeOllama(monkeypatch, models=["qwen3.5:4b"])

    def garbage(url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(200, json={"message": {"content": "maybe"}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(esc.httpx, "post", garbage)
    assert esc.ollama_judge(EXCERPT) is None
    assert fake.urls  # the status call was made; only the answer was unusable


# ---------------------------------------------------------------- the cache
def _uncertain(text: str, value: str) -> RawSpan:
    start = text.index(value)
    return RawSpan(start, start + len(value), "NAME", 0.6, "model")


def test_the_cache_never_holds_excerpt_text() -> None:
    text = "Dear Customer Care team, I am Asha Verma and my order was late."
    asked: list[str] = []

    def judge(excerpt: str) -> bool:
        asked.append(excerpt)
        return True

    spans = [_uncertain(text, "Asha Verma")]
    esc.escalate(text, spans, judge)
    esc.escalate(text, spans, judge)
    assert len(asked) == 1  # the second time the verdict came from the cache
    assert len(esc._cache) == 1
    for key in esc._cache:
        assert isinstance(key, str) and len(key) == 64 and int(key, 16) >= 0
        assert "Asha" not in key and "Verma" not in key
        assert key != hashlib.sha256(asked[0].encode()).hexdigest()  # salted: not a plain lookup of the text
    assert "Asha" not in repr(esc._cache)


def test_the_cache_is_bounded_and_drops_the_least_recently_used() -> None:
    asked: list[str] = []

    def judge(excerpt: str) -> bool:
        asked.append(excerpt)
        return True

    def ask(i: int) -> None:
        text = f"Ticket {i}: I am Asha Verma."
        esc.escalate(text, [_uncertain(text, "Asha Verma")], judge)

    for i in range(esc.CACHE_MAX):
        ask(i)
    assert len(esc._cache) == esc.CACHE_MAX == 2048
    ask(0)  # used again, so it is now the most recent
    for i in range(esc.CACHE_MAX, esc.CACHE_MAX + 500):
        ask(i)
        assert len(esc._cache) <= 2048
    before = len(asked)
    ask(0)
    assert len(asked) == before  # still cached
    ask(1)
    assert len(asked) == before + 1  # dropped long ago, asked again
