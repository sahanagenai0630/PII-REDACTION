import { useEffect, useRef, useState } from "react";
import { download, GatewayError, v2 } from "../api";
import { Icon } from "../components/Icon";
import { ASPECT_TEXT, MOOD_TEXT, SIGNAL_TEXT } from "../mvpCopy";
import type { V2Job } from "../types";
import ui from "../ui.module.css";
import live from "./Flow.module.css";
import styles from "./Batch.module.css";

const MOODS = ["negative", "mixed", "neutral", "positive"] as const;

/** A spreadsheet of reviews or complaints, one per row: every row protected, then summed up in one view.
 *  Opened from Protect when the file is a spreadsheet. */
export function Rows({ file }: { file: File }) {
  const [job, setJob] = useState<V2Job | null>(null);
  const [error, setError] = useState("");
  const started = useRef<File | null>(null);

  const running = job !== null && (job.status === "queued" || job.status === "running");

  useEffect(() => {
    if (started.current === file) return;
    started.current = file;
    setJob(null);
    setError("");
    v2.batch(file, "fast")
      .then(setJob)
      .catch((e) => setError(e instanceof GatewayError ? e.message : String(e)));
  }, [file]);

  useEffect(() => {
    if (!job || !running) return;
    const t = window.setInterval(() => {
      v2.job(job.id)
        .then(setJob)
        .catch(() => undefined);
    }, 1000);
    return () => window.clearInterval(t);
  }, [job?.id, running]);

  const s = job?.summary;
  const total = s ? Object.values(s.overall).reduce((a, b) => a + b, 0) : 0;
  const pct = (n: number) => (total ? Math.round((n / total) * 100) : 0);
  const urgent = job?.rows?.filter((r) => s?.urgent_rows.includes(r.row)) ?? [];

  return (
    <div className={live.page}>
      {error && (
        <div className={`${ui.banner} ${ui.bannerErr}`} role="alert">
          <Icon name="alert" size={20} />
          <p>
            <strong>That did not work.</strong>
            {error}
          </p>
          <span />
        </div>
      )}

      {job && s && (
        <>
          <section className={`${ui.card} ${live.result}`} aria-label="Progress">
            <div className={styles.progressHead}>
              <strong>{running ? "Reading every row…" : job.status === "cancelled" ? "Stopped" : "Every row read"}</strong>
              <span>
                {job.done} of {job.total} rows{s.seconds ? ` · ${s.seconds} s` : ""}
                {s.held > 0 && ` · ${s.held} waiting for a quick look (not sent)`}
                {s.held > 0 && !running && (
                  <>
                    {" "}
                    <a href="#/check" className={styles.link}>
                      Look now
                    </a>
                  </>
                )}
              </span>
              {running ? (
                <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => void v2.cancel(job.id)}>
                  Stop
                </button>
              ) : (
                <span className={styles.doneActions}>
                  <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.small}`} onClick={() => void download(`/v2/batch/${job.id}/export`, "results_safe.csv")}>
                    <Icon name="download" size={14} /> Download results
                  </button>
                </span>
              )}
            </div>
            <div className={styles.bar}>
              <span style={{ width: `${(job.done / Math.max(1, job.total)) * 100}%` }} />
            </div>
          </section>

          <div className={styles.tiles}>
            <Tile value={s.analysed} label="analysed" />
            <Tile value={`${pct(s.overall.negative ?? 0)}%`} label="negative" tone="err" />
            <Tile value={s.urgent_rows.length} label="urgent" tone={s.urgent_rows.length ? "err" : undefined} />
            <Tile value={s.values_masked} label="personal details hidden" tone="ok" />
          </div>

          {total > 0 && (
            <section className={`${ui.card} ${ui.cardPad}`} aria-label="Mood">
              <h2 className={styles.h2}>Mood</h2>
              <div className={styles.stack} role="img" aria-label={MOODS.map((m) => `${MOOD_TEXT[m]} ${pct(s.overall[m] ?? 0)}%`).join(", ")}>
                {MOODS.map((m) => (s.overall[m] ? <span key={m} className={styles[m]} style={{ flex: s.overall[m] }} title={`${MOOD_TEXT[m]}: ${s.overall[m]}`} /> : null))}
              </div>
              <div className={styles.legend}>
                {MOODS.map((m) => (
                  <span key={m}>
                    <i className={styles[m]} /> {MOOD_TEXT[m]} {pct(s.overall[m] ?? 0)}%
                  </span>
                ))}
              </div>
            </section>
          )}

          <div className={styles.two}>
            <ListCard title="What customers are signalling" items={Object.entries(s.signals).map(([k, n]) => [SIGNAL_TEXT[k] ?? k, n])} />
            <ListCard title="Most complained about" items={s.top_negative_topics.map(([k, n]) => [ASPECT_TEXT[k] ?? k, n])} />
          </div>

          {urgent.length > 0 && (
            <section className={`${ui.card} ${ui.cardPad}`} aria-label="Urgent">
              <h2 className={styles.h2}>Urgent, first</h2>
              <ul className={styles.urgent}>
                {urgent.map((r) => (
                  <li key={r.row}>
                    <span className={styles.rowNo}>Row {r.row}</span>
                    <span>{r.masked_text}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}

function Tile({ value, label, tone }: { value: number | string; label: string; tone?: "ok" | "err" }) {
  return (
    <div className={`${ui.card} ${styles.tile} ${tone ? styles[tone] : ""}`}>
      <b>{value}</b>
      <span>{label}</span>
    </div>
  );
}

function ListCard({ title, items }: { title: string; items: [string, number][] }) {
  return (
    <section className={`${ui.card} ${ui.cardPad}`}>
      <h2 className={styles.h2}>{title}</h2>
      {items.length === 0 ? (
        <p className={styles.empty}>Nothing yet</p>
      ) : (
        <ul className={styles.list}>
          {items.slice(0, 6).map(([k, n]) => (
            <li key={k}>
              <span>{k}</span>
              <b>{n}</b>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
