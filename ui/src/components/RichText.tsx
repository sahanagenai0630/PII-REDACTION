import { categoryOf, friendlyType } from "../entities";
import type { Piece } from "../preview";
import styles from "./RichText.module.css";

interface Props {
  pieces: Piece[];
  activeKey: string | null;
  onTrace: (key: string | null) => void;
}

const TITLE: Record<Piece["kind"], (p: Piece) => string> = {
  plain: () => "",
  span: (p) => `${friendlyType(p.type!)} found${p.escalated ? ", confirmed by the local LLM" : ""}`,
  token: (p) => `Placeholder for a ${friendlyType(p.type!).toLowerCase()}. The real value stays in the vault.`,
  leak: (p) => `${friendlyType(p.type!)} not caught: sent outside in clear`,
  restored: (p) => `${friendlyType(p.type!)} put back from the vault`,
};

/** Renders text pieces. Hovering or focusing a marked piece traces it across every panel. */
export function RichText({ pieces, activeKey, onTrace }: Props) {
  return (
    <p className={styles.text} data-tracing={activeKey ? "true" : undefined}>
      {pieces.map((p, i) => {
        if (p.kind === "plain") return <span key={i}>{p.text}</span>;
        const cat = categoryOf(p.type!);
        const active = p.key === activeKey;
        return (
          <mark
            key={i}
            tabIndex={0}
            className={`${styles[p.kind]} ${styles[cat]} ${active ? styles.active : ""}`}
            title={TITLE[p.kind](p)}
            onMouseEnter={() => onTrace(p.key ?? null)}
            onMouseLeave={() => onTrace(null)}
            onFocus={() => onTrace(p.key ?? null)}
            onBlur={() => onTrace(null)}
          >
            {p.text}
            {p.escalated && <span className={styles.llmBadge}>LLM</span>}
          </mark>
        );
      })}
    </p>
  );
}
