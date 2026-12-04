import { useEffect, useMemo, useRef, useState } from "react";
import { download, GatewayError, v2 } from "../api";
import { Icon } from "../components/Icon";
import { SentimentCard } from "../components/SentimentCard";
import { OriginalText, RestoredText, TokenText } from "../components/Text";
import { TrustList } from "../components/TrustList";
import { HELD_TEXT, TASKS } from "../mvpCopy";
import type { EntityType, RedactedSpan, V2Analysis, V2Document, V2Sample, V2Task } from "../types";
import ui from "../ui.module.css";
import live from "./Live.module.css";
import styles from "./Analyse.module.css";

type Mode = "text" | "file";

const secs = (ms?: number) => (ms === undefined ? "" : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`);

function maps(spans: RedactedSpan[]) {
  const types = new Map<string, EntityType>();
  const values = new Map<string, string>();
  for (const s of spans) {
    if (!s.placeholder) continue;
    types.set(s.placeholder, s.type);
    if (!values.has(s.placeholder)) values.set(s.placeholder, s.text);
  }
  return { types, values };
}

export function Analyse({ aiLabel }: { aiLabel: string }) {
  const [mode, setMode] = useState<Mode>("text");
  const [samples, setSamples] = useState<V2Sample[]>([]);
  const [sampleId, setSampleId] = useState("");
  const [text, setText] = useState("");
  const [task, setTask] = useState<V2Task>("sentiment");
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState<"" | "masking" | "ai" | "upload">("");
  const [res, setRes] = useState<V2Analysis | null>(null);
  const [doc, setDoc] = useState<V2Document | null>(null);
  const [error, setError] = useState("");
  const [real, setReal] = useState(true);
  const [active, setActive] = useState<string | null>(null);
  const [started, setStarted] = useState(0);
  const [now, setNow] = useState(0);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    v2.samples()
      .then((s) => {
        setSamples(s);
        const first = s[0];
        if (first) pick(first);
      })
      .catch(() => setSamples([]));
  }, []);

  useEffect(() => {
    if (!busy) return;
    const t = window.setInterval(() => setNow(performance.now()), 200);
    return () => window.clearInterval(t);
  }, [busy]);

  function pick(s: V2Sample) {
    setSampleId(s.id);
    setText(s.text);
    setTask(s.task);
    setQuestion(s.question ?? "");
    setRes(null);
    setError("");
  }

  const taskInfo = TASKS.find((t) => t.id === task) ?? TASKS[0]!;
  const needsQuestion = task === "ask";
  const sendsToAi = task !== "redact_only";

  async function run() {
    if (busy) return;
    setError("");
    setRes(null);
    setReal(true);
    setStarted(performance.now());
    try {
      if (mode === "text") {
        if (!text.trim()) return;
        setBusy(sendsToAi ? "ai" : "masking");
        setRes(await v2.analyse(text, task, needsQuestion ? question : undefined));
      } else if (doc) {
        setBusy("ai");
        setRes(await v2.askDoc(doc.request_id, task, needsQuestion ? question : undefined));
      }
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }

  async function onFile(f: File | undefined) {
    if (!f) return;
    setError("");
    setRes(null);
    setDoc(null);
    setStarted(performance.now());
    setBusy("upload");
    try {
      const d = await v2.upload(f);
      setDoc(d);
      if (task === "redact_only") setTask("summarise");
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      setBusy("");
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function decide(approve: boolean) {
    if (!res) return;
    setBusy(approve ? "ai" : "masking");
    setStarted(performance.now());
    try {
      const out = await v2.release(res.request_id, approve);
      if (out.status === "rejected") {
        setRes({ ...res, status: "rejected", trust: { ...res.trust, headline: "Rejected. Nothing was sent." } });
      } else setRes(out);
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }

  const spans = useMemo(() => res?.spans ?? [], [res]);
  const { types, values } = useMemo(() => {
    const all = [...spans, ...(doc?.pages.flatMap((p) => p.spans as RedactedSpan[]) ?? [])];
    return maps(all.map((s) => ({ ...s, text: (s as RedactedSpan).text ?? "" })));
  }, [spans, doc]);
  const docValues = useMemo(() => {
    // documents: the masked page holds offsets into each page's own text
    const m = new Map<string, string>();
    for (const p of doc?.pages ?? []) for (const s of p.spans) if (s.placeholder && !m.has(s.placeholder)) m.set(s.placeholder, p.text.slice(s.start, s.end));
    return m;
  }, [doc]);
  const allValues = useMemo(() => new Map([...docValues, ...values]), [docValues, values]);

  const found = new Set(spans.map((s) => s.placeholder)).size;
  const elapsed = busy ? now - started : 0;
  const isSentiment = res?.task === "sentiment" && res.result;
  const restoredOk = Boolean(res?.restored_reply);

  return (
    <div className={live.page}>
      <header className={live.head}>
        <div>
          <h1 className={live.title}>Analyse</h1>
          <p className={live.sub}>Hide personal details, then let the AI help. Only placeholders leave this machine.</p>
        </div>
      </header>

      {/* ---- input --------------------------------------------------------------------- */}
      <section className={`${ui.card} ${live.input}`} aria-label="Content">
        <div className={live.sectionHead}>
          <div className={ui.segmented} role="group" aria-label="Input">
            <button type="button" className={ui.segment} aria-pressed={mode === "text"} onClick={() => setMode("text")} disabled={Boolean(busy)}>
              <strong>Paste text</strong>
            </button>
            <button type="button" className={ui.segment} aria-pressed={mode === "file"} onClick={() => setMode("file")} disabled={Boolean(busy)}>
              <strong>Upload a file</strong>
            </button>
          </div>
          {mode === "text" && samples.length > 0 && (
            <select
              className={`${ui.select} ${live.sample}`}
              value={sampleId}
              onChange={(e) => {
                const s = samples.find((x) => x.id === e.target.value);
                if (s) pick(s);
              }}
              aria-label="Example"
              disabled={Boolean(busy)}
            >
              {sampleId === "" && <option value="">Your own text</option>}
              {samples.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
            </select>
          )}
        </div>

        {mode === "text" ? (
          <textarea
            className={live.textarea}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setSampleId("");
              setRes(null);
            }}
            rows={6}
            spellCheck={false}
            aria-label="Text to analyse"
            disabled={Boolean(busy)}
            placeholder="Paste a review, complaint, email or chat message…"
          />
        ) : (
          <label className={styles.drop}>
            <input ref={fileRef} type="file" accept=".pdf,.docx,.xlsx,.csv,.txt,.md" onChange={(e) => void onFile(e.target.files?.[0])} disabled={Boolean(busy)} hidden />
            <Icon name="upload" size={22} />
            <span>
              <strong>{doc ? doc.name : "Choose a PDF, Word, Excel, CSV or text file"}</strong>
              <span>{doc ? `${doc.pages.length} page(s) · ${Object.values(doc.types).reduce((a, b) => a + b, 0)} details hidden · choose another` : "Up to 25 MB. Read in memory, never stored."}</span>
            </span>
          </label>
        )}

        <div className={live.controls}>
          <label className={live.taskLabel}>
            What should the AI do?
            <select className={ui.select} value={task} onChange={(e) => setTask(e.target.value as V2Task)} disabled={Boolean(busy)}>
              {TASKS.filter((t) => mode === "text" || t.id !== "redact_only").map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className={`${ui.btn} ${ui.primary} ${live.run}`}
            onClick={() => void run()}
            disabled={Boolean(busy) || (mode === "text" ? !text.trim() : !doc) || (needsQuestion && !question.trim())}
          >
            {busy ? <span className={live.spinner} aria-hidden="true" /> : <Icon name="shieldCheck" size={17} />}
            {busy ? "Working…" : sendsToAi ? "Protect and analyse" : "Hide personal details"}
          </button>
        </div>
        {needsQuestion && (
          <input
            className={styles.question}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Your question, e.g. What does the customer want and by when?"
            aria-label="Question"
            disabled={Boolean(busy)}
          />
        )}
        <p className={styles.hint}>{taskInfo.hint}</p>
      </section>

      {busy && (
        <div className={`${ui.banner} ${ui.bannerInfo}`} role="status">
          <span className={live.spinner} aria-hidden="true" />
          <p>
            <strong>
              {busy === "upload" ? "Reading and masking the file…" : busy === "masking" ? "Hiding personal details…" : `${aiLabel} is working on the masked text…`}
            </strong>
            {secs(elapsed)}
            {busy === "ai" && " · on a laptop this can take a minute"}
          </p>
          <span />
        </div>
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

      {/* ---- document: masked pages ----------------------------------------------------- */}
      {mode === "file" && doc && !res && !busy && <DocumentView doc={doc} types={types} />}

      {/* ---- verdict ------------------------------------------------------------------------ */}
      {res && !busy && <Verdict res={res} onDecide={(a) => void decide(a)} />}

      {/* ---- what the AI saw --------------------------------------------------------------- */}
      {res && mode === "text" && res.masked_text !== undefined && (
        <section className={`${ui.card} ${live.result}`} aria-label="What the AI saw">
          <div className={live.sectionHead}>
            <h2>{res.status === "masked" ? "Personal details hidden" : "What the AI saw"}</h2>
            <div className={live.facts}>
              <span className={live.fact}>
                <b>{found}</b> details hidden
              </span>
            </div>
          </div>
          <div className={live.compare}>
            <div className={live.col}>
              <div className={live.colHead}>
                <Icon name="lock" size={13} /> Original <span>stays here</span>
              </div>
              <div className={live.box}>
                <OriginalText text={text} spans={spans} active={active} onHover={setActive} key={res.request_id} />
              </div>
            </div>
            <div className={live.arrow} aria-hidden="true">
              <Icon name="arrowRight" size={18} />
            </div>
            <div className={live.col}>
              <div className={live.colHead}>
                <Icon name="globe" size={13} /> Masked <span>placeholders only</span>
              </div>
              <div className={`${live.box} ${live.boxOut}`}>
                <TokenText text={res.masked_text} types={types} active={active} onHover={setActive} key={`m${res.request_id}`} />
              </div>
            </div>
          </div>
          {res.masked_question && (
            <p className={styles.qline}>
              Question sent: <TokenText text={res.masked_question} types={types} active={active} onHover={setActive} animate={false} />
            </p>
          )}
        </section>
      )}

      {/* ---- the answer -------------------------------------------------------------------- */}
      {res && res.status === "done" && (
        <section className={`${ui.card} ${live.result}`} aria-label="Answer">
          <div className={live.sectionHead}>
            <h2>{isSentiment ? "How the customer feels" : "Answer"}</h2>
            {restoredOk && (
              <div className={ui.segmented} role="group" aria-label="Show">
                <button type="button" className={ui.segment} aria-pressed={real} onClick={() => setReal(true)}>
                  <strong>With real details</strong>
                </button>
                <button type="button" className={ui.segment} aria-pressed={!real} onClick={() => setReal(false)}>
                  <strong>As the AI wrote it</strong>
                </button>
              </div>
            )}
          </div>
          {isSentiment && res.result ? (
            <SentimentCard
              result={res.result}
              aspects={real && res.restored_result ? res.restored_result.aspects : res.result.aspects}
              summary={real && res.restored_result ? res.restored_result.summary : res.result.summary}
            />
          ) : (
            <div className={`${live.box} ${live.reply}`}>
              {real && res.restored_reply ? (
                <RestoredText text={res.restored_reply} values={allValues} types={types} active={active} onHover={setActive} />
              ) : (
                <TokenText text={res.ai_reply ?? ""} types={types} active={active} onHover={setActive} key="ai" />
              )}
            </div>
          )}
          {res.pages_used && res.pages_used.length > 0 && doc && res.pages_used.length < doc.pages.length && (
            <p className={styles.hint}>Based on {res.pages_used.length} of {doc.pages.length} pages: the ones closest to your question.</p>
          )}
        </section>
      )}

      {res && <TrustList report={res.trust} />}
    </div>
  );
}

function Verdict({ res, onDecide }: { res: V2Analysis; onDecide: (approve: boolean) => void }) {
  const t = res.trust;
  if (res.status === "held") {
    const why = [...new Set(res.hold_reasons ?? [])].map((r) => HELD_TEXT[r] ?? "").filter(Boolean).join(" ");
    return (
      <div className={`${ui.banner} ${ui.bannerWarn}`} role="status">
        <Icon name="pause" size={20} />
        <p>
          <strong>Waiting for a person to check. Nothing was sent to the AI.</strong>
          {why}
        </p>
        <span className={styles.actions}>
          <button type="button" className={`${ui.btn} ${ui.primary} ${ui.small}`} onClick={() => onDecide(true)}>
            Looks fine, send
          </button>
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => onDecide(false)}>
            Reject
          </button>
        </span>
      </div>
    );
  }
  const kind = res.status === "blocked" || res.status === "error" ? ui.bannerErr : res.status === "rejected" ? ui.bannerWarn : ui.bannerOk;
  return (
    <div className={`${ui.banner} ${kind}`} role="status">
      <Icon name={res.status === "done" || res.status === "masked" ? "shieldCheck" : "shield"} size={20} />
      <p>
        <strong>{t.headline}</strong>
        {res.timings ? `Took ${secs(res.timings.total_ms)}.` : ""}
      </p>
      <span />
    </div>
  );
}

function DocumentView({ doc, types }: { doc: V2Document; types: ReadonlyMap<string, EntityType> }) {
  const [page, setPage] = useState(0);
  const p = doc.pages[page];
  const stem = doc.name.replace(/\.[^.]+$/, "");
  return (
    <section className={`${ui.card} ${live.result}`} aria-label="Masked document">
      <div className={live.sectionHead}>
        <h2>Masked copy</h2>
        <div className={styles.downloads}>
          <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.small}`} onClick={() => void download(`/v2/documents/${doc.request_id}/download?format=docx`, `${stem}_masked.docx`)}>
            <Icon name="download" size={14} /> Word
          </button>
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => void download(`/v2/documents/${doc.request_id}/download?format=txt`, `${stem}_masked.txt`)}>
            <Icon name="download" size={14} /> Text
          </button>
        </div>
      </div>
      {doc.pages.length > 1 && (
        <div className={styles.pager} role="tablist" aria-label="Pages">
          {doc.pages.slice(0, 60).map((pg, i) => (
            <button key={pg.label} type="button" role="tab" aria-selected={i === page} className={styles.pageBtn} onClick={() => setPage(i)} title={`${pg.label}: ${pg.found} hidden`}>
              {i + 1}
            </button>
          ))}
        </div>
      )}
      {p && (
        <div className={`${live.box} ${live.boxOut} ${styles.pageBox}`}>
          <TokenText text={p.masked_text} types={types} active={null} onHover={() => undefined} key={page} animate={false} />
        </div>
      )}
      <p className={styles.hint}>Now choose what the AI should do with it above, and press the button.</p>
    </section>
  );
}
