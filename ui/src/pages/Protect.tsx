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
import { Rows } from "./Batch";
import flow from "./Flow.module.css";
import styles from "./Protect.module.css";

/** What the AI can do. One tap runs it. */
const ACTIONS: { id: V2Task; label: string; icon: IconName; hint: string; title: string }[] = [
  { id: "draft_email", label: "Draft a reply", icon: "send", hint: "A polite answer to the writer", title: "Your reply is ready" },
  { id: "summarise", label: "Summarise", icon: "list", hint: "The key points, short", title: "Summary" },
  { id: "sentiment", label: "How do they feel?", icon: "smile", hint: "Mood and what upset them", title: "How they feel" },
  { id: "classify_intent", label: "What do they want?", icon: "marker", hint: "Refund, claim, change…", title: "What they want" },
  { id: "ask", label: "Ask a question", icon: "sparkle", hint: "Anything about the text", title: "Answer" },
];

interface Example {
  id: string;
  title: string;
  task: V2Task;
  question?: string;
  text: string;
}

const BASE = import.meta.env.DEV ? "/api" : "";

/** A first guess at what the person wants, so the right action is already highlighted. */
function suggest(text: string, isDoc: boolean): V2Task {
  if (isDoc) return "summarise";
  if (/refund|worst|disappoint|angry|terrible|unhappy|rude|love|great|thank|awful|furious/i.test(text) && text.length < 2500) return "sentiment";
  if (/^\s*(dear|hi|hello|to the)/i.test(text)) return "draft_email";
  return text.length > 1500 ? "summarise" : "draft_email";
}

const secs = (ms?: number) => (ms === undefined ? "" : ms < 1000 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} s`);
const isSheet = (name: string) => /\.(csv|xlsx)$/i.test(name);

/** Plain words for the summary line under the box: "2 names · 1 phone · 1 card". */
function kindOf(t: string): [string, string] {
  if (t === "NAME") return ["name", "names"];
  if (t === "ADDRESS") return ["address", "addresses"];
  if (t === "DOB") return ["date of birth", "dates of birth"];
  if (t === "EMAIL") return ["email", "emails"];
  if (t.startsWith("PHONE")) return ["phone", "phones"];
  if (t === "CARD") return ["card", "cards"];
  if (["ACCOUNT_NO", "IBAN", "IFSC", "UPI", "ROUTING_NO", "US_ROUTING", "SORT_CODE"].includes(t)) return ["bank detail", "bank details"];
  if (t === "CUSTOM" || t.startsWith("TERM")) return ["company word", "company words"];
  return ["ID number", "ID numbers"];
}

function typeSummary(types: string[]): string {
  const n = new Map<string, { c: number; k: [string, string] }>();
  for (const t of types) {
    const k = kindOf(t);
    const cur = n.get(k[0]) ?? { c: 0, k };
    cur.c += 1;
    n.set(k[0], cur);
  }
  return [...n.values()]
    .sort((x, y) => y.c - x.c)
    .slice(0, 4)
    .map(({ c, k }) => `${c} ${c === 1 ? k[0] : k[1]}`)
    .join(" · ");
}

export function Protect({
  aiName,
  guided = null,
  onGuidedStarted = () => undefined,
  onHeld,
  onOpenCheck,
}: {
  aiName: string;
  guided?: string | null;
  onGuidedStarted?: () => void;
  onHeld: () => void;
  onOpenCheck: () => void;
}) {
  const [examples, setExamples] = useState<Example[]>([]);
  const [exampleId, setExampleId] = useState("");
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(true);
  const [scan, setScan] = useState<V2Analysis | null>(null);
  const [scanning, setScanning] = useState(false);
  const [doc, setDoc] = useState<V2Document | null>(null);
  const [docFile, setDocFile] = useState<File | null>(null);
  const [reading, setReading] = useState("");
  const [pages, setPages] = useState(false);
  const [suggested, setSuggested] = useState<V2Task>("draft_email");
  const [asking, setAsking] = useState(false);
  const [question, setQuestion] = useState("");
  const [running, setRunning] = useState<V2Task | "rows" | null>(null);
  const [stage, setStage] = useState(0);
  const [res, setRes] = useState<V2Analysis | null>(null);
  const [rows, setRows] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");
  const [over, setOver] = useState(false);
  const [folded, setFolded] = useState(false); // after an answer, the text folds into one line so the answer sits higher
  const scanNo = useRef(0);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const resultRef = useRef<HTMLDivElement>(null);
  const autoRun = useRef(false); // the guided example from To check drafts a reply once its details are hidden

  useEffect(() => {
    Promise.all([v2.samples().catch(() => []), api.samples().catch(() => [])]).then(([mvp, letters]) => {
      const all: Example[] = [
        ...mvp.map((s) => ({ id: `mvp:${s.id}`, title: s.title, task: s.task === "redact_only" ? "summarise" : s.task, question: s.question, text: s.text })),
        ...letters.map((s) => ({ id: `letter:${s.id}`, title: s.title, task: "draft_email" as V2Task, text: s.text })),
      ];
      setExamples(all); // the page starts empty: the examples wait under the box
    });
  }, []);

  // hide the details as soon as there is text: no button to press
  useEffect(() => {
    if (doc) return;
    const t = text.trim();
    if (!t) {
      setScan(null);
      return;
    }
    const no = ++scanNo.current;
    const timer = window.setTimeout(() => {
      setScanning(true);
      v2.analyse(text, "redact_only")
        .then((r) => no === scanNo.current && setScan(r))
        .catch((e) => no === scanNo.current && setError(e instanceof GatewayError ? e.message : String(e)))
        .finally(() => no === scanNo.current && setScanning(false));
    }, 650);
    return () => window.clearTimeout(timer);
  }, [text, doc]);

  function clearResult() {
    setFolded(false);
    setRes(null);
    setRows(false);
    setError("");
    setAsking(false);
  }

  function pick(e: Example) {
    setExampleId(e.id);
    setDoc(null);
    setDocFile(null);
    setText(e.text);
    setSuggested(e.task);
    setQuestion(e.question ?? "");
    setEditing(false);
    clearResult();
  }

  function onType(v: string) {
    setText(v);
    setExampleId("");
    setSuggested(suggest(v, false));
    clearResult();
  }

  async function onFile(f: File | undefined) {
    if (!f) return;
    clearResult();
    setText("");
    setScan(null);
    setExampleId("");
    setDoc(null);
    setDocFile(f);
    setReading(f.name);
    try {
      const d = await v2.upload(f);
      setDoc(d);
      setSuggested(suggest("", true));
    } catch (e) {
      setDocFile(null);
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      setReading("");
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function exampleSheet() {
    const r = await fetch(`${BASE}/v2/samples/reviews.csv`).catch(() => null);
    if (!r?.ok) return setError("The example file is missing.");
    await onFile(new File([await r.blob()], "40_customer_reviews.csv", { type: "text/csv" }));
  }

  async function run(task: V2Task) {
    if (running) return;
    if (task === "ask" && !question.trim()) {
      setAsking(true);
      return;
    }
    clearResult();
    if (task === "ask") setAsking(true);
    setRunning(task);
    setStage(0);
    const toAi = window.setTimeout(() => setStage(1), 700);
    window.setTimeout(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
    try {
      const q = task === "ask" ? question : undefined;
      const out = doc ? await v2.askDoc(doc.request_id, task, q) : await v2.analyse(text, task, q, "C");
      setRes(out);
      setFolded(!doc);
      if (out.status === "held") onHeld();
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      window.clearTimeout(toAi);
      setRunning(null);
    }
  }

  async function reject() {
    if (!res) return;
    try {
      await v2.release(res.request_id, false);
      setRes({ ...res, status: "rejected", trust: { ...res.trust, headline: "Not sent. Nothing reached the AI." } });
      onHeld();
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    }
  }

  function copy(what: string, value: string) {
    void navigator.clipboard.writeText(value);
    setCopied(what);
    window.setTimeout(() => setCopied(""), 1600);
  }

  // ------------------------------------------------------------------- derived
  const scanSpans = useMemo(() => (scan?.spans ?? []) as RedactedSpan[], [scan]);
  const docTypes = useMemo(() => (doc ? Object.entries(doc.types).flatMap(([k, n]) => Array<string>(n).fill(k)) : []), [doc]);
  const hiddenTypes = doc ? docTypes : [...new Map(scanSpans.map((s) => [s.placeholder, s.type])).values()];
  const hiddenCount = hiddenTypes.length;
  const ready = doc ? true : Boolean(scan) && !scanning && text.trim().length > 0;
  const mayHold = !doc && (scan?.hold_reasons?.length ?? 0) > 0;
  const slim = folded && !doc && Boolean(scan) && Boolean(text.trim());

  // "See an example" on To check: show the example here, hide its details, then draft a reply (it is held)
  useEffect(() => {
    if (!guided) return;
    onGuidedStarted();
    setDoc(null);
    setDocFile(null);
    setExampleId("");
    setText(guided);
    setSuggested("draft_email");
    setEditing(false);
    clearResult();
    autoRun.current = true;
  }, [guided]);
  useEffect(() => {
    if (!autoRun.current || !ready || running) return;
    autoRun.current = false;
    void run("draft_email");
  }, [ready, running]);

  const spans = useMemo(() => (res?.spans ?? []) as RedactedSpan[], [res]);
  const types = useMemo(() => {
    const m = new Map<string, EntityType>();
    for (const s of spans) if (s.placeholder) m.set(s.placeholder, s.type);
    for (const p of doc?.pages ?? []) for (const s of p.spans) if (s.placeholder) m.set(s.placeholder, s.type);
    return m;
  }, [spans, doc]);
  const values = useMemo(() => {
    const m = new Map<string, string>();
    for (const p of doc?.pages ?? []) for (const s of p.spans) if (s.placeholder && !m.has(s.placeholder)) m.set(s.placeholder, Array.from(p.text).slice(s.start, s.end).join(""));
    for (const s of spans) if (s.placeholder && !m.has(s.placeholder)) m.set(s.placeholder, s.text);
    return m;
  }, [spans, doc]);


  return (
    <div className={styles.page}>
      <header className={styles.hero}>
        <h1>Use AI without giving away personal details</h1>
        <p>Paste or drop anything. Personal details are hidden before the AI sees them.</p>
      </header>

      {/* ---- the one box ------------------------------------------------------------------ */}
      <section
        className={`${styles.composer} ${over ? styles.over : ""}`}
        aria-label="Your content"
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          void onFile(e.dataTransfer.files[0]);
        }}
      >
        {docFile || reading ? (
          <div className={styles.fileRow}>
            <span className={styles.fileIcon}>
              <Icon name="file" size={22} />
            </span>
            <span className={styles.fileText}>
              <strong>{doc?.name ?? reading}</strong>
              <span>{doc ? `${doc.pages.length} ${doc.pages.length === 1 ? "page" : "pages"} · read in memory, never stored` : "Reading the file and hiding personal details…"}</span>
            </span>
            {doc && (
              <>
                <button type="button" className={styles.linkBtn} onClick={() => setPages((v) => !v)}>
                  {pages ? "Hide the safe copy" : "See the safe copy"}
                </button>
                <button
                  type="button"
                  className={`${ui.btn} ${ui.secondary} ${ui.small}`}
                  onClick={() => void download(`/v2/documents/${doc.request_id}/download?format=docx`, `${doc.name.replace(/\.[^.]+$/, "")}_safe.docx`)}
                >
                  <Icon name="download" size={14} /> Download safe copy
                </button>
              </>
            )}
            <button
              type="button"
              className={styles.close}
              aria-label="Remove the file"
              onClick={() => {
                setDoc(null);
                setDocFile(null);
                setPages(false);
                clearResult();
                setEditing(true);
              }}
            >
              <Icon name="x" size={16} />
            </button>
          </div>
        ) : slim ? (
          <div className={styles.slim}>
            <span className={styles.slimText}>{text.replace(/\s+/g, " ").trim()}</span>
            <span className={`${styles.status} ${styles.ok}`}>
              <Icon name="shieldCheck" size={16} />
              <strong>{hiddenCount === 0 ? "Nothing personal found" : `${hiddenCount} ${hiddenCount === 1 ? "detail" : "details"} hidden`}</strong>
            </span>
            <span className={styles.slimLinks}>
              <button type="button" className={styles.linkBtn} onClick={() => setFolded(false)}>
                Show text
              </button>
              <button
                type="button"
                className={styles.linkBtn}
                onClick={() => {
                  setFolded(false);
                  setEditing(true);
                  window.setTimeout(() => areaRef.current?.focus(), 0);
                }}
              >
                Edit
              </button>
            </span>
          </div>
        ) : editing || !scan ? (
          <textarea
            ref={areaRef}
            className={styles.area}
            value={text}
            onChange={(e) => onType(e.target.value)}
            onFocus={() => setEditing(true)}
            onBlur={() => text.trim() && setEditing(false)}
            onPaste={() => window.setTimeout(() => areaRef.current?.blur(), 0)}
            rows={8}
            spellCheck={false}
            aria-label="Text to protect"
            placeholder="Paste a letter, email, review or chat… or drop a PDF, Word or Excel file here"
            disabled={Boolean(running)}
          />
        ) : (
          <div
            className={styles.view}
            role="button"
            tabIndex={0}
            title="Click to edit"
            onClick={() => {
              setEditing(true);
              window.setTimeout(() => areaRef.current?.focus(), 0);
            }}
            onKeyDown={(e) => e.key === "Enter" && setEditing(true)}
          >
            <OriginalText text={text} spans={scanSpans} active={null} onHover={() => undefined} key={scan.request_id} />
          </div>
        )}

        {doc && pages && <DocPages doc={doc} types={types} />}

        <div className={styles.bar} hidden={slim}>
          {reading || scanning ? (
            <span className={styles.status}>
              <span className={`${flow.spinner} ${styles.spin}`} aria-hidden="true" /> Looking for personal details…
            </span>
          ) : ready ? (
            <span className={`${styles.status} ${hiddenCount ? styles.ok : ""}`}>
              <Icon name="shieldCheck" size={16} />
              <strong>{hiddenCount === 0 ? "Nothing personal found" : `${hiddenCount} personal ${hiddenCount === 1 ? "detail" : "details"} hidden`}</strong>
              {hiddenCount > 0 && <span className={styles.kinds}>{typeSummary(hiddenTypes)}</span>}
            </span>
          ) : (
            <button type="button" className={styles.upload} onClick={() => fileRef.current?.click()}>
              <Icon name="upload" size={15} /> Upload a file
            </button>
          )}
          {mayHold && ready && (
            <span className={styles.heads}>
              <Icon name="pause" size={14} /> A person will take a quick look before it is sent
            </span>
          )}
          <span className={styles.barRight}>
            {ready && !doc && scan?.masked_text && (
              <button type="button" className={styles.linkBtn} onClick={() => copy("safe", scan.masked_text ?? "")}>
                {copied === "safe" ? "Copied" : "Copy safe text"}
              </button>
            )}
            {!doc && text && !editing && (
              <button
                type="button"
                className={styles.linkBtn}
                onClick={() => {
                  onType("");
                  setEditing(true);
                  window.setTimeout(() => areaRef.current?.focus(), 0);
                }}
              >
                Clear
              </button>
            )}
            {!running && examples.length > 0 && (
              <select
                className={styles.examples}
                value=""
                onChange={(ev) => {
                  if (ev.target.value === "sheet") return void exampleSheet();
                  const x = examples.find((e) => e.id === ev.target.value);
                  if (x) pick(x);
                }}
                aria-label="Try an example"
              >
                <option value="">{exampleId || docFile ? "Another example" : "Try an example"}</option>
                {examples.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.title}
                  </option>
                ))}
                <option value="sheet">Spreadsheet of 40 customer reviews</option>
              </select>
            )}
          </span>
          <input ref={fileRef} type="file" accept=".pdf,.docx,.xlsx,.csv,.txt,.md" hidden onChange={(e) => void onFile(e.target.files?.[0])} />
        </div>
      </section>

      {/* ---- what should the AI do ----------------------------------------------------------- */}
      {ready && (
        <section className={styles.actions} aria-label="What should the AI do?">
          <span className={styles.actionsLabel}>Ask the AI to</span>
          <div className={styles.filters}>
            {docFile && isSheet(docFile.name) && (
              <button type="button" className={`${styles.filter} ${styles.suggested}`} onClick={() => (clearResult(), setRows(true))} disabled={Boolean(running)} aria-pressed={rows}>
                <Icon name="list" size={16} /> Read every row
              </button>
            )}
            {ACTIONS.filter((a) => !(docFile && isSheet(docFile.name)) || a.id === "summarise" || a.id === "ask").map((a) => {
              const isSuggested = a.id === suggested && !(docFile && isSheet(docFile.name));
              return (
                <button
                  key={a.id}
                  type="button"
                  className={`${styles.filter} ${isSuggested ? styles.suggested : ""}`}
                  onClick={() => void run(a.id)}
                  disabled={Boolean(running) && running !== a.id}
                  aria-pressed={res?.task === a.id || running === a.id || (a.id === "ask" && asking)}
                  title={a.hint}
                >
                  {running === a.id ? <span className={`${flow.spinner} ${styles.spin}`} aria-hidden="true" /> : <Icon name={a.icon} size={16} />} {a.label}
                </button>
              );
            })}
          </div>
          {asking && (
            <form
              className={styles.ask}
              onSubmit={(e) => {
                e.preventDefault();
                void run("ask");
              }}
            >
              <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="For example: what does the customer want, and by when?" aria-label="Your question" autoFocus disabled={Boolean(running)} />
              <button type="submit" className={`${ui.btn} ${ui.primary}`} disabled={!question.trim() || Boolean(running)} aria-label="Ask">
                <Icon name="arrowRight" size={17} />
              </button>
            </form>
          )}
        </section>
      )}

      <div ref={resultRef} className={styles.anchor} />

      {/* ---- tracker -------------------------------------------------------------------------- */}
      {running && running !== "rows" && <Tracker stage={stage} aiName={aiName} />}

      {error && (
        <div className={`${ui.banner} ${ui.bannerErr}`} role="alert">
          <Icon name="alert" size={20} />
          <p>
            <strong>That did not work.</strong>
            {error}
          </p>
          <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => setError("")}>
            Close
          </button>
        </div>
      )}

      {rows && docFile && <Rows file={docFile} />}

      {res && !running && (
        <Outcome key={`${res.request_id}:${res.task}`} res={res} types={types} values={values} text={text} isDoc={Boolean(doc)} onOpenCheck={onOpenCheck} onReject={() => void reject()} copied={copied} onCopy={copy} />
      )}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ */

function Tracker({ stage, aiName }: { stage: number; aiName: string }) {
  const [t0] = useState(() => performance.now());
  const [now, setNow] = useState(t0);
  useEffect(() => {
    const t = window.setInterval(() => setNow(performance.now()), 250);
    return () => window.clearInterval(t);
  }, []);
  const steps = ["Personal details hidden", `${aiName === "The AI" ? "The AI" : "The stand-in AI"} is writing`, "Real details go back in"];
  return (
    <section className={styles.tracker} aria-label="Progress" role="status">
      <div className={styles.track}>
        {steps.map((s, i) => (
          <span key={s} className={`${styles.stop} ${i < stage ? styles.stopDone : ""} ${i === stage ? styles.stopNow : ""}`}>
            <i>{i < stage ? <Icon name="check" size={13} /> : null}</i>
            <b>{s}</b>
          </span>
        ))}
        <span className={styles.line}>
          <span style={{ width: stage === 0 ? "18%" : "62%" }} />
        </span>
      </div>
      <p>
        {stage === 0 ? "Hiding personal details…" : "The AI only sees placeholders. On a laptop this can take up to a minute."} <span>{secs(now - t0)}</span>
      </p>
    </section>
  );
}

function Outcome({
  res,
  types,
  values,
  text,
  isDoc,
  onOpenCheck,
  onReject,
  copied,
  onCopy,
}: {
  res: V2Analysis;
  types: ReadonlyMap<string, EntityType>;
  values: ReadonlyMap<string, string>;
  text: string;
  isDoc: boolean;
  onOpenCheck: () => void;
  onReject: () => void;
  copied: string;
  onCopy: (what: string, value: string) => void;
}) {
  const [real, setReal] = useState(true);
  const [proof, setProof] = useState(false);
  const [active, setActive] = useState<string | null>(null);
  const spans = (res.spans ?? []) as RedactedSpan[];

  if (res.status === "held") {
    const why = [...new Set(res.hold_reasons ?? [])].map((r) => HELD_TEXT[r] ?? "").filter(Boolean).join(" ");
    return (
      <section className={`${styles.outcome} ${styles.hold}`} aria-label="Needs a quick look">
        <span className={styles.outcomeIcon}>
          <Icon name="pause" size={22} />
        </span>
        <div>
          <h2>One thing needs a quick look first</h2>
          <p>{why || "Something in it was unclear."} Nothing has been sent to the AI.</p>
        </div>
        <div className={styles.outcomeActions}>
          <button type="button" className={`${ui.btn} ${ui.primary}`} onClick={onOpenCheck}>
            Look now
          </button>
          <button type="button" className={`${ui.btn} ${ui.ghost}`} onClick={onReject}>
            Don't send
          </button>
        </div>
      </section>
    );
  }
  if (res.status !== "done") {
    const bad = res.status === "blocked" || res.status === "error";
    return (
      <section className={`${styles.outcome} ${bad ? styles.blocked : styles.hold}`} aria-label="Result">
        <span className={styles.outcomeIcon}>
          <Icon name={bad ? "shield" : "check"} size={22} />
        </span>
        <div>
          <h2>{res.trust?.headline}</h2>
          <p>{bad ? "The final check stopped it before anything left. Nothing personal reached the AI." : "You can change the text and try again."}</p>
        </div>
      </section>
    );
  }

  const action = ACTIONS.find((a) => a.id === res.task);
  const isSentiment = res.task === "sentiment" && Boolean(res.result);
  const hasRestored = Boolean(res.restored_reply || res.restored_result);
  const plain = real && res.restored_reply ? res.restored_reply : (res.ai_reply ?? "");

  return (
    <>
      <section className={styles.answer} aria-label="Answer">
        <div className={styles.answerHead}>
          <span className={styles.answerIcon}>
            <Icon name={action?.icon ?? "sparkle"} size={18} />
          </span>
          <h2>{action?.title ?? "Answer"}</h2>
          <span className={styles.answerMeta}>
            <Icon name="shieldCheck" size={14} /> {new Set(spans.map((s) => s.placeholder)).size || ""} details stayed private · {secs(res.timings.total_ms)}
          </span>
        </div>
        {isSentiment && res.result ? (
          <SentimentCard
            result={res.result}
            aspects={real && res.restored_result ? res.restored_result.aspects : res.result.aspects}
            summary={real && res.restored_result ? res.restored_result.summary : res.result.summary}
          />
        ) : (
          <div className={styles.answerText}>
            {real && res.restored_reply ? (
              <RestoredText text={res.restored_reply} values={values} types={types} active={active} onHover={setActive} />
            ) : (
              <TokenText text={res.ai_reply ?? ""} types={types} active={active} onHover={setActive} key="ai" />
            )}
          </div>
        )}
        {res.flags && res.flags.invented.length > 0 && (
          <p className={flow.note}>
            <Icon name="alert" size={13} /> The AI wrote a placeholder that was never sent ({res.flags.invented.join(", ")}). It was left as it is.
          </p>
        )}
        <div className={styles.answerFoot}>
          {!isSentiment && (
            <button type="button" className={`${ui.btn} ${ui.primary} ${ui.small}`} onClick={() => onCopy("answer", plain)}>
              {copied === "answer" ? <Icon name="check" size={14} /> : null} {copied === "answer" ? "Copied" : "Copy"}
            </button>
          )}
          {hasRestored && (
            <button type="button" className={styles.linkBtn} onClick={() => setReal((v) => !v)}>
              {real ? "Show it as the AI wrote it" : "Show it with the real details"}
            </button>
          )}
          <button type="button" className={`${styles.linkBtn} ${styles.proofBtn}`} onClick={() => setProof((v) => !v)} aria-expanded={proof}>
            <Icon name="arrowRight" size={13} className={proof ? flow.rot : ""} /> How it was protected
          </button>
        </div>
      </section>

      <FollowUps requestId={res.request_id} types={types} values={values} onCopy={onCopy} copied={copied} />

      {proof && (
        <div className={`${styles.proof} ${ui.enter}`}>
          {!isDoc && res.masked_text !== undefined && (
            <section className={`${ui.card} ${flow.result}`} aria-label="What the AI saw">
              <div className={flow.compare}>
                <div className={flow.col}>
                  <div className={flow.colHead}>
                    <Icon name="lock" size={13} /> Your text <span>stays here</span>
                  </div>
                  <div className={flow.box}>
                    <OriginalText text={text} spans={spans} active={active} onHover={setActive} key={res.request_id} />
                  </div>
                </div>
                <div className={flow.arrow} aria-hidden="true">
                  <Icon name="arrowRight" size={18} />
                </div>
                <div className={flow.col}>
                  <div className={flow.colHead}>
                    <Icon name="globe" size={13} /> What the AI saw <span>placeholders only</span>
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
          {res.trust && <TrustList report={res.trust} />}
          {spans.length > 0 && (
            <div className={`${ui.card} ${ui.cardPad}`}>
              <EntityTable spans={spans} active={active} onHover={setActive} />
            </div>
          )}
        </div>
      )}
    </>
  );
}

function DocPages({ doc, types }: { doc: V2Document; types: ReadonlyMap<string, EntityType> }) {
  const [page, setPage] = useState(0);
  const p = doc.pages[page];
  return (
    <div className={styles.pages}>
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
        <div className={styles.pageBox}>
          <TokenText text={p.masked_text} types={types} active={null} onHover={() => undefined} key={page} animate={false} />
        </div>
      )}
    </div>
  );
}

/** Keep talking about the same text: every question is hidden with the same placeholders, the AI sees the
 *  earlier turns with placeholders only, and each answer comes back with the real details. */
function FollowUps({
  requestId,
  types,
  values,
  onCopy,
  copied,
}: {
  requestId: string;
  types: ReadonlyMap<string, EntityType>;
  values: ReadonlyMap<string, string>;
  onCopy: (what: string, value: string) => void;
  copied: string;
}) {
  const [turns, setTurns] = useState<{ q: string; res: V2Analysis | null; error?: string }[]>([]);
  const [q, setQ] = useState("");
  const busy = turns.some((t) => !t.res && !t.error);
  const endRef = useRef<HTMLDivElement>(null);

  async function ask(e: React.FormEvent) {
    e.preventDefault();
    const question = q.trim();
    if (!question || busy) return;
    setQ("");
    const i = turns.length;
    setTurns((t) => [...t, { q: question, res: null }]);
    window.setTimeout(() => endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }), 60);
    try {
      const res = await v2.followUp(requestId, question);
      setTurns((t) => t.map((x, j) => (j === i ? { ...x, res } : x)));
    } catch (err) {
      const msg = err instanceof GatewayError ? err.message : String(err);
      setTurns((t) => t.map((x, j) => (j === i ? { ...x, error: msg } : x)));
    }
  }

  return (
    <section className={styles.thread} aria-label="Follow-up questions">
      {turns.map((t, i) => (
        <div key={i} className={styles.turn}>
          <p className={styles.mine}>{t.q}</p>
          {t.error ? (
            <p className={styles.theirsErr}>
              <Icon name="alert" size={14} /> {t.error}
            </p>
          ) : !t.res ? (
            <p className={styles.theirs}>
              <span className={`${flow.spinner} ${styles.spin}`} aria-hidden="true" /> Hiding your question, then asking. The AI only sees placeholders…
            </p>
          ) : t.res.status !== "done" ? (
            <p className={styles.theirsErr}>
              <Icon name="shield" size={14} /> {t.res.trust?.headline ?? "Not sent."}
            </p>
          ) : (
            <div className={styles.theirs}>
              {t.res.restored_reply ? (
                <RestoredText text={t.res.restored_reply} values={values} types={types} active={null} onHover={() => undefined} />
              ) : (
                <TokenText text={t.res.ai_reply ?? ""} types={types} active={null} onHover={() => undefined} />
              )}
              <button type="button" className={styles.linkBtn} onClick={() => onCopy(`f${i}`, t.res?.restored_reply ?? t.res?.ai_reply ?? "")}>
                {copied === `f${i}` ? "Copied" : "Copy"}
              </button>
            </div>
          )}
        </div>
      ))}
      <form className={styles.ask} onSubmit={(e) => void ask(e)}>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={turns.length ? "Ask something else…" : "Ask a follow-up, like: make it shorter, or when did this happen?"}
          aria-label="Follow-up question"
          disabled={busy}
          maxLength={1000}
        />
        <button type="submit" className={`${ui.btn} ${ui.primary}`} disabled={!q.trim() || busy} aria-label="Ask">
          <Icon name="arrowRight" size={17} />
        </button>
      </form>
      <div ref={endRef} />
    </section>
  );
}
