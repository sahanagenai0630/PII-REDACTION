"""Masking and restoring chat messages: one set of rules for `Gateway.chat` and the HTTP service.

A chat message is more than its `content`. Tool-call arguments, the `name` field and any field a
provider adds later also travel to the LLM, and each one can carry a private detail. So an outgoing
message is never copied: it is rebuilt from a short list of fields this module knows how to check.

    role                must be a short identifier ("user", "assistant", "tool", ...)
    content             text, None, or a list of text parts; each part is rebuilt as {type, text}
    tool_calls          each call rebuilt as {id, type, function: {name, arguments}}; arguments is JSON in a string
    function_call       the older single-call form: {name, arguments}
    name                a short identifier; refused if a detector finds a private detail in it
    tool_call_id, id    short identifiers issued by the LLM; refused if an ID is visible in them
    refusal, reasoning_content, reasoning   text, masked like content

Anything else is refused with `UnsupportedMessage`: an unknown field that carries something, an
image, audio or file part, tool arguments that are not a string. Refusing is the fail-closed choice.
A field this module cannot read is a field it cannot check, and dropping it silently would change
what the caller asked for. The one exception is an unknown field that carries nothing (null, "", []
or {}): providers put such fields on the assistant messages they return ("annotations": [],
"audio": null), clients send them back as history, and leaving an empty field out loses nothing.

Inside tool arguments all string values of one arguments object are masked together, in one detector
run. Each value is read with its key in front ("customer name: Rajesh Kumar"), which is how the
detector finds a bare name. Up to ARGUMENT_SINGLES short values in which that run found nothing are
then read once more on their own, because a single word such as a surname is what the joint run
misses most often. Dictionary keys and numbers are masked with the rules only: they are almost
always schema names and plain figures, and the name model would rewrite them. A number that is
masked becomes a placeholder string and comes back from `restore_json_text` as a string, not a number.

Identifiers go out as written, so they are checked, not masked:

- `name` on a "tool" or "function" message, and a function name: the rules must find nothing.
- `name` on any other message may be a participant: the conversation's detector must find nothing
  either. Common role words ("supervisor", "researcher", "user_proxy") are accepted without asking
  the name model, which mistakes some of them for a person. Any other word the model objects to can
  be allowed with `Policy(allow=...)` (PG_ALLOW_VALUES in the service).
- `tool_call_id` and `tool_calls[].id` are issued by the LLM and cannot be renamed by the caller.
  Only the ID rules read them (no address or name rules: a random id often has six digits in a row).
  An id that is a UUID or a long hexadecimal string, with or without a word prefix such as
  "chatcmpl-tool-", is accepted as it is: one in a few hundred random ids of that kind contains
  digits that pass for a phone or an Aadhaar number, and refusing it would stop the conversation
  for good. `guard_payload` leaves the same ids out for the same reason.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from privacy_gateway.errors import PrivacyGatewayError

if TYPE_CHECKING:
    from privacy_gateway.gateway import Conversation, Gateway

__all__ = [
    "ARGUMENT_SINGLES",
    "MESSAGE_KEYS",
    "SYSTEM_ROLES",
    "UnsupportedMessage",
    "check_identifier",
    "guard_payload",
    "mask_json_text",
    "mask_message",
    "restore_json_text",
]

MESSAGE_KEYS = (
    "role",
    "content",
    "tool_calls",
    "function_call",
    "tool_call_id",
    "name",
    "refusal",
    "reasoning_content",
    "reasoning",
)
SYSTEM_ROLES = ("system", "developer")
# Roles whose `name` is a function name, not a participant's name.
_FUNCTION_ROLES = ("tool", "function")
_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_SEPARATORS = re.compile(r"[_.:-]+")
# An id the LLM or a tool runner made up: optional word prefixes, then a UUID or 24 to 64 hex characters.
_OPAQUE_ID = re.compile(
    r"(?:[A-Za-z]+[_.:-])*([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{24,64})", re.I
)
_HEX_LETTER = re.compile(r"[a-f]", re.I)
_ID_KEYS = ("id", "tool_call_id")
# Tool arguments: how many short values may get a detector run of their own after the joint run
# (`Conversation.mask_many`). One arguments object therefore costs at most this many runs plus one.
ARGUMENT_SINGLES = 4
# Words that name a role in a multi-agent conversation, not a person. A participant `name` made only
# of these words and numbers is not shown to the name model.
_ROLE_WORDS = frozenset(
    """
    admin administrator adviser advisor agent ai analyst approver architect assistant auditor billing bot browser
    candidate chat checker client coach code coder consultant coordinator critic customer designer developer
    director dispatcher doctor editor engineer evaluator executor expert file function group guest helper host human
    interviewer judge lawyer lead manager math member mentor moderator narrator nurse operator orchestrator owner
    planner player product programmer proxy refund reporter requester research researcher responder retriever
    reviewer router sales scientist scraper search searcher service speaker specialist student summariser summarizer
    supervisor support surfer system teacher team tester tool translator triage tutor user validator verifier web
    worker writer
    """.split()
)


class UnsupportedMessage(TypeError, PrivacyGatewayError):
    """A message cannot be checked, so it is refused. Nothing was sent.

    `code` is "bad_request" (the message is not shaped like a chat message) or "unsupported_content"
    (it is, but it carries something that cannot be masked or checked). The text of the error names
    the field and the rule, never the content.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _bad(message: str) -> UnsupportedMessage:
    return UnsupportedMessage("bad_request", message)


def _unsupported(message: str) -> UnsupportedMessage:
    return UnsupportedMessage("unsupported_content", message)


def _is_opaque_id(value: str) -> bool:
    """A UUID or long hex string (after word prefixes) with at least one letter in it: a made-up id."""
    m = _OPAQUE_ID.fullmatch(value)
    return m is not None and _HEX_LETTER.search(m.group(1)) is not None


def _role_words(spaced: str) -> bool:
    """True when every word is a role word or a number ("user proxy", "agent 2")."""
    words = spaced.casefold().split()
    return bool(words) and all(w in _ROLE_WORDS or w.isdigit() for w in words)


def _identifier(conv: Conversation, value: Any, field: str, *, person: bool = False) -> str:
    """An identifier goes out as written, so it must be short, plain, and free of private details.

    It cannot be replaced by a placeholder (the LLM and the tool runner match on it), which is why a
    finding means refusal. With `person` the value may be a participant's name, so the conversation's
    full detector also reads it with the separators turned into spaces, unless it is made of role
    words only.
    """
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise _bad(f"{field} must be 1 to 128 characters from letters, digits and _ . : -")
    spaced = _SEPARATORS.sub(" ", value).strip()
    found = conv.finds(value) or (spaced != value and conv.finds(spaced))
    if not found and person and spaced and not _role_words(spaced):
        found = conv.finds(spaced, rules_only=False)
    if found:
        hint = (
            " (a participant name the detector takes for a person can be allowed with Policy.allow)" if person else ""
        )
        raise _unsupported(f"{field} looks like it holds a private detail, so the message is refused{hint}")
    return value


def check_identifier(conv: Conversation, value: Any, field: str) -> str:
    """Return `value` if it may go out as written as a function or schema name, else raise.

    The check `mask_message` applies to a function name, for names that travel outside the messages
    (the `tools` list of a chat request). `field` names the place in the error; the value is never
    quoted.
    """
    return _identifier(conv, value, field)


def _call_id(conv: Conversation, value: Any, field: str) -> str:
    """An id issued by the LLM: it goes out as written and the caller cannot choose another.

    Only the ID rules read it, on the value as written. The address and name rules are for prose: a
    random id often has six digits in a row, which they read as a postcode. A UUID or long hex id is
    accepted without a check (see the module text).
    """
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise _bad(f"{field} must be 1 to 128 characters from letters, digits and _ . : -")
    if not _is_opaque_id(value) and conv.finds_id(value):
        raise _unsupported(f"{field} looks like it holds a private detail, so the message is refused")
    return value


def _text(conv: Conversation, value: Any, field: str, own: bool) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _bad(f"{field} must be text")
    return conv.mask(value, rules_only=own) if value else value


def _content(conv: Conversation, content: Any, own: bool) -> Any:
    if content is None or isinstance(content, str):
        return _text(conv, content, "content", own)
    if not isinstance(content, list):
        raise _bad("message content must be text or a list of text parts")
    parts = []
    for part in content:
        if not (isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)):
            raise _unsupported("only text parts can be masked; images, audio and files are refused")
        parts.append({"type": "text", "text": conv.mask(part["text"], rules_only=own) if part["text"] else ""})
    return parts


def _function(conv: Conversation, fn: Any, field: str, own: bool) -> dict[str, Any]:
    if not isinstance(fn, dict):
        raise _bad(f"{field} must be an object with a name and arguments")
    arguments = fn.get("arguments", "")
    if not isinstance(arguments, str):
        # An object would have to be re-serialised by a client we do not control: refuse it.
        raise _unsupported(f"{field}.arguments must be a JSON string; an object cannot be checked and is refused")
    return {
        "name": _identifier(conv, fn.get("name"), f"{field}.name"),
        "arguments": mask_json_text(conv, arguments, rules_only=own),
    }


def _tool_calls(conv: Conversation, calls: Any, own: bool) -> list[dict[str, Any]] | None:
    if calls is None:
        return None
    if not isinstance(calls, list):
        raise _bad("tool_calls must be a list")
    out = []
    for call in calls:
        if not isinstance(call, dict):
            raise _bad("each tool call must be an object")
        kind = call.get("type", "function")
        if kind != "function":
            raise _unsupported("only tool calls of type 'function' can be checked; other types are refused")
        rebuilt: dict[str, Any] = {}
        if "id" in call:
            rebuilt["id"] = _call_id(conv, call["id"], "tool_calls[].id")
        rebuilt["type"] = "function"
        rebuilt["function"] = _function(conv, call.get("function"), "tool_calls[].function", own)
        out.append(rebuilt)
    return out


def mask_message(conv: Conversation, message: Any, *, system_messages: str = "rules") -> dict[str, Any]:
    """Return a new message that is safe to send, built only from fields that were masked or checked.

    `conv` is the `Conversation` every message of the request shares. With `system_messages="rules"`
    a message with role "system" or "developer" gets the rules only (see `Gateway.chat`). Raises
    `UnsupportedMessage` for anything that cannot be checked; the caller's message is not modified.
    """
    if not isinstance(message, dict):
        raise _bad("each message must be an object")
    if any(key not in MESSAGE_KEYS and not _carries_nothing(value) for key, value in message.items()):
        raise _unsupported(
            "a message has a field that cannot be checked, so it is refused; the fields that can are "
            + ", ".join(MESSAGE_KEYS)
        )
    role = message.get("role")
    if not isinstance(role, str) or not _IDENTIFIER.fullmatch(role):
        raise _bad("each message needs a role, a short word such as 'user' or 'assistant'")
    own = system_messages == "rules" and role in SYSTEM_ROLES

    out: dict[str, Any] = {}
    for key, value in message.items():  # the caller's field order is kept
        if key not in MESSAGE_KEYS:
            continue  # an unknown field that carries nothing: left out
        if key == "role":
            out[key] = role
        elif key == "content":
            out[key] = _content(conv, value, own)
        elif key == "tool_calls":
            out[key] = _tool_calls(conv, value, own)
        elif key == "function_call":
            out[key] = None if value is None else _function(conv, value, "function_call", own)
        elif key == "tool_call_id":
            out[key] = _call_id(conv, value, "tool_call_id")
        elif key == "name":
            out[key] = _identifier(conv, value, "name", person=role not in _FUNCTION_ROLES)
        else:  # refusal, reasoning_content, reasoning
            out[key] = _text(conv, value, key, own)
    return out


def _carries_nothing(value: Any) -> bool:
    """None, "", [] or {}: a field with one of these has nothing to check and nothing to lose."""
    return value is None or (isinstance(value, (str, list, dict)) and not value)


def mask_json_text(conv: Conversation, raw: str, *, rules_only: bool = False) -> str:
    """Mask JSON held in a string (tool-call arguments) and return valid JSON.

    All string values are masked together in one detector run (`Conversation.mask_many`), each with
    its key as a label, and at most ARGUMENT_SINGLES short values get a run of their own. So the
    cost follows the amount of text, not the number of values. Keys and numbers are masked with the
    rules only; a number in which something was found is replaced by its placeholder, as a string.
    Text that is not valid JSON is masked as plain text, so nothing passes unread.
    """
    if not isinstance(raw, str):
        raise _bad("tool arguments must be a JSON string")
    if not raw:
        return raw
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return conv.mask(raw, rules_only=rules_only)

    strings: list[str] = []
    labels: list[str] = []

    def collect(v: Any, label: str) -> None:
        if isinstance(v, str):
            if v:
                strings.append(v)
                labels.append(label)
        elif isinstance(v, list):
            for x in v:
                collect(x, label)
        elif isinstance(v, dict):
            for k, x in v.items():
                collect(x, k)

    try:
        collect(data, "")
    except RecursionError:
        return conv.mask(raw, rules_only=rules_only)
    values = iter(conv.mask_many(strings, rules_only=rules_only, labels=labels, singles=ARGUMENT_SINGLES))

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return next(values) if v else v
        if isinstance(v, bool) or v is None:
            return v
        if isinstance(v, (int, float)):
            written = str(v)
            masked = conv.mask(written, rules_only=True)
            return v if masked == written else masked
        if isinstance(v, list):
            return [walk(x) for x in v]
        return {(conv.mask(k, rules_only=True) if k else k): walk(x) for k, x in v.items()}

    try:
        return json.dumps(walk(data), ensure_ascii=False)
    except RecursionError:
        return conv.mask(raw, rules_only=rules_only)


def restore_json_with(raw: str, restore: Callable[[str], str]) -> str:
    """Apply `restore` to every string value and key of the JSON in `raw`, and serialise it again.

    Working on the parsed values is what keeps the result valid: a real value with a double quote, a
    backslash or a line break is escaped by the serialiser. Text that is not valid JSON to begin with
    is restored as plain text and stays what it was, plain text.
    """
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return restore(raw)

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return restore(v)
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {restore(k): walk(x) for k, x in v.items()}
        return v

    try:
        return json.dumps(walk(data), ensure_ascii=False)
    except RecursionError:
        return restore(raw)


def restore_json_text(gateway: Gateway, request_id: str, raw: str) -> str:
    """Put real values back into JSON held in a string (the tool-call arguments in an LLM reply).

    Values and keys are restored; the result is valid JSON whenever `raw` was. Raises `UnknownRequest`
    when the map is gone. One "restored" event is emitted for the whole string.
    """
    return gateway.restore_json(request_id, raw)


def guard_payload(gateway: Gateway, payload: Any) -> None:
    """The outgoing check over a whole payload: every field, including the ones no masking step touched.

    Run it on the complete message list (or request body) after masking. Raises `EgressBlocked` if an
    ID is still visible. The payload is read twice:

    - every string value, every key and every number on its own, as the text it really is. JSON
      escaping writes a line break as a backslash and the letter n, and an ID right after it would
      no longer start at a word boundary, so the serialised form alone is not enough;
    - the serialised form, where a key and its value sit next to each other ("account_no": "...").

    A UUID or long hex string under "id" or "tool_call_id" is left out of both (see the module text).
    """
    texts: list[str] = []

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            texts.append(v)
        elif isinstance(v, list):
            return [walk(x) for x in v]
        elif isinstance(v, dict):
            out = {}
            for k, x in v.items():
                texts.append(str(k))
                opaque = k in _ID_KEYS and isinstance(x, str) and _is_opaque_id(x)
                out[k] = "" if opaque else walk(x)
            return out
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            texts.append(str(v))
        return v

    cleaned = walk(payload)
    for text in texts:
        if len(text) >= 5:  # no ID is shorter
            gateway.guard(text)
    gateway.guard(json.dumps(cleaned, ensure_ascii=False))
