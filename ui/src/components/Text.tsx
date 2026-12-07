import { useMemo, type CSSProperties, type ReactNode } from "react";
import { categoryOf, friendlyType } from "../entities";
import { cut } from "../highlight";
import { markValues, splitPlaceholders } from "../text";
import type { EntityType, RedactedSpan } from "../types";
import styles from "./Text.module.css";

type Hover = { active: string | null; onHover: (token: string | null) => void };

/**
 * Plain text from the LLM: "**bold**" becomes bold (the state carries across placeholders, so
 * "**[CLAIM_1]**" works), and with `flag`, leftover placeholder-shaped tokens are marked as invented.
 */
function inline(text: string, state: { bold: boolean }, key: string, flag = false): ReactNode[] {
  const out: ReactNode[] = [];
  text.split("**").forEach((seg, i) => {
    if (i > 0) state.bold = !state.bold;
    if (!seg) return;
    const parts: ReactNode[] = flag
      ? splitPlaceholders(seg).map((p, j) =>
          p.token ? (
            <span key={j} className={`${styles.token} ${styles.invented}`} title="Not in this request's map: flagged, never filled in">
              {p.text}
            </span>
          ) : (
            p.text
          ),
        )
      : [seg];
    out.push(state.bold ? <strong key={`${key}-${i}`}>{parts}</strong> : <span key={`${key}-${i}`}>{parts}</span>);
  });
  return out;
}

function pct(score: number | null): string {
  return score === null ? "human" : `${Math.round(score * 100)}%`;
}

const SOURCE: Record<string, string> = { rule: "Rules", model: "AI model", llm: "Local check", gold: "Reviewer" };

/** The original letter, each detected detail marked in its category colour. */
/** Show the hover label below a highlight when there is no room above it inside its scrolling box. */
function flipTip(el: HTMLElement) {
  let box = el.parentElement;
  while (box && box !== document.body && getComputedStyle(box).overflowY === "visible") box = box.parentElement;
  const top = box && box !== document.body ? box.getBoundingClientRect().top : 0;
  el.dataset.below = String(el.getBoundingClientRect().top - top < 80);
}

export function OriginalText({
  text,
  spans,
  active,
  onHover,
  animate = true,
  onSpanClick,
}: { text: string; spans: RedactedSpan[]; animate?: boolean; onSpanClick?: (index: number) => void } & Hover) {
  const pieces = useMemo(() => cut(text, spans), [text, spans]);
  let n = 0;
  return (
    <p className={styles.text}>
      {pieces.map((p, i) => {
        if (!p.item) return <span key={i}>{p.text}</span>;
        const s = p.item;
        const order = n++;
        const index = spans.indexOf(s);
        const token = s.placeholder ?? "";
        const style = { "--d": `${order * 45}ms` } as CSSProperties;
        const label = `${friendlyType(s.type)} · ${SOURCE[s.source] ?? s.source} · confidence ${pct(s.score)}${
          s.validated === true ? " · valid ID number" : s.validated === false ? " · ID shape only" : ""
        } → ${token}`;
        const Tag = onSpanClick ? "button" : "mark";
        return (
          <Tag
            key={i}
            type={onSpanClick ? "button" : undefined}
            className={`${styles.mark} ${styles[categoryOf(s.type)]} ${animate ? styles.reveal : ""} ${
              active === token ? styles.active : ""
            } ${s.validated === false ? styles.shapeOnly : ""}`}
            style={style}
            onMouseEnter={(e) => {
              flipTip(e.currentTarget);
              onHover(token);
            }}
            onMouseLeave={() => onHover(null)}
            onFocus={(e) => {
              flipTip(e.currentTarget);
              onHover(token);
            }}
            onBlur={() => onHover(null)}
            onClick={onSpanClick ? () => onSpanClick(index) : undefined}
            aria-label={`${p.text}: ${label}`}
          >
            {p.text}
            <span className={styles.tip} role="tooltip">
              <strong>{friendlyType(s.type)}</strong>
              <span>
                {SOURCE[s.source] ?? s.source} · {pct(s.score)}
                {s.validated === true ? " · valid ID ✓" : s.validated === false ? " · ID shape only" : ""}
              </span>
              <code>{token}</code>
            </span>
          </Tag>
        );
      })}
    </p>
  );
}

/** Text with placeholders shown as chips. Tokens not in `known` are flagged (invented by the LLM). */
export function TokenText({
  text,
  types,
  active,
  onHover,
  animate = true,
}: { text: string; types: ReadonlyMap<string, EntityType>; animate?: boolean } & Hover) {
  const pieces = useMemo(() => splitPlaceholders(text), [text]);
  const state = { bold: false };
  let n = 0;
  return (
    <p className={styles.text}>
      {pieces.map((p, i) => {
        if (!p.token) return inline(p.text, state, String(i));
        const type = types.get(p.token);
        const cls = type ? styles[categoryOf(type)] : styles.invented;
        const style = { "--d": `${n++ * 45}ms` } as CSSProperties;
        const chip = (
          <span
            key={i}
            className={`${styles.token} ${cls} ${animate ? styles.pop : ""} ${active === p.token ? styles.active : ""}`}
            style={style}
            onMouseEnter={() => onHover(p.token)}
            onMouseLeave={() => onHover(null)}
            title={type ? friendlyType(type) : "Not in this request's map: flagged, never filled in"}
          >
            {p.text}
          </span>
        );
        return state.bold ? <strong key={`b${i}`}>{chip}</strong> : chip;
      })}
    </p>
  );
}

/** The restored reply, with every real value that came back from the vault marked. */
export function RestoredText({
  text,
  values,
  types,
  active,
  onHover,
}: { text: string; values: ReadonlyMap<string, string>; types: ReadonlyMap<string, EntityType> } & Hover) {
  const pieces = useMemo(() => markValues(text, values), [text, values]);
  const state = { bold: false };
  return (
    <p className={styles.text}>
      {pieces.map((p, i) => {
        if (!p.item) return inline(p.text, state, String(i), true);
        const token = p.item.token;
        const type = types.get(token);
        const mark = (
          <mark
            key={i}
            className={`${styles.mark} ${type ? styles[categoryOf(type)] : ""} ${styles.restored} ${
              active === token ? styles.active : ""
            }`}
            onMouseEnter={() => onHover(token)}
            onMouseLeave={() => onHover(null)}
            title={`Restored from ${token}`}
          >
            {p.text}
          </mark>
        );
        return state.bold ? <strong key={`b${i}`}>{mark}</strong> : mark;
      })}
    </p>
  );
}
