"""The LangChain adapter. The import checks always run; the adapter tests need langchain-core."""

from __future__ import annotations

import asyncio
import importlib.util
import subprocess
import sys
from typing import Any

import pytest

HAVE_LANGCHAIN = importlib.util.find_spec("langchain_core") is not None
needs_langchain = pytest.mark.skipif(not HAVE_LANGCHAIN, reason="langchain-core is not installed")

EMAIL = "asha.verma@example.test"
PAN = "AKRPK4821M"
QUESTION = f"My email is {EMAIL} and my PAN is {PAN}."


def test_importing_the_package_pulls_in_neither_langchain_nor_numpy() -> None:
    code = (
        "import sys\n"
        "import privacy_gateway\n"
        "import privacy_gateway.integrations\n"
        "import privacy_gateway.aio, privacy_gateway.streaming, privacy_gateway.llm_client\n"
        "bad = sorted(m for m in sys.modules if m.split('.')[0] in ('langchain', 'langchain_core', 'numpy'))\n"
        "print(bad)\n"
        "sys.exit(1 if bad else 0)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.skipif(HAVE_LANGCHAIN, reason="langchain-core is installed")
def test_without_langchain_the_adapter_says_what_to_install() -> None:
    with pytest.raises(ImportError, match="langchain-core"):
        importlib.import_module("privacy_gateway.integrations.langchain")


def _setup() -> tuple[Any, Any, list[Any]]:
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from privacy_gateway.gateway import Gateway
    from privacy_gateway.integrations.langchain import protect

    seen: list[Any] = []

    def model(messages: list[Any]) -> Any:
        seen.append(messages)
        return AIMessage(content="We will write to [EMAIL_1] about [PAN_1].")

    async def amodel(messages: list[Any]) -> Any:
        return model(messages)

    return protect, (Gateway("rules"), RunnableLambda(model, afunc=amodel)), seen


def _sent_text(seen: list[Any]) -> str:
    return " ".join(str(m.content) for call in seen for m in call)


@needs_langchain
def test_the_model_receives_placeholders_and_the_caller_the_restored_text() -> None:
    from langchain_core.messages import HumanMessage, SystemMessage

    protect, (gw, model), seen = _setup()
    safe = protect(model, gw)
    out = safe.invoke([SystemMessage(content="Answer briefly."), HumanMessage(content=QUESTION)])
    assert out == f"We will write to {EMAIL} about {PAN}."
    sent = _sent_text(seen)
    assert EMAIL not in sent and PAN not in sent and "[EMAIL_1]" in sent and "[PAN_1]" in sent
    assert [m.type for m in seen[0]] == ["system", "human"]


@needs_langchain
def test_text_tuples_prompt_values_and_content_parts_are_accepted() -> None:
    from langchain_core.messages import HumanMessage
    from langchain_core.prompts import ChatPromptTemplate

    protect, (gw, model), seen = _setup()
    safe = protect(model, gw, lang="en")
    expected = f"We will write to {EMAIL} about {PAN}."
    assert safe.invoke(QUESTION) == expected
    assert safe.invoke([("user", QUESTION)]) == expected
    assert safe.invoke([HumanMessage(content=[{"type": "text", "text": QUESTION}, "and thank you"])]) == expected
    chain = ChatPromptTemplate.from_messages([("system", "Answer briefly."), ("user", "{q}")]) | safe
    assert chain.invoke({"q": QUESTION}) == expected
    assert len(seen) == 4
    sent = _sent_text(seen)
    assert EMAIL not in sent and PAN not in sent


@needs_langchain
def test_ainvoke_masks_and_restores() -> None:
    protect, (gw, model), seen = _setup()
    safe = protect(model, gw)
    out = asyncio.run(safe.ainvoke([("user", QUESTION)]))
    assert out == f"We will write to {EMAIL} about {PAN}."
    assert EMAIL not in _sent_text(seen)


@needs_langchain
def test_what_cannot_be_masked_is_refused_before_the_model_is_called() -> None:
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    protect, (gw, model), seen = _setup()
    safe = protect(model, gw)
    call = {"name": "lookup", "args": {"email": EMAIL}, "id": "call_1"}
    with pytest.raises(TypeError, match="tool calls"):
        safe.invoke([HumanMessage(content=QUESTION), AIMessage(content="", tool_calls=[call])])
    with pytest.raises(TypeError, match="refused"):
        safe.invoke([ToolMessage(content=EMAIL, tool_call_id="call_1")])
    with pytest.raises(TypeError):
        safe.invoke([HumanMessage(content=[{"type": "image_url", "image_url": {"url": "https://example.test/a.png"}}])])
    with pytest.raises(TypeError):
        safe.invoke({"question": QUESTION})
    assert seen == []
    with pytest.raises(TypeError):
        protect(lambda messages: "x", gw)
    with pytest.raises(TypeError):
        protect(model, object())


@needs_langchain
def test_names_and_extra_fields_are_not_sent_on() -> None:
    from langchain_core.messages import HumanMessage

    protect, (gw, model), seen = _setup()
    protect(model, gw).invoke([HumanMessage(content=QUESTION, name="Asha Verma", additional_kwargs={"note": EMAIL})])
    (sent,) = seen[0]
    assert sent.name is None and sent.additional_kwargs == {}


@needs_langchain
def test_an_id_the_gateway_cannot_hide_blocks_the_call() -> None:
    from privacy_gateway.gateway import EgressBlocked, Gateway

    protect, (_, model), seen = _setup()

    class Leaky(Gateway):
        def guard(self, text: str) -> None:  # stands in for any outgoing-check failure
            raise EgressBlocked(["EMAIL"])

    with pytest.raises(EgressBlocked):
        protect(model, Leaky("rules")).invoke(QUESTION)
    assert seen == []
