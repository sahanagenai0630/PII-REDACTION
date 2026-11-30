import { labelFor, normaliseValue } from "./entities";
import type { EntityType } from "./types";

/** Anything with code-point offsets into the original text. */
export interface Ranged {
  start: number;
  end: number;
}

export type Cut<T extends Ranged> = { text: string; item: T | null };

/**
 * Split text into plain and marked pieces. Offsets are code points (Python string
 * indices), so we slice Array.from(text), never text.slice: an emoji or other astral
 * character is one code point but two UTF-16 units and would shift every highlight.
 * Overlapping items are skipped (the merger never produces overlaps).
 */
export function cut<T extends Ranged>(text: string, items: readonly T[]): Cut<T>[] {
  const cps = Array.from(text);
  const sorted = [...items].sort((a, b) => a.start - b.start || b.end - a.end);
  const out: Cut<T>[] = [];
  let pos = 0;
  for (const it of sorted) {
    if (it.start < pos || it.end > cps.length || it.end <= it.start) continue;
    if (it.start > pos) out.push({ text: cps.slice(pos, it.start).join(""), item: null });
    out.push({ text: cps.slice(it.start, it.end).join(""), item: it });
    pos = it.end;
  }
  if (pos < cps.length) out.push({ text: cps.slice(pos).join(""), item: null });
  return out;
}

/**
 * Assign placeholders like the tokeniser: numbered per label in order of first
 * appearance, and the same value always gets the same placeholder.
 */
export function assignPlaceholders<T extends Ranged & { type: EntityType; text: string }>(
  spans: readonly T[],
): Map<T, string> {
  const byValue = new Map<string, string>();
  const counters = new Map<string, number>();
  const out = new Map<T, string>();
  for (const s of [...spans].sort((a, b) => a.start - b.start)) {
    const label = labelFor(s.type);
    const key = `${label}|${normaliseValue(s.type, s.text)}`;
    let token = byValue.get(key);
    if (!token) {
      const n = (counters.get(label) ?? 0) + 1;
      counters.set(label, n);
      token = `[${label}_${n}]`;
      byValue.set(key, token);
    }
    out.set(s, token);
  }
  return out;
}
