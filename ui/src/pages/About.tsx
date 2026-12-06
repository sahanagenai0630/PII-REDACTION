import { useCallback, useEffect, useState, type KeyboardEvent } from "react";
import { Icon } from "../components/Icon";
import ui from "../ui.module.css";
import styles from "./About.module.css";

/* One synthetic letter, followed through every step. Values are invented for the demo. */
type Kind = "person" | "govid" | "contact";
type Detail = { v: string; tok: string; kind: Kind; label: string; how: string };
type Seg = string | Detail;

const NAME: Detail = { v: "Rajesh Kumar", tok: "NAME_1", kind: "person", label: "Name", how: "Found by the model · 96% sure" };
const PAN: Detail = { v: "AKRPK4821M", tok: "PAN_1", kind: "govid", label: "PAN", how: "Found by a rule · valid PAN format" };
const PHONE: Detail = { v: "+91 98450 12763", tok: "PHONE_1", kind: "contact", label: "Phone", how: "Found by a rule · Indian mobile" };

const LETTER: Seg[] = ["Dear Sir, I am ", NAME, ", PAN ", PAN, ". Please call me on ", PHONE, " about the charge on my card."];
const REPLY: Seg[] = ["Dear ", NAME, ", thank you for writing. We will call you on ", PHONE, " today about the charge."];

type Place = "in" | "out";
const STAGES: { short: string; title: string; text: string; place: Place }[] = [
  {
    short: "Arrives",
    title: "A letter arrives",
    text: "A customer writes in. Their letter holds a name, a tax ID and a phone number. Nothing has left the bank.",
    place: "in",
  },
  {
    short: "Find",
    title: "Find the personal details",
    text: "Rules with check digits catch ID numbers and phones. A small model running on the bank's own machine finds names and addresses.",
    place: "in",
  },
  {
    short: "Replace",
    title: "Swap them for placeholders",
    text: "Each value becomes a placeholder. The real values are encrypted and stay inside the bank for 24 hours.",
    place: "in",
  },
  {
    short: "Check",
    title: "Check before anything leaves",
    text: "A last scan looks for anything still shaped like an ID. If it finds one, nothing is sent. Unsure letters wait for a person.",
    place: "in",
  },
  {
    short: "AI answers",
    title: "The outside AI answers",
    text: "The AI drafts a reply working only with placeholders. It never sees a real value.",
    place: "out",
  },
  {
    short: "Restore",
    title: "Put the real values back",
    text: "Back inside, placeholders in the reply are swapped for the real values. Only authorised staff can do this, and each time is logged.",
    place: "in",
  },
];

const STEP_MS = 4800;

/** If this happens · what the gateway does · action. Every row is covered by automated tests (make test). */
const GUARDS: [string, string, string][] = [
  ["A detail slips past the finders", "The outgoing text is scanned once more. Anything shaped like an ID number stops the send.", "Blocks"],
  ["The gateway is unsure, slow or fails", "The detail stays hidden, or the text waits for a person. An error never reveals anything.", "Holds"],
  ["The text tries to give the AI orders", "It is treated as plain text, never followed, and the answer is checked.", "Flags"],
  ["The AI claims something the text does not say", "Every judgement must quote the text. Anything without a real quote is removed.", "Removes"],
  ["The AI writes a placeholder it was never sent", "It is flagged as made up and left alone. The gateway never guesses a value.", "Flags"],
  ["Someone asks for the real details", "Only staff with permission get them back, and every restore is logged.", "Restricts"],
  ["Someone reads the logs later", "Logs hold ids, counts and timings only. Never the text, never a value.", "Keeps clean"],
];

const PLACES: { icon: "shieldCheck" | "globe" | "cpu"; title: string; text: string }[] = [
  { icon: "shieldCheck", title: "Web app", text: "Protect letters, emails, reviews and files, look at anything unclear, and add your company's own words." },
  { icon: "globe", title: "Browser extension", text: "Details are hidden the moment you press Send in ChatGPT, Gemini, Copilot or Claude, and put back in the answer." },
  { icon: "cpu", title: "Your own systems", text: "The same gateway as a service inside your network, for any tool that calls an AI." },
];

const PARTS = ["Exact number checks", "Name and address finder", "Second look by a local AI"];
const APPROACHES: { id: string; name: string; uses: boolean[]; note?: string }[] = [
  { id: "A", name: "Rules only", uses: [true, false, false] },
  { id: "B", name: "Model only", uses: [false, true, false] },
  { id: "C", name: "Privacy Gateway", uses: [true, true, false], note: "Recommended" },
  { id: "D", name: "+ second look", uses: [true, true, true] },
];

function reducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
}

function Render({ segs, mode }: { segs: Seg[]; mode: "plain" | "found" | "token" | "restored" }) {
  let n = 0;
  return (
    <>
      {segs.map((s, i) => {
        if (typeof s === "string") return <span key={i}>{s}</span>;
        const delay = { animationDelay: `${n++ * 220}ms` };
        if (mode === "plain") return <span key={i}>{s.v}</span>;
        if (mode === "found")
          return (
            <mark key={i} className={`${styles.hl} ${styles[s.kind]}`} data-label={s.label} style={delay}>
              {s.v}
            </mark>
          );
        if (mode === "token")
          return (
            <span key={i} className={`${styles.tok} ${styles[s.kind]}`} style={delay}>
              [{s.tok}]
            </span>
          );
        return (
          <span key={i} className={styles.back} style={delay}>
            {s.v}
          </span>
        );
      })}
    </>
  );
}

function Evidence({ step }: { step: number }) {
  const details = [NAME, PAN, PHONE];
  if (step === 0)
    return (
      <p className={styles.evNote}>
        <Icon name="lock" size={14} /> The letter is still inside the bank. Nothing has been sent anywhere.
      </p>
    );
  if (step === 1)
    return (
      <ul className={styles.evList}>
        {details.map((d, i) => (
          <li key={d.tok} style={{ animationDelay: `${i * 180}ms` }}>
            <span className={`${styles.dot} ${styles[d.kind]}`} />
            <b>{d.label}</b>
            <span>{d.how}</span>
          </li>
        ))}
      </ul>
    );
  if (step === 2)
    return (
      <div className={styles.vault}>
        <div className={styles.vaultHead}>
          <Icon name="lock" size={13} /> Encrypted store · inside the bank · deleted after 24 h
        </div>
        {details.map((d, i) => (
          <div key={d.tok} className={styles.vaultRow} style={{ animationDelay: `${i * 180}ms` }}>
            <code>[{d.tok}]</code>
            <Icon name="arrowRight" size={13} />
            <span className={styles.cipher}>{"•".repeat(Math.min(12, d.v.length))}</span>
            <span className={styles.vaultTag}>encrypted</span>
          </div>
        ))}
      </div>
    );
  if (step === 3)
    return (
      <ul className={styles.checks}>
        {["Nothing shaped like an ID is left", "No detail the detectors were unsure about", "Language and names read with confidence"].map((c, i) => (
          <li key={c} style={{ animationDelay: `${500 + i * 380}ms` }}>
            <Icon name="check" size={13} /> {c}
          </li>
        ))}
        <li className={styles.cleared} style={{ animationDelay: "1700ms" }}>
          <Icon name="send" size={13} /> Cleared to send
        </li>
      </ul>
    );
  if (step === 4)
    return (
      <div className={styles.zero}>
        <strong>0</strong>
        <span>real values seen by the outside AI. It received three placeholders and the plain words around them.</span>
      </div>
    );
  return (
    <div className={styles.audit}>
      <Icon name="shieldCheck" size={14} />
      <span>
        <b>Audit log</b> · who and when · 2 restored · 0 made up · 0 unclear
      </span>
    </div>
  );
}

export function About({ onTry }: { onTry: () => void }) {
  const [step, setStep] = useState(0);
  const [more, setMore] = useState(false);
  const [playing, setPlaying] = useState(() => !reducedMotion());

  useEffect(() => {
    if (!playing) return;
    const t = window.setTimeout(() => setStep((s) => (s + 1) % STAGES.length), step === STAGES.length - 1 ? STEP_MS + 1600 : STEP_MS);
    return () => window.clearTimeout(t);
  }, [playing, step]);

  const go = useCallback((i: number) => {
    setPlaying(false);
    setStep(Math.max(0, Math.min(STAGES.length - 1, i)));
  }, []);

  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowRight") go(step + 1);
    if (e.key === "ArrowLeft") go(step - 1);
  };

  const st = STAGES[step] ?? STAGES[0]!;
  const outside = st.place === "out";

  return (
    <div className={styles.page}>
      <header className={styles.top}>
        <div>
          <h1 className={styles.title}>How it works</h1>
          <p className={styles.sub}>A privacy filter inside your network, between your staff and an outside AI. Follow one made-up letter through it.</p>
        </div>
        <button type="button" className={`${ui.btn} ${ui.secondary}`} onClick={onTry}>
          Try it yourself <Icon name="arrowRight" size={15} />
        </button>
      </header>

      <section className={`${ui.card} ${styles.journey}`} aria-label="Follow one letter" onKeyDown={onKey}>
        {/* Where the letter is: inside the bank, across the boundary, and back */}
        <div className={styles.rail}>
          <div className={styles.zones} aria-hidden="true">
            <span className={styles.zIn}>
              <Icon name="lock" size={11} /> Inside the bank
            </span>
            <span className={styles.zOut}>
              <Icon name="globe" size={11} /> Outside
            </span>
            <span className={styles.zIn}>
              <Icon name="lock" size={11} /> Inside
            </span>
          </div>
          <div className={styles.track}>
            <span className={styles.fill} style={{ width: `calc(${step / (STAGES.length - 1)} * (100% - 100% / 6))` }} aria-hidden="true" />
            <span className={`${styles.wall} ${styles.wallOut}`} aria-hidden="true" />
            <span className={`${styles.wall} ${styles.wallBack}`} aria-hidden="true" />
            <ol className={styles.stops}>
              {STAGES.map((s, i) => (
                <li key={s.short}>
                  <button
                    type="button"
                    className={`${styles.stop} ${i < step ? styles.past : ""} ${i === step ? styles.now : ""} ${s.place === "out" ? styles.stopOut : ""}`}
                    aria-current={i === step ? "step" : undefined}
                    aria-label={`Step ${i + 1}: ${s.title}`}
                    onClick={() => go(i)}
                  >
                    <span className={styles.num}>{i < step ? <Icon name="check" size={12} /> : i + 1}</span>
                    <span className={styles.stopLabel}>{s.short}</span>
                    {i === step && playing && <span key={step} className={styles.timer} style={{ animationDuration: `${STEP_MS}ms` }} />}
                  </button>
                </li>
              ))}
            </ol>
          </div>
        </div>

        <div className={styles.stage}>
          <div className={styles.story} key={`s${step}`}>
            <span className={`${styles.where} ${outside ? styles.whereOut : ""}`}>
              <Icon name={outside ? "globe" : "lock"} size={12} />
              {outside ? "Outside the bank" : "Inside the bank"}
            </span>
            <h2>{st.title}</h2>
            <p>{st.text}</p>
            <div className={styles.controls}>
              <button type="button" className={`${ui.btn} ${ui.secondary} ${ui.small}`} onClick={() => go(step - 1)} disabled={step === 0}>
                Back
              </button>
              <button type="button" className={`${ui.btn} ${ui.primary} ${ui.small}`} onClick={() => go(step === STAGES.length - 1 ? 0 : step + 1)}>
                {step === STAGES.length - 1 ? "Start again" : "Next step"}
              </button>
              <button
                type="button"
                className={`${ui.btn} ${ui.ghost} ${ui.small}`}
                onClick={() => setPlaying((p) => !p)}
                aria-pressed={playing}
                aria-label={playing ? "Pause the walkthrough" : "Play the walkthrough"}
              >
                <Icon name={playing ? "pause" : "play"} size={14} /> {playing ? "Pause" : "Play"}
              </button>
            </div>
          </div>

          <div className={`${styles.doc} ${outside ? styles.docOut : ""}`}>
            <div className={styles.docBar}>
              <span>{step < 4 ? "Customer letter" : step === 4 ? "At the outside AI" : "Reply for the customer"}</span>
              <span className={styles.docState}>
                {["Original", "Details found", "Placeholders in", "Scanned", "Placeholders only", "Real values back"][step]}
              </span>
            </div>
            <div className={styles.docBody} key={`d${step}`}>
              {step === 3 && <span className={styles.beam} aria-hidden="true" />}
              {step === 4 ? (
                <>
                  <p className={styles.sent}>
                    <span className={styles.docLabel}>Received</span>
                    <Render segs={LETTER} mode="token" />
                  </p>
                  <p className={styles.reply}>
                    <span className={styles.docLabel}>Its reply</span>
                    <Render segs={REPLY} mode="token" />
                  </p>
                </>
              ) : step === 5 ? (
                <p className={styles.reply}>
                  <Render segs={REPLY} mode="restored" />
                </p>
              ) : (
                <p>
                  <Render segs={LETTER} mode={step === 0 ? "plain" : step === 1 ? "found" : "token"} />
                </p>
              )}
            </div>
            <div className={styles.evidence} key={`e${step}`}>
              <Evidence step={step} />
            </div>
          </div>
        </div>
      </section>


      <section aria-label="Where it can run">
        <h2 className={`${styles.h2} ${styles.placesHead}`}>Where it can run</h2>
        <div className={styles.places}>
          {PLACES.map((pl) => (
            <article key={pl.title} className={`${ui.card} ${styles.place}`}>
              <span className={styles.placeIcon}>
                <Icon name={pl.icon} size={18} />
              </span>
              <h3>{pl.title}</h3>
              <p>{pl.text}</p>
            </article>
          ))}
        </div>
      </section>

      <div>

        <section className={`${ui.card} ${ui.cardPad} ${styles.limits}`} aria-label="Limits">
          <h2 className={styles.h2}>Good to know</h2>
          <ul>
            <li>
              <b>All data is synthetic.</b> Results are not evidence of performance on real customer traffic.
            </li>
            <li>
              <b>Placeholders are still personal data</b> under GDPR, because they can be reversed. The encrypted store is a design choice, not a
              compliance claim.
            </li>
            <li>
              <b>Indirect clues are out of scope,</b> such as a rare job title plus a small town.
            </li>
            <li>
              <b>New ID formats or letter types</b> need re-testing before anyone relies on these results.
            </li>
          </ul>
        </section>
      </div>
      <button type="button" className={styles.moreBtn} onClick={() => setMore((v) => !v)} aria-expanded={more}>
        <Icon name="arrowRight" size={13} className={more ? styles.rot : ""} /> {more ? "Less detail" : "More detail: the safety checks, and four ways of finding details compared"}
      </button>
      {more && (
        <>
      <section className={`${ui.card} ${styles.guards}`} aria-label="Safeguards">
        <div className={styles.guardHead}>
          <h2 className={styles.h2}>Safety checks on every request</h2>
          <p>What happens when something goes wrong. In every case the gateway plays safe: it hides more, never less. Each check is covered by automated tests.</p>
        </div>
        <div className={styles.ledger} role="table" aria-label="Safeguards">
          <div className={styles.ledgerHead} role="row">
            <span role="columnheader">If this happens</span>
            <span role="columnheader">The gateway</span>
            <span role="columnheader" className={styles.sr}>
              Action
            </span>
          </div>
          {GUARDS.map(([risk, fix, verb], i) => (
            <div key={risk} className={styles.ledgerRow} role="row" style={{ animationDelay: `${i * 60}ms` }}>
              <span role="cell" className={styles.risk}>
                {risk}
              </span>
              <span role="cell">{fix}</span>
              <span role="cell">
                <span className={styles.verb}>{verb}</span>
              </span>
            </div>
          ))}
        </div>
      </section>
        <section className={`${ui.card} ${ui.cardPad} ${styles.fourCard}`} aria-label="The four approaches">
          <h2 className={styles.h2}>Four ways to find details, compared</h2>
          <p className={styles.note}>Only the finding step changes. Placeholders, the encrypted store and putting details back are the same for all four.</p>
          <table className={styles.matrix}>
            <thead>
              <tr>
                <th scope="col">
                  <span className={styles.sr}>Approach</span>
                </th>
                {PARTS.map((p) => (
                  <th key={p} scope="col">
                    {p}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {APPROACHES.map((a) => (
                <tr key={a.id} className={a.note ? styles.rec : ""}>
                  <th scope="row">
                    <span className={styles.sysId}>{a.id}</span>
                    <span>
                      {a.name}
                      {a.note && <em>{a.note}</em>}
                    </span>
                  </th>
                  {a.uses.map((u, j) => (
                    <td key={PARTS[j]}>
                      {u ? (
                        <span className={styles.on} aria-label="used">
                          <Icon name="check" size={12} />
                        </span>
                      ) : (
                        <span className={styles.off} aria-label="not used" />
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        </>
      )}
    </div>
  );
}
