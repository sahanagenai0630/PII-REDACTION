import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, GatewayError, type Role } from "../api";
import { EntityTable } from "../components/EntityTable";
import { Icon } from "../components/Icon";
import { Pipeline, type Stage, type StageState } from "../components/Pipeline";
import { OriginalText, RestoredText, TokenText } from "../components/Text";
import { HOLD_TEXT } from "../copy";
import type { DemoInfo, EntityType, RedactResponse, RoundtripResponse, Sample, SystemId, Task } from "../types";
import ui from "../ui.module.css";
import styles from "./Live.module.css";

const SYSTEMS: { id: SystemId; name: string; hint: string }[] = [
  { id: "A", name: "A · Rules", hint: "patterns + checksums" },
  { id: "B", name: "B · Model", hint: "NER model alone" },
  { id: "C", name: "C · Hybrid", hint: "rules + model" },
  { id: "D", name: "D · + LLM check", hint: "local Qwen on unsure spans" },
];

const TASKS: { id: Task; label: string }[] = [
  { id: "draft_reply", label: "Draft a reply" },
  { id: "summarise", label: "Summarise for a case worker" },
  { id: "classify_intent", label: "Classify the intent" },
];

/** A letter with an unvalidated 13-digit reference and no cue: the hold logic stops it for review. */
const HELD_SAMPLE: Sample = {
  id: "held",
  title: "Unclear reference number (gets held)",
  lang: "en",
  text: "Dear Sir,\nMy reference is 4521 8890 1234 5 and the money has still not arrived.\nI am Rohan Mehta, you can reach me on +91 98201 44551.\nRegards,\nRohan Mehta",
};

const LANG_LABEL: Record<string, string> = { en: "EN", hi: "HI", "hi-Latn": "Hinglish", de: "DE", fr: "FR", es: "ES" };

type Phase = "idle" | "detecting" | "detected" | "checking" | "llm" | "done" | "held" | "blocked" | "error";

interface Run {
  phase: Phase;
  redact?: RedactResponse;
  rt?: RoundtripResponse;
  detectMs?: number;
  llmMs?: number;
  llmStart?: number;
  detectStart?: number;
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

export function Live({
  info,
  role,
  onOpenReview,
  onChanged,
}: {
  info: DemoInfo | null;
  role: Role;
  onOpenReview: () => void;
  onChanged: () => void;
}) {
  const [samples, setSamples] = useState<Sample[]>([]);
  const [sampleId, setSampleId] = useState<string>("");
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(false);
  const [system, setSystem] = useState<SystemId>("C");
  const [task, setTask] = useState<Task>("draft_reply");
  const [run, setRun] = useState<Run>({ phase: "idle" });
  const [active, setActive] = useState<string | null>(null);
  const runId = useRef(0);

  useEffect(() => {
    api
      .samples()
      .then((s) => {
        const all = [...s, HELD_SAMPLE];
        const first = all.find((x) => x.id === "claim") ?? all[0] ?? HELD_SAMPLE;
        setSamples(all);
        setSampleId(first.id);
        setText(first.text);
      })
      .catch(() => {
        setSamples([HELD_SAMPLE]);
        setSampleId(HELD_SAMPLE.id);
        setText(HELD_SAMPLE.text);
      });
  }, []);

  const pick = (s: Sample) => {
    setSampleId(s.id);
    setText(s.text);
    setEditing(false);
    setRun({ phase: "idle" });
  };

  const busy = ["detecting", "detected", "checking", "llm"].includes(run.phase);

  const go = useCallback(async () => {
    if (!text.trim() || busy) return;
    const id = ++runId.current;
    const alive = () => id === runId.current;
    setActive(null);
    setRun({ phase: "detecting", detectStart: performance.now() });
    const t0 = performance.now();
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
    const detectMs = performance.now() - t0;
    setRun({ phase: "detected", redact, detectMs });
    if (redact.held) {
      window.setTimeout(() => alive() && setRun({ phase: "held", redact, detectMs }), 700);
      onChanged();
      return;
    }
    await new Promise((r) => window.setTimeout(r, 750));
    if (!alive()) return;
    setRun({ phase: "checking", redact, detectMs });
    await new Promise((r) => window.setTimeout(r, 380));
    if (!alive()) return;
    const llmStart = performance.now();
    setRun({ phase: "llm", redact, detectMs, llmStart });
    try {
      const rt = await api.roundtrip(text, system, task);
      if (!alive()) return;
      setRun({ phase: "done", redact, detectMs, llmMs: performance.now() - llmStart, rt });
    } catch (e) {
      if (!alive()) return;
      const err = e instanceof GatewayError ? e : new GatewayError(0, "error", String(e));
      const phase: Phase = err.code === "egress_blocked" ? "blocked" : err.code === "held_for_review" ? "held" : "error";
      setRun({ phase, redact, detectMs, error: { code: err.code, message: err.message } });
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

  const elapsed = useElapsed(run.llmStart, run.phase === "llm");
  const detectElapsed = useElapsed(run.detectStart, run.phase === "detecting");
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

  const st = (phases: Phase[], doneAfter: Phase[]): StageState =>
    phases.includes(run.phase) ? "active" : doneAfter.includes(run.phase) ? "done" : "idle";
  const restoreLocked = run.phase === "done" && !run.rt?.restored_text;
  const stages: Stage[] = [
    {
      id: "detect",
      title: "Detect",
      detail:
        system === "A"
          ? "Patterns, checksums, cue words"
          : system === "B"
            ? "Local NER model"
            : system === "D"
              ? "Hybrid, then a local LLM checks unsure spans"
              : "Rules for IDs, model for names",
      icon: "scan",
      state: st(["detecting"], ["detected", "checking", "llm", "done", "held", "blocked"]),
      ms: run.phase === "detecting" ? detectElapsed : run.detectMs,
    },
    {
      id: "redact",
      title: "Redact",
      detail: "Swap for placeholders; real values to the encrypted vault",
      icon: "tag",
      state: run.phase === "held" ? "held" : st([], ["detected", "checking", "llm", "done", "blocked"]),
    },
    {
      id: "check",
      title: "Outbound check",
      detail: "Re-scan the outgoing text; block on any ID",
      icon: "shield",
      state: run.phase === "blocked" ? "blocked" : st(["checking"], ["llm", "done"]),
    },
    {
      id: "llm",
      title: "LLM",
      detail: info ? info.llm.label.replace(/^(local|external) · /, "") : "Language model",
      icon: "sparkle",
      state: st(["llm"], ["done"]),
      ms: run.phase === "llm" ? elapsed : run.llmMs,
    },
    {
      id: "restore",
      title: "Restore",
      detail: restoreLocked ? "Needs the case-officer role" : "Put real values back; audited",
      icon: "restore",
      state: restoreLocked ? "locked" : st([], ["done"]),
    },
  ];

  const nDetails = new Set(spans.map((s) => s.placeholder)).size;
  const sample = samples.find((s) => s.id === sampleId);
  const restore = run.rt?.restore;

  return (
    <div className={styles.page}>
      <section className={styles.hero}>
        <div>
          <div className={ui.eyebrow}>Personal data never leaves the network</div>
          <h1 className={styles.h1}>Redact before the LLM. Restore after.</h1>
          <p className={styles.lede}>
            Pick a synthetic customer letter and run it. The gateway finds personal details, sends only placeholders to the language model and puts the
            real values back into the reply, for people allowed to see them.
          </p>
        </div>
      </section>

      <section className={`${ui.card} ${styles.composer}`} aria-label="Letter">
        <div className={styles.samples} role="tablist" aria-label="Sample letters">
          {samples.map((s) => (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={s.id === sampleId}
              className={styles.sample}
              onClick={() => pick(s)}
            >
              <span className={styles.lang}>{LANG_LABEL[s.lang] ?? s.lang}</span>
              {s.title}
            </button>
          ))}
        </div>

        <div className={styles.letterBox}>
          {editing ? (
            <textarea
              className={styles.textarea}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                setSampleId("");
                setRun({ phase: "idle" });
              }}
              rows={Math.min(14, Math.max(6, text.split("\n").length + 1))}
              aria-label="Letter text"
              spellCheck={false}
              autoFocus
            />
          ) : (
            <button type="button" className={styles.letterPreview} onClick={() => setEditing(true)} title="Click to edit">
              <span>{text || "Pick a sample or write your own letter."}</span>
              <span className={styles.editHint}>
                <Icon name="marker" size={13} /> Edit
              </span>
            </button>
          )}
        </div>

        <div className={styles.controls}>
          <div className={ui.segmented} role="group" aria-label="Detection system">
            {SYSTEMS.map((s) => {
              const planned = info ? info.systems.planned.includes(s.id) : s.id === "D";
              return (
                <button
                  key={s.id}
                  type="button"
                  className={ui.segment}
                  aria-pressed={system === s.id}
                  disabled={planned || busy}
                  onClick={() => setSystem(s.id)}
                  title={planned ? "Planned: not built in this POC" : undefined}
                >
                  <strong>{s.name}</strong>
                  <span>{s.hint}</span>
                </button>
              );
            })}
          </div>
          <select className={ui.select} value={task} onChange={(e) => setTask(e.target.value as Task)} aria-label="Task for the LLM" disabled={busy}>
            {TASKS.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </select>
          <button type="button" className={`${ui.btn} ${ui.primary} ${styles.run}`} onClick={() => void go()} disabled={busy || !text.trim()}>
            {busy ? <span className={styles.spinner} aria-hidden="true" /> : <Icon name="play" size={16} />}
            {busy ? "Running…" : "Run letter"}
            {!busy && <span className={ui.kbd}>Ctrl ↵</span>}
          </button>
        </div>
      </section>

      <Pipeline stages={stages} boundaryAfter={2} llmWhere={info?.llm.where ?? "on this machine"} />

      {run.phase === "held" && run.redact && (
        <div className={`${ui.banner} ${ui.bannerWarn}`} role="status">
          <Icon name="pause" size={22} />
          <p>
            <strong>Held for human review. Nothing was sent to the LLM.</strong>
            {run.redact.hold_reasons.map((r) => HOLD_TEXT[r] ?? r).join(" ")}
          </p>
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={onOpenReview}>
            Open review queue <Icon name="arrowRight" size={14} />
          </button>
        </div>
      )}
      {run.phase === "blocked" && (
        <div className={`${ui.banner} ${ui.bannerErr}`} role="alert">
          <Icon name="shield" size={22} />
          <p>
            <strong>Blocked at the network boundary.</strong>
            The outbound check still saw an identifier ({run.error?.message.replace("outgoing text still had ", "")}), so nothing left the network. This is
            the safety net that catches what a detector misses.
          </p>
          <span />
        </div>
      )}
      {run.phase === "error" && (
        <div className={`${ui.banner} ${ui.bannerErr}`} role="alert">
          <Icon name="alert" size={22} />
          <p>
            <strong>{run.error?.code === "llm_unavailable" ? "The language model did not answer." : "Something went wrong."}</strong>
            {run.error?.message}. Nothing was retried with other text.
          </p>
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => void go()}>
            Try again
          </button>
        </div>
      )}
      {run.phase === "done" && (
        <div className={`${ui.banner} ${ui.bannerOk}`} role="status">
          <Icon name="shieldCheck" size={22} />
          <p>
            <strong>
              {nDetails} personal {nDetails === 1 ? "detail" : "details"} masked · 0 left the network
              {restore ? ` · ${restore.restored.length} restored` : ""}
            </strong>
            Reply by {run.rt ? (info?.llm.label ?? "the LLM") : "the LLM"} in {((run.llmMs ?? 0) / 1000).toFixed(1)} s.
            {restore && restore.invented.length > 0 ? ` The model invented ${restore.invented.join(", ")}: flagged, never filled in.` : ""}
          </p>
          <span />
        </div>
      )}

      <section className={styles.panels} aria-label="What each side sees">
        <article className={`${ui.card} ${styles.panel}`}>
          <header className={styles.panelHead}>
            <span className={styles.panelTitle}>
              <span className={styles.step}>1</span> Original letter
            </span>
            <span className={`${ui.pill} ${ui.pillNavy}`}>
              <Icon name="lock" size={12} /> Inside the network
            </span>
          </header>
          <div className={styles.panelBody}>
            {spans.length > 0 ? (
              <OriginalText text={text} spans={spans} active={active} onHover={setActive} key={run.redact?.request_id} />
            ) : (
              <p className={styles.plain}>{text}</p>
            )}
          </div>
          {sample && <footer className={styles.panelFoot}>{sample.title}</footer>}
        </article>

        <article className={`${ui.card} ${styles.panel}`}>
          <header className={styles.panelHead}>
            <span className={styles.panelTitle}>
              <span className={styles.step}>2</span> Sent to the LLM
            </span>
            <span className={`${ui.pill} ${redactedText ? ui.pillBlue : ui.pillNeutral}`}>
              <Icon name="globe" size={12} /> Crosses the boundary
            </span>
          </header>
          <div className={styles.panelBody}>
            {redactedText ? (
              <TokenText text={redactedText} types={types} active={active} onHover={setActive} key={run.redact?.request_id} />
            ) : (
              <Placeholder busy={run.phase === "detecting"} text="The redacted letter appears here. Only this text may leave the network." />
            )}
          </div>
        </article>

        <article className={`${ui.card} ${styles.panel}`}>
          <header className={styles.panelHead}>
            <span className={styles.panelTitle}>
              <span className={styles.step}>3</span> LLM reply
            </span>
            {run.rt && <span className={`${ui.pill} ${ui.pillNeutral}`}>{info?.llm.label.replace(/^(local|external) · /, "") ?? "LLM"}</span>}
          </header>
          <div className={styles.panelBody}>
            {run.rt ? (
              <TokenText text={run.rt.llm_reply} types={types} active={active} onHover={setActive} key={run.rt.request_id} />
            ) : run.phase === "llm" || run.phase === "checking" ? (
              <div className={styles.waiting}>
                <div className={ui.skeleton} aria-hidden="true">
                  <span style={{ width: "92%" }} />
                  <span style={{ width: "78%" }} />
                  <span style={{ width: "85%" }} />
                  <span style={{ width: "40%" }} />
                </div>
                <p className={styles.waitNote}>
                  <Icon name="cpu" size={14} /> The model only ever sees placeholders · {(elapsed / 1000).toFixed(1)} s
                </p>
              </div>
            ) : (
              <Placeholder text="The model's answer, with placeholders kept exactly as written." />
            )}
          </div>
        </article>

        <article className={`${ui.card} ${styles.panel} ${run.rt?.restored_text ? styles.panelOk : ""}`}>
          <header className={styles.panelHead}>
            <span className={styles.panelTitle}>
              <span className={styles.step}>4</span> Restored reply
            </span>
            <span className={`${ui.pill} ${ui.pillNavy}`}>
              <Icon name="lock" size={12} /> Inside the network
            </span>
          </header>
          <div className={styles.panelBody}>
            {run.rt?.restored_text ? (
              <RestoredText text={run.rt.restored_text} values={values} types={types} active={active} onHover={setActive} />
            ) : restoreLocked ? (
              <div className={styles.locked}>
                <span className={styles.lockIcon}>
                  <Icon name="lock" size={22} />
                </span>
                <strong>Real values stay in the vault</strong>
                <p>
                  You are signed in as a <b>viewer</b>. Only the case-officer role may restore, and every restore is written to the audit log.
                  {role === "viewer" ? " Switch role at the top right to see it." : ""}
                </p>
              </div>
            ) : (
              <Placeholder text="The reply with the real values put back, for the case-officer role only." />
            )}
          </div>
          {restore && (
            <footer className={styles.panelFoot}>
              <span className={styles.stat}>
                <Icon name="check" size={13} /> {restore.restored.length} restored
              </span>
              <span className={restore.invented.length ? styles.statWarn : styles.stat}>{restore.invented.length} invented</span>
              <span className={restore.ambiguous.length ? styles.statWarn : styles.stat}>{restore.ambiguous.length} ambiguous</span>
              <span className={styles.stat}>{restore.unrestored.length} not used by the model</span>
            </footer>
          )}
        </article>
      </section>

      {spans.length > 0 && (
        <section className={`${ui.card} ${ui.cardPad} ${ui.enter}`} aria-label="Detected details">
          <div className={ui.cardHead}>
            <h2 className={ui.cardTitle}>
              <Icon name="tag" size={16} /> What was found
            </h2>
            <span className={`${ui.pill} ${ui.pillNeutral}`}>
              System {system} · {nDetails} placeholders · {spans.length} mentions
            </span>
          </div>
          <EntityTable spans={spans} active={active} onHover={setActive} />
        </section>
      )}
    </div>
  );
}

function Placeholder({ text, busy = false }: { text: string; busy?: boolean }) {
  return busy ? (
    <div className={ui.skeleton} aria-hidden="true">
      <span style={{ width: "88%" }} />
      <span style={{ width: "72%" }} />
      <span style={{ width: "80%" }} />
    </div>
  ) : (
    <p className={styles.empty}>{text}</p>
  );
}
