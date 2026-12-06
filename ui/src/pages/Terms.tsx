import { useEffect, useRef, useState } from "react";
import { GatewayError, v2 } from "../api";
import { Icon } from "../components/Icon";
import type { V2Category, V2Terms } from "../types";
import ui from "../ui.module.css";
import live from "./Flow.module.css";
import styles from "./Terms.module.css";

const EMPTY = { name: "", words: "", description: "", patterns: "", advanced: false };

export function Terms({ canEdit }: { canEdit: boolean }) {
  const [terms, setTerms] = useState<V2Terms | null>(null);
  const [form, setForm] = useState(EMPTY);
  const [editing, setEditing] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [probe, setProbe] = useState("I moved my Platinum Plus Savings to the new plan, ask EMP-204871.");
  const [hits, setHits] = useState<Record<string, number> | null>(null);
  const [marks, setMarks] = useState<{ text: string; spans: { start: number; end: number; category: string }[] } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    v2.terms()
      .then(setTerms)
      .catch(() => setMsg({ ok: false, text: "Could not load the list." }));
  }, []);

  const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);

  async function act<T>(fn: () => Promise<T>, ok: string, after?: (r: T) => void) {
    setMsg(null);
    try {
      const r = await fn();
      after?.(r);
      setMsg({ ok: true, text: ok });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof GatewayError ? e.message : String(e) });
    }
  }

  function edit(c: V2Category) {
    setForm({
      name: c.name,
      words: (c.terms ?? []).join("\n"),
      description: c.description ?? "",
      patterns: (c.patterns ?? []).join("\n"),
      advanced: Boolean(c.patterns?.length),
    });
    setEditing(true);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  const save = () =>
    act(
      () =>
        v2.saveCategory({
          name: form.name.trim(),
          description: form.description.trim() || undefined,
          terms: lines(form.words),
          patterns: lines(form.patterns),
          enabled: true,
        }),
      "Saved. It applies to the next request.",
      (r) => {
        setTerms(r);
        setForm(EMPTY);
        setEditing(false);
      },
    );

  return (
    <div className={live.page}>
      <header className={live.head}>
        <div>
          <h1 className={live.title}>Private words</h1>
          <p className={live.sub}>Your organisation's own sensitive words: product names, project names, staff codes. Always hidden, like any personal detail.</p>
        </div>
        {canEdit && !editing && (
          <div className={styles.headActions}>
            <button type="button" className={`${ui.btn} ${ui.ghost}`} onClick={() => fileRef.current?.click()}>
              <Icon name="upload" size={15} /> Upload a list
            </button>
            <button type="button" className={`${ui.btn} ${ui.primary}`} onClick={() => setEditing(true)}>
              Add a group
            </button>
            <input
              ref={fileRef}
              type="file"
              accept=".csv,.xlsx"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void act(() => v2.uploadTerms(f), "List added.", (r) => setTerms(r));
                e.target.value = "";
              }}
            />
          </div>
        )}
      </header>

      {msg && (
        <div className={`${ui.banner} ${msg.ok ? ui.bannerOk : ui.bannerErr}`} role="status">
          <Icon name={msg.ok ? "check" : "alert"} size={18} />
          <p>{msg.text}</p>
          <span />
        </div>
      )}
      {!canEdit && (
        <div className={`${ui.banner} ${ui.bannerInfo}`}>
          <Icon name="lock" size={18} />
          <p>Only an administrator can change this list.</p>
          <span />
        </div>
      )}

      {editing && (
        <section className={`${ui.card} ${ui.cardPad} ${styles.form}`} aria-label="Group">
          <label>
            Group name
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Internal product names" maxLength={60} />
          </label>
          <label>
            Words or phrases, one per line
            <textarea rows={5} value={form.words} onChange={(e) => setForm({ ...form, words: e.target.value })} placeholder={"Platinum Plus Savings\nProject Falcon"} />
          </label>
          <label>
            Also find similar words <span>(optional: describe them in a few words)</span>
            <input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="e.g. internal bank product name" maxLength={80} />
          </label>
          {form.advanced ? (
            <label>
              Code formats <span>(advanced: one pattern per line, e.g. EMP-\d{"{6}"})</span>
              <textarea className={styles.mono} rows={2} value={form.patterns} onChange={(e) => setForm({ ...form, patterns: e.target.value })} />
            </label>
          ) : (
            <button type="button" className={styles.link} onClick={() => setForm({ ...form, advanced: true })}>
              + Codes with a fixed format (advanced)
            </button>
          )}
          <div className={styles.formActions}>
            <button type="button" className={`${ui.btn} ${ui.ghost}`} onClick={() => (setEditing(false), setForm(EMPTY))}>
              Cancel
            </button>
            <button type="button" className={`${ui.btn} ${ui.primary}`} onClick={() => void save()} disabled={!form.name.trim() || (!lines(form.words).length && !lines(form.patterns).length && !form.description.trim())}>
              Save group
            </button>
          </div>
        </section>
      )}

      <div className={styles.grid}>
        {terms?.categories.map((c) => (
          <section key={c.name} className={`${ui.card} ${ui.cardPad} ${styles.cat} ${c.enabled ? "" : styles.off}`}>
            <div className={styles.catHead}>
              <h2>{c.name}</h2>
              {canEdit && (
                <span className={styles.catActions}>
                  <button type="button" className={styles.iconBtn} onClick={() => edit(c)} title="Edit" aria-label={`Edit ${c.name}`}>
                    <Icon name="marker" size={14} />
                  </button>
                  <button type="button" className={`${styles.iconBtn} ${styles.danger}`} onClick={() => window.confirm(`Delete "${c.name}"?`) && void act(() => v2.deleteCategory(c.name), "Deleted.", setTerms)} title="Delete" aria-label={`Delete ${c.name}`}>
                    <Icon name="x" size={14} />
                  </button>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={c.enabled}
                    aria-label={`${c.name}: ${c.enabled ? "on" : "off"}`}
                    title={c.enabled ? "On: these words are hidden" : "Off: these words are not hidden"}
                    className={styles.switch}
                    onClick={() => void act(() => v2.saveCategory({ name: c.name, description: c.description, terms: c.terms ?? [], patterns: c.patterns ?? [], enabled: !c.enabled }), c.enabled ? "Switched off." : "Switched on.", setTerms)}
                  >
                    <span />
                  </button>
                </span>
              )}
            </div>
            <div className={styles.chips}>
              {(c.terms ?? []).slice(0, 12).map((t) => (
                <span key={t} className={styles.chip}>
                  {t}
                </span>
              ))}
              {(c.terms?.length ?? 0) > 12 && <span className={styles.more}>+{(c.terms?.length ?? 0) - 12} more</span>}
              {(c.patterns ?? []).length > 0 && (
                <span className={styles.more}>
                  {c.patterns!.length === 1 ? "Codes in a fixed format" : `${c.patterns!.length} code formats`}
                </span>
              )}
            </div>
            {c.description && <p className={styles.desc}>Also finds words like: “{c.description}”</p>}
          </section>
        ))}
      </div>

      <section className={`${ui.card} ${ui.cardPad}`} aria-label="Try it">
        <h2 className={styles.h2}>Try a sentence</h2>
        <p className={styles.desc}>Type something that mentions one of your words and see what would be hidden.</p>
        <div className={styles.probe}>
          <input value={probe} onChange={(e) => (setProbe(e.target.value), setHits(null))} aria-label="Sentence" />
          <button type="button" className={`${ui.btn} ${ui.secondary}`} onClick={() => void v2.testTerms(probe).then((r) => { setHits(r.hits); setMarks({ text: probe, spans: r.spans ?? [] }); })} disabled={!probe.trim()}>
            Check
          </button>
        </div>
        {hits && marks && (
          <div className={styles.result}>
            <p className={styles.marked}>
              {Object.keys(hits).length === 0 ? (
                "None of your private words were found in this sentence."
              ) : (
                <MarkedSentence text={marks.text} spans={marks.spans} />
              )}
            </p>
            {Object.keys(hits).length > 0 && (
              <p className={styles.desc}>
                Would be hidden: {Object.entries(hits).map(([k, n]) => `${n} from “${k}”`).join(", ")}
              </p>
            )}
          </div>
        )}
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
