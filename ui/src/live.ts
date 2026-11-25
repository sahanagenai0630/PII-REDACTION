/**
 * Live mode: turn a real /roundtrip response into the same View the panels draw.
 *
 * When gold labels are known for the letter (the explain-back sample), anything the
 * response did not fully cover is shown as a leak. Placeholders come from the
 * response itself (RedactedSpan.placeholder), never guessed here.
 */
import { labelFor, normaliseValue } from "./entities";
import { cut } from "./highlight";
import type { Detection, Gold, Piece, Row, View } from "./preview";
import type { RedactedSpan, RoundtripResponse } from "./types";

const TOKEN_RE = /\[[A-Z]+(?:_[A-Z]+)*_[1-9][0-9]*\]/g;

const leakKey = (g: Gold) => `leak:${labelFor(g.type)}|${normaliseValue(g.type, g.text)}`;

function detectionOf(s: RedactedSpan, stub: boolean): Detection {
  const how = stub ? "Gateway stub pipeline: simple pattern, not the real detector" : `Live, source: ${s.source}`;
  return { source: s.source, score: s.score ?? 0, validated: s.validated, how };
}

/** Split plain text further wherever a leaked value appears in clear. */
function markLeaks(text: string, leaks: Gold[]): Piece[] {
  const out: Piece[] = [];
  let rest = text;
  while (rest) {
    let best: { at: number; g: Gold } | null = null;
    for (const g of leaks) {
      const at = rest.indexOf(g.text);
      if (at >= 0 && (!best || at < best.at)) best = { at, g };
    }
    if (!best) {
      out.push({ kind: "plain", text: rest });
      break;
    }
    if (best.at > 0) out.push({ kind: "plain", text: rest.slice(0, best.at) });
    out.push({ kind: "leak", text: best.g.text, key: leakKey(best.g), type: best.g.type });
    rest = rest.slice(best.at + best.g.text.length);
  }
  return out;
}

export function buildLive(letter: string, gold: Gold[], resp: RoundtripResponse, stub: boolean): View {
  const masked = resp.spans.filter((s): s is RedactedSpan & { placeholder: string } => s.placeholder !== null);
  const spanOfToken = new Map<string, RedactedSpan>();
  for (const s of masked) if (!spanOfToken.has(s.placeholder)) spanOfToken.set(s.placeholder, s);

  // which code points did the response mask?
  const covered = new Array<boolean>(Array.from(letter).length).fill(false);
  for (const s of masked) for (let i = s.start; i < s.end; i++) covered[i] = true;
  const fully = (g: Gold) => covered.slice(g.start, g.end).every(Boolean);
  const leaks = gold.filter((g) => !fully(g));
  const overlapsMask = (g: Gold) => masked.some((s) => s.start < g.end && g.start < s.end);

  type Item = { start: number; end: number; span?: RedactedSpan & { placeholder: string }; leak?: Gold };
  const items: Item[] = [
    ...masked.map((s) => ({ start: s.start, end: s.end, span: s })),
    ...leaks.filter((g) => !overlapsMask(g)).map((g) => ({ start: g.start, end: g.end, leak: g })),
  ];
  const pieces = cut(letter, items);

  const original: Piece[] = pieces.map(({ text, item }) => {
    if (!item) return { kind: "plain", text };
    if (item.span)
      return {
        kind: "span",
        text,
        key: item.span.placeholder,
        type: item.span.type,
        escalated: item.span.source === "llm",
      };
    return { kind: "leak", text, key: leakKey(item.leak!), type: item.leak!.type };
  });
  let sent: Piece[] = pieces.map(({ text, item }) => {
    if (!item) return { kind: "plain", text };
    if (item.span)
      return { kind: "token", text: item.span.placeholder, key: item.span.placeholder, type: item.span.type };
    return { kind: "leak", text, key: leakKey(item.leak!), type: item.leak!.type };
  });
  if (sent.map((p) => p.text).join("") !== resp.redacted_text) sent = [{ kind: "plain", text: resp.redacted_text }];

  // reply: placeholders the response knows become tokens, leaked values are marked
  const reply: Piece[] = [];
  let pos = 0;
  for (const m of resp.llm_reply.matchAll(TOKEN_RE)) {
    const at = m.index ?? 0;
    if (at > pos) reply.push(...markLeaks(resp.llm_reply.slice(pos, at), leaks));
    const s = spanOfToken.get(m[0]);
    reply.push(s ? { kind: "token", text: m[0], key: m[0], type: s.type } : { kind: "plain", text: m[0] });
    pos = at + m[0].length;
  }
  if (pos < resp.llm_reply.length) reply.push(...markLeaks(resp.llm_reply.slice(pos), leaks));

  let restored: Piece[];
  if (resp.restored_text === null || resp.restore === null) {
    restored = [
      {
        kind: "plain",
        text: "Not shown: putting real values back needs the restore role, and this demo has no restore key.",
      },
    ];
  } else {
    const back = new Set(resp.restore.restored);
    restored = reply.map((p) =>
      p.kind === "token" && back.has(p.text) ? { ...p, kind: "restored", text: spanOfToken.get(p.text)!.text } : p,
    );
    if (restored.map((p) => p.text).join("") !== resp.restored_text)
      restored = [{ kind: "plain", text: resp.restored_text }];
  }

  // table: every gold detail, plus anything masked that the gold labels don't list
  const rows: Row[] = gold.map((g) => {
    const s = fully(g) ? masked.find((x) => x.start <= g.start && x.end >= g.end) : undefined;
    return {
      key: s ? s.placeholder : leakKey(g),
      gold: g,
      token: s?.placeholder ?? null,
      detection: s ? detectionOf(s, stub) : null,
    };
  });
  masked
    .filter((s) => !gold.some((g) => s.start < g.end && g.start < s.end))
    .forEach((s, i) => {
      const g: Gold = { id: `extra-${i}`, start: s.start, end: s.end, type: s.type, text: s.text, lang: s.lang };
      rows.push({ key: s.placeholder, gold: g, token: s.placeholder, detection: detectionOf(s, stub) });
    });

  return {
    original,
    sent,
    reply,
    restored,
    rows,
    stats: {
      inLetter: gold.length,
      found: gold.length - leaks.length,
      crossed: leaks.length,
      restored: reply.filter((p) => p.kind === "token").length,
    },
  };
}
