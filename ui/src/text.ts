import { cut, type Cut, type Ranged } from "./highlight";

/** Canonical placeholder, as the gateway writes it: [NAME_1], [ACCT_12], [PASSPORT_IN_1]. */
export const PLACEHOLDER = /\[([A-Z]+(?:_[A-Z]+)*)_([1-9][0-9]*)\]/g;

export interface TokenPiece {
  text: string;
  token: string | null;
}

/** Split text into plain runs and placeholder tokens. */
export function splitPlaceholders(text: string): TokenPiece[] {
  const out: TokenPiece[] = [];
  let pos = 0;
  for (const m of text.matchAll(PLACEHOLDER)) {
    const at = m.index ?? 0;
    if (at > pos) out.push({ text: text.slice(pos, at), token: null });
    out.push({ text: m[0], token: m[0] });
    pos = at + m[0].length;
  }
  if (pos < text.length) out.push({ text: text.slice(pos), token: null });
  return out;
}

export interface ValueMark extends Ranged {
  token: string;
}

/**
 * Find restored values in the restored reply, so the UI can show where each real value came back.
 * Offsets are code points (like every span), longest value first, never overlapping.
 */
export function markValues(text: string, values: ReadonlyMap<string, string>): Cut<ValueMark>[] {
  const cps = Array.from(text);
  const taken = new Array<boolean>(cps.length).fill(false);
  const marks: ValueMark[] = [];
  const entries = [...values.entries()].filter(([, v]) => v.length > 0).sort((a, b) => b[1].length - a[1].length);
  for (const [token, value] of entries) {
    const v = Array.from(value);
    for (let i = 0; i + v.length <= cps.length; i++) {
      let hit = true;
      for (let j = 0; j < v.length; j++) {
        if (taken[i + j] || cps[i + j] !== v[j]) {
          hit = false;
          break;
        }
      }
      if (!hit) continue;
      for (let j = 0; j < v.length; j++) taken[i + j] = true;
      marks.push({ start: i, end: i + v.length, token });
      i += v.length - 1;
    }
  }
  return cut(text, marks);
}

/** Code-point offsets of the current text selection inside `root`, or null. */
export function selectionOffsets(root: HTMLElement): { start: number; end: number } | null {
  const sel = window.getSelection();
  if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null;
  const range = sel.getRangeAt(0);
  if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return null;
  const pre = document.createRange();
  pre.selectNodeContents(root);
  pre.setEnd(range.startContainer, range.startOffset);
  const start = Array.from(pre.toString()).length;
  const length = Array.from(range.toString()).length;
  return length > 0 ? { start, end: start + length } : null;
}
