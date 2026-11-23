/**
 * Preview mode: the explain-back sample letter (docs/explain_back.md) run through each
 * system as EXPECTED output. Nothing here is measured. The page says so whenever it
 * shows this data. When the gateway is running, live results replace it.
 */
import { normaliseValue, labelFor } from "./entities";
import { assignPlaceholders, cut } from "./highlight";
import type { EntityType, Lang, Source } from "./types";

export const SAMPLE_LETTER =
  "Dear Sir,\n" +
  "I am Rajesh Kumar, PAN AKRPK4821M, Aadhaar 7394 2618 0533. Rs 45,000 was debited from my " +
  "account ending 4521 on 3 Nov without my consent.\n" +
  "Mera naam Rajesh Kumar hai, please meri patni Sunita ji ko bhi +91 98450 12763 par call karein.";

export interface Gold {
  id: string;
  start: number;
  end: number;
  type: EntityType;
  text: string;
  lang: Lang;
}

/** Gold labels for the sample (all values synthetic; the Aadhaar only has a valid checksum). */
export const SAMPLE_GOLD: Gold[] = [
  { id: "rajesh1", start: 15, end: 27, type: "NAME", text: "Rajesh Kumar", lang: "en" },
  { id: "pan", start: 33, end: 43, type: "PAN", text: "AKRPK4821M", lang: "en" },
  { id: "aadhaar", start: 53, end: 67, type: "AADHAAR", text: "7394 2618 0533", lang: "en" },
  { id: "acct", start: 114, end: 118, type: "ACCOUNT_NO", text: "4521", lang: "en" },
  { id: "rajesh2", start: 158, end: 170, type: "NAME", text: "Rajesh Kumar", lang: "hi-Latn" },
  { id: "sunita", start: 194, end: 200, type: "NAME", text: "Sunita", lang: "hi-Latn" },
  { id: "phone", start: 211, end: 226, type: "PHONE_IN", text: "+91 98450 12763", lang: "hi-Latn" },
];

export type PreviewSystem = "A" | "B" | "C" | "D";

export interface Detection {
  source: Source;
  score: number;
  validated: boolean | null;
  how: string;
}

const rule = (score: number, validated: boolean | null, how: string): Detection => ({ source: "rule", score, validated, how });
const model = (score: number, how = "Local NER model"): Detection => ({ source: "model", score, validated: null, how });

/** Expected (illustrative) detections per system. Not measured. */
const DETECTIONS: Record<PreviewSystem, Partial<Record<string, Detection>>> = {
  A: {
    pan: rule(0.99, true, "Pattern + holder-type check"),
    aadhaar: rule(0.99, true, "Pattern + Verhoeff checksum"),
    acct: rule(0.9, null, "Cue “account ending” + digits"),
    rajesh2: rule(0.7, null, "Hinglish cue “mera naam”"),
    phone: rule(0.99, true, "Pattern + prefix check"),
  },
  B: {
    rajesh1: model(0.94),
    pan: model(0.71),
    rajesh2: model(0.81),
    sunita: model(0.58),
    phone: model(0.88),
  },
  C: {
    rajesh1: model(0.94),
    pan: rule(0.99, true, "Pattern + holder-type check"),
    aadhaar: rule(0.99, true, "Pattern + Verhoeff checksum"),
    acct: rule(0.9, null, "Cue “account ending” + digits"),
    rajesh2: model(0.81),
    sunita: model(0.58, "Local NER model, uncertain"),
    phone: rule(0.99, true, "Pattern + prefix check"),
  },
  D: {
    rajesh1: model(0.94),
    pan: rule(0.99, true, "Pattern + holder-type check"),
    aadhaar: rule(0.99, true, "Pattern + Verhoeff checksum"),
    acct: rule(0.9, null, "Cue “account ending” + digits"),
    rajesh2: model(0.81),
    sunita: { source: "llm", score: 0.58, validated: null, how: "Uncertain, confirmed by local LLM" },
    phone: rule(0.99, true, "Pattern + prefix check"),
  },
};

export type PieceKind = "plain" | "span" | "token" | "leak" | "restored";

export interface Piece {
  kind: PieceKind;
  text: string;
  key?: string;
  type?: EntityType;
  escalated?: boolean;
}

export interface Row {
  key: string;
  gold: Gold;
  token: string | null;
  detection: Detection | null;
}

export interface Stats {
  inLetter: number;
  found: number;
  crossed: number;
  restored: number;
}

export interface View {
  original: Piece[];
  sent: Piece[];
  reply: Piece[];
  restored: Piece[];
  rows: Row[];
  stats: Stats;
}

type ReplyPart = string | { ref: string };

/** The expected LLM reply for a draft-reply task, written against whatever the LLM saw. */
const REPLY: ReplyPart[] = [
  "Dear ",
  { ref: "rajesh1" },
  ", we have raised a dispute for the Rs 45,000 debit on your account ending ",
  { ref: "acct" },
  ". We will call you and ",
  { ref: "sunita" },
  " ji on ",
  { ref: "phone" },
  " within two working days.",
];

const valueKey = (g: Gold) => `${labelFor(g.type)}|${normaliseValue(g.type, g.text)}`;

export function buildPreview(system: PreviewSystem): View {
  const found = DETECTIONS[system];
  const detected = SAMPLE_GOLD.filter((g) => found[g.id]);
  const tokens = assignPlaceholders(detected);

  // a value crosses the boundary if ANY of its occurrences was missed
  const leakedValues = new Set(SAMPLE_GOLD.filter((g) => !found[g.id]).map(valueKey));
  const keyOf = (g: Gold) => tokens.get(g) ?? `leak:${valueKey(g)}`;
  const tokenForValue = new Map(detected.map((g) => [valueKey(g), tokens.get(g)!]));

  const pieces = cut(SAMPLE_LETTER, SAMPLE_GOLD);
  const original: Piece[] = pieces.map(({ text, item }) => {
    if (!item) return { kind: "plain", text };
    const d = found[item.id];
    return d
      ? { kind: "span", text, key: keyOf(item), type: item.type, escalated: d.source === "llm" }
      : { kind: "leak", text, key: keyOf(item), type: item.type };
  });
  const sent: Piece[] = pieces.map(({ text, item }) => {
    if (!item) return { kind: "plain", text };
    return found[item.id]
      ? { kind: "token", text: tokens.get(item)!, key: keyOf(item), type: item.type }
      : { kind: "leak", text, key: keyOf(item), type: item.type };
  });

  const reply: Piece[] = [];
  const restored: Piece[] = [];
  for (const part of REPLY) {
    if (typeof part === "string") {
      reply.push({ kind: "plain", text: part });
      restored.push({ kind: "plain", text: part });
      continue;
    }
    const g = SAMPLE_GOLD.find((x) => x.id === part.ref)!;
    const vk = valueKey(g);
    const token = tokenForValue.get(vk);
    if (token && !leakedValues.has(vk)) {
      reply.push({ kind: "token", text: token, key: token, type: g.type });
      restored.push({ kind: "restored", text: g.text, key: token, type: g.type });
    } else {
      // the LLM saw the real value, so it writes it back in clear
      const key = `leak:${vk}`;
      reply.push({ kind: "leak", text: g.text, key, type: g.type });
      restored.push({ kind: "leak", text: g.text, key, type: g.type });
    }
  }

  const rows: Row[] = SAMPLE_GOLD.map((g) => ({
    key: keyOf(g),
    gold: g,
    token: tokens.get(g) ?? null,
    detection: found[g.id] ?? null,
  }));

  return {
    original,
    sent,
    reply,
    restored,
    rows,
    stats: {
      inLetter: SAMPLE_GOLD.length,
      found: detected.length,
      crossed: SAMPLE_GOLD.length - detected.length,
      restored: reply.filter((p) => p.kind === "token").length,
    },
  };
}

export const SYSTEMS: { id: PreviewSystem; name: string; blurb: string }[] = [
  { id: "A", name: "Rules", blurb: "Patterns, checksums and cue words. The simple baseline." },
  { id: "B", name: "Model", blurb: "A small local NER model on its own." },
  { id: "C", name: "Hybrid", blurb: "Rules for IDs, the model for names, addresses and dates of birth." },
  { id: "D", name: "Hybrid + LLM check", blurb: "Hybrid, plus a local LLM second opinion on uncertain spans." },
];
