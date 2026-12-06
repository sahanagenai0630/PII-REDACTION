import { useEffect, useRef, useState } from "react";
import { GatewayError, v2 } from "../api";
import { Icon } from "../components/Icon";
import type { V2Category, V2Terms } from "../types";
import ui from "../ui.module.css";
import styles from "./Terms.module.css";

/** Where words typed into the box go. */
const MINE = "Your words";
const SAMPLE = "Aisha asked to move her Platinum Plus Savings to Wealth Elite Current under Project Falcon. Ask EMP-204871.";

export function Terms({ canEdit }: { canEdit: boolean }) {
  const [terms, setTerms] = useState<V2Terms | null>(null);
  const [word, setWord] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [probe, setProbe] = useState(SAMPLE);
  const [marks, setMarks] = useState<{ text: string; spans: { start: number; end: number; category: string }[] } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    v2.terms()
      .then(setTerms)
      .catch(() => setMsg({ ok: false, text: "Could not load the list." }));
  }, []);

  // try it: marks update as you type, and when the list changes
  useEffect(() => {
    if (!probe.trim()) {
      setMarks(null);
      return;
    }
    const t = window.setTimeout(() => {
      v2.testTerms(probe)
        .then((r) => setMarks({ text: probe, spans: r.spans ?? [] }))
        .catch(() => setMarks(null));
    }, 300);
    return () => window.clearTimeout(t);
  }, [probe, terms]);

  async function act<T>(fn: () => Promise<T>, ok: string, after?: (r: T) => void) {
    setMsg(null);
    try {
      const r = await fn();
      after?.(r);
      setMsg({ ok: true, text: ok });
      window.setTimeout(() => setMsg(null), 2500);
    } catch (e) {
      setMsg({ ok: false, text: e instanceof GatewayError ? e.message : String(e) });
    }
  }

  const save = (c: V2Category, list: string[], enabled = c.enabled) =>
    v2.saveCategory({ name: c.name, description: c.description, terms: list, patterns: c.patterns ?? [], enabled });

  function add() {
    const items = word
      .split(/[,\n]/)
      .map((x) => x.trim())
      .filter(Boolean);
    if (!items.length) return;
    const mine = terms?.categories.find((c) => c.name === MINE);
    const list = [...new Set([...(mine?.terms ?? []), ...items])];
    void act(
      () => (mine ? save(mine, list, true) : v2.saveCategory({ name: MINE, terms: list, patterns: [], enabled: true })),
      items.length === 1 ? `“${items[0]}” will be hidden from now on.` : `${items.length} words will be hidden from now on.`,
      (r) => {
        setTerms(r);
        setWord("");
      },
    );
  }

  const groups = terms?.categories ?? [];
  const count = groups.reduce((n, c) => n + (c.terms?.length ?? 0) + (c.patterns?.length ?? 0), 0);

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1>Your company's words</h1>
        <p>Product names, project names, staff codes: anything only your company uses. They are hidden like any personal detail. No code changes needed.</p>
      </header>

      {canEdit ? (
        <section className={styles.addCard} aria-label="Add words">
          <form
            className={styles.add}
            onSubmit={(e) => {
              e.preventDefault();
              add();
            }}
          >
            <Icon name="tag" size={18} />
            <input value={word} onChange={(e) => setWord(e.target.value)} placeholder="Add a word or name, like Project Falcon" aria-label="Word to hide" maxLength={400} />
            <button type="submit" className={`${ui.btn} ${ui.primary}`} disabled={!word.trim()}>
              Add
            </button>
          </form>
          <p className={styles.upload}>
            Have a list already?{" "}
            <button type="button" className={styles.link} onClick={() => fileRef.current?.click()}>
              Upload a spreadsheet
            </button>{" "}
            (one word per row).
            <input
              ref={fileRef}
              type="file"
              accept=".csv,.xlsx"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void act(() => v2.uploadTerms(f), "Your list was added.", (r) => setTerms(r));
                e.target.value = "";
              }}
            />
          </p>
        </section>
      ) : (
        <div className={`${ui.banner} ${ui.bannerInfo}`}>
          <Icon name="lock" size={18} />
          <p>Only an administrator can change this list.</p>
          <span />
        </div>
      )}

      {msg && (
        <p className={`${styles.toast} ${msg.ok ? styles.toastOk : styles.toastErr}`} role="status">
          <Icon name={msg.ok ? "check" : "alert"} size={15} /> {msg.text}
        </p>
      )}

      {/* ---- try it ------------------------------------------------------------------ */}
      <section className={styles.try} aria-label="Try it">
        <label htmlFor="probe">Try it: type a sentence</label>
        <input id="probe" value={probe} onChange={(e) => setProbe(e.target.value)} />
        <p className={styles.marked} aria-live="polite">
          {marks && marks.spans.length > 0 ? (
            <>
              <MarkedSentence text={marks.text} spans={marks.spans} />
              <span className={styles.hits}>
                <Icon name="shieldCheck" size={14} /> {marks.spans.length} hidden
              </span>
            </>
          ) : (
            <span className={styles.none}>{probe.trim() ? "None of your words are in this sentence." : " "}</span>
          )}
        </p>
      </section>

      {/* ---- the list ---------------------------------------------------------------- */}
      <section className={styles.list} aria-label="Your list">
        <h2>
          Your list <span>{count}</span>
        </h2>
        {groups.length === 0 && <p className={styles.none}>Nothing yet. Add your first word above.</p>}
        {groups.map((c) => (
          <div key={c.name} className={`${styles.group} ${c.enabled ? "" : styles.off}`}>
            <div className={styles.groupHead}>
              <h3>{c.name}</h3>
              {!c.enabled && <span className={styles.paused}>Paused</span>}
              {canEdit && (
                <span className={styles.groupActions}>
                  {!c.enabled && (
                    <button type="button" className={styles.link} onClick={() => void act(() => save(c, c.terms ?? [], true), "Turned on.", setTerms)}>
                      Turn on
                    </button>
                  )}
                  <button type="button" className={styles.quiet} onClick={() => window.confirm(`Remove the whole group “${c.name}”?`) && void act(() => v2.deleteCategory(c.name), "Removed.", setTerms)}>
                    Remove group
                  </button>
                </span>
              )}
            </div>
            <div className={styles.chips}>
              {(c.terms ?? []).map((t) => (
                <span key={t} className={styles.chip}>
                  {t}
                  {canEdit && (
                    <button type="button" aria-label={`Remove ${t}`} onClick={() => void act(() => save(c, (c.terms ?? []).filter((x) => x !== t)), `“${t}” removed.`, setTerms)}>
                      <Icon name="x" size={12} />
                    </button>
                  )}
                </span>
              ))}
              {(c.patterns ?? []).length > 0 && <span className={`${styles.chip} ${styles.code}`}>Codes in a fixed format</span>}
              {c.description && <span className={`${styles.chip} ${styles.code}`}>and similar: {c.description}</span>}
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}

function MarkedSentence({ text, spans }: { text: string; spans: { start: number; end: number; category: string }[] }) {
  // offsets are code points (Python string indices), so slice by code point
  const cps = Array.from(text);
  const out: React.ReactNode[] = [];
  let pos = 0;
  for (const sp of [...spans].sort((a, b) => a.start - b.start)) {
    if (sp.start < pos) continue;
    out.push(cps.slice(pos, sp.start).join(""));
    out.push(
      <mark key={sp.start} title={sp.category}>
        {cps.slice(sp.start, sp.end).join("")}
      </mark>,
    );
    pos = sp.end;
  }
  out.push(cps.slice(pos).join(""));
  return <>{out}</>;
}
