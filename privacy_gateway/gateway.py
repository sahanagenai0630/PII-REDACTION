"""The component's public surface: hide private details before text reaches an LLM, put them back after.

    from privacy_gateway import Gateway, OpenAICompatible

    gw = Gateway()                                   # rules + the installed model pack
    r = gw.redact("Call Eleanor Whitfield on 07700 900123.")
    r.text                                           # "Call [NAME_1] on [PHONE_1]."
    gw.guard(r.text)                                 # raises EgressBlocked if an ID is still visible
    gw.restore(r.request_id, "I rang [NAME_1].").text

    llm = OpenAICompatible("https://llm.example/v1", "any-model", api_key_env="LLM_API_KEY")
    gw.chat([{"role": "user", "content": "..."}], llm).text      # the three steps in one call

Detectors
    "hybrid"  rules for IDs, the NER model for names, addresses and dates of birth (the evaluated system C).
              Needs a model pack; without one the Gateway refuses to start, it does not quietly drop to rules.
    "rules"   rules only (system A): no model, a few megabytes. Names and addresses are NOT found.
`checker=True` adds the optional second look at uncertain model detections by a local LLM (system D).
That LLM is sent the original text, so it must run inside your own network: it is the Ollama server
at OLLAMA_URL / OLLAMA_MODEL, and if it does not answer the detail simply stays masked.

Fail closed: a text the hold logic is unsure about is returned with `held=True`, and `chat` refuses
to send it (`Held`) unless told otherwise. The vault keeps each request's placeholder map encrypted;
without `vault_path` it lives in memory and is gone when the process ends.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from privacy_gateway.contracts.span import Lang, Span
from privacy_gateway.engine import llm as _llm
from privacy_gateway.engine import model as _model
from privacy_gateway.engine import tokenise as _tok
from privacy_gateway.engine.detect import detect, guess_lang
from privacy_gateway.engine.hold import decide
from privacy_gateway.engine.llm import EgressBlocked
from privacy_gateway.engine.vault import SqliteVault, Vault, _key_from_hex, open_vault
from privacy_gateway.llm_client import LLM, Message

__all__ = ["ChatReply", "Conversation", "EgressBlocked", "Gateway", "Held", "Redacted", "Restored", "UnknownRequest"]

_SYSTEMS = {"rules": "A", "hybrid": "C"}
SYSTEM_ROLES = ("system", "developer")


class Held(RuntimeError):
    """The text was masked, but the gateway is not sure everything private is hidden: a person should look."""

    def __init__(self, reasons: list[str], leftovers: list[str], request_id: str) -> None:
        super().__init__("held for review: " + ", ".join(reasons))
        self.reasons = reasons
        self.leftovers = leftovers
        self.request_id = request_id


class UnknownRequest(KeyError):
    """No placeholder map for this request id: never stored here, already forgotten, or expired."""


@dataclass(frozen=True)
class Redacted:
    text: str
    request_id: str
    spans: list[Span] = field(repr=False)
    placeholders: list[str] = field(repr=False)  # the placeholder of each span, in the same order
    held: bool
    hold_reasons: list[str]
    leftovers: list[str]
    lang: str


@dataclass(frozen=True)
class Restored:
    text: str
    restored: list[str]
    unrestored: list[str]  # in this request's map, absent from the text
    invented: list[str]  # placeholder-shaped, not in the map: left as written, never guessed
    ambiguous: list[str]  # no number, e.g. "[NAME]": could be anyone, never guessed


@dataclass(frozen=True)
class ChatReply:
    text: str
    request_id: str
    sent: list[Message] = field(repr=False)  # exactly what the LLM received
    raw_reply: str = field(repr=False)  # the LLM's reply before restoring
    restored: Restored = field(repr=False)


class Conversation:
    """Mask several texts that go to the LLM together, then store one placeholder map for all of them.

        conv = gw.conversation()
        masked = [conv.mask(t) for t in texts]     # [NAME_1] is the same person in every text
        request_id = conv.commit()                 # raises Held or EgressBlocked; nothing may be sent then
        ...
        gw.restore(request_id, reply)

    `Gateway.chat` and the HTTP server are built on this; use it directly for prompt shapes they do
    not cover (tool arguments, retrieved documents, several prompts in one batch).
    """

    def __init__(self, gateway: Gateway, lang: str | None = None) -> None:
        self._gw = gateway
        self._lang = lang
        self._scope = _tok.Scope()
        self._masked: list[str] = []
        self.hold_reasons: list[str] = []
        self.leftovers: list[str] = []
        self.count = 0  # private details masked so far, repeats included

    def mask(self, text: str, *, rules_only: bool = False) -> str:
        """Mask one text. `rules_only` is for instructions written by the developer (system prompts):
        IDs are still masked, but the name model is not run, because on instruction text it mistakes
        ordinary words for names and would rewrite the prompt."""
        if not text:
            return text
        language = Lang(self._lang) if self._lang else Lang(guess_lang(text))
        spans, _ = detect(text, "A" if rules_only else self._gw.system, language.value)
        red = _tok.redact(text, spans, self._scope)
        hold = decide(spans, red.redacted_text, language)
        self.hold_reasons.extend(r.value for r in hold.reasons if r.value not in self.hold_reasons)
        self.leftovers.extend(k for k in hold.leftovers if k not in self.leftovers)
        self.count += len(spans)
        self._masked.append(red.redacted_text)
        return red.redacted_text

    def commit(self, *, allow_held: bool = False) -> str:
        """Store the placeholder map and return its request id, after the hold and outgoing checks."""
        request_id = self._gw.vault.put(dict(self._scope.mapping))
        if self.hold_reasons and not allow_held:
            raise Held(self.hold_reasons, self.leftovers, request_id)
        try:
            for text in self._masked:
                self._gw.guard(text)
        except EgressBlocked:
            self._gw.forget(request_id)
            raise
        return request_id


class Gateway:
    def __init__(
        self,
        detector: str = "hybrid",
        *,
        model_pack: str | Path | None = None,
        checker: bool = False,
        vault: Vault | SqliteVault | None = None,
        vault_path: str | Path | None = None,
        vault_key: str | bytes | None = None,
        preload: bool = False,
    ) -> None:
        if detector not in _SYSTEMS:
            raise ValueError(f"detector must be 'hybrid' or 'rules', not {detector!r}")
        if checker and detector != "hybrid":
            raise ValueError("the checker LLM only applies to the hybrid detector")
        self.detector = detector
        self.system = "D" if checker else _SYSTEMS[detector]
        if detector == "hybrid":
            if model_pack is not None:
                _model.use_pack(model_pack)  # process-wide: one model is loaded per process
            _model.resolve_backend()  # raises ModelUnavailable now, not on the first request
            if preload:
                _model.get_model()
        if vault is not None:
            self.vault: Vault | SqliteVault = vault
        elif vault_path is not None:
            if vault_key is None:
                raise ValueError("vault_path needs vault_key (64 hex characters or 32 bytes)")
            key = _key_from_hex(vault_key) if isinstance(vault_key, str) else vault_key
            self.vault = SqliteVault(vault_path, key)
        else:
            self.vault = open_vault()  # VAULT_PATH + VAULT_KEY from the environment, else in memory
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- the three steps
    def redact(self, text: str, *, lang: str | None = None, request_id: str | None = None) -> Redacted:
        """Mask one text. `lang` is en, hi, hi-Latn, de, fr or es; guessed when left out."""
        language = Lang(lang) if lang else Lang(guess_lang(text))
        spans, _ = detect(text, self.system, language.value)
        red = _tok.redact(text, spans)
        hold = decide(spans, red.redacted_text, language)
        rid = self.vault.put(red.mapping, request_id)
        return Redacted(
            text=red.redacted_text,
            request_id=rid,
            spans=spans,
            placeholders=red.span_tokens,
            held=hold.held,
            hold_reasons=[r.value for r in hold.reasons],
            leftovers=hold.leftovers,
            lang=language.value,
        )

    def guard(self, text: str) -> None:
        """Last check on text about to leave: raises EgressBlocked if the rules still see an ID in it."""
        _llm.egress_guard(text)

    def restore(self, request_id: str, text: str) -> Restored:
        """Put the real values back into text that carries this request's placeholders."""
        mapping = self.vault.get(request_id)
        if mapping is None:
            raise UnknownRequest(request_id)
        r = _tok.restore(text, mapping)
        return Restored(r.restored_text, r.restored, r.unrestored, r.invented, r.ambiguous)

    def forget(self, request_id: str) -> None:
        """Delete this request's placeholder map now, without waiting for it to expire."""
        self.vault.delete(request_id)

    def conversation(self, *, lang: str | None = None) -> Conversation:
        """Several texts that travel together and share one placeholder numbering (see Conversation)."""
        return Conversation(self, lang)

    # ---------------------------------------------------------------- all three around one LLM call
    def chat(
        self,
        messages: list[Message],
        llm: LLM,
        *,
        lang: str | None = None,
        allow_held: bool = False,
        system_messages: str = "rules",
    ) -> ChatReply:
        """Mask every message, check them, call `llm` with the masked messages, restore its reply.

        One numbering is shared by the whole conversation, so [NAME_1] is the same person in every
        message. `llm` is an OpenAICompatible or any callable taking the messages and returning text.
        Message content must be text, or a list of parts in which only "text" parts carry content:
        images and files cannot be checked, so they are refused, not passed through.

        `system_messages="rules"` (default): messages with role "system" or "developer" are your own
        instructions, so only IDs are masked in them. Pass "full" if you put customer text there.
        """
        if system_messages not in ("rules", "full"):
            raise ValueError("system_messages must be 'rules' or 'full'")
        conv = self.conversation(lang=lang)
        sent: list[Message] = []

        for message in messages:
            own = system_messages == "rules" and message.get("role") in SYSTEM_ROLES

            def mask(text: str, own: bool = own) -> str:
                return conv.mask(text, rules_only=own)

            content: Any = message.get("content")
            if content is None or isinstance(content, str):
                sent.append({**message, "content": mask(content) if content else content})
                continue
            if not isinstance(content, list):
                raise TypeError("message content must be text or a list of parts")
            parts = []
            for part in content:
                if not (isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)):
                    raise TypeError("only text parts can be masked; images and files are refused")
                parts.append({**part, "text": mask(part["text"])})
            sent.append({**message, "content": parts})

        request_id = conv.commit(allow_held=allow_held)

        raw = llm(sent)
        return ChatReply(
            text=(restored := self.restore(request_id, raw)).text,
            request_id=request_id,
            sent=sent,
            raw_reply=raw,
            restored=restored,
        )
