import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, GatewayError } from "../api";
import { EntityTable } from "../components/EntityTable";
import { Icon } from "../components/Icon";
import { OriginalText, RestoredText, TokenText } from "../components/Text";
import { HOLD_TEXT } from "../copy";
import type { DemoInfo, EntityType, RedactResponse, RoundtripResponse, Sample, SystemId, Task } from "../types";
import ui from "../ui.module.css";
import styles from "./Live.module.css";

const METHODS: { id: SystemId; name: string; text: string }[] = [
  { id: "C", name: "Hybrid", text: "Rules for ID numbers, an AI model for names and addresses. Recommended." },
  { id: "D", name: "Hybrid + local check", text: "Hybrid, plus a small local AI that double-checks unsure details. Fewer letters for review, slower." },
  { id: "A", name: "Rules only", text: "Patterns and check digits. The simple baseline we compare against." },
  { id: "B", name: "AI model only", text: "The detection model on its own, for comparison." },
];

const TASKS: { id: Task; label: string }[] = [
  { id: "draft_reply", label: "Draft a reply" },
  { id: "summarise", label: "Summarise" },
  { id: "classify_intent", label: "Classify the request" },
];

/** A letter with an unclear 13-digit reference and no cue word: the gateway holds it for a person. */
const HELD_SAMPLE: Sample = {
  id: "held",
  title: "Unclear reference number (held for review)",
  lang: "en",
  text: "Dear Sir,\nMy reference is 4521 8890 1234 5 and the money has still not arrived.\nI am Rohan Mehta, you can reach me on +91 98201 44551.\nRegards,\nRohan Mehta",
};

type Phase = "idle" | "masking" | "masked" | "ai" | "done" | "held" | "blocked" | "error";

interface Run {
  phase: Phase;
  redact?: RedactResponse;
  rt?: RoundtripResponse;
  maskMs?: number;
  aiMs?: number;
  started?: number;
  error?: { code: string; message: string };
}

function useElapsed(since: number | undefined, running: boolean): number {
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    if (!running) return;
    const t = window.setInterval(() => setNow(performance.now()), 100);
    return () => window.clearInterval(t);
  }, [running]);
  return since && running ? now - since : 0;
}

const secs = (ms: number | undefined) => (ms === undefined ? "" : ms < 1000 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} s`);

export function Live({
  info,
  onOpenReview,
  onChanged,
  preset = null,
  onPresetUsed,
}: {
  info: DemoInfo | null;
  onOpenReview: () => void;
  onChanged: () => void;
  preset?: string | null;
  onPresetUsed?: () => void;
}) {
  const [samples, setSamples] = useState<Sample[]>([]);
  const [sampleId, setSampleId] = useState("");
  const [text, setText] = useState("");
  const [system, setSystem] = useState<SystemId>("C");
  const [task, setTask] = useState<Task>("draft_reply");
  const [run, setRun] = useState<Run>({ phase: "idle" });
  const [active, setActive] = useState<string | null>(null);
  const [showReal, setShowReal] = useState(true);
  const [advanced, setAdvanced] = useState(false);
  const [details, setDetails] = useState(false);
  const runId = useRef(0);
  const loadHeld = useRef(preset === HELD_SAMPLE.id); // opened from Review: load the held sample, ready to run

  useEffect(() => {
    api
      .samples()
      .then((s) => {
        const all = [...s, HELD_SAMPLE];
        const first = loadHeld.current ? HELD_SAMPLE : (all.find((x) => x.id === "claim") ?? all[0] ?? HELD_SAMPLE);
        setSamples(all);
        setSampleId(first.id);
        setText(first.text);
        if (loadHeld.current) onPresetUsed?.();
      })
      .catch(() => {
        setSamples([HELD_SAMPLE]);
        setSampleId(HELD_SAMPLE.id);
        setText(HELD_SAMPLE.text);
      });
  }, []);

  const busy = run.phase === "masking" || run.phase === "masked" || run.phase === "ai";

  const go = useCallback(async () => {
    if (!text.trim() || busy) return;
    const id = ++runId.current;
    const alive = () => id === runId.current;
    setActive(null);
    setDetails(false);
    setShowReal(true);
    const t0 = performance.now();
    setRun({ phase: "masking", started: t0 });
    let redact: RedactResponse;
    try {
      redact = await api.redact(text, system);
    } catch (e) {
      if (!alive()) return;
      const err = e instanceof GatewayError ? e : new GatewayError(0, "error", String(e));
      setRun({ phase: "error", error: { code: err.code, message: err.message } });
      return;
    }
    if (!alive()) return;
    const maskMs = performance.now() - t0;
    setRun({ phase: "masked", redact, maskMs });
    if (redact.held) {
      window.setTimeout(() => alive() && setRun({ phase: "held", redact, maskMs }), 600);
      onChanged();
      return;
    }
    await new Promise((r) => window.setTimeout(r, 700));
    if (!alive()) return;
    const aiStart = performance.now();
    setRun({ phase: "ai", redact, maskMs, started: aiStart });
    try {
      const rt = await api.roundtrip(text, system, task);
      if (!alive()) return;
      setRun({ phase: "done", redact, maskMs, aiMs: performance.now() - aiStart, rt });
    } catch (e) {
      if (!alive()) return;
      const err = e instanceof GatewayError ? e : new GatewayError(0, "error", String(e));
      const phase: Phase = err.code === "egress_blocked" ? "blocked" : err.code === "held_for_review" ? "held" : "error";
      setRun({ phase, redact, maskMs, error: { code: err.code, message: err.message } });
      onChanged();
    }
  }, [text, system, task, busy, onChanged]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") void go();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  const elapsed = useElapsed(run.started, run.phase === "masking" || run.phase === "ai");
  const spans = run.rt?.spans ?? run.redact?.spans ?? [];
  const redactedText = run.rt?.redacted_text ?? run.redact?.redacted_text ?? "";
  const types = useMemo(() => {
    const m = new Map<string, EntityType>();
    for (const s of spans) if (s.placeholder) m.set(s.placeholder, s.type);
    return m;
  }, [spans]);
  const values = useMemo(() => {
    const m = new Map<string, string>();
    for (const s of spans) if (s.placeholder && !m.has(s.placeholder)) m.set(s.placeholder, s.text);
    return m;
  }, [spans]);

  const found = new Set(spans.map((s) => s.placeholder)).size;
  const method = METHODS.find((m) => m.id === system) ?? METHODS[0]!;
  const restore = run.rt?.restore;
  const stage = (a: Phase[], d: Phase[]) => (a.includes(run.phase) ? "active" : d.includes(run.phase) ? "done" : "idle");
  const steps = [
    { title: "Mask personal data", note: run.phase === "masking" ? secs(elapsed) : secs(run.maskMs), state: run.phase === "held" ? "held" : stage(["masking"], ["masked", "ai", "done", "blocked"]) },
    { title: "AI writes the reply", note: run.phase === "ai" ? secs(elapsed) : secs(run.aiMs), state: run.phase === "blocked" ? "blocked" : stage(["ai"], ["done"]) },
    { title: "Put real values back", note: restore ? `${restore.restored.length} restored` : "", state: stage([], ["done"]) },
  ];

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <div>
          <h1 className={styles.title}>Redact</h1>
          <p className={styles.sub}>Hide personal data before a letter reaches the AI, then put it back in the reply.</p>
        </div>
      </header>

      {/* ---- 1 · letter ------------------------------------------------------------- */}
      <section className={`${ui.card} ${styles.input}`} aria-label="Letter">
        <div className={styles.sectionHead}>
          <span className={styles.step}>1</span>
          <h2>Customer letter</h2>
          <select
            className={`${ui.select} ${styles.sample}`}
            value={sampleId}
            onChange={(e) => {
              const s = samples.find((x) => x.id === e.target.value);
              if (s) {
                setSampleId(s.id);
                setText(s.text);
                setRun({ phase: "idle" });
              }
            }}
            aria-label="Sample letter"
            disabled={busy}
          >
            {sampleId === "" && <option value="">Your own text</option>}
            {samples.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
        </div>

        <textarea
          className={styles.textarea}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setSampleId("");
            setRun({ phase: "idle" });
          }}
          rows={6}
          spellCheck={false}
          aria-label="Letter text"
          disabled={busy}
        />

        <div className={styles.controls}>
          <button type="button" className={styles.methodToggle} onClick={() => setAdvanced((v) => !v)} aria-expanded={advanced}>
            <Icon name="scan" size={15} /> Detection: <b>{method.name}</b>
            <Icon name="arrowRight" size={13} className={advanced ? styles.rot : ""} />
          </button>
          <label className={styles.taskLabel}>
            AI task
            <select className={ui.select} value={task} onChange={(e) => setTask(e.target.value as Task)} disabled={busy}>
              {TASKS.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className={`${ui.btn} ${ui.primary} ${styles.run}`} onClick={() => void go()} disabled={busy || !text.trim()}>
            {busy ? <span className={styles.spinner} aria-hidden="true" /> : <Icon name="shieldCheck" size={17} />}
            {busy ? "Working…" : "Protect and send"}
          </button>
        </div>

        {advanced && (
          <div className={styles.methods} role="radiogroup" aria-label="Detection method">
            {METHODS.map((m) => {
              const planned = info?.systems.planned.includes(m.id) ?? false;
              return (
                <button
                  key={m.id}
                  type="button"
                  role="radio"
                  aria-checked={system === m.id}
                  className={styles.method}
                  disabled={busy || planned}
                  onClick={() => setSystem(m.id)}
                >
                  <span className={styles.radio} />
                  <span>
                    <strong>{m.name}</strong>
                    <span>{m.text}</span>
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* ---- progress ------------------------------------------------------------- */}
      {run.phase !== "idle" && (
        <ol className={styles.steps} aria-label="Progress">
          {steps.map((s, i) => (
            <li key={s.title} className={`${styles.stepItem} ${styles[s.state]}`}>
              <span className={styles.stepDot}>
                {s.state === "done" ? <Icon name="check" size={14} /> : s.state === "held" ? <Icon name="pause" size={14} /> : s.state === "blocked" ? <Icon name="x" size={14} /> : i + 1}
              </span>
              <span className={styles.stepText}>
                <strong>{s.title}</strong>
                <span>{s.note}</span>
              </span>
            </li>
          ))}
        </ol>
      )}

      {/* ---- outcome banners --------------------------------------------------------- */}
      {run.phase === "held" && run.redact && (
        <div className={`${ui.banner} ${ui.bannerWarn}`} role="status">
          <Icon name="pause" size={20} />
          <p>
            <strong>Held for a person to check. Nothing was sent to the AI.</strong>
            {run.redact.hold_reasons.map((r) => HOLD_TEXT[r] ?? r).join(" ")}
          </p>
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={onOpenReview}>
            Open review <Icon name="arrowRight" size={14} />
          </button>
        </div>
      )}
      {run.phase === "blocked" && (
        <div className={`${ui.banner} ${ui.bannerErr}`} role="alert">
          <Icon name="shield" size={20} />
          <p>
            <strong>Stopped at the bank's boundary.</strong>
            A final check still saw an ID number in the outgoing text, so nothing was sent.
          </p>
          <span />
        </div>
      )}
      {run.phase === "error" && (
        <div className={`${ui.banner} ${ui.bannerErr}`} role="alert">
          <Icon name="alert" size={20} />
          <p>
            <strong>{run.error?.code === "llm_unavailable" ? "The AI model did not answer." : "Something went wrong."}</strong>
            {run.error?.message}
          </p>
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => void go()}>
            Try again
          </button>
        </div>
      )}

      {/* ---- 2 · what the AI received ----------------------------------------------- */}
      {spans.length > 0 || redactedText ? (
        <section className={`${ui.card} ${styles.result}`} aria-label="What the AI received">
          <div className={styles.sectionHead}>
            <span className={styles.step}>2</span>
            <h2>What the AI received</h2>
            <div className={styles.facts}>
              <span className={styles.fact}>
                <b>{found}</b> personal details hidden
              </span>
              <span className={`${styles.fact} ${styles.factOk}`}>
                <Icon name="shieldCheck" size={14} /> <b>0</b> left the bank
              </span>
            </div>
          </div>
          <div className={styles.compare}>
            <div className={styles.col}>
              <div className={styles.colHead}>
                <Icon name="lock" size={13} /> Customer letter <span>stays inside the bank</span>
              </div>
              <div className={styles.box}>
                <OriginalText text={text} spans={spans} active={active} onHover={setActive} key={run.redact?.request_id} />
              </div>
            </div>
            <div className={styles.arrow} aria-hidden="true">
              <Icon name="arrowRight" size={18} />
            </div>
            <div className={styles.col}>
              <div className={styles.colHead}>
                <Icon name="globe" size={13} /> Sent to the AI <span>placeholders only</span>
              </div>
              <div className={`${styles.box} ${styles.boxOut}`}>
                <TokenText text={redactedText} types={types} active={active} onHover={setActive} key={run.redact?.request_id} />
              </div>
            </div>
          </div>
        </section>
      ) : run.phase === "masking" ? (
        <section className={`${ui.card} ${styles.result}`}>
          <div className={ui.skeleton} aria-hidden="true">
            <span style={{ width: "90%" }} />
            <span style={{ width: "75%" }} />
            <span style={{ width: "82%" }} />
          </div>
        </section>
      ) : null}

      {/* ---- 3 · reply ------------------------------------------------------------- */}
      {(run.phase === "ai" || run.phase === "done") && (
        <section className={`${ui.card} ${styles.result}`} aria-label="Reply">
          <div className={styles.sectionHead}>
            <span className={styles.step}>3</span>
            <h2>Reply</h2>
            {run.rt?.restored_text && (
              <div className={ui.segmented} role="group" aria-label="Show">
                <button type="button" className={ui.segment} aria-pressed={showReal} onClick={() => setShowReal(true)}>
                  <strong>With real values</strong>
                </button>
                <button type="button" className={ui.segment} aria-pressed={!showReal} onClick={() => setShowReal(false)}>
                  <strong>As the AI wrote it</strong>
                </button>
              </div>
            )}
          </div>
          <div className={`${styles.box} ${styles.reply}`}>
            {run.phase === "ai" ? (
              <div className={styles.waiting}>
                <div className={ui.skeleton} aria-hidden="true">
                  <span style={{ width: "92%" }} />
                  <span style={{ width: "78%" }} />
                  <span style={{ width: "85%" }} />
                </div>
                <p>
                  <Icon name="cpu" size={14} /> {info?.llm.label.replace(/^(local|external) · /, "") ?? "The AI"} is writing · it only sees placeholders
                </p>
              </div>
            ) : run.rt ? (
              showReal && run.rt.restored_text ? (
                <RestoredText text={run.rt.restored_text} values={values} types={types} active={active} onHover={setActive} />
              ) : (
                <TokenText text={run.rt.llm_reply} types={types} active={active} onHover={setActive} key="ai" />
              )
            ) : null}
          </div>
          {restore && restore.invented.length > 0 && (
            <p className={styles.note}>
              <Icon name="alert" size={13} /> The AI made up {restore.invented.join(", ")}. It was flagged and left as it is, never filled in.
            </p>
          )}
        </section>
      )}

      {/* ---- details ------------------------------------------------------------- */}
      {spans.length > 0 && (
        <section className={styles.detailsWrap}>
          <button type="button" className={styles.detailsToggle} onClick={() => setDetails((v) => !v)} aria-expanded={details}>
            <Icon name="arrowRight" size={13} className={details ? styles.rot : ""} />
            {details ? "Hide details" : "Show details"}
            <span>
              {found} placeholders · {method.name} · masked in {secs(run.maskMs)}
              {run.aiMs ? ` · AI reply in ${secs(run.aiMs)}` : ""}
            </span>
          </button>
          {details && (
            <div className={`${ui.card} ${ui.cardPad} ${ui.enter}`}>
              <EntityTable spans={spans} active={active} onHover={setActive} />
            </div>
          )}
        </section>
      )}
    </div>
  );
}
