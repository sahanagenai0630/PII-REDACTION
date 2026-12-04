import { ASPECT_TEXT, MOOD_TEXT, SIGNAL_TEXT } from "../mvpCopy";
import type { Aspect, SentimentView } from "../types";
import { Icon } from "./Icon";
import styles from "./SentimentCard.module.css";

/**
 * Sentiment at a glance: mood, urgency, what the customer is signalling, and each topic with the quote
 * that backs it. `aspects` are the restored ones for the restore role, otherwise placeholders.
 */
export function SentimentCard({ result, aspects, summary }: { result: SentimentView; aspects: Aspect[]; summary?: string }) {
  const mood = result.overall;
  return (
    <div className={styles.card}>
      <div className={styles.top}>
        <span className={`${styles.mood} ${styles[mood]}`}>
          <Icon name="smile" size={18} /> {MOOD_TEXT[mood] ?? mood}
        </span>
        {result.urgency && (
          <span className={`${styles.urgency} ${result.urgency === "high" ? styles.high : ""}`}>
            {result.urgency === "high" ? "Urgent" : result.urgency === "medium" ? "Medium urgency" : "Not urgent"}
          </span>
        )}
        {result.signals.map((s) => (
          <span key={s} className={styles.signal}>
            {SIGNAL_TEXT[s] ?? s}
          </span>
        ))}
      </div>

      {summary && <p className={styles.summary}>{summary}</p>}

      {aspects.length > 0 && (
        <ul className={styles.aspects}>
          {aspects.map((a, i) => (
            <li key={i}>
              <span className={`${styles.dot} ${styles[a.sentiment]}`} aria-label={a.sentiment} />
              <strong>{ASPECT_TEXT[a.aspect] ?? a.aspect}</strong>
              <q>{a.evidence}</q>
            </li>
          ))}
        </ul>
      )}

    </div>
  );
}
