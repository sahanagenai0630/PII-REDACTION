import { Icon, type IconName } from "./Icon";
import styles from "./Pipeline.module.css";

export type StageState = "idle" | "active" | "done" | "blocked" | "held" | "locked";

export interface Stage {
  id: string;
  title: string;
  detail: string;
  icon: IconName;
  state: StageState;
  ms?: number | null;
}

function time(ms: number | null | undefined): string | null {
  if (ms === null || ms === undefined) return null;
  return ms < 1000 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} s`;
}

const STATE_WORD: Record<StageState, string> = {
  idle: "waiting",
  active: "running",
  done: "done",
  blocked: "blocked",
  held: "held for review",
  locked: "needs restore role",
};

/**
 * The request's path, left to right, with the network boundary drawn between the outbound
 * check and the LLM. Everything left of the line runs inside the network.
 */
export function Pipeline({ stages, boundaryAfter, llmWhere }: { stages: Stage[]; boundaryAfter: number; llmWhere: string }) {
  const outside = llmWhere.startsWith("outside");
  return (
    <ol className={styles.track} aria-label="Request pipeline">
      {stages.map((s, i) => {
        const next = stages[i + 1];
        return (
        <li key={s.id} className={`${styles.stage} ${styles[s.state]}`} aria-label={`${s.title}: ${STATE_WORD[s.state]}`}>
          <div className={styles.node}>
            <span className={styles.ring} />
            <Icon name={s.state === "done" ? "check" : s.state === "blocked" ? "x" : s.state === "held" ? "pause" : s.state === "locked" ? "lock" : s.icon} size={17} />
          </div>
          <div className={styles.copy}>
            <div className={styles.title}>
              {s.title}
              {time(s.ms) && <span className={styles.ms}>{time(s.ms)}</span>}
            </div>
            <div className={styles.detail}>{s.detail}</div>
          </div>
          {next && (
            <span className={`${styles.link} ${next.state !== "idle" ? styles.linkOn : ""}`} aria-hidden="true">
              {i === boundaryAfter && (
                <span className={styles.boundary}>
                  <span className={styles.boundaryLabel}>
                    <Icon name="shieldCheck" size={13} /> network boundary
                    <em>{outside ? "LLM outside" : "LLM on this machine"}</em>
                  </span>
                </span>
              )}
              {i === boundaryAfter && next.state === "active" && <span className={styles.packet} />}
            </span>
          )}
        </li>
        );
      })}
    </ol>
  );
}
