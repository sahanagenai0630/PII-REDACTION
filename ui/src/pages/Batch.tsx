import { useEffect, useRef, useState } from "react";
import { download, GatewayError, v2 } from "../api";
import { Icon } from "../components/Icon";
import { ASPECT_TEXT, MOOD_TEXT, SIGNAL_TEXT } from "../mvpCopy";
import type { V2Job } from "../types";
import ui from "../ui.module.css";
import live from "./Flow.module.css";
import styles from "./Batch.module.css";

const BASE = import.meta.env.DEV ? "/api" : "";
const MOODS = ["negative", "mixed", "neutral", "positive"] as const;

export function Batch() {
  const [mode, setMode] = useState<"fast" | "ai">("fast");
  const [job, setJob] = useState<V2Job | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const running = job !== null && (job.status === "queued" || job.status === "running");

  useEffect(() => {
    if (!job || !running) return;
    const t = window.setInterval(() => {
      v2.job(job.id)
        .then(setJob)
        .catch(() => undefined);
    }, 1000);
    return () => window.clearInterval(t);
  }, [job?.id, running]);

  async function start(file: File) {
    setError("");
    setBusy(true);
    try {
      setJob(await v2.batch(file, mode));
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function example() {
    const res = await fetch(`${BASE}/v2/samples/reviews.csv`);
    if (!res.ok) return setError("The example file is missing.");
    await start(new File([await res.blob()], "example_reviews.csv", { type: "text/csv" }));
  }

  const s = job?.summary;
  const total = s ? Object.values(s.overall).reduce((a, b) => a + b, 0) : 0;
  const pct = (n: number) => (total ? Math.round((n / total) * 100) : 0);
  const urgent = job?.rows?.filter((r) => s?.urgent_rows.includes(r.row)) ?? [];

  return (
    <div className={live.page}>
      <header className={live.head}>
        <div>
          <h1 className={live.title}>Many at once</h1>
          <p className={live.sub}>A whole file of reviews or complaints, summed up in one view. Every row is protected before anything reads it.</p>
        </div>
      </header>

      {!job && (
        <section className={`${ui.card} ${live.input}`}>
          <div className={live.sectionHead}>
            <span className={live.step}>1</span>
            <h2>How should each row be read?</h2>
          </div>
          <div className={styles.modes} role="radiogroup" aria-label="How to read each row">
            {[
              { id: "fast" as const, name: "Quick", text: "Simple keywords. About a second a row." },
              { id: "ai" as const, name: "Thorough", text: "The AI reads every row. Better at mood and topics; about a minute a row on a laptop." },
            ].map((m) => (
              <button key={m.id} type="button" role="radio" aria-checked={mode === m.id} className={live.method} onClick={() => setMode(m.id)} disabled={busy}>
                <span className={live.radio} />
                <span>
                  <strong>{m.name}</strong>
                  <span>{m.text}</span>
                </span>
              </button>
            ))}
          </div>

          <div className={`${live.sectionHead} ${styles.second}`}>
            <span className={live.step}>2</span>
            <h2>Choose your file</h2>
          </div>
          <label className={styles.drop}>
            <input ref={fileRef} type="file" accept=".csv,.xlsx,.txt" hidden disabled={busy} onChange={(e) => e.target.files?.[0] && void start(e.target.files[0])} />
            {busy ? <span className={`${live.spinner} ${styles.darkSpin}`} /> : <Icon name="upload" size={20} />}
            <span>
              <strong>{busy ? "Reading the file…" : "Choose a CSV or Excel file"}</strong>
              <span>One text per row, up to 500 rows. The column with the text is found by itself.</span>
            </span>
          </label>
          <p className={styles.or}>
            No file to hand?{" "}
            <button type="button" className={styles.link} onClick={() => void example()} disabled={busy}>
              Try 40 example reviews
            </button>
          </p>
        </section>
      )}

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
              <strong>{running ? "Working…" : job.status === "cancelled" ? "Stopped" : "Done"}</strong>
              <span>
                {job.done} of {job.total} rows{s.seconds ? ` · ${s.seconds} s` : ""}
                {s.held > 0 && ` · ${s.held} kept back for a person (not sent)`}
                {s.held > 0 && !running && (
                  <>
                    {" "}
                    <a href="#/check" className={styles.link}>
                      Check them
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
                  <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => setJob(null)}>
                    Start again
                  </button>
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
