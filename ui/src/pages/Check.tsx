import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { GatewayError, v2 } from "../api";
import { Icon } from "../components/Icon";
import { SentimentCard } from "../components/SentimentCard";
import { OriginalText, RestoredText, TokenText } from "../components/Text";
import { labelFor } from "../entities";
import { HELD_TEXT } from "../mvpCopy";
import { selectionOffsets } from "../text";
import type { EntityType, RedactedSpan, V2Analysis, V2Held, V2Task } from "../types";
import ui from "../ui.module.css";
import flow from "./Flow.module.css";
import styles from "./Check.module.css";

const TASK_NAME: Record<V2Task, string> = {
  draft_email: "Draft a reply",
  summarise: "Summarise",
  sentiment: "How do they feel?",
  classify_intent: "What do they want?",
  ask: "Ask a question",
  redact_only: "Only hide details",
};

/** What a reviewer can mark as "hide this too" (the gateway accepts exactly these). */
const KINDS: { type: EntityType; label: string }[] = [
  { type: "NAME", label: "Name" },
  { type: "ADDRESS", label: "Address" },
  { type: "ACCOUNT_NO", label: "Account or ID number" },
  { type: "PHONE_INTL", label: "Phone" },
  { type: "EMAIL", label: "Email" },
  { type: "DOB", label: "Date of birth" },
  { type: "CUSTOM", label: "Something else" },
];

/** A letter with an unclear reference number and no word saying what it is: the gateway holds it. */
const EXAMPLE =
  "Dear Sir,\nMy reference is 4521 8890 1234 5 and the money has still not arrived.\nI am Rohan Mehta, you can reach me on +91 98201 44551.\nRegards,\nRohan Mehta";

function ago(t: number): string {
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  return `${Math.floor(s / 3600)} h ago`;
}

interface Added {
  start: number;
  end: number;
  type: EntityType;
}

export function Check({ onChanged, onTry }: { onChanged: () => void; onTry: () => void }) {
  const [items, setItems] = useState<V2Held[] | null>(null);
  const [denied, setDenied] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState<"" | "send" | "reject" | "example">("");
  const [error, setError] = useState("");
  const [done, setDone] = useState<{ id: string; res: V2Analysis; text: string; spans: RedactedSpan[] } | null>(null);

  const load = useCallback(async () => {
    try {
      const h = await v2.held();
      setDenied(false);
      setItems(h);
      setSelected((cur) => (cur && h.some((x) => x.request_id === cur) ? cur : (h[0]?.request_id ?? null)));
    } catch (e) {
      if (e instanceof GatewayError && e.status === 403) setDenied(true);
      setItems([]);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function tryExample() {
    setBusy("example");
    setError("");
    try {
      await v2.analyse(EXAMPLE, "draft_email");
      setDone(null);
      await load();
      onChanged();
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }

  async function decide(item: V2Held, approve: boolean, added: Added[], shown: RedactedSpan[]) {
    setBusy(approve ? "send" : "reject");
    setError("");
    try {
      const res = await v2.release(item.request_id, approve, {
        hide: added.map(({ start, end, type }) => ({ start, end, type })),
        show: shown.map((s) => ({ start: s.start, end: s.end })),
      });
      setDone({ id: item.request_id, res, text: item.text, spans: (res.spans ?? []) as RedactedSpan[] });
      await load();
      onChanged();
    } catch (e) {
      setError(e instanceof GatewayError ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }

  const current = items?.find((q) => q.request_id === selected) ?? null;

  return (
    <div className={flow.page}>
      <header className={flow.head}>
        <div>
          <h1 className={flow.title}>To check</h1>
          <p className={flow.sub}>When something was unclear, it waits here for a quick look. Nothing is sent until you decide.</p>
        </div>
      </header>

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

      {done && <Outcome done={done} onClose={() => setDone(null)} />}

      {denied ? (
        <Empty icon="lock" title="Checking needs permission" text="Only staff allowed to see personal details can check and release held items." />
      ) : items === null ? (
        <div className={`${ui.card} ${ui.cardPad}`}>
          <div className={ui.skeleton} aria-hidden="true">
            <span style={{ width: "60%" }} />
            <span style={{ width: "80%" }} />
          </div>
        </div>
      ) : items.length === 0 ? (
        !done && (
          <Empty
            icon="check"
            title="Nothing is waiting"
            text="All clear. When something is unclear, it waits here and nothing is sent until you look."
            action={
              <button type="button" className={`${ui.btn} ${ui.secondary}`} onClick={() => void tryExample()} disabled={Boolean(busy)}>
                {busy === "example" ? <span className={`${flow.spinner} ${styles.darkSpin}`} /> : <Icon name="play" size={15} />}
                See an example
              </button>
            }
            secondary={
              <button type="button" className={styles.link} onClick={onTry}>
                or protect your own text
              </button>
            }
          />
        )
      ) : (
        <div className={`${styles.layout} ${items.length === 1 ? styles.single : ""}`}>
          <ul className={styles.list} aria-label="Waiting" hidden={items.length === 1}>
            {items.map((q) => (
              <li key={q.request_id}>
                <button type="button" className={styles.item} aria-current={q.request_id === selected ? "true" : undefined} onClick={() => setSelected(q.request_id)}>
                  <span className={styles.itemTop}>
                    <strong>{TASK_NAME[q.task] ?? q.task}</strong>
                    <span>{ago(q.created)}</span>
                  </span>
                  <span className={styles.snippet}>{q.masked_text.slice(0, 90)}…</span>
                  <span className={styles.reason}>
                    <Icon name="pause" size={12} /> {short(q.hold_reasons)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {current && <Detail key={current.request_id} item={current} busy={busy} onDecide={(a, add, show) => void decide(current, a, add, show)} />}
        </div>
      )}
    </div>
  );
}

function short(reasons: string[]): string {
  const r = reasons[0];
  if (r === "unvalidated_shape_no_cue") return "Unclear number";
  if (r === "leftover_scan") return "Something may still be visible";
  if (r === "uncertain_band" || r === "hinglish_low_confidence") return "Unsure about a detail";
  return "Needs a look";
}

function Detail({ item, busy, onDecide }: { item: V2Held; busy: string; onDecide: (approve: boolean, added: Added[], shown: RedactedSpan[]) => void }) {
  const [added, setAdded] = useState<Added[]>([]);
  const [shown, setShown] = useState<RedactedSpan[]>([]);
  const [pending, setPending] = useState<{ start: number; end: number } | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [peek, setPeek] = useState(false);
  const textRef = useRef<HTMLDivElement>(null);

  const found = item.spans as RedactedSpan[];
  // what will be hidden: found spans not shown, plus the reviewer's additions (an addition that overlaps
  // found spans replaces them, as the gateway does)
  const spans = useMemo<RedactedSpan[]>(() => {
    let out = found.filter((s) => !shown.includes(s));
    for (const a of added) out = out.filter((s) => !(s.start < a.end && a.start < s.end));
    const extra = added.map((a) => ({
      start: a.start,
      end: a.end,
      type: a.type,
      text: item.text.slice(a.start, a.end),
      source: "gold",
      score: null,
      lang: "en",
      validated: null,
      placeholder: `added:${a.start}`,
    })) as unknown as RedactedSpan[];
    return [...out, ...extra].sort((a, b) => a.start - b.start);
  }, [found, shown, added, item.text]);

  const preview = useMemo(() => previewText(item.text, spans), [item.text, spans]);
  const why = [...new Set(item.hold_reasons)].map((r) => HELD_TEXT[r] ?? "").filter(Boolean).join(" ");
  const changes = added.length + shown.length;

  function onMouseUp() {
    if (!textRef.current) return;
    const off = selectionOffsets(textRef.current);
    if (!off) return;
    // trim spaces around the selection
    const raw = item.text.slice(off.start, off.end);
    const lead = raw.length - raw.trimStart().length;
    const trail = raw.length - raw.trimEnd().length;
    const start = off.start + lead;
    const end = off.end - trail;
    if (end > start) setPending({ start, end });
  }

  function clickSpan(i: number) {
    const s = spans[i];
    if (!s) return;
    if (s.placeholder?.startsWith("added:")) setAdded((a) => a.filter((x) => x.start !== s.start));
    else setShown((v) => [...v, s]);
  }

  return (
    <section className={`${ui.card} ${styles.detail}`} aria-label="Item to check">
      <div className={styles.whyLine}>
        <span className={styles.whyIcon}>
          <Icon name="pause" size={16} />
        </span>
        <p>
          <strong>{why || short(item.hold_reasons)}</strong>
        </p>
      </div>

      <div className={styles.block}>
        <p className={styles.help}>
          <Icon name="marker" size={13} /> Coloured words will be hidden. Missed something? Select it. Hidden by mistake? Click it.
        </p>
        <div ref={textRef} className={`${flow.box} ${styles.text}`} onMouseUp={onMouseUp}>
          <OriginalText text={item.text} spans={spans} active={active} onHover={setActive} onSpanClick={clickSpan} animate={false} />
        </div>
        {pending && (
          <div className={styles.picker} role="group" aria-label="Hide as">
            <span>
              Hide “<b>{item.text.slice(pending.start, pending.end).slice(0, 40)}</b>” as
            </span>
            {KINDS.map((k) => (
              <button
                key={k.type}
                type="button"
                className={`${ui.btn} ${ui.secondary} ${ui.small}`}
                onClick={() => {
                  setAdded((a) => [...a.filter((x) => !(x.start < pending.end && pending.start < x.end)), { ...pending, type: k.type }]);
                  setPending(null);
                  window.getSelection()?.removeAllRanges();
                }}
              >
                {k.label}
              </button>
            ))}
            <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small}`} onClick={() => setPending(null)}>
              Cancel
            </button>
          </div>
        )}
        {shown.length > 0 && (
          <p className={styles.shownLine}>
            <Icon name="eye" size={13} /> Will be shown as written:{" "}
            {shown.map((s) => (
              <button key={`${s.start}`} type="button" className={styles.chip} onClick={() => setShown((v) => v.filter((x) => x !== s))} title="Hide it again">
                {s.text} <Icon name="x" size={11} />
              </button>
            ))}
          </p>
        )}
      </div>

      {peek && (
        <div className={`${styles.block} ${ui.enter}`}>
          <div className={`${flow.box} ${flow.boxOut}`}>
            <TokenText text={preview.text} types={preview.types} active={null} onHover={() => undefined} animate={false} />
          </div>
        </div>
      )}

      <div className={styles.actions}>
        <button type="button" className={styles.link} onClick={() => setPeek((v) => !v)} aria-expanded={peek}>
          {peek ? "Hide the preview" : "Preview what the AI will see"}
        </button>
        <span className={styles.changes}>{changes > 0 ? `${changes} ${changes === 1 ? "change" : "changes"} by you` : ""}</span>
        <button type="button" className={`${ui.btn} ${ui.ghost}`} onClick={() => onDecide(false, added, shown)} disabled={Boolean(busy)}>
          Don't send
        </button>
        <button type="button" className={`${ui.btn} ${ui.primary}`} onClick={() => onDecide(true, added, shown)} disabled={Boolean(busy)}>
          {busy === "send" ? <span className={flow.spinner} aria-hidden="true" /> : <Icon name="check" size={16} />}
          {busy === "send" ? "Sending…" : "Looks good, send it"}
        </button>
      </div>
    </section>
  );
}

/** A preview of the masked text with simple numbered placeholders (the gateway numbers them for real). */
function previewText(text: string, spans: RedactedSpan[]): { text: string; types: Map<string, EntityType> } {
  const cps = Array.from(text);
  const counters = new Map<string, number>();
  const seen = new Map<string, string>();
  const types = new Map<string, EntityType>();
  let out = "";
  let pos = 0;
  for (const s of [...spans].sort((a, b) => a.start - b.start)) {
    if (s.start < pos) continue;
    const label = labelFor(s.type);
    const value = cps.slice(s.start, s.end).join("").toLowerCase().replace(/\s+/g, " ");
    const key = `${label}|${value}`;
    let tok = seen.get(key);
    if (!tok) {
      const n = (counters.get(label) ?? 0) + 1;
      counters.set(label, n);
      tok = `[${label}_${n}]`;
      seen.set(key, tok);
      types.set(tok, s.type);
    }
    out += cps.slice(pos, s.start).join("") + tok;
    pos = s.end;
  }
  return { text: out + cps.slice(pos).join(""), types };
}

function Outcome({ done, onClose }: { done: { res: V2Analysis; text: string; spans: RedactedSpan[] }; onClose: () => void }) {
  const r = done.res;
  const values = useMemo(() => {
    const m = new Map<string, string>();
    for (const s of done.spans) if (s.placeholder && !m.has(s.placeholder)) m.set(s.placeholder, s.text);
    return m;
  }, [done.spans]);
  const types = useMemo(() => {
    const m = new Map<string, EntityType>();
    for (const s of done.spans) if (s.placeholder) m.set(s.placeholder, s.type);
    return m;
  }, [done.spans]);
  const [active, setActive] = useState<string | null>(null);
  const ok = r.status === "done";
  return (
    <section className={`${ui.card} ${flow.result} ${ui.enter}`} aria-label="Decision">
      <div className={flow.sectionHead}>
        <span className={`${styles.badge} ${ok ? styles.badgeOk : r.status === "rejected" ? styles.badgeWarn : styles.badgeErr}`}>
          <Icon name={ok ? "check" : r.status === "rejected" ? "x" : "shield"} size={14} />
        </span>
        <h2>{ok ? "Done. Here is the answer, with the real details back." : r.status === "rejected" ? "Not sent. Nothing reached the AI." : (r.trust?.headline ?? "Not sent.")}</h2>
        <button type="button" className={`${ui.btn} ${ui.ghost} ${ui.small} ${styles.close}`} onClick={onClose}>
          Close
        </button>
      </div>
      {ok &&
        (r.task === "sentiment" && r.result ? (
          <SentimentCard result={r.result} aspects={r.restored_result?.aspects ?? r.result.aspects} summary={r.restored_result?.summary ?? r.result.summary} />
        ) : (
          <div className={`${flow.box} ${flow.reply}`}>
            {r.restored_reply ? (
              <RestoredText text={r.restored_reply} values={values} types={types} active={active} onHover={setActive} />
            ) : (
              <TokenText text={r.ai_reply ?? ""} types={types} active={active} onHover={setActive} />
            )}
          </div>
        ))}
    </section>
  );
}

function Empty({ icon, title, text, action, secondary }: { icon: "check" | "lock"; title: string; text: string; action?: React.ReactNode; secondary?: React.ReactNode }) {
  return (
    <div className={`${ui.card} ${styles.empty}`}>
      <span className={styles.emptyIcon}>
        <Icon name={icon} size={22} />
      </span>
      <h2>{title}</h2>
      <p>{text}</p>
      {action}
      {secondary}
    </div>
  );
}
