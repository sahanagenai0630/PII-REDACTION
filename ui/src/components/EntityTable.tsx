import { categoryOf, CATEGORY_NAME, friendlyType } from "../entities";
import type { RedactedSpan } from "../types";
import styles from "./EntityTable.module.css";

const SOURCE: Record<string, string> = { rule: "Rules", model: "AI model", llm: "Local check", gold: "Reviewer" };

/** One row per placeholder: what was found, by which detector, how sure, and whether a checksum backs it. */
export function EntityTable({
  spans,
  active,
  onHover,
}: {
  spans: RedactedSpan[];
  active: string | null;
  onHover: (token: string | null) => void;
}) {
  const rows = new Map<string, RedactedSpan[]>();
  for (const s of spans) {
    if (!s.placeholder) continue;
    rows.set(s.placeholder, [...(rows.get(s.placeholder) ?? []), s]);
  }
  if (rows.size === 0) return <p className={styles.empty}>Nothing personal was found in this letter.</p>;
  return (
    <div className={styles.wrap}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">Placeholder</th>
            <th scope="col">Detail</th>
            <th scope="col">Found by</th>
            <th scope="col">Confidence</th>
            <th scope="col">ID check</th>
          </tr>
        </thead>
        <tbody>
          {[...rows.entries()].map(([token, group], i) => {
            const s = group[0];
            if (!s) return null;
            const score = Math.min(...group.map((g) => g.score ?? 1));
            const cat = categoryOf(s.type);
            return (
              <tr
                key={token}
                className={`${active === token ? styles.active : ""}`}
                style={{ animationDelay: `${i * 35}ms` }}
                onMouseEnter={() => onHover(token)}
                onMouseLeave={() => onHover(null)}
              >
                <td>
                  <code className={`${styles.token} ${styles[cat]}`}>{token}</code>
                </td>
                <td>
                  <div className={styles.type}>{friendlyType(s.type)}</div>
                  <div className={styles.sub}>
                    {CATEGORY_NAME[cat]}
                    {group.length > 1 ? ` · ${group.length} mentions` : ""}
                  </div>
                </td>
                <td className={styles.source}>{[...new Set(group.map((g) => SOURCE[g.source] ?? g.source))].join(" + ")}</td>
                <td>
                  <div className={styles.conf} aria-label={`${Math.round(score * 100)} percent`}>
                    <span className={styles.bar}>
                      <span style={{ width: `${Math.round(score * 100)}%` }} className={score < 0.85 ? styles.low : ""} />
                    </span>
                    <span className={styles.num}>{Math.round(score * 100)}%</span>
                  </div>
                </td>
                <td>
                  {s.validated === true && <span className={`${styles.badge} ${styles.ok}`}>Valid ID number</span>}
                  {s.validated === false && <span className={`${styles.badge} ${styles.warn}`}>ID shape only</span>}
                  {s.validated === null && <span className={styles.na}>–</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
