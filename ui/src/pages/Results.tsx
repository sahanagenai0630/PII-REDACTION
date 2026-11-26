import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { Icon } from "../components/Icon";
import { friendlyType } from "../entities";
import type { CurveRow, EntityType, PrivacyRow, ResultsPayload, SystemResult } from "../types";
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

function Kpi({ label, value, format, note }: { label: string; value: number; format: (x: number) => string; note?: string }) {
  const v = useCountUp(value);
  return (
    <div className={styles.kpi}>
      <span className={styles.kpiLabel}>{label}</span>
      <span className={styles.kpiValue}>{format(v)}</span>
      {note && <span className={styles.kpiNote}>{note}</span>}
    </div>
  );
}

export function Results() {
  const [data, setData] = useState<ResultsPayload | null>(null);
  const [failed, setFailed] = useState(false);
  const [view, setView] = useState<"chart" | "table">("chart");

  useEffect(() => {
    api
      .results()
      .then(setData)
      .catch(() => setFailed(true));
  }, []);

  const summary = data?.summary;
  const deltas = useMemo(() => {
    const rep = data?.report as { deltas?: Delta[] } | undefined;
    return (rep?.deltas ?? []).filter((d) => d.value !== null && d.ci && (d.comparison.startsWith("C") || d.comparison.startsWith("D")));
  }, [data]);

  if (failed || (data && !summary)) {
    return (
      <div className={styles.page}>
        <Hero />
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
  if (!summary) return <div className={styles.page}><Hero /><div className={ui.skeleton}><span style={{ height: 120 }} /><span style={{ height: 320 }} /></div></div>;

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

  return (
    <div className={styles.page}>
      <Hero summary={summary} />

      <div className={`${ui.banner} ${ui.bannerInfo}`}>
        <Icon name="info" size={20} />
        <p>
          <strong>Read these as an upper bound.</strong> Dev letters share sentence templates with the letters the rules were written against. Letters in
          new wording are in the sealed test split, which is reported only after the leads accept the single final run. All letters are synthetic.
        </p>
        <span />
      </div>

      <section className={styles.kpis} aria-label="Headline numbers">
        {systems.map((s, i) => {
          const r: SystemResult | undefined = summary.systems[s.id];
          if (!r) return null;
          return (
            <article key={s.id} className={`${ui.card} ${styles.sysCard}`} style={{ animationDelay: `${i * 70}ms` }}>
              <header className={styles.sysHead}>
                <span className={styles.swatch} style={{ background: s.color }} />
                <span className={styles.sysName}>
                  {s.id} · {s.name}
                </span>
                <span className={styles.sysLatency}>{r.latency_ms_per_letter < 10 ? `${r.latency_ms_per_letter.toFixed(1)}` : Math.round(r.latency_ms_per_letter)} ms / letter</span>
              </header>
              <div className={styles.kpiRow}>
                <Kpi label="Letters with a leak" value={r.overall.doc_leak_rate} format={(x) => pct(x)} note="lower is better" />
                <Kpi label="Details masked" value={r.overall.must_mask_recall} format={(x) => pct(x)} note={`of ${r.overall.entities.toLocaleString()}`} />
                <Kpi label="Precision" value={r.overall.precision} format={(x) => pct(x)} note="masks on real details" />
              </div>
            </article>
          );
        })}
      </section>

      {deltas.length > 0 && (
        <section className={`${ui.card} ${ui.cardPad}`} aria-label="Hybrid versus rules">
          <div className={ui.cardHead}>
            <h2 className={ui.cardTitle}>
              <Icon name="sparkle" size={16} /> Does the hybrid beat plain rules?
            </h2>
            <span className={`${ui.pill} ${ui.pillNeutral}`}>Paired bootstrap · 1,000 resamples of letters · 95% interval</span>
          </div>
          <div className={styles.deltas}>
            {deltas.map((d) => (
              <div key={`${d.type}-${d.metric}`} className={styles.delta}>
                <span className={styles.deltaLabel}>
                  <b>{d.comparison.startsWith("D") ? "Hybrid + LLM" : "Hybrid"}</b> · {friendlyType(d.type as EntityType)} · {d.metric === "recall_strict" ? "exact spans" : "characters covered"}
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
        </section>
      )}

      {data?.privacy && data.privacy.length > 0 && <Privacy rows={data.privacy} curves={data.review_curves ?? {}} />}

      <section className={`${ui.card} ${ui.cardPad}`} aria-label="Recall by identifier type">
        <div className={ui.cardHead}>
          <div>
            <h2 className={ui.cardTitle}>Share of details masked, by type</h2>
            <p className={styles.sub}>A detail counts as masked when every character is covered. Bars show the 95% interval over letters.</p>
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
        <div className={styles.legend}>
          {systems.map((s) => (
            <span key={s.id}>
              <span className={styles.swatch} style={{ background: s.color }} /> {s.id} · {s.name}
            </span>
          ))}
          <span className={styles.legendNote}>† fewer than 50 examples: low confidence</span>
        </div>
        {view === "chart" ? <DotPlot summary={summary} types={types} /> : <RecallTable summary={summary} types={types} />}
      </section>

      <section className={`${ui.card} ${ui.cardPad}`} aria-label="By language">
        <div className={ui.cardHead}>
          <h2 className={ui.cardTitle}>By language</h2>
          <span className={`${ui.pill} ${ui.pillNeutral}`}>Hindi and Hinglish always reported separately</span>
        </div>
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
      </section>
    </div>
  );
}

function Privacy({ rows, curves }: { rows: PrivacyRow[]; curves: Record<string, CurveRow[]> }) {
  const sys = (id: string) => SYS.find((s) => s.id === id);
  return (
    <section className={`${ui.card} ${ui.cardPad}`} aria-label="Privacy run">
      <div className={ui.cardHead}>
        <div>
          <h2 className={ui.cardTitle}>
            <Icon name="shieldCheck" size={16} /> What would have left the network
          </h2>
          <p className={styles.sub}>
            Every dev letter through the real redacted path: held letters and blocked prompts never leave. Every personal value in the letter acts as a
            canary.
          </p>
        </div>
      </div>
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
    </section>
  );
}

function Hero({ summary }: { summary?: ResultsPayload["summary"] }) {
  return (
    <section className={styles.hero}>
      <div className={ui.eyebrow}>Evaluation · dev split</div>
      <h1 className={styles.h1}>Does a small local detector beat plain rules?</h1>
      {summary && (
        <p className={styles.meta}>
          <span>{summary.letters} synthetic letters in 6 languages</span>
          <span>Model {summary.model.split("/").pop()} (threshold {summary.model_threshold})</span>
          <span>{summary.hardware}</span>
          <span>
            Dataset <code>{summary.dataset_sha256.slice(0, 12)}</code>
          </span>
        </p>
      )}
    </section>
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
