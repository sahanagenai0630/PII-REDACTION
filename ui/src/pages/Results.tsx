import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { Icon } from "../components/Icon";
import { friendlyType } from "../entities";
import type { CurveRow, EntityType, PrivacyRow, ResultsPayload, Robustness } from "../types";
import ui from "../ui.module.css";
import styles from "./Results.module.css";

const SYS = [
  { id: "A", name: "Rules", color: "var(--series-a)" },
  { id: "B", name: "Model", color: "var(--series-b)" },
  { id: "C", name: "Hybrid", color: "var(--series-c)" },
  { id: "D", name: "Hybrid + LLM check", color: "var(--series-d)" },
] as const;

const LANGS: Record<string, string> = { en: "English", hi: "Hindi", "hi-Latn": "Hinglish", de: "German", fr: "French", es: "Spanish" };
const FIRST = ["NAME", "ADDRESS", "DOB"];

interface Delta {
  comparison: string;
  type: string;
  metric: string;
  value: number;
  ci: { lo: number; hi: number };
  ci_excludes_zero: boolean;
}

const pct = (x: number | null | undefined, d = 1) => (x === null || x === undefined ? "–" : `${(x * 100).toFixed(d)}%`);

type Split = "dev" | "test";

/** One row of the scoreboard: the numbers a reader needs, nothing else. */
const METRICS = [
  { key: "doc_leak_rate", label: "Letters with a leak", hint: "lower is better", better: "low" },
  { key: "must_mask_recall", label: "Details masked", hint: "recall, must-mask types", better: "high" },
  { key: "precision", label: "Precision", hint: "masks on real details", better: "high" },
] as const;

function bestSystem(summary: NonNullable<ResultsPayload["summary"]>): string {
  const ids = Object.keys(summary.systems);
  return ids.reduce((a, b) => {
    const ra = summary.systems[a]!.overall, rb = summary.systems[b]!.overall;
    if (rb.doc_leak_rate !== ra.doc_leak_rate) return rb.doc_leak_rate < ra.doc_leak_rate ? b : a;
    return rb.must_mask_recall > ra.must_mask_recall ? b : a;
  });
}

function weakSpots(summary: NonNullable<ResultsPayload["summary"]>, sys: string) {
  const r = summary.systems[sys]!;
  const types = Object.entries(r.by_type)
    .filter(([, v]) => (v?.n ?? 0) >= 20)
    .map(([t, v]) => ({ label: friendlyType(t as EntityType), value: v!.masked_recall, n: v!.n }))
    .sort((a, b) => a.value - b.value)
    .slice(0, 3);
  const langs = Object.entries(r.by_lang)
    .map(([l, v]) => ({ label: LANGS[l] ?? l, value: v!.doc_leak_rate }))
    .sort((a, b) => b.value - a.value)
    .slice(0, 2);
  return { types, langs };
}

export function Results() {
  const [data, setData] = useState<ResultsPayload | null>(null);
  const [failed, setFailed] = useState(false);
  const [view, setView] = useState<"chart" | "table">("chart");
  const [split, setSplit] = useState<Split>("dev");

  useEffect(() => {
    api
      .results()
      .then(setData)
      .catch(() => setFailed(true));
  }, []);

  const deltas = useMemo(() => {
    const rep = data?.report as { deltas?: Delta[] } | undefined;
    return (rep?.deltas ?? []).filter((d) => d.value !== null && d.ci && (d.comparison.startsWith("C") || d.comparison.startsWith("D")));
  }, [data]);

  const summary = split === "test" ? data?.test_provisional : data?.summary;

  if (failed || (data && !data.summary)) {
    return (
      <div className={styles.page}>
        <div className={`${ui.banner} ${ui.bannerInfo}`}>
          <Icon name="info" size={20} />
          <p>
            <strong>No results yet.</strong> Run <code>make eval SPLIT=dev</code> and <code>make report SPLIT=dev</code>, then reload.
          </p>
          <span />
        </div>
      </div>
    );
  }
  if (!summary) return <div className={styles.page}><div className={ui.skeleton}><span style={{ height: 120 }} /><span style={{ height: 320 }} /></div></div>;

  const systems = SYS.filter((s) => summary.systems[s.id]);
  const base = Object.values(summary.systems)[0];
  if (!base) return null;
  const types = Object.keys(base.by_type)
    .filter((t) => (base.by_type[t]?.n ?? 0) > 0)
    .sort((a, b) => {
      const ia = FIRST.indexOf(a), ib = FIRST.indexOf(b);
      if (ia >= 0 || ib >= 0) return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
      return a.localeCompare(b);
    });
  const best = bestSystem(summary);
  const bestName = SYS.find((s) => s.id === best)?.name ?? best;
  const rules = summary.systems.A?.overall;
  const top = summary.systems[best]!.overall;
  const weak = weakSpots(summary, best);
  const colBest = (key: (typeof METRICS)[number]["key"], better: "low" | "high") => {
    const vals = systems.map((s) => summary.systems[s.id]!.overall[key]);
    return better === "low" ? Math.min(...vals) : Math.max(...vals);
  };
  const devC = data?.review_curves?.[best]?.[1] ?? data?.review_curves?.[best]?.[0];
  const priv = data?.privacy?.find((r) => r.system === best);

  return (
    <div className={styles.page}>
      <section className={styles.head}>
        <div>
          <h1 className={styles.h1}>Evaluation</h1>
          <p className={styles.meta}>
            <span>{summary.letters} synthetic letters · 6 languages</span>
            <span>Detector {summary.model.split("/").pop()}</span>
            <span>{summary.hardware.split(",")[0]}</span>
          </p>
        </div>
        <div className={ui.segmented} role="group" aria-label="Which letters">
          <button type="button" className={ui.segment} aria-pressed={split === "dev"} onClick={() => setSplit("dev")}>
            <strong>Familiar wording</strong>
            <span>dev split · {data?.summary?.letters ?? ""} letters</span>
          </button>
          <button
            type="button"
            className={ui.segment}
            aria-pressed={split === "test"}
            disabled={!data?.test_provisional}
            onClick={() => setSplit("test")}
          >
            <strong>Unseen wording</strong>
            <span>test split · provisional</span>
          </button>
        </div>
      </section>

      <section className={`${ui.card} ${styles.verdict}`} aria-label="Verdict">
        <span className={styles.verdictIcon}>
          <Icon name="shieldCheck" size={22} />
        </span>
        <p>
          <strong>
            {best} · {bestName} is the safest:
          </strong>{" "}
          {pct(top.doc_leak_rate)} of letters leak a detail{rules && best !== "A" ? `, against ${pct(rules.doc_leak_rate)} for rules alone` : ""}.{" "}
          It masks {pct(top.must_mask_recall)} of personal details at {pct(top.precision)} precision.
          {split === "dev" ? (
            <span className={styles.verdictNote}> Familiar wording flatters the rules; switch to unseen wording for the fair test.</span>
          ) : (
            <span className={styles.verdictNote}> Run on 26 Nov with earlier code, before the pass marks were frozen: provisional until the leads accept it.</span>
          )}
        </p>
      </section>

      <div className={styles.overview}>
        <section className={`${ui.card} ${styles.board}`} aria-label="Scoreboard">
          <table className={styles.boardTable}>
            <thead>
              <tr>
                <th scope="col">System</th>
                {METRICS.map((m) => (
                  <th key={m.key} scope="col">
                    {m.label}
                    <small>{m.hint}</small>
                  </th>
                ))}
                <th scope="col">
                  Speed<small>per letter, CPU</small>
                </th>
              </tr>
            </thead>
            <tbody>
              {systems.map((s) => {
                const r = summary.systems[s.id]!;
                return (
                  <tr key={s.id} className={s.id === best ? styles.bestRow : undefined}>
                    <th scope="row">
                      <span className={styles.swatch} style={{ background: s.color }} /> {s.id} · {s.name}
                      {s.id === best && <span className={`${ui.pill} ${ui.pillOk} ${styles.bestPill}`}>best</span>}
                    </th>
                    {METRICS.map((m) => {
                      const v = r.overall[m.key];
                      const isBest = v === colBest(m.key, m.better);
                      return (
                        <td key={m.key} className={isBest ? styles.cellBest : undefined}>
                          <div className={styles.meter}>
                            <span
                              className={m.better === "low" ? styles.meterBad : styles.meterGood}
                              style={{ width: `${Math.max(2, Math.min(100, v * 100))}%` }}
                            />
                          </div>
                          <b>{pct(v)}</b>
                        </td>
                      );
                    })}
                    <td className={styles.num}>
                      {r.latency_ms_per_letter < 10 ? `${r.latency_ms_per_letter.toFixed(1)} ms` : r.latency_ms_per_letter < 1000 ? `${Math.round(r.latency_ms_per_letter)} ms` : `${(r.latency_ms_per_letter / 1000).toFixed(1)} s`}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>

        <section className={styles.insights} aria-label="Key findings">
          <article className={`${ui.card} ${styles.insight}`}>
            <h3>Weakest types · {best}</h3>
            <ul>
              {weak.types.map((t) => (
                <li key={t.label}>
                  <span>{t.label}</span>
                  <b className={t.value < 0.95 ? styles.bad : undefined}>{pct(t.value)}</b>
                </li>
              ))}
            </ul>
          </article>
          <article className={`${ui.card} ${styles.insight}`}>
            <h3>Most leaks by language · {best}</h3>
            <ul>
              {weak.langs.map((l) => (
                <li key={l.label}>
                  <span>{l.label}</span>
                  <b className={l.value > 0.1 ? styles.bad : undefined}>{pct(l.value)} of letters</b>
                </li>
              ))}
            </ul>
          </article>
          {split === "dev" && (priv || devC) && (
            <article className={`${ui.card} ${styles.insight}`}>
              <h3>Safety net · {best}</h3>
              <ul>
                {priv && (
                  <li>
                    <span>Values sent out</span>
                    <b className={priv.values_outbound ? styles.bad : styles.good}>{priv.values_outbound}</b>
                  </li>
                )}
                {devC && (
                  <li>
                    <span>Held for a human</span>
                    <b>{pct(devC.held_share, 0)} of letters</b>
                  </li>
                )}
                {devC && (
                  <li>
                    <span>Leaks after review</span>
                    <b>
                      {pct(devC.leak_before)} → {pct(devC.leak_after)}
                    </b>
                  </li>
                )}
              </ul>
            </article>
          )}
        </section>
      </div>

      <h2 className={styles.deeper}>Deeper analysis</h2>

      <details className={`${ui.card} ${styles.fold}`} open={false}>
        <summary>
          <span>Share of details masked, by identifier type</span>
          <small>{types.length} types · 95% intervals</small>
        </summary>
        <div className={styles.foldBody}>
          <div className={styles.foldTools}>
            <div className={styles.legend}>
              {systems.map((s) => (
                <span key={s.id}>
                  <span className={styles.swatch} style={{ background: s.color }} /> {s.id} · {s.name}
                </span>
              ))}
              <span className={styles.legendNote}>† fewer than 50 examples: low confidence</span>
            </div>
            <div className={ui.segmented} role="group" aria-label="View">
              <button type="button" className={ui.segment} aria-pressed={view === "chart"} onClick={() => setView("chart")}>
                <strong>Chart</strong>
              </button>
              <button type="button" className={ui.segment} aria-pressed={view === "table"} onClick={() => setView("table")}>
                <strong>Table</strong>
              </button>
            </div>
          </div>
          {view === "chart" ? <DotPlot summary={summary} types={types} /> : <RecallTable summary={summary} types={types} />}
        </div>
      </details>

      <details className={`${ui.card} ${styles.fold}`}>
        <summary>
          <span>By language</span>
          <small>names masked and letters with a leak</small>
        </summary>
        <div className={styles.foldBody}>
          <LanguageTable summary={summary} />
        </div>
      </details>

      {split === "dev" && deltas.length > 0 && (
        <details className={`${ui.card} ${styles.fold}`}>
          <summary>
            <span>Does the hybrid really beat plain rules?</span>
            <small>
              {deltas.filter((d) => d.ci_excludes_zero).length} of {deltas.length} differences are real · paired bootstrap, 95%
            </small>
          </summary>
          <div className={styles.foldBody}>
            <div className={styles.deltas}>
              {deltas.map((d) => (
                <div key={`${d.comparison}-${d.type}-${d.metric}`} className={styles.delta}>
                  <span className={styles.deltaLabel}>
                    <b>{d.comparison.startsWith("D") ? "Hybrid + LLM" : "Hybrid"}</b> · {friendlyType(d.type as EntityType)} ·{" "}
                    {d.metric === "recall_strict" ? "exact spans" : "characters covered"}
                  </span>
                  <span className={styles.deltaValue}>
                    {d.value >= 0 ? "+" : "−"}
                    {Math.abs(d.value * 100).toFixed(1)} pts
                  </span>
                  <span className={styles.deltaCi}>
                    {(d.ci.lo * 100).toFixed(1)} to {(d.ci.hi * 100).toFixed(1)}
                  </span>
                  <span className={`${ui.pill} ${d.ci_excludes_zero ? ui.pillOk : ui.pillNeutral}`}>
                    {d.ci_excludes_zero ? <Icon name="check" size={12} /> : null}
                    {d.ci_excludes_zero ? "Real gain" : "No clear difference"}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </details>
      )}

      {split === "dev" && data?.privacy && data.privacy.length > 0 && (
        <details className={`${ui.card} ${styles.fold}`}>
          <summary>
            <span>What would have left the network</span>
            <small>privacy run on the real redacted path · held and blocked letters</small>
          </summary>
          <div className={styles.foldBody}>
            <Privacy rows={data.privacy} curves={data.review_curves ?? {}} />
          </div>
        </details>
      )}

      {split === "dev" && data?.robustness && (
        <details className={`${ui.card} ${styles.fold}`}>
          <summary>
            <span>Robustness: IDs written in tricky or hostile ways</span>
            <small>
              {data.robustness.letters} letters · worst case for {best}:{" "}
              {pct(Math.min(...Object.values(data.robustness.masked).map((r) => r[best] ?? 1)))} masked
            </small>
          </summary>
          <div className={styles.foldBody}>
            <RobustnessTable r={data.robustness} />
          </div>
        </details>
      )}

      <details className={`${ui.card} ${styles.fold}`}>
        <summary>
          <span>Security controls and how each is tested</span>
          <small>{CONTROLS.length} controls · each backed by an automated test</small>
        </summary>
        <div className={styles.foldBody}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Control</th>
                <th scope="col">What it stops</th>
                <th scope="col">Proved by</th>
              </tr>
            </thead>
            <tbody>
              {CONTROLS.map((c) => (
                <tr key={c.control}>
                  <th scope="row">{c.control}</th>
                  <td>{c.stops}</td>
                  <td>
                    <code>{c.test}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>

      <details className={`${ui.card} ${styles.fold}`}>
        <summary>
          <span>How to read these numbers</span>
          <small>method and caveats</small>
        </summary>
        <div className={`${styles.foldBody} ${styles.method}`}>
          <p>
            <b>Details masked</b> counts a personal detail as safe only when every character is covered by a placeholder. <b>Letters with a leak</b> is
            the share of letters where at least one detail was not fully masked: one missed Aadhaar number is a leak.
          </p>
          <p>
            <b>Familiar wording</b> (dev) uses the sentence templates the rules were written against, so it is an upper bound. <b>Unseen wording</b>{" "}
            (test) uses sealed templates; the run shown was made on 26 Nov with earlier code and covers systems A to C only.
          </p>
          <p>
            Intervals are 95% bootstrap intervals over letters. Types with fewer than 50 examples are marked †. All letters are synthetic; these
            numbers are not evidence of performance on real traffic. Dataset <code>{summary.dataset_sha256.slice(0, 12)}</code>.
          </p>
        </div>
      </details>
    </div>
  );
}

const CONTROLS = [
  { control: "Outbound check", stops: "Any structured ID still visible in the prompt, even a mistyped one, is blocked before the LLM", test: "tests/security/test_no_egress.py" },
  { control: "No network egress", stops: "Detection, vault and restore never open a connection off the machine; the LLM runs locally", test: "tests/security/test_no_egress.py" },
  { control: "Encrypted vault", stops: "Real values at rest: AES-256-GCM per request, bound to its id, owner-only file, 24 h expiry", test: "tests/security/test_vault_at_rest.py" },
  { control: "Fail closed", stops: "No vault key, no start; a shape-only ID is still masked; an unsure letter is held for a human", test: "tests/security, tests/unit/test_edge_cases.py" },
  { control: "Restore role", stops: "Only the case-officer key gets real values back; every restore is audited", test: "tests/contract/test_gateway.py" },
  { control: "Placeholder injection", stops: "A letter that already contains [NAME_1] can't pull someone else's value into the reply", test: "tests/unit/test_edge_cases.py" },
  { control: "Safe logs", stops: "Logs carry counts, types and ids only: never letter text or values", test: "tests/contract/test_gateway.py" },
  { control: "Synthetic only", stops: "The external Gemini path is refused unless SYNTHETIC_ONLY=true", test: "tests/security/test_no_egress.py" },
];

function RobustnessTable({ r }: { r: Robustness }) {
  const sys = SYS.filter((s) => r.systems.includes(s.id));
  const tone = (v: number | null | undefined) => (v == null ? "" : v >= 0.99 ? styles.good : v < 0.9 ? styles.bad : "");
  return (
    <div className={styles.tableWrap}>
      <p className={styles.sub}>
        Every structured ID in {r.letters} dev letters rewritten one way at a time; names, addresses and dates untouched. Cells show the share still
        fully masked.
      </p>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">How the IDs were written</th>
            {sys.map((s) => (
              <th key={s.id} scope="col">
                <span className={styles.swatch} style={{ background: s.color }} /> {s.id} · {s.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {r.perturbations.map((p) => (
            <tr key={p.id}>
              <th scope="row">{p.label}</th>
              {sys.map((s) => {
                const v = r.masked[p.id]?.[s.id];
                return (
                  <td key={s.id} className={`${styles.num} ${tone(v)}`}>
                    {pct(v)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LanguageTable({ summary }: { summary: NonNullable<ResultsPayload["summary"]> }) {
  const systems = SYS.filter((s) => summary.systems[s.id]);
  const base = Object.values(summary.systems)[0]!;
  return (
    <div className={styles.tableWrap}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">Language</th>
            <th scope="col">Letters</th>
            {systems.map((s) => (
              <th key={s.id} scope="col" colSpan={2}>
                <span className={styles.swatch} style={{ background: s.color }} /> {s.id} · {s.name}
              </th>
            ))}
          </tr>
          <tr className={styles.subhead}>
            <th />
            <th />
            {systems.map((s) => [<th key={`${s.id}n`}>Names masked</th>, <th key={`${s.id}l`}>Letters with a leak</th>])}
          </tr>
        </thead>
        <tbody>
          {Object.keys(base.by_lang).map((lg) => (
            <tr key={lg}>
              <th scope="row">{LANGS[lg] ?? lg}</th>
              <td className={styles.num}>{base.by_lang[lg]?.docs}</td>
              {systems.map((s) => {
                const v = summary.systems[s.id]?.by_lang[lg];
                return [
                  <td key={`${s.id}n`} className={styles.num}>
                    {pct(v?.name_recall)}
                  </td>,
                  <td key={`${s.id}l`} className={`${styles.num} ${v && v.doc_leak_rate > 0.1 ? styles.bad : ""}`}>
                    {pct(v?.doc_leak_rate)}
                  </td>,
                ];
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Privacy({ rows, curves }: { rows: PrivacyRow[]; curves: Record<string, CurveRow[]> }) {
  const sys = (id: string) => SYS.find((s) => s.id === id);
  return (
    <div aria-label="Privacy run">
      <p className={styles.sub}>
        Every dev letter through the real redacted path: held letters and blocked prompts never leave. Every personal value in the letter acts as a
        canary.
      </p>
      <div className={styles.privacyLegend}>
        <span>
          <i className={styles.segClean} /> Sent, nothing personal
        </span>
        <span>
          <i className={styles.segLeak} /> Sent with a personal value
        </span>
        <span>
          <i className={styles.segHeld} /> Held for a human
        </span>
        <span>
          <i className={styles.segBlocked} /> Blocked at the boundary
        </span>
      </div>
      <div className={styles.privacy}>
        {rows.map((r, i) => {
          const clean = r.sent - r.sent_with_leak;
          const w = (n: number) => `${(100 * n) / Math.max(1, r.letters)}%`;
          const curve = curves[r.system]?.[1] ?? curves[r.system]?.[0];
          const s = sys(r.system);
          return (
            <div key={r.system} className={styles.privacyRow} style={{ animationDelay: `${i * 70}ms` }}>
              <div className={styles.privacyName}>
                <span className={styles.swatch} style={{ background: s?.color }} /> {r.system} · {s?.name ?? r.system}
              </div>
              <div className={styles.stack} role="img" aria-label={`${clean} sent clean, ${r.sent_with_leak} sent with a value, ${r.held} held, ${r.blocked} blocked`}>
                <span className={styles.segClean} style={{ width: w(clean) }} title={`${clean} sent, nothing personal`} />
                <span className={styles.segLeak} style={{ width: w(r.sent_with_leak) }} title={`${r.sent_with_leak} sent with a personal value`} />
                <span className={styles.segHeld} style={{ width: w(r.held) }} title={`${r.held} held for a human`} />
                <span className={styles.segBlocked} style={{ width: w(r.blocked) }} title={`${r.blocked} blocked at the boundary`} />
              </div>
              <div className={styles.privacyNum}>
                <strong className={r.values_outbound ? styles.bad : styles.good}>{r.values_outbound}</strong>
                <span>
                  values out{r.values_outbound ? ` · ${Object.keys(r.by_type).map((t) => friendlyType(t as EntityType)).join(", ")}` : ""}
                  {r.partly_visible ? ` · ${r.partly_visible} partly visible` : ""}
                </span>
              </div>
              <div className={styles.privacyMeta}>
                {pct(r.held / Math.max(1, r.letters), 0)} held
                {curve ? ` · leaks ${pct(curve.leak_before)} → ${pct(curve.leak_after)} after review` : ""}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(900);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => e && setW(Math.max(560, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function DotPlot({ summary, types }: { summary: NonNullable<ResultsPayload["summary"]>; types: string[] }) {
  const [hover, setHover] = useState<{ x: number; y: number; html: string[] } | null>(null);
  const [wrapRef, width] = useWidth<HTMLDivElement>();
  const rowH = 32;
  const left = 170;
  const right = 24;
  const top = 26;
  const height = top + types.length * rowH + 8;
  let lo = 1;
  for (const s of SYS) for (const t of types) lo = Math.min(lo, summary.systems[s.id]?.by_type[t]?.masked_ci[0] ?? 1);
  const min = Math.max(0, Math.floor(lo * 10) / 10);
  const x = (v: number) => left + ((v - min) / (1 - min)) * (width - left - right);
  const ticks: number[] = [];
  for (let v = min; v <= 1.0001; v += min < 0.5 ? 0.1 : 0.05) ticks.push(Math.round(v * 100) / 100);

  return (
    <div className={styles.plotWrap} ref={wrapRef} onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} className={styles.plot} role="img" aria-label="Share of details masked by type and system, with 95% intervals">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={top - 6} y2={height - 8} className={styles.grid} />
            <text x={x(t)} y={14} className={styles.tick} textAnchor="middle">
              {Math.round(t * 100)}%
            </text>
          </g>
        ))}
        {types.map((t, i) => {
          const y = top + i * rowH + rowH / 2;
          const n = Object.values(summary.systems)[0]?.by_type[t]?.n ?? 0;
          return (
            <g key={t} className={styles.row} style={{ animationDelay: `${i * 30}ms` }}>
              {i % 2 === 0 && <rect x={0} y={y - rowH / 2} width={width} height={rowH} className={styles.band} />}
              <text x={left - 14} y={y + 4} textAnchor="end" className={styles.rowLabel}>
                {friendlyType(t as EntityType)}
                {n < 50 ? " †" : ""}
              </text>
              {SYS.map((s, k) => {
                const r = summary.systems[s.id]?.by_type[t];
                if (!r) return null;
                const yy = y + (k - (SYS.length - 1) / 2) * 6.5;
                const tip = [
                  `${s.id} · ${s.name} · ${friendlyType(t as EntityType)}`,
                  `${pct(r.masked_recall)} masked (${pct(r.masked_ci[0], 0)}–${pct(r.masked_ci[1], 0)})`,
                  `exact spans ${pct(r.strict_recall)} · n = ${r.n}`,
                ];
                return (
                  <g
                    key={s.id}
                    onMouseEnter={() => setHover({ x: x(r.masked_recall), y: yy, html: tip })}
                    className={styles.mark}
                  >
                    <line x1={x(r.masked_ci[0])} x2={x(r.masked_ci[1])} y1={yy} y2={yy} stroke={s.color} strokeWidth={2} strokeLinecap="round" opacity={0.45} />
                    <circle cx={x(r.masked_recall)} cy={yy} r={4.5} fill={s.color} stroke="var(--card)" strokeWidth={2} />
                    <rect x={x(r.masked_ci[0]) - 6} y={yy - 5} width={Math.max(14, x(r.masked_ci[1]) - x(r.masked_ci[0]) + 12)} height={10} fill="transparent" />
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
      {hover && (
        <div className={styles.tooltip} style={{ left: `${(hover.x / width) * 100}%`, top: `${(hover.y / height) * 100}%` }}>
          <strong>{hover.html[0]}</strong>
          <span>{hover.html[1]}</span>
          <span>{hover.html[2]}</span>
        </div>
      )}
    </div>
  );
}

function RecallTable({ summary, types }: { summary: NonNullable<ResultsPayload["summary"]>; types: string[] }) {
  return (
    <div className={styles.tableWrap}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">Type</th>
            <th scope="col">n</th>
            {SYS.filter((s) => summary.systems[s.id]).map((s) => (
              <th key={s.id} scope="col">
                {s.id} · {s.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {types.map((t) => (
            <tr key={t}>
              <th scope="row">
                {friendlyType(t as EntityType)}
                {(Object.values(summary.systems)[0]?.by_type[t]?.n ?? 0) < 50 ? " †" : ""}
              </th>
              <td className={styles.num}>{Object.values(summary.systems)[0]?.by_type[t]?.n}</td>
              {SYS.filter((s) => summary.systems[s.id]).map((s) => {
                const r = summary.systems[s.id]?.by_type[t];
                return (
                  <td key={s.id} className={styles.num}>
                    {r ? (
                      <>
                        {pct(r.masked_recall)} <span className={styles.ci}>({pct(r.masked_ci[0], 0)}–{pct(r.masked_ci[1], 0)})</span>
                      </>
                    ) : (
                      "–"
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
