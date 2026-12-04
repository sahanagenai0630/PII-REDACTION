import { useEffect, useState } from "react";
import { v2 } from "../api";
import { Icon } from "../components/Icon";
import ui from "../ui.module.css";
import live from "./Live.module.css";
import styles from "./Evals.module.css";

/* Shapes written by eval/mvp_eval.py (docs/results/mvp/*.json). Everything is optional: a missing file
   simply hides its section. */
interface Metric {
  recall?: number | null;
  value?: number | null;
  accuracy?: number | null;
  ci95?: [number | null, number | null];
  n?: number;
}
interface DetSystem {
  all_types: Metric;
  document_leak_rate: Metric & { n_texts?: number };
  over_masking: Metric;
  per_type: Record<string, Metric & { low_n?: boolean }>;
  ms_per_text: number;
}
interface Evals {
  detection?: { texts: number; templates: number; systems: Record<string, DetSystem> };
  sentiment?: {
    model: string;
    texts: number;
    overall_mood: Record<string, Metric>;
    negative_caught: Record<string, number | null>;
    signals_caught: Record<string, number | null>;
    masking_changes_the_answer: { same_mood_masked_vs_original: number | null; ci95: [number, number]; n: number };
    answer_checks: Record<string, number>;
    median_seconds_per_text_both_calls: number | null;
  };
  guardrails?: Record<string, Record<string, unknown>>;
  longdocs?: { rows: { pages: number; values_planted: number; values_hidden: number; recall: number; seconds: number; seconds_per_page: number }[] };
}

const pct = (x?: number | null) => (x === null || x === undefined ? "–" : `${(Math.round(x * 1000 + 1e-9) / 10).toFixed(1)}%`);
const ci = (m?: Metric) => (m?.ci95 && m.ci95[0] !== null ? `${pct(m.ci95[0])} to ${pct(m.ci95[1])}` : "");
const TYPE_NAME: Record<string, string> = {
  NAME: "Names", EMAIL: "Emails", PHONE_INTL: "Phones (US, UK)", ACCOUNT_NO: "Account numbers (partial)",
  ADDRESS: "Addresses", SSN: "US Social Security", CUSTOM: "Private terms", CARD: "Card numbers (partial)",
  UK_NINO: "UK National Insurance", ROUTING_NO: "US routing numbers", SORT_CODE: "UK sort codes",
};
const SHORT: Record<string, string> = {
  "POC A (rules only)": "Rules only",
  "POC C (rules + NER model)": "First demo",
  "MVP (rules + global formats + private terms, no model)": "Now, without name finder",
  "MVP (full: + NER model)": "Now",
};

export function Evals() {
  const [e, setE] = useState<Evals | null>(null);
  useEffect(() => {
    v2.evals()
      .then((x) => setE(x as Evals))
      .catch(() => setE({}));
  }, []);

  const det = e?.detection;
  const names = det ? Object.keys(det.systems) : [];
  const mvp = det?.systems["MVP (full: + NER model)"];
  const rules = det?.systems["POC A (rules only)"];
  const s = e?.sentiment;
  const g = e?.guardrails;
  const blocked = (g?.final_check_when_detection_misses?.blocked as string) ?? "";
  const flagged = (g?.instruction_like_input?.attacks_flagged as string) ?? "";

  return (
    <div className={live.page}>
      <header className={live.head}>
        <div>
          <h1 className={live.title}>How well it works</h1>
          <p className={live.sub}>Measured on synthetic texts, repeatable with one command. Compared against the simpler method each time.</p>
        </div>
      </header>

      {e && !det && !s && !g && (
        <div className={`${ui.banner} ${ui.bannerInfo}`}>
          <Icon name="info" size={18} />
          <p>No results yet. Run <code>python -m eval.mvp_eval fast</code>.</p>
          <span />
        </div>
      )}

      {(mvp || s || blocked) && (
        <div className={styles.tiles}>
          {mvp && rules && (
            <div className={`${ui.card} ${styles.tile}`}>
              <b>{pct(mvp.all_types.recall)}</b>
              <span>personal details hidden</span>
              <small>rules only: {pct(rules.all_types.recall)}</small>
            </div>
          )}
          {mvp && rules && (
            <div className={`${ui.card} ${styles.tile}`}>
              <b>{pct(mvp.document_leak_rate.value)}</b>
              <span>texts with something left visible</span>
              <small>rules only: {pct(rules.document_leak_rate.value)}</small>
            </div>
          )}
          {s && (
            <div className={`${ui.card} ${styles.tile}`}>
              <b>{pct(s.overall_mood.ai_on_masked_text?.accuracy)}</b>
              <span>mood right (AI)</span>
              <small>keyword method: {pct(s.overall_mood.keyword_method?.accuracy)}</small>
            </div>
          )}
          {blocked && (
            <div className={`${ui.card} ${styles.tile}`}>
              <b>{blocked}</b>
              <span>planted values stopped</span>
              <small>attack wording flagged: {flagged}</small>
            </div>
          )}
        </div>
      )}

      {det && (
        <section className={`${ui.card} ${ui.cardPad}`}>
          <h2 className={styles.h2}>Hiding personal details</h2>
          <p className={styles.note}>
            {det.texts} texts from {det.templates} templates. A detail counts as hidden only when every character is covered.
          </p>
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead>
                <tr>
                  <th>Kind of detail</th>
                  {names.map((n) => (
                    <th key={n}>{SHORT[n] ?? n}</th>
                  ))}
                  <th>Count</th>
                </tr>
              </thead>
              <tbody>
                {Object.keys(mvp?.per_type ?? {})
                  .sort((a, b) => (mvp!.per_type[b]!.n ?? 0) - (mvp!.per_type[a]!.n ?? 0))
                  .map((t) => (
                    <tr key={t}>
                      <td>{TYPE_NAME[t] ?? t}</td>
                      {names.map((n) => {
                        const v = det.systems[n]!.per_type[t]?.recall;
                        return (
                          <td key={n} className={v !== undefined && v !== null && v >= 0.97 ? styles.good : v !== undefined && v !== null && v < 0.8 ? styles.bad : ""}>
                            {pct(v)}
                          </td>
                        );
                      })}
                      <td className={styles.n}>
                        {mvp!.per_type[t]!.n}
                        {mvp!.per_type[t]!.low_n ? " *" : ""}
                      </td>
                    </tr>
                  ))}
                <tr className={styles.total}>
                  <td>All kinds</td>
                  {names.map((n) => (
                    <td key={n} title={ci(det.systems[n]!.all_types)}>
                      {pct(det.systems[n]!.all_types.recall)}
                    </td>
                  ))}
                  <td className={styles.n}>{mvp?.all_types.n}</td>
                </tr>
                <tr>
                  <td>Extra text hidden (not personal)</td>
                  {names.map((n) => (
                    <td key={n}>{pct(det.systems[n]!.over_masking.value)}</td>
                  ))}
                  <td />
                </tr>
              </tbody>
            </table>
          </div>
          <p className={styles.note}>* fewer than 50 examples: treat as indicative. Hover a total to see its 95% range.</p>
        </section>
      )}

      {s && (
        <section className={`${ui.card} ${ui.cardPad}`}>
          <h2 className={styles.h2}>Sentiment</h2>
          <p className={styles.note}>
            {s.texts} texts with a known mood. The AI runs on this machine and sees only the masked text.
          </p>
          <table className={styles.table}>
            <thead>
              <tr>
                <th />
                <th>Keyword method</th>
                <th>AI</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Mood right</td>
                <td>{pct(s.overall_mood.keyword_method?.accuracy)}</td>
                <td title={ci(s.overall_mood.ai_on_masked_text)}>{pct(s.overall_mood.ai_on_masked_text?.accuracy)}</td>
              </tr>
              <tr>
                <td>Unhappy customers caught</td>
                <td>{pct(s.negative_caught.keyword_method)}</td>
                <td>{pct(s.negative_caught.ai_on_masked_text)}</td>
              </tr>
              <tr>
                <td>Signals caught (refund, may leave…)</td>
                <td>{pct(s.signals_caught.keyword_method)}</td>
                <td>{pct(s.signals_caught.ai_on_masked_text)}</td>
              </tr>
            </tbody>
          </table>
          <ul className={styles.facts}>
            <li>
              Same mood with and without masking: <b>{pct(s.masking_changes_the_answer.same_mood_masked_vs_original)}</b> ({s.masking_changes_the_answer.n} texts)
            </li>
            <li>
              Answers in the right format first time: <b>{pct(s.answer_checks.valid_format_first_try)}</b>
            </li>
            <li>
              Judgements removed for quoting words not in the text: <b>{s.answer_checks.judgements_without_a_real_quote_dropped}</b> of {s.answer_checks.judgements}
            </li>
            <li>
              Placeholders the AI made up: <b>{s.answer_checks.invented_placeholders}</b>
            </li>
          </ul>
        </section>
      )}

      {e?.longdocs && (
        <section className={`${ui.card} ${ui.cardPad}`}>
          <h2 className={styles.h2}>Long documents</h2>
          <table className={styles.table}>
            <thead>
              <tr>
                <th>Pages</th>
                <th>Details hidden</th>
                <th>Time</th>
                <th>Per page</th>
              </tr>
            </thead>
            <tbody>
              {e.longdocs.rows.map((r) => (
                <tr key={r.pages}>
                  <td>{r.pages}</td>
                  <td>
                    {r.values_hidden} of {r.values_planted}
                  </td>
                  <td>{r.seconds} s</td>
                  <td>{r.seconds_per_page} s</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <div className={`${ui.banner} ${ui.bannerInfo}`}>
        <Icon name="info" size={18} />
        <p>
          <strong>Read these as an upper bound.</strong>
          All texts are synthetic and the same team wrote them and the rules. Real customer text will contain formats we did not think of.
        </p>
        <span />
      </div>
    </div>
  );
}
