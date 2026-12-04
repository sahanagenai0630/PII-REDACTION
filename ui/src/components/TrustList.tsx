import { useState } from "react";
import type { TrustReport } from "../types";
import { Icon } from "./Icon";
import styles from "./TrustList.module.css";

/**
 * The checklist behind every answer. Folded by default to one line; anything that needs attention is
 * shown without opening it, so the screen stays short when all is well.
 */
export function TrustList({ report }: { report: TrustReport }) {
  const [open, setOpen] = useState(false);
  const shown = report.checks.filter((c) => c.status !== "skip");
  const attention = shown.filter((c) => c.status === "warn" || c.status === "fail");
  const passed = shown.filter((c) => c.status === "pass").length;

  return (
    <section className={styles.wrap} aria-label="Checks">
      <button type="button" className={styles.toggle} onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <Icon name="shieldCheck" size={16} />
        <strong>
          {passed} of {shown.length} checks passed
        </strong>
        {attention.length > 0 && <span className={styles.attn}>{attention.length} to look at</span>}
        <span className={styles.more}>{open ? "Hide" : "See all checks"}</span>
      </button>
      {(open ? shown : attention).length > 0 && (
        <ul className={styles.list}>
          {(open ? shown : attention).map((c) => (
            <li key={c.id} className={styles[c.status]}>
              <span className={styles.mark}>
                <Icon name={c.status === "pass" ? "check" : c.status === "fail" ? "x" : "alert"} size={13} />
              </span>
              <span>
                <strong>{c.label}</strong>
                <span className={styles.detail}>{c.detail}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
