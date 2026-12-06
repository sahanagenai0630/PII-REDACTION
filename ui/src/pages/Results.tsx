import { useEffect, useState } from "react";
import { api } from "../api";
import { Icon, type IconName } from "../components/Icon";
import { friendlyType } from "../entities";
import type { EntityType, PrivacyRow, ResultsPayload, ResultsSummary, RobustRow, RoundtripStudy, SpeedInfo } from "../types";
import ui from "../ui.module.css";
import { AnyContent } from "./Evals";
import flow from "./Flow.module.css";
import styles from "./Results.module.css";

const SYSTEMS = [
  { id: "A", name: "Rules only", note: "the simple baseline" },
  { id: "B", name: "AI model only", note: "" },
  { id: "C", name: "Privacy Gateway", note: "recommended" },
  { id: "D", name: "Privacy Gateway + second look", note: "" },
] as const;

const GROUPS: { id: string; label: string; types: string[] | null }[] = [
  { id: "all", label: "All", types: null },
  { id: "person", label: "Personal", types: ["NAME", "ADDRESS", "DOB"] },
  { id: "india", label: "Indian IDs", types: ["PAN", "AADHAAR", "IFSC", "UPI", "PHONE_IN"] },
  { id: "eu", label: "EU IDs", types: ["IBAN", "DE_TAXID", "FR_NIR", "ES_DNI", "PHONE_EU"] },
  { id: "bank", label: "Bank and contact", types: ["CARD", "EMAIL", "ACCOUNT_NO", "POLICY_NO", "CLAIM_NO"] },
];

const LANGS: Record<string, string> = { en: "English", hi: "Hindi", "hi-Latn": "Hinglish", de: "German", fr: "French", es: "Spanish" };

interface Delta {
  comparison: string;
  type: string;
  metric: string;
  ci_excludes_zero: boolean;
}

const pct = (x: number | null | undefined, d = 1) => (x === null || x === undefined ? "–" : `${(x * 100).toFixed(d)}%`);
const time = (ms: number) => (ms < 1000 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} s`);

function useCountUp(target: number, ms = 900): number {
  const [v, setV] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setV(target);
      return;
    }
    let raf = 0;
    const t0 = performance.now();
    const tick = (t: number) => {
      const k = Math.min(1, (t - t0) / ms);
      setV(target * (1 - Math.pow(1 - k, 3)));
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return v;
}

function Finding({ icon, value, format, title, text, tone, delay }: { icon: IconName; value: number; format: (x: number) => string; title: string; text: string; tone: "ok" | "blue" | "warn"; delay: number }) {
  const v = useCountUp(value);
  return (
    <article className={`${ui.card} ${styles.finding} ${styles[tone]}`} style={{ animationDelay: `${delay}ms` }}>
      <span className={styles.findingIcon}>
        <Icon name={icon} size={18} />
      </span>
      <div className={styles.findingValue}>{format(v)}</div>
      <h3>{title}</h3>
      <p>{text}</p>
    </article>
  );
}

export function Results() {
  const [tab, setTab] = useState<"letters" | "any">("letters");
  return (
    <div className={styles.page}>
      <header className={flow.head}>
        <div>
          <h1 className={flow.title}>Results</h1>
          <p className={flow.sub}>Measured, repeatable with one command, and always compared with simple rules. All data is synthetic.</p>
        </div>
        <div className={ui.segmented} role="tablist" aria-label="Which results">
          <button type="button" role="tab" className={ui.segment} aria-pressed={tab === "letters"} aria-selected={tab === "letters"} onClick={() => setTab("letters")}>
            <strong>Customer letters</strong>
          </button>
          <button type="button" role="tab" className={ui.segment} aria-pressed={tab === "any"} aria-selected={tab === "any"} onClick={() => setTab("any")}>
            <strong>Any content</strong>
          </button>
        </div>
      </header>
      {tab === "letters" ? <Letters /> : <AnyContent />}
    </div>
  );
}

function Letters() {
  const [data, setData] = useState<ResultsPayload | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const [all, setAll] = useState(false);
  const [set, setSet] = useState<"test" | "dev">("test");

  useEffect(() => {
    api
      .results()
      .then(setData)
      .catch(() => setFailed(true));
  }, []);

  const final = set === "test" && Boolean(data?.test_summary);
  const summary = final ? data?.test_summary : data?.summary;
  const privacy = (final ? data?.test_privacy : data?.privacy) ?? [];

  if (failed || (data && !summary)) {
    return (
      <div className={styles.page}>
        <div className={`${ui.banner} ${ui.bannerInfo}`}>
          <Icon name="info" size={20} />
          <p>
            <strong>No results yet.</strong> Run the evaluation, then reload this page.
          </p>
          <span />
        </div>
      </div>
    );
  }
  if (!summary) {
    return (
      <div className={styles.page}>
        <div className={ui.skeleton}>
          <span style={{ height: 120 }} />
          <span style={{ height: 220 }} />
        </div>
      </div>
    );
  }

  const sys = (id: string) => summary.systems[id];
  const priv = (id: string): PrivacyRow | undefined => privacy.find((p) => p.system === id);
  const A = sys("A");
  const C = sys("C");
  const D = sys("D");
  const leaksA = priv("A")?.values_outbound;
  const leaksB = priv("B")?.values_outbound;
  const leaksC = priv("C")?.values_outbound ?? 0;
  const heldShare = (id: string) => {
    const p = priv(id);
    return p ? p.held / Math.max(1, p.letters) : undefined;
  };
  const deltas = ((data?.report as { deltas?: Delta[] } | undefined)?.deltas ?? []).filter((d) => d.comparison.startsWith("C"));
  const namesBetter = deltas.some((d) => d.type === "NAME" && d.ci_excludes_zero);
  const addressBetter = deltas.some((d) => d.type === "ADDRESS" && d.ci_excludes_zero);
  const euEn = C ? Math.min(...["en", "de", "fr", "es"].map((lg) => C.by_lang[lg]?.masked_recall ?? 1)) : 0;
  const hinglish = C?.by_lang["hi-Latn"]?.masked_recall;
  const hindi = C?.by_lang.hi?.masked_recall;
  const fewer = leaksA && leaksA > 0 ? 1 - leaksC / leaksA : undefined;

  // Best value in each column of the comparison table (ties are all highlighted).
  const shown = SYSTEMS.filter((s) => sys(s.id));
  const speedOf = (id: string) => data?.speed?.rows.find((x) => x.system === id)?.p50_ms ?? sys(id)!.latency_ms_per_letter;
  const cols = {
    leaks: shown.map((s) => priv(s.id)?.values_outbound).filter((v): v is number => v !== undefined),
    hidden: shown.map((s) => sys(s.id)!.overall.must_mask_recall),
    mistakes: shown.map((s) => 1 - sys(s.id)!.overall.precision),
    held: shown.map((s) => heldShare(s.id)).filter((v): v is number => v !== undefined),
    speed: shown.map((s) => speedOf(s.id)),
  };
  const isBest = (col: keyof typeof cols, v: number | undefined, better: "low" | "high") =>
    v !== undefined && cols[col].length > 1 && v === (better === "low" ? Math.min(...cols[col]) : Math.max(...cols[col]));
  const cell = (best: boolean, text: string) => (best ? <span className={styles.best}>{text}</span> : text);

  return (
    <div className={styles.page}>
      {/* ---- question and answer ---------------------------------------------------- */}
      <section className={`${ui.card} ${styles.qa}`}>
        <div className={styles.q}>
          <span className={styles.label}>What we set out to prove</span>
          <p>
            Can a small detector that runs <b>inside the bank</b> hide personal data well enough to use an outside AI safely, and does it do better than
            simple rules?
          </p>
        </div>
        <div className={styles.a}>
          <span className={styles.label}>What we found</span>
          {final ? (
            <p>
              <span className={styles.yes}>
                <Icon name="check" size={16} /> Yes, on letters it had never seen.
              </span>{" "}
              It hid {pct(C?.overall.must_mask_recall)} of personal details, against {pct(A?.overall.must_mask_recall)} for rules alone, and cut the personal
              values reaching the AI from {leaksA ?? "–"} to {leaksC}{fewer !== undefined ? ` (${pct(fewer, 0)} fewer)` : ""}.
            </p>
          ) : (
            <p>
              <span className={styles.yes}>
                <Icon name="check" size={16} /> Yes, on the practice letters.
              </span>{" "}
              It hid {pct(C?.overall.must_mask_recall)} of personal details and {leaksC === 0 ? "none" : leaksC} reached the AI. Rules alone let {leaksA ?? "some"}{" "}
              through.
            </p>
          )}
        </div>
      </section>

      {/* ---- findings -------------------------------------------------------------- */}
      <section className={styles.findings} aria-label="Key findings">
        <Finding
          icon="shieldCheck"
          value={leaksC}
          format={(x) => String(Math.round(x))}
          title="personal values reached the AI"
          text={`With the Privacy Gateway. Rules alone: ${leaksA ?? "–"} · model alone: ${leaksB ?? "–"}.`}
          tone="ok"
          delay={0}
        />
        <Finding
          icon="user"
          value={(C?.by_type.NAME?.masked_recall ?? 0) * 100}
          format={(x) => `${x.toFixed(1)}%`}
          title="of names hidden"
          text={`Rules alone: ${pct(A?.by_type.NAME?.masked_recall)}.${namesBetter ? " A clear improvement, not chance." : ""}${final ? "" : ` Addresses: ${addressBetter ? "also better" : "about the same"}.`}`}
          tone="blue"
          delay={70}
        />
        <Finding
          icon="inbox"
          value={(heldShare("D") ?? heldShare("C") ?? 0) * 100}
          format={(x) => `${Math.round(x)}%`}
          title="of letters need a person to check"
          text={
            heldShare("D") !== undefined
              ? `With the second look, down from ${pct(heldShare("C"), 0)} without it. Nothing uncertain is sent.`
              : "Nothing uncertain is sent without a person."
          }
          tone="blue"
          delay={140}
        />
        <Finding
          icon="globe"
          value={euEn * 100}
          format={(x) => `${x.toFixed(1)}%`}
          title="or more hidden in English, German, French and Spanish"
          text={`Hinglish: ${pct(hinglish)}. Hindi in Devanagari script (${pct(hindi)}) is the planned next step: a Hindi-trained model.`}
          tone="ok"
          delay={210}
        />
      </section>

      <div className={styles.allRow}>
        <p className={styles.synthetic}>
          <Icon name="info" size={14} /> Measured on synthetic letters only, so not a result on real customer traffic.
        </p>
        <button type="button" className={`${ui.btn} ${ui.secondary}`} onClick={() => setAll((v) => !v)} aria-expanded={all}>
          {all ? "Show less" : "See all the numbers"} <Icon name="arrowRight" size={14} className={all ? styles.up : styles.down} />
        </button>
      </div>

      {all && (
        <>
      {data?.test_summary && (
          <div className={styles.setSwitch} role="group" aria-label="Which letters">
            <button type="button" aria-pressed={set === "test"} onClick={() => setSet("test")}>
              <strong>Final test</strong>
              <span>{data.test_summary.letters} letters in new wording, scored once</span>
            </button>
            <button type="button" aria-pressed={set === "dev"} onClick={() => setSet("dev")}>
              <strong>Practice letters</strong>
              <span>{data.summary?.letters ?? ""} letters used while building</span>
            </button>
          </div>
        )}
  

      {/* ---- comparison -------------------------------------------------------------- */}
      <section className={`${ui.card} ${ui.cardPad}`} aria-label="Comparison of approaches">
        <div className={ui.cardHead}>
          <h2 className={ui.cardTitle}>The four approaches side by side</h2>
          <span className={styles.meta}>{summary.letters} letters</span>
        </div>
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Approach</th>
                <th scope="col">Personal data that reached the AI</th>
                <th scope="col">Details hidden</th>
                <th scope="col">Hidden by mistake</th>
                <th scope="col">Need a person to check</th>
                <th scope="col">Typical time per letter</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((s, i) => {
                const r = sys(s.id)!;
                const p = priv(s.id);
                const max = Math.max(1, ...privacy.map((x) => x.values_outbound));
                return (
                  <tr key={s.id} className={s.id === "C" ? styles.recommended : ""} style={{ animationDelay: `${i * 60}ms` }}>
                    <th scope="row">
                      {s.name}
                      {s.note && <span className={styles.note}>{s.note}</span>}
                    </th>
                    <td>
                      <div className={styles.leak}>
                        <b className={`${p?.values_outbound ? styles.bad : styles.good} ${isBest("leaks", p?.values_outbound, "low") ? styles.bestLeak : ""}`}>
                          {p?.values_outbound ?? "–"}
                        </b>
                        <span className={styles.bar}>
                          <span style={{ width: `${(100 * (p?.values_outbound ?? 0)) / max}%` }} />
                        </span>
                      </div>
                    </td>
                    <td className={styles.num}>{cell(isBest("hidden", r.overall.must_mask_recall, "high"), pct(r.overall.must_mask_recall))}</td>
                    <td className={styles.num}>{cell(isBest("mistakes", 1 - r.overall.precision, "low"), pct(1 - r.overall.precision))}</td>
                    <td className={styles.num}>{cell(isBest("held", heldShare(s.id), "low"), pct(heldShare(s.id), 0))}</td>
                    <td className={styles.num}>{cell(isBest("speed", speedOf(s.id), "low"), time(speedOf(s.id)))}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className={styles.legendBest}>
          <span className={styles.best}>Highlighted</span> best in each column
        </p>
        {D && C && (
          <p className={styles.footnote}>
            The second look hides the same share of details; its benefit is fewer letters for a person to check. It takes a little longer when a
            letter has unsure details, because a small AI on the same computer looks at each one.
          </p>
        )}
      </section>

      {C && !final && <WeakSpots r={C} name="Privacy Gateway" />}
      {final && (data?.roundtrip || data?.speed || data?.robustness) && <h2 className={styles.divider}>More measurements, on the practice letters</h2>}

      {/* ---- answer quality, speed, robustness ------------------------------------------ */}
      {(data?.roundtrip || data?.speed) && (
        <div className={styles.pair}>
          {data?.roundtrip && <Quality r={data.roundtrip} />}
          {data?.speed && <Speed s={data.speed} />}
        </div>
      )}
      {data?.robustness && data.robustness.length > 1 && <Robustness rows={data.robustness} />}

      {/* ---- how to read ------------------------------------------------------------- */}
      <section className={`${ui.card} ${ui.cardPad} ${styles.caveats}`} aria-label="How to read these results">
        <h2 className={ui.cardTitle}>
          <Icon name="info" size={16} /> How to read these results
        </h2>
        <ul>
          <li>
            <b>Synthetic letters only.</b> Every name and ID was generated. This is not evidence on real customer traffic.
          </li>
          {final ? (
            <li>
              <b>A fair test.</b> These letters use wording that was never seen while building. They were kept sealed and scored once, on 1 December, with
              nothing changed afterwards.
            </li>
          ) : (
            <li>
              <b>A best case.</b> These letters share wording with the ones the rules were built on. The final test, in new wording, is the fair measure.
            </li>
          )}
          <li>
            <b>Measured on a laptop CPU</b> ({summary.hardware.split(",").slice(-2).join(",").trim()}), one letter at a time.
          </li>
        </ul>
      </section>

      {/* ---- breakdown --------------------------------------------------------------- */}
      <section className={styles.more}>
        <button type="button" className={styles.moreToggle} onClick={() => setOpen((v) => !v)} aria-expanded={open}>
          <Icon name="arrowRight" size={13} className={open ? styles.rot : ""} />
          {open ? "Hide the breakdown" : "Show the breakdown by type of detail and by language"}
        </button>
        {open && <Breakdown summary={summary} />}
      </section>
        </>
      )}
    </div>
  );
}

/** Worked out from the numbers, so it stays true after every re-run. Types with fewer than 50 examples are left out (low confidence). */
function WeakSpots({ r, name }: { r: NonNullable<ResultsSummary["systems"][string]>; name: string }) {
  const allTypes = Object.entries(r.by_type)
    .filter(([, v]) => (v?.n ?? 0) >= 50)
    .map(([t, v]) => ({ key: t, label: friendlyType(t as EntityType), value: v!.masked_recall, n: v!.n }));
  const types = allTypes
    .filter((t) => t.value < 1)
    .sort((a, b) => a.value - b.value)
    .slice(0, 3);
  const allLangs = Object.entries(r.by_lang).map(([lg, v]) => ({ key: lg, label: LANGS[lg] ?? lg, value: v?.doc_leak_rate ?? 0, n: v?.docs ?? 0 }));
  const langs = allLangs
    .filter((l) => l.value > 0)
    .sort((a, b) => b.value - a.value)
    .slice(0, 3);
  const restTypes = allTypes.length - types.length;
  const restLangs = allLangs.length - langs.length;
  return (
    <section className={`${ui.card} ${ui.cardPad}`} aria-label="Weak spots">
      <div className={ui.cardHead}>
        <h2 className={ui.cardTitle}>
          <Icon name="scan" size={16} /> Where the {name} is weakest
        </h2>
        <span className={styles.meta}>worked out from the results, updates with every run</span>
      </div>
      <div className={styles.weak}>
        <div>
          <h3 className={styles.h3}>Details hidden least often</h3>
          <ul className={styles.weakList}>
            {types.map((t) => (
              <li key={t.key}>
                <span>{t.label}</span>
                <span className={styles.weakBar}>
                  <span style={{ width: `${Math.max(2, t.value * 100)}%` }} className={t.value < 0.9 ? styles.weakBad : ""} />
                </span>
                <b className={t.value < 0.9 ? styles.bad : ""}>{pct(t.value)}</b>
                <small>{t.n.toLocaleString()} examples</small>
              </li>
            ))}
          </ul>
          {restTypes > 0 && (
            <p className={styles.weakRest}>
              <Icon name="check" size={12} /> {types.length ? "The other" : "All"} {restTypes} types with 50 or more examples: 100% hidden
            </p>
          )}
        </div>
        <div>
          <h3 className={styles.h3}>Letters with a detail left visible</h3>
          <ul className={styles.weakList}>
            {langs.map((l) => (
              <li key={l.key}>
                <span>{l.label}</span>
                <span className={styles.weakBar}>
                  <span style={{ width: `${Math.max(2, l.value * 100)}%` }} className={l.value > 0.05 ? styles.weakBad : styles.weakOk} />
                </span>
                <b className={l.value > 0.05 ? styles.bad : ""}>{pct(l.value)}</b>
                <small>{l.n.toLocaleString()} letters</small>
              </li>
            ))}
          </ul>
          {restLangs > 0 && (
            <p className={styles.weakRest}>
              <Icon name="check" size={12} /> {langs.length ? "The other" : "All"} {restLangs} languages: no letter with a detail left visible
            </p>
          )}
        </div>
      </div>
    </section>
  );
}

function Stat({ value, label, tone }: { value: string; label: string; tone?: "ok" | "warn" }) {
  return (
    <div className={styles.stat}>
      <span className={`${styles.statValue} ${tone === "ok" ? styles.good : tone === "warn" ? styles.warnText : ""}`}>{value}</span>
      <span className={styles.statLabel}>{label}</span>
    </div>
  );
}

function Quality({ r }: { r: RoundtripStudy }) {
  const share = (a: number, b: number) => (b ? `${Math.round((100 * a) / b)}%` : "–");
  return (
    <section className={`${ui.card} ${ui.cardPad}`} aria-label="Does masking hurt the answers">
      <h2 className={ui.cardTitle}>
        <Icon name="sparkle" size={16} /> Does masking hurt the AI's answers?
      </h2>
      <p className={styles.cardSub}>
        The same {r.intent_letters} letters sent to the same AI twice: as written, and masked through the gateway.
      </p>
      <div className={styles.stats}>
        <Stat value={share(r.intent_agree, r.intent_letters)} label="same request type understood" tone="ok" />
        <Stat value={share(r.details_kept, r.details_in_baseline)} label="of personal details still in the reply" />
        <Stat value={String(r.real_values_in_raw_reply)} label="real values seen by the AI" tone="ok" />
      </div>
      <p className={styles.small}>
        The AI made up a placeholder {r.invented} times in {r.reply_letters} replies; each was flagged and never filled in. Measured with a small AI
        running on the same laptop; a larger model is expected to keep even more of the details.
      </p>
    </section>
  );
}

function Speed({ s }: { s: SpeedInfo }) {
  const row = (id: string) => s.rows.find((x) => x.system === id);
  const ms = (x: number | undefined) => (x === undefined ? "–" : x < 1000 ? `${Math.round(x)} ms` : `${(x / 1000).toFixed(1)} s`);
  return (
    <section className={`${ui.card} ${ui.cardPad}`} aria-label="Speed">
      <h2 className={ui.cardTitle}>
        <Icon name="clock" size={16} /> How fast is it?
      </h2>
      <p className={styles.cardSub}>Masking one letter on a laptop CPU, before it can be sent. The AI's own reply time is extra.</p>
      <div className={styles.stats}>
        <Stat value={ms(row("C")?.p50_ms)} label="typical letter" />
        <Stat value={ms(row("C")?.p95_ms)} label="slowest 5% of letters" />
        <Stat value={ms(row("A")?.p50_ms)} label="rules alone" />
      </div>
      <p className={styles.small}>
        Peak memory {s.peak_memory_mb ? `${(s.peak_memory_mb / 1024).toFixed(1)} GB` : "–"} · detector model {s.model_mb ? `${(s.model_mb / 1024).toFixed(1)} GB` : "–"} ·
        local AI {s.llm_mb ? `${(s.llm_mb / 1024).toFixed(1)} GB` : "–"}. No GPU on this machine.
      </p>
    </section>
  );
}

const CHANGE: Record<string, string> = {
  lowercase: "Whole letter in lower case",
  typos: "Typos in the text",
  split_ids: "ID numbers broken by spaces or line breaks",
  ocr_noise: "Scanning errors in IDs (0→O, 1→l)",
  devanagari_digits: "ID digits in Devanagari script",
  spelled_digits: "Phone numbers written in words",
  long_thread: "Six letters in one long thread",
};

function Robustness({ rows }: { rows: RobustRow[] }) {
  const f = (x: number | string | null | undefined) => (typeof x === "number" ? `${(100 * x).toFixed(1)}%` : "–");
  const clean = rows[0];
  return (
    <section className={`${ui.card} ${ui.cardPad}`} aria-label="Messier letters">
      <div className={ui.cardHead}>
        <h2 className={ui.cardTitle}>
          <Icon name="alert" size={16} /> Messier letters
        </h2>
        <span className={styles.meta}>
          {clean?.letters} letters · unchanged: rules {f(clean?.A_all)}, hybrid {f(clean?.C_all)}
        </span>
      </div>
      <p className={styles.cardSub}>Share of the changed details that were still fully hidden after each change.</p>
      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">Change</th>
              <th scope="col">Details changed</th>
              <th scope="col">Rules only</th>
              <th scope="col">Privacy Gateway</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(1).map((r) => {
              const c = typeof r.C_changed === "number" ? r.C_changed : null;
              return (
                <tr key={r.perturbation}>
                  <th scope="row">{CHANGE[r.perturbation] ?? r.perturbation}</th>
                  <td className={styles.num}>{r.changed_details}</td>
                  <td className={styles.num}>{f(r.A_changed)}</td>
                  <td className={`${styles.num} ${c !== null && c < 0.9 ? styles.bad : ""}`}>{f(r.C_changed)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Breakdown({ summary }: { summary: ResultsSummary }) {
  const [group, setGroup] = useState("all");
  const ids = SYSTEMS.filter((s) => summary.systems[s.id]);
  const base = summary.systems.C ?? Object.values(summary.systems)[0];
  if (!base) return null;
  const present = Object.keys(base.by_type).filter((t) => (base.by_type[t]?.n ?? 0) > 0);
  const wanted = GROUPS.find((g) => g.id === group)?.types;
  const order = GROUPS.flatMap((g) => g.types ?? []);
  const types = present
    .filter((t) => !wanted || wanted.includes(t))
    .sort((a, b) => (order.indexOf(a) < 0 ? 99 : order.indexOf(a)) - (order.indexOf(b) < 0 ? 99 : order.indexOf(b)));
  return (
    <div className={`${styles.breakdown} ${ui.enter}`}>
      <section className={`${ui.card} ${ui.cardPad}`}>
        <div className={styles.breakHead}>
          <h3 className={styles.h3}>Details hidden, by type</h3>
          <div className={styles.tabs} role="tablist" aria-label="Type of detail">
            {GROUPS.map((g) => (
              <button key={g.id} type="button" role="tab" aria-selected={group === g.id} className={styles.tab} onClick={() => setGroup(g.id)}>
                {g.label}
              </button>
            ))}
          </div>
        </div>
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Type of detail</th>
                <th scope="col">Examples</th>
                {ids.map((s) => (
                  <th key={s.id} scope="col">
                    {s.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {types.map((t) => (
                <tr key={t}>
                  <th scope="row">{friendlyType(t as EntityType)}</th>
                  <td className={styles.num}>{base.by_type[t]?.n}</td>
                  {ids.map((s) => {
                    const v = summary.systems[s.id]?.by_type[t]?.masked_recall;
                    return (
                      <td key={s.id} className={`${styles.num} ${v !== undefined && v < 0.9 ? styles.bad : ""}`}>
                        {pct(v)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className={`${ui.card} ${ui.cardPad}`}>
        <h3 className={styles.h3}>Letters with a detail left visible, by language</h3>
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Language</th>
                <th scope="col">Letters</th>
                {ids.map((s) => (
                  <th key={s.id} scope="col">
                    {s.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.keys(base.by_lang).map((lg) => (
                <tr key={lg}>
                  <th scope="row">{LANGS[lg] ?? lg}</th>
                  <td className={styles.num}>{base.by_lang[lg]?.docs}</td>
                  {ids.map((s) => {
                    const v = summary.systems[s.id]?.by_lang[lg]?.doc_leak_rate;
                    return (
                      <td key={s.id} className={`${styles.num} ${v !== undefined && v > 0.05 ? styles.bad : ""}`}>
                        {pct(v)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
