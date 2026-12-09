"""Restore placeholders in a reply that arrives in chunks.

A streamed reply can split a placeholder anywhere: one chunk ends with "[NA" and the next starts
with "ME_1]". Restoring each chunk on its own would let the pieces through as written. A
`StreamRestorer` keeps back the end of the text for as long as it could still turn into a
placeholder, and passes everything before it through `Gateway.restore`:

    restorer = StreamRestorer(gw, request_id)
    for chunk in llm_stream:                 # masked text from the LLM
        text = restorer.feed(chunk)
        if text:
            send_to_user(text)               # real values are back in
    send_to_user(restorer.flush())           # whatever was still held when the stream ended

What is held back, and for how long:

- text after an opening bracket that has not been closed yet, such as "[NAME" or "\\[PHONE\\_";
- the run of letters, digits, underscores and backslashes at the very end, such as "NAME_1", because
  the next chunk may continue it.

So ordinary text is delayed by at most the word being written. Nothing is held for more than
`max_pending` characters: a bracket still open after that many characters is not a placeholder, and
its text is released. A placeholder written with more than `max_pending` characters between its
brackets (dozens of spaces) is therefore not restored when streamed, although it is when the reply is
restored whole.

The chunks must be the LLM's reply for this request. The restorer only puts values back; it does
not check the text, and it never guesses: invented and ambiguous placeholders are left as written
and listed in `invented` and `ambiguous`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from privacy_gateway.contracts.entities import LABEL_TYPES

if TYPE_CHECKING:
    from privacy_gateway.gateway import Gateway

__all__ = ["StreamRestorer"]

_OPENERS = "[({<"
_CLOSERS = "])}>"
# The four non-ASCII characters the restorer's case-insensitive matching treats as s, k and i.
_FOLDED = "ſKİı"
# The longest placeholder body: the longest label, an escaped underscore, three digits, and room to spare.
_SPAN = max(len(label) for label in LABEL_TYPES) + 8
# The glue character: put before a piece that starts in the middle of a word, so the restorer sees a
# word character there, as it would in the whole text. No label starts with an underscore.
_GLUE = "_"


def _run_char(c: str) -> bool:
    """A character that can be part of a placeholder written without brackets, or of its escaping."""
    return (c.isascii() and c.isalnum()) or c == "_" or c == "\\" or c in _FOLDED


class StreamRestorer:
    """Feed it the chunks of a streamed reply; it returns text with the real values put back.

    Args:
        gateway: The `Gateway` that masked the request.
        request_id: The request whose placeholder map is used (from `Redacted`, `ChatReply` or
            `Conversation.commit`). If the map is gone, `feed` raises the gateway's `UnknownRequest`.
        max_pending: The most characters that are held back waiting for a placeholder to finish.
            At least 16 more than the longest placeholder; the default suits every built-in label.

    Feeding a reply in any chunking gives the same text as restoring it whole. `restored`,
    `invented` and `ambiguous` list what has been seen so far, as `Gateway.restore` reports them.
    One restorer serves one reply and is not safe to share between threads.
    """

    def __init__(self, gateway: Gateway, request_id: str, *, max_pending: int = 64) -> None:
        if max_pending < _SPAN + 16:
            raise ValueError(f"max_pending must be at least {_SPAN + 16}, or placeholders could be cut in two")
        self._gw = gateway
        self._request_id = request_id
        self._max = max_pending
        self._buf = ""
        self._glued = False  # the text already emitted ended inside the word that _buf continues
        self._restored: set[str] = set()
        self._invented: set[str] = set()
        self._ambiguous: set[str] = set()
        self._leftover: set[str] = set()
        self._closed = False

    # ---------------------------------------------------------------- what was found so far
    @property
    def restored(self) -> list[str]:
        """Placeholders that have been replaced by their values so far."""
        return sorted(self._restored)

    @property
    def invented(self) -> list[str]:
        """Placeholder-shaped text that is not in this request's map. Left as written."""
        return sorted(self._invented)

    @property
    def ambiguous(self) -> list[str]:
        """Placeholders without a number, such as "[NAME]". Left as written."""
        return sorted(self._ambiguous)

    @property
    def leftover(self) -> list[str]:
        """Broken placeholder text the gateway reported, if this version of `Gateway.restore` reports any."""
        return sorted(self._leftover)

    @property
    def pending(self) -> int:
        """How many characters are being held back right now."""
        return len(self._buf)

    # ---------------------------------------------------------------- the stream
    def feed(self, chunk: str) -> str:
        """Add the next chunk. Returns the text that is safe to show now, which may be empty."""
        if self._closed:
            raise RuntimeError("this StreamRestorer was flushed; make a new one for the next reply")
        if not isinstance(chunk, str):
            raise TypeError("a chunk must be text")
        if not chunk:
            return ""
        self._buf += chunk
        cut, glued_after = self._cut(self._buf)
        if cut == 0:
            return ""
        piece, self._buf = self._buf[:cut], self._buf[cut:]
        out = self._restore(piece)
        self._glued = glued_after
        return out

    def flush(self) -> str:
        """The stream has ended: restore and return whatever was still held back."""
        self._closed = True
        piece, self._buf = self._buf, ""
        out = self._restore(piece) if piece else ""
        self._glued = False
        return out

    # ---------------------------------------------------------------- internals
    def _restore(self, piece: str) -> str:
        result = self._gw.restore(self._request_id, (_GLUE + piece) if self._glued else piece)
        text = result.text
        if self._glued:
            if text.startswith(_GLUE):
                text = text[len(_GLUE) :]
            else:  # the restorer consumed the glue: restore the piece as it is
                result = self._gw.restore(self._request_id, piece)
                text = result.text
        self._restored.update(getattr(result, "restored", ()))
        self._invented.update(getattr(result, "invented", ()))
        self._ambiguous.update(getattr(result, "ambiguous", ()))
        self._leftover.update(getattr(result, "leftover", ()))
        return text

    def _cut(self, buf: str) -> tuple[int, bool]:
        """Where the safe text ends, and whether that cut is in the middle of a word.

        Everything before the cut can be restored now: no placeholder can start before it and end
        after it, whatever the next chunks hold.
        """
        n = len(buf)

        # 1. The run at the very end: the next chunk may continue it into a placeholder.
        run = n
        while run > 0 and _run_char(buf[run - 1]):
            run -= 1
        if n - run > self._max:
            cut, glued = self._cut_inside_run(buf, run)
        else:
            cut, glued = run, False

        # 2. The last opening bracket, if nothing has closed it. Only the last one matters: a
        # placeholder has no bracket inside it. Its body is label characters, spaces and hyphens.
        # A bracket still open max_pending characters later is not a placeholder: the search stops there.
        for j in range(n - 1, max(0, n - self._max) - 1, -1):
            c = buf[j]
            if c in _OPENERS:
                while j > 0 and buf[j - 1] == "\\":  # a Markdown-escaped bracket: keep its backslash with it
                    j -= 1
                if j < cut:
                    cut, glued = j, False
                break
            if c in _CLOSERS or not (_run_char(c) or c.isspace() or c == "-"):
                break  # already closed, or not the inside of a placeholder
        return cut, glued

    def _cut_inside_run(self, buf: str, run: int) -> tuple[int, bool]:
        """A cut inside an unbroken run longer than max_pending (a hash, a long path, a blob).

        Two kinds of place are safe. A backslash that does not escape anything: a placeholder may
        start after it but cannot contain it. Or a point with no backslash for a placeholder's length
        either side: a placeholder without brackets starts only at the run's start or after a
        backslash, so none is near; the rest is then restored with a glue character in front, so a
        label is not mistaken for the start of a word. If neither exists, the tail is kept back and
        the cut is glued all the same.
        """
        n = len(buf)
        top = n - _SPAN
        for c in range(top, run + _SPAN, -1):
            if buf[c] == "\\":
                if buf[c - 1] != "\\" and buf[c + 1] not in "_\\":
                    return c, False
            elif "\\" not in buf[c - _SPAN : c + _SPAN]:
                return c, True
        return top, True
