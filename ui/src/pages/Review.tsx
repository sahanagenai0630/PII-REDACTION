import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, GatewayError } from "../api";
import { Icon } from "../components/Icon";
import { OriginalText, RestoredText, TokenText } from "../components/Text";
import { HOLD_SHORT, HOLD_TEXT, LEFTOVER_TEXT } from "../copy";
import { friendlyType } from "../entities";
import { selectionOffsets } from "../text";
import type { AuditRow, EntityType, HeldLetter, ReviewOutcome, Task } from "../types";
import ui from "../ui.module.css";
import styles from "./Review.module.css";

const MASKABLE: EntityType[] = ["NAME", "ADDRESS", "DOB", "ACCOUNT_NO", "CARD", "PHONE_IN", "PHONE_EU", "EMAIL", "AADHAAR", "PAN", "IBAN", "POLICY_NO", "CLAIM_NO", "UPI"];

const METHOD: Record<string, string> = { A: "Rules only", B: "AI model only", C: "Hybrid", D: "Hybrid + local check" };
const LANG: Record<string, string> = { en: "English", hi: "Hindi", "hi-Latn": "Hinglish", de: "German", fr: "French", es: "Spanish" };

const ACTION: Record<string, string> = {
  approve: "Approved and sent",
  reject: "Rejected",
  unmask: "Unmasked a detail",
  mark_missed: "Masked a missed detail",
};

function ago(t: number): string {
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  return `${Math.floor(s / 3600)} h ago`;
}

export function Review({ onChanged, onTryLive }: { onChanged: () => void; onTryLive: () => void }) {
  const [queue, setQueue] = useState<HeldLetter[] | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [denied, setDenied] = useState(false);
  const [outcome, setOutcome] = useState<{ id: string; result: ReviewOutcome; letter: HeldLetter } | null>(null);

  const load = useCallback(async () => {
    try {
      const [q, a] = await Promise.all([api.queue(), api.audit()]);
      setDenied(false);
      setQueue(q);
      setAudit(a);
      setSelected((cur) => (cur && q.some((x) => x.request_id === cur) ? cur : (q[0]?.request_id ?? null)));
    } catch (e) {
      if (e instanceof GatewayError && e.status === 403) setDenied(true);
      setQueue([]);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const current = queue?.find((q) => q.request_id === selected) ?? null;

  if (denied) {
    return (
      <div className={styles.page}>
        <Header />
        <div className={`${ui.card} ${styles.emptyCard}`}>
          <span className={styles.emptyIcon}>
            <Icon name="lock" size={24} />
          </span>
          <h2>Reviewing needs permission</h2>
          <p>A reviewer sees the original letter, so only authorised users can open this queue.</p>
        </div>
      </div>
    );
  }

  return (
    <div className={styles.page}>
      <Header count={queue?.length ?? 0} />
      {outcome && (
        <Outcome
          outcome={outcome}
          onClose={() => {
            setOutcome(null);
          }}
        />
      )}
      {queue && queue.length === 0 && !outcome ? (
        <div className={`${ui.card} ${styles.emptyCard}`}>
          <span className={`${styles.emptyIcon} ${styles.emptyOk}`}>
            <Icon name="check" size={24} />
          </span>
          <h2>Nothing is waiting</h2>
          <p>A letter is held when the detector is unsure, or when something that looks personal is still visible after masking.</p>
          <button type="button" className={`${ui.btn} ${ui.secondary}`} onClick={onTryLive}>
            Try the "held for review" sample <Icon name="arrowRight" size={15} />
          </button>
        </div>
      ) : (
        queue &&
        queue.length > 0 && (
          <div className={styles.split}>
            <aside className={styles.list} aria-label="Held letters">
              {queue.map((q, i) => (
                <button
                  key={q.request_id}
                  type="button"
                  className={styles.item}
                  aria-current={q.request_id === selected}
                  onClick={() => setSelected(q.request_id)}
                  style={{ animationDelay: `${i * 40}ms` }}
                >
                  <div className={styles.itemTop}>
                    <span className={`${ui.pill} ${ui.pillWarn}`}>
                      <Icon name="pause" size={12} /> Held
                    </span>
                    <span className={styles.itemMeta}>
                      {METHOD[q.system] ?? q.system} · {LANG[q.lang] ?? q.lang} · {ago(q.created_at)}
                    </span>
                  </div>
                  <p className={styles.snippet}>{q.redacted_text.slice(0, 120)}…</p>
                  <div className={styles.reasons}>
                    {q.reasons.map((r) => (
                      <span key={r} className={styles.reason}>
                        {HOLD_SHORT[r] ?? r}
                      </span>
                    ))}
                  </div>
                </button>
              ))}
            </aside>
            {current && (
              <Detail
                key={current.request_id}
                letter={current}
                onUpdated={(l) => setQueue((q) => q?.map((x) => (x.request_id === l.request_id ? l : x)) ?? null)}
                onDone={(result) => {
                  setOutcome({ id: current.request_id, result, letter: current });
                  void load();
                  onChanged();
                }}
                onAudit={() => void api.audit().then(setAudit)}
              />
            )}
          </div>
        )
      )}

      {audit.length > 0 && (
        <section className={`${ui.card} ${ui.cardPad}`} aria-label="Review audit">
          <div className={ui.cardHead}>
            <h2 className={ui.cardTitle}>
              <Icon name="clock" size={16} /> Activity log
            </h2>
            <span className={`${ui.pill} ${ui.pillNeutral}`}>Who, when, what. Never the data itself.</span>
          </div>
          <ol className={styles.audit}>
            {[...audit].reverse().map((a, i) => (
              <li key={`${a.request_id}-${a.at}-${i}`}>
                <span className={`${styles.auditDot} ${a.action === "reject" ? styles.auditBad : a.action === "approve" ? styles.auditOk : ""}`} />
                <span className={styles.auditWhat}>
                  {ACTION[a.action] ?? a.action}
                  {a.span_type ? ` · ${friendlyType(a.span_type as EntityType)}` : ""}
                </span>
                <span className={styles.auditWho}>{a.reviewer}</span>
                <code className={styles.auditId}>{a.request_id.slice(0, 8)}</code>
                <span className={styles.auditWhen}>{new Date(a.at * 1000).toLocaleTimeString()}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}

function Header({ count }: { count?: number }) {
  return (
    <header className={styles.hero}>
      <h1 className={styles.h1}>
        Review {count ? <span className={styles.h1Count}>{count}</span> : null}
      </h1>
      <p className={styles.lede}>Letters the gateway was unsure about wait here. Fix the masking, then send or reject. Every action is logged.</p>
    </header>
  );
}

function Detail({
  letter,
  onUpdated,
  onDone,
  onAudit,
}: {
  letter: HeldLetter;
  onUpdated: (l: HeldLetter) => void;
  onDone: (r: ReviewOutcome) => void;
  onAudit: () => void;
}) {
  const [active, setActive] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [task, setTask] = useState<Task>("draft_reply");
  const [pending, setPending] = useState<{ start: number; end: number; text: string } | null>(null);
  const [maskType, setMaskType] = useState<EntityType>("ACCOUNT_NO");
  const [confirm, setConfirm] = useState<number | null>(null);
  const textRef = useRef<HTMLDivElement>(null);

  const types = useMemo(() => {
    const m = new Map<string, EntityType>();
    for (const s of letter.spans) if (s.placeholder) m.set(s.placeholder, s.type);
    return m;
  }, [letter.spans]);

  const act = async (body: Record<string, unknown>, label: string) => {
    setBusy(label);
    setError(null);
    try {
      const r = await api.review(letter.request_id, body);
      onAudit();
      if (r.status === "held" && r.letter) onUpdated(r.letter);
      else onDone(r);
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      setBusy(null);
      setPending(null);
      setConfirm(null);
    }
  };

  const onMouseUp = () => {
    if (!textRef.current) return;
    const off = selectionOffsets(textRef.current);
    if (!off) return;
    const cps = Array.from(letter.text);
    const raw = cps.slice(off.start, off.end).join("");
    const lead = raw.length - raw.trimStart().length;
    const trail = raw.length - raw.trimEnd().length;
    const start = off.start + Array.from(raw.slice(0, lead)).length;
    const end = off.end - Array.from(raw.slice(raw.length - trail)).length;
    if (end > start) setPending({ start, end, text: cps.slice(start, end).join("") });
  };

  return (
    <section className={`${ui.card} ${styles.detail}`} aria-label="Held letter">
      <div className={styles.why}>
        <h2 className={styles.detailTitle}>Why it was held</h2>
        <ul className={styles.whyList}>
          {letter.reasons.map((r) => (
            <li key={r}>
              <Icon name="alert" size={15} />
              <span>
                <strong>{HOLD_SHORT[r] ?? r}.</strong> {HOLD_TEXT[r] ?? ""}
              </span>
            </li>
          ))}
        </ul>
        {letter.leftovers.length > 0 && (
          <div className={styles.leftovers}>
            Still visible after redaction:
            {letter.leftovers.map((l) => (
              <span key={l} className={`${ui.pill} ${ui.pillWarn}`}>
                {LEFTOVER_TEXT[l] ?? l}
              </span>
            ))}
          </div>
        )}
      </div>

      <div className={styles.cols}>
        <div>
          <div className={styles.colHead}>
            <span>Original</span>
            <span className={styles.colHint}>Select text to mask it · click a highlight to unmask</span>
          </div>
          <div className={styles.box} ref={textRef} onMouseUp={onMouseUp}>
            <OriginalText text={letter.text} spans={letter.spans} active={active} onHover={setActive} animate={false} onSpanClick={(i) => setConfirm(i)} />
          </div>
          {pending && (
            <div className={styles.popover} role="dialog" aria-label="Mask selection">
              <span className={styles.popText}>“{pending.text.length > 40 ? `${pending.text.slice(0, 40)}…` : pending.text}”</span>
              <select className={`${ui.select} ${styles.popSelect}`} value={maskType} onChange={(e) => setMaskType(e.target.value as EntityType)} aria-label="Type">
                {MASKABLE.map((t) => (
                  <option key={t} value={t}>
                    {friendlyType(t)}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className={`${ui.btn} ${ui.primary} ${ui.small}`}
                disabled={busy !== null}
                onClick={() => void act({ action: "mark_missed", start: pending.start, end: pending.end, type: maskType }, "mark")}
              >
                <Icon name="marker" size={14} /> Mask
              </button>
              <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => setPending(null)}>
                Cancel
              </button>
            </div>
          )}
          {confirm !== null && letter.spans[confirm] && (
            <div className={styles.popover} role="dialog" aria-label="Unmask">
              <span className={styles.popText}>
                Unmask <b>{letter.spans[confirm].text}</b> ({friendlyType(letter.spans[confirm].type)})? It will be sent to the LLM in clear.
              </span>
              <button type="button" className={`${ui.btn} ${ui.danger} ${ui.small}`} disabled={busy !== null} onClick={() => void act({ action: "unmask", span_index: confirm }, "unmask")}>
                <Icon name="eyeOff" size={14} /> Unmask
              </button>
              <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => setConfirm(null)}>
                Keep masked
              </button>
            </div>
          )}
        </div>
        <div>
          <div className={styles.colHead}>
            <span>What would be sent</span>
            <span className={styles.colHint}>{letter.leftovers.length === 0 ? "Nothing risky left" : `${letter.leftovers.length} risky ${letter.leftovers.length === 1 ? "item" : "items"} left`}</span>
          </div>
          <div className={styles.box}>
            <TokenText text={letter.redacted_text} types={types} active={active} onHover={setActive} animate={false} />
          </div>
        </div>
      </div>

      {error && (
        <div className={`${ui.banner} ${ui.bannerErr}`} role="alert">
          <Icon name="alert" size={20} />
          <p>{error}</p>
          <span />
        </div>
      )}

      <div className={styles.actions}>
        <select className={ui.select} value={task} onChange={(e) => setTask(e.target.value as Task)} aria-label="Task for the LLM">
          <option value="draft_reply">Draft a reply</option>
          <option value="summarise">Summarise</option>
          <option value="classify_intent">Classify the intent</option>
        </select>
        <button type="button" className={`${ui.btn} ${ui.danger}`} disabled={busy !== null} onClick={() => void act({ action: "reject" }, "reject")}>
          <Icon name="x" size={15} /> Reject
        </button>
        <button type="button" className={`${ui.btn} ${ui.primary}`} disabled={busy !== null} onClick={() => void act({ action: "approve", task }, "approve")}>
          {busy === "approve" ? <span className={styles.spinner} /> : <Icon name="send" size={15} />}
          {busy === "approve" ? "Sending to the LLM…" : "Approve and send"}
        </button>
      </div>
    </section>
  );
}

function Outcome({ outcome, onClose }: { outcome: { result: ReviewOutcome; letter: HeldLetter }; onClose: () => void }) {
  const { result, letter } = outcome;
  const types = new Map<string, EntityType>();
  const values = new Map<string, string>();
  for (const s of letter.spans)
    if (s.placeholder) {
      types.set(s.placeholder, s.type);
      if (!values.has(s.placeholder)) values.set(s.placeholder, s.text);
    }
  if (result.status === "rejected") {
    return (
      <div className={`${ui.banner} ${ui.bannerInfo}`} role="status">
        <Icon name="x" size={20} />
        <p>
          <strong>Rejected.</strong> The letter was not sent and the decision is in the audit trail.
        </p>
        <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={onClose}>
          Dismiss
        </button>
      </div>
    );
  }
  return (
    <section className={`${ui.card} ${styles.outcome}`} aria-label="Approved letter">
      <div className={`${ui.banner} ${ui.bannerOk}`}>
        <Icon name="shieldCheck" size={22} />
        <p>
          <strong>Approved and sent with placeholders only.</strong>
          {result.restore ? `${result.restore.restored.length} values restored for the reviewer.` : ""}
        </p>
        <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={onClose}>
          Dismiss
        </button>
      </div>
      <div className={styles.cols}>
        <div>
          <div className={styles.colHead}>
            <span>LLM reply</span>
          </div>
          <div className={styles.box}>
            <TokenText text={result.llm_reply ?? ""} types={types} active={null} onHover={() => undefined} />
          </div>
        </div>
        <div>
          <div className={styles.colHead}>
            <span>Restored for the reviewer</span>
          </div>
          <div className={styles.box}>
            <RestoredText text={result.restored_text ?? ""} values={values} types={types} active={null} onHover={() => undefined} />
          </div>
        </div>
      </div>
    </section>
  );
}
