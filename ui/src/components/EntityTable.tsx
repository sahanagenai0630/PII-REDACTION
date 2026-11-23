import { CATEGORY_NAME, categoryOf, friendlyType, type Category } from "../entities";
import type { Detection, Row } from "../preview";
import type { Lang } from "../types";
import styles from "./EntityTable.module.css";

const LANG: Record<Lang, string> = {
  en: "English",
  hi: "Hindi",
  "hi-Latn": "Hinglish",
  de: "German",
  fr: "French",
  es: "Spanish",
};

function foundBy(d: Detection): { label: string; tone: string } {
  if (d.source === "llm") return { label: "Local LLM check", tone: styles.toneLlm! };
  if (d.source === "model") return { label: "Model", tone: styles.toneModel! };
  if (d.validated === true) return { label: "Rules, checksum passed", tone: styles.toneRule! };
  if (d.validated === false) return { label: "Rules, shape only", tone: styles.toneShape! };
  return { label: "Rules, cue word", tone: styles.toneRule! };
}

interface Props {
  rows: Row[];
  activeKey: string | null;
  onTrace: (key: string | null) => void;
}

export function EntityTable({ rows, activeKey, onTrace }: Props) {
  const cats = [...new Set(rows.map((r) => categoryOf(r.gold.type)))] as Category[];
  return (
    <div className={styles.wrap}>
      <div className={styles.legend} aria-label="Colour key">
        {cats.map((c) => (
          <span key={c} className={`${styles.swatch} ${styles[c]}`}>
            {CATEGORY_NAME[c]}
          </span>
        ))}
        <span className={`${styles.swatch} ${styles.missed}`}>Not caught</span>
      </div>
      <div className={styles.scroller}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Placeholder</th>
              <th>Detail</th>
              <th>Type</th>
              <th>Found by</th>
              <th className={styles.confHead}>Confidence</th>
              <th>Language</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const cat = categoryOf(r.gold.type);
              const d = r.detection;
              const fb = d ? foundBy(d) : null;
              return (
                <tr
                  key={r.gold.id}
                  className={`${styles[cat]} ${r.key === activeKey ? styles.activeRow : ""} ${d ? "" : styles.missedRow}`}
                  onMouseEnter={() => onTrace(r.key)}
                  onMouseLeave={() => onTrace(null)}
                >
                  <td>
                    {r.token ? (
                      <span className={styles.token}>{r.token}</span>
                    ) : (
                      <span className={styles.notCaught}>Not caught</span>
                    )}
                  </td>
                  <td className={styles.value}>{r.gold.text}</td>
                  <td>{friendlyType(r.gold.type)}</td>
                  <td>
                    {fb ? (
                      <span className={`${styles.badge} ${fb.tone}`} title={d!.how}>
                        {fb.label}
                      </span>
                    ) : (
                      <span className={styles.leakText}>Sent outside in clear</span>
                    )}
                  </td>
                  <td>
                    {d ? (
                      <div className={styles.conf} title={d.how}>
                        <div className={styles.bar}>
                          <div className={styles.fill} style={{ width: `${Math.round(d.score * 100)}%` }} />
                        </div>
                        <span>{d.score.toFixed(2)}</span>
                      </div>
                    ) : (
                      <span className={styles.dash}>none</span>
                    )}
                  </td>
                  <td>{LANG[r.gold.lang]}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
