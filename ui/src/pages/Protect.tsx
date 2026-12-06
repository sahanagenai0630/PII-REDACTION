import { useEffect, useMemo, useRef, useState } from "react";
import { api, download, GatewayError, v2 } from "../api";
import { EntityTable } from "../components/EntityTable";
import { Icon, type IconName } from "../components/Icon";
import { SentimentCard } from "../components/SentimentCard";
import { OriginalText, RestoredText, TokenText } from "../components/Text";
import { TrustList } from "../components/TrustList";
import { HELD_TEXT } from "../mvpCopy";
import type { EntityType, RedactedSpan, V2Analysis, V2Document, V2Task } from "../types";
import ui from "../ui.module.css";
import flow from "./Flow.module.css";
import styles from "./Protect.module.css";

/** What the AI can do, in the order most people need it. */
const TASKS: { id: V2Task; label: string; icon: IconName; hint: string }[] = [
  { id: "draft_email", label: "Draft a reply", icon: "send", hint: "A polite reply to the writer, with the real details put back for you." },
  { id: "summarise", label: "Summarise", icon: "list", hint: "Up to five short points." },
  { id: "sentiment", label: "How do they feel?", icon: "smile", hint: "Mood, urgency and topics, each backed by a quote from the text." },
  { id: "classify_intent", label: "What do they want?", icon: "marker", hint: "Complaint, refund, claim, change of details…" },
  { id: "ask", label: "Ask a question", icon: "sparkle", hint: "Ask anything about the text. Your question is protected too." },
  { id: "redact_only", label: "Only hide details", icon: "eyeOff", hint: "Get a safe copy to use anywhere. Nothing is sent to any AI." },
];

interface Example {
  id: string;
  title: string;
  group: string;
  task: V2Task;
  question?: string;
  text: string;
}

const secs = (ms?: number) => (ms === undefined ? "" : ms < 1000 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} s`);

type Busy = "" | "upload" | "work" | "release";

export function Protect({ aiName, onHeld, onOpenCheck }: { aiName: string; onHeld: () => void; onOpenCheck: () => void }) {
  const [mode, setMode] = useState<"text" | "file">("text");
  const [examples, setExamples] = useState<Example[]>([]);
  const [exampleId, setExampleId] = useState("");
  const [text, setText] = useState("");
  const [task, setTask] = useState<V2Task>("draft_email");
  const [question, setQuestion] = useState("");
  const [careful, setCareful] = useState(false);
  const [options, setOptions] = useState(false);
  const [busy, setBusy] = useState<Busy>("");
  const [stage, setStage] = useState(0); // while working: 0 hiding, 1 the AI is answering
  const [res, setRes] = useState<V2Analysis | null>(null);
  const [doc, setDoc] = useState<V2Document | null>(null);
  const [sentText, setSentText] = useState(""); // the text the result belongs to
  const [error, setError] = useState("");
  const [real, setReal] = useState(true);
  const [active, setActive] = useState<string | null>(null);
  const [details, setDetails] = useState(false);
  const [started, setStarted] = useState(0);
  const [now, setNow] = useState(0);
  const fileRef = useRef<HTMLInputElement>(null);
  const resultRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    Promise.all([v2.samples().catch(() => []), api.samples().catch(() => [])]).then(([mvp, letters]) => {
      const all: Example[] = [
        ...letters.map((s) => ({
          id: `letter:${s.id}`,
          title: s.title,
          group: "Customer letters: India and Europe",
          task: "draft_email" as V2Task,
          text: s.text,
        })),
        ...mvp.map((s) => ({ id: `mvp:${s.id}`, title: s.title, group: "Reviews, emails and chats: worldwide", task: s.task, question: s.question, text: s.text })),
      ];
      setExamples(all);
      const first = all.find((e) => e.id === "letter:claim") ?? all[0];
      if (first) pick(first);
    });
  }, []);

  useEffect(() => {
    if (!busy) return;
    const t = window.setInterval(() => setNow(performance.now()), 200);
    return () => window.clearInterval(t);
  }, [busy]);

  function pick(e: Example) {
    setExampleId(e.id);
    setText(e.text);
    setTask(e.task);
    setQuestion(e.question ?? "");
    reset();
  }

  function reset() {
    setRes(null);
    setError("");
    setDetails(false);
  }

  const taskInfo = TASKS.find((t) => t.id === task) ?? TASKS[0]!;
  const needsQuestion = task === "ask";
  const sendsToAi = task !== "redact_only";
  const canRun = !busy && (mode === "text" ? Boolean(text.trim()) : Boolean(doc)) && (!needsQuestion || Boolean(question.trim()));

  async function run() {
    if (!canRun) return;
    reset();
    setReal(true);
    setStage(0);
    setBusy("work");
    setStarted(performance.now());
    setSentText(text);
    const toAi = window.setTimeout(() => setStage(1), 900);
    try {
      const out =
        mode === "text"
          ? await v2.analyse(text, task, needsQuestion ? question : undefined, careful ? "D" : "C")
          : await v2.askDoc(doc!.request_id, task, needsQuestion ? question : undefined);
      setRes(out);
      if (out.status === "held") onHeld();
      window.setTimeout(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      window.clearTimeout(toAi);
      setBusy("");
    }
  }

  async function onFile(f: File | undefined) {
    if (!f) return;
    reset();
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

  async function reject() {
    if (!res) return;
    setBusy("release");
    try {
      await v2.release(res.request_id, false);
      setRes({ ...res, status: "rejected", trust: { ...res.trust, headline: "Rejected. Nothing was sent." } });
      onHeld();
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }

  // -------------------------------------------------------------- derived
  const spans = useMemo(() => res?.spans ?? [], [res]);
  const types = useMemo(() => {
    const m = new Map<string, EntityType>();
    for (const s of spans) if (s.placeholder) m.set(s.placeholder, s.type);
    for (const p of doc?.pages ?? []) for (const s of p.spans) if (s.placeholder) m.set(s.placeholder, s.type);
    return m;
  }, [spans, doc]);
  const values = useMemo(() => {
    const m = new Map<string, string>();
    for (const p of doc?.pages ?? []) for (const s of p.spans) if (s.placeholder && !m.has(s.placeholder)) m.set(s.placeholder, p.text.slice(s.start, s.end));
    for (const s of spans) if (s.placeholder && !m.has(s.placeholder)) m.set(s.placeholder, s.text);
    return m;
  }, [spans, doc]);

  const found = new Set(spans.map((s) => s.placeholder)).size;
  const elapsed = busy ? now - started : 0;
  const isSentiment = res?.task === "sentiment" && Boolean(res.result);
  const hasRestored = Boolean(res?.restored_reply || res?.restored_result);
  const busyWord = busy === "upload" ? "Reading the file and hiding personal details…" : busy === "release" ? "Working…" : stage === 0 || !sendsToAi ? "Hiding personal details…" : `${aiName} is answering. It only sees placeholders.`;

  // three steps: hidden -> AI answered -> real details back
  type S = "idle" | "active" | "done" | "held" | "blocked";
  const steps: { title: string; note: string; state: S }[] = [
    {
      title: "Personal details hidden",
      note: res?.timings?.detect_ms ? `${found} hidden · ${secs(res.timings.detect_ms)}` : res ? `${found} hidden` : "",
      state: busy === "work" && stage === 0 ? "active" : res ? "done" : "idle",
    },
    {
      title: "AI answered",
      note: res?.status === "held" ? "Waiting for a person" : res?.status === "blocked" ? "Stopped before sending" : res?.status === "rejected" ? "Not sent" : res?.timings?.ai_ms ? secs(res.timings.ai_ms) : "",
      state: busy === "work" && stage === 1 ? "active" : res?.status === "done" ? "done" : res?.status === "held" || res?.status === "rejected" ? "held" : res?.status === "blocked" ? "blocked" : "idle",
    },
    {
      title: "Real details back",
      note: res?.status === "done" ? (hasRestored ? "Only for staff allowed to see them" : "Placeholders kept") : "",
      state: res?.status === "done" ? "done" : "idle",
    },
  ];
  const showSteps = sendsToAi && (busy === "work" || (res && res.status !== "masked"));

  return (
    <div className={flow.page}>
      <header className={flow.head}>
        <div>
          <h1 className={flow.title}>Protect</h1>
          <p className={flow.sub}>Hide personal details, let the AI help, then get the real details back.</p>
        </div>
      </header>

      {/* ---- 1 · content ------------------------------------------------------------------- */}
      <section className={`${ui.card} ${flow.input}`} aria-label="Your content">
        <div className={flow.sectionHead}>
          <span className={flow.step}>1</span>
          <h2>Your content</h2>
          <div className={ui.segmented} role="group" aria-label="Paste text or upload a file">
            <button type="button" className={ui.segment} aria-pressed={mode === "text"} onClick={() => { setMode("text"); reset(); }} disabled={Boolean(busy)}>
              <strong>Paste text</strong>
            </button>
            <button type="button" className={ui.segment} aria-pressed={mode === "file"} onClick={() => { setMode("file"); reset(); }} disabled={Boolean(busy)}>
              <strong>Upload a file</strong>
            </button>
          </div>
          {mode === "text" && examples.length > 0 && (
            <label className={styles.examples}>
              <span>Try an example</span>
              <select
                className={ui.select}
                value={exampleId}
                onChange={(e) => {
                  const x = examples.find((s) => s.id === e.target.value);
                  if (x) pick(x);
                }}
                disabled={Boolean(busy)}
              >
                {exampleId === "" && <option value="">Your own text</option>}
                {[...new Set(examples.map((e) => e.group))].map((g) => (
                  <optgroup key={g} label={g}>
                    {examples
                      .filter((e) => e.group === g)
                      .map((e) => (
                        <option key={e.id} value={e.id}>
                          {e.title}
                        </option>
                      ))}
                  </optgroup>
                ))}
              </select>
            </label>
          )}
        </div>

        {mode === "text" ? (
          <textarea
            className={flow.textarea}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setExampleId("");
              reset();
            }}
            rows={7}
            spellCheck={false}
            aria-label="Text to protect"
            disabled={Boolean(busy)}
            placeholder="Paste a customer letter, email, review or chat message…"
          />
        ) : (
          <label className={`${styles.drop} ${doc ? styles.dropDone : ""}`}>
            <input ref={fileRef} type="file" accept=".pdf,.docx,.xlsx,.csv,.txt,.md" onChange={(e) => void onFile(e.target.files?.[0])} disabled={Boolean(busy)} hidden />
            <Icon name={doc ? "file" : "upload"} size={22} />
            <span>
              <strong>{doc ? doc.name : "Choose a PDF, Word, Excel, CSV or text file"}</strong>
              <span>
                {doc
                  ? `${doc.pages.length} ${doc.pages.length === 1 ? "page" : "pages"} · ${Object.values(doc.types).reduce((a, b) => a + b, 0)} personal details hidden · choose another file`
                  : "Up to 25 MB. Read in memory and never stored."}
              </span>
            </span>
          </label>
        )}
      </section>

      {/* ---- 2 · task ----------------------------------------------------------------------- */}
      <section className={`${ui.card} ${flow.input}`} aria-label="What should the AI do?">
        <div className={flow.sectionHead}>
          <span className={flow.step}>2</span>
          <h2>What should the AI do?</h2>
        </div>
        <div className={styles.tasks} role="radiogroup" aria-label="Task">
          {TASKS.filter((t) => mode === "text" || t.id !== "redact_only").map((t) => (
            <button
              key={t.id}
              type="button"
              role="radio"
              aria-checked={task === t.id}
              className={styles.task}
              onClick={() => {
                setTask(t.id);
                reset();
              }}
              disabled={Boolean(busy)}
            >
              <Icon name={t.icon} size={17} />
              {t.label}
            </button>
          ))}
        </div>
        <p className={styles.hint}>{taskInfo.hint}</p>
        {needsQuestion && (
          <input
            className={styles.question}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && void run()}
            placeholder="For example: What does the customer want, and by when?"
            aria-label="Your question"
            disabled={Boolean(busy)}
            autoFocus
          />
        )}

        <div className={styles.go}>
          {mode === "text" && sendsToAi && (
            <button type="button" className={styles.more} onClick={() => setOptions((v) => !v)} aria-expanded={options}>
              <Icon name="arrowRight" size={13} className={options ? flow.rot : ""} /> More options
            </button>
          )}
          <span className={styles.promise}>
            <Icon name="lock" size={14} /> {sendsToAi ? "Only placeholders leave this computer" : "Nothing leaves this computer"}
          </span>
          <button type="button" className={`${ui.btn} ${ui.primary} ${flow.run}`} onClick={() => void run()} disabled={!canRun}>
            {busy === "work" ? <span className={flow.spinner} aria-hidden="true" /> : <Icon name="shieldCheck" size={17} />}
            {busy === "work" ? "Working…" : sendsToAi ? "Protect and send" : "Hide details"}
          </button>
        </div>
        {options && mode === "text" && sendsToAi && (
          <div className={flow.methods} role="radiogroup" aria-label="How carefully to check">
            {[
              { on: false, name: "Standard", text: "Exact checks for numbers and IDs, plus a model that finds names and addresses. Recommended." },
              { on: true, name: "With a second look", text: "A small AI on this computer takes a second look at anything uncertain. Fewer items wait for a person; a little slower." },
            ].map((m) => (
              <button key={m.name} type="button" role="radio" aria-checked={careful === m.on} className={flow.method} onClick={() => setCareful(m.on)} disabled={Boolean(busy)}>
                <span className={flow.radio} />
                <span>
                  <strong>{m.name}</strong>
                  <span>{m.text}</span>
                </span>
              </button>
            ))}
          </div>
        )}
      </section>

      {/* ---- progress ----------------------------------------------------------------------- */}
      <div ref={resultRef} className={styles.anchor} />
      {showSteps && (
        <ol className={flow.steps} aria-label="Progress">
          {steps.map((s, i) => (
            <li key={s.title} className={`${flow.stepItem} ${flow[s.state]}`}>
              <span className={flow.stepDot}>
                {s.state === "done" ? <Icon name="check" size={14} /> : s.state === "held" ? <Icon name="pause" size={14} /> : s.state === "blocked" ? <Icon name="x" size={14} /> : i + 1}
              </span>
              <span className={flow.stepText}>
                <strong>{s.title}</strong>
                <span>{s.state === "active" ? secs(elapsed) : s.note}</span>
              </span>
            </li>
          ))}
        </ol>
      )}

      {busy && (
        <div className={`${ui.banner} ${ui.bannerInfo}`} role="status">
          <span className={`${flow.spinner} ${styles.darkSpin}`} aria-hidden="true" />
          <p>
            <strong>{busyWord}</strong>
            {secs(elapsed)}
            {busy === "work" && stage === 1 && " · on a laptop this can take up to a minute"}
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
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => void run()} disabled={!canRun}>
            Try again
          </button>
        </div>
      )}

      {/* ---- document: masked copy ------------------------------------------------------------ */}
      {mode === "file" && doc && !res && !busy && <DocumentView doc={doc} types={types} />}

      {/* ---- verdict ---------------------------------------------------------------------------- */}
      {res && !busy && <Verdict res={res} onOpenCheck={onOpenCheck} onReject={() => void reject()} />}

      {/* ---- what the AI saw --------------------------------------------------------------------- */}
      {res && mode === "text" && res.masked_text !== undefined && (
        <section className={`${ui.card} ${flow.result}`} aria-label="What the AI saw">
          <div className={flow.sectionHead}>
            <h2>{res.status === "masked" ? "Your safe copy" : "What the AI saw"}</h2>
            <div className={flow.facts}>
              <span className={flow.fact}>
                <b>{found}</b> personal {found === 1 ? "detail" : "details"} hidden
              </span>
              {res.status === "masked" && (
                <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.small}`} onClick={() => void navigator.clipboard.writeText(res.masked_text ?? "")}>
                  Copy safe copy
                </button>
              )}
            </div>
          </div>
          <div className={flow.compare}>
            <div className={flow.col}>
              <div className={flow.colHead}>
                <Icon name="lock" size={13} /> Original <span>stays on this computer</span>
              </div>
              <div className={flow.box}>
                <OriginalText text={sentText} spans={spans} active={active} onHover={setActive} key={res.request_id} />
              </div>
            </div>
            <div className={flow.arrow} aria-hidden="true">
              <Icon name="arrowRight" size={18} />
            </div>
            <div className={flow.col}>
              <div className={flow.colHead}>
                <Icon name="globe" size={13} /> {res.status === "masked" ? "Safe copy" : "Sent to the AI"} <span>placeholders only</span>
              </div>
              <div className={`${flow.box} ${flow.boxOut}`}>
                <TokenText text={res.masked_text} types={types} active={active} onHover={setActive} key={`m${res.request_id}`} />
              </div>
            </div>
          </div>
          {res.masked_question && (
            <p className={styles.qline}>
              Your question, as sent: <TokenText text={res.masked_question} types={types} active={active} onHover={setActive} animate={false} />
            </p>
          )}
        </section>
      )}

      {/* ---- the answer ------------------------------------------------------------------------ */}
      {res && res.status === "done" && (
        <section className={`${ui.card} ${flow.result}`} aria-label="Answer">
          <div className={flow.sectionHead}>
            <h2>{isSentiment ? "How the customer feels" : "The answer"}</h2>
            {hasRestored && (
              <div className={`${ui.segmented} ${styles.right}`} role="group" aria-label="Show">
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
            <div className={`${flow.box} ${flow.reply}`}>
              {real && res.restored_reply ? (
                <RestoredText text={res.restored_reply} values={values} types={types} active={active} onHover={setActive} />
              ) : (
                <TokenText text={res.ai_reply ?? ""} types={types} active={active} onHover={setActive} key="ai" />
              )}
            </div>
          )}
          {res.pages_used && res.pages_used.length > 0 && doc && res.pages_used.length < doc.pages.length && (
            <p className={styles.hint}>Based on the {res.pages_used.length} pages closest to your question, out of {doc.pages.length}.</p>
          )}
          {res.flags && res.flags.invented.length > 0 && (
            <p className={flow.note}>
              <Icon name="alert" size={13} /> The AI wrote a placeholder that was never sent ({res.flags.invented.join(", ")}). It was left as it is, never filled in.
            </p>
          )}
        </section>
      )}

      {res && res.trust && <TrustList report={res.trust} />}

      {res && spans.length > 0 && (
        <section className={flow.detailsWrap}>
          <button type="button" className={flow.detailsToggle} onClick={() => setDetails((v) => !v)} aria-expanded={details}>
            <Icon name="arrowRight" size={13} className={details ? flow.rot : ""} />
            {details ? "Hide details" : "Show details"}
            <span>
              what was hidden, how sure we are{res.timings ? ` · ${secs(res.timings.total_ms)} in all` : ""}
            </span>
          </button>
          {details && (
            <div className={`${ui.card} ${ui.cardPad} ${ui.enter}`}>
              <EntityTable spans={spans as RedactedSpan[]} active={active} onHover={setActive} />
            </div>
          )}
        </section>
      )}
    </div>
  );
}

function Verdict({ res, onOpenCheck, onReject }: { res: V2Analysis; onOpenCheck: () => void; onReject: () => void }) {
  if (res.status === "held") {
    const why = [...new Set(res.hold_reasons ?? [])].map((r) => HELD_TEXT[r] ?? "").filter(Boolean).join(" ");
    return (
      <div className={`${ui.banner} ${ui.bannerWarn}`} role="status">
        <Icon name="pause" size={20} />
        <p>
          <strong>A person should look at this first. Nothing was sent to the AI.</strong>
          {why || "Something in it was unclear."}
        </p>
        <span className={styles.actions}>
          <button type="button" className={`${ui.btn} ${ui.primary} ${ui.small}`} onClick={onOpenCheck}>
            Check it now <Icon name="arrowRight" size={14} />
          </button>
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={onReject}>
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
        <strong>{res.trust?.headline}</strong>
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
    <section className={`${ui.card} ${flow.result}`} aria-label="Safe copy of the file">
      <div className={flow.sectionHead}>
        <h2>Safe copy of your file</h2>
        <div className={styles.downloads}>
          <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.small}`} onClick={() => void download(`/v2/documents/${doc.request_id}/download?format=docx`, `${stem}_safe.docx`)}>
            <Icon name="download" size={14} /> Word
          </button>
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => void download(`/v2/documents/${doc.request_id}/download?format=txt`, `${stem}_safe.txt`)}>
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
        <div className={`${flow.box} ${flow.boxOut} ${styles.pageBox}`}>
          <TokenText text={p.masked_text} types={types} active={null} onHover={() => undefined} key={page} animate={false} />
        </div>
      )}
      <p className={styles.hint}>Your file is ready. Choose what the AI should do with it above, then press Protect and send.</p>
    </section>
  );
}
