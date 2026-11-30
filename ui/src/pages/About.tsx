import { Icon, type IconName } from "../components/Icon";
import type { DemoInfo } from "../types";
import ui from "../ui.module.css";
import styles from "./About.module.css";

const FLOW: { icon: IconName; title: string; text: string; outside?: boolean }[] = [
  { icon: "scan", title: "Normalise", text: "Unicode clean-up, digits from any script to 0–9, an exact offset map back to the original." },
  { icon: "shield", title: "Detect", text: "Rules with checksums for IDs, a local NER model for names and addresses, merged." },
  { icon: "tag", title: "Redact", text: "Each value becomes a placeholder like [NAME_1]; the real value goes to an encrypted vault for 24 h." },
  { icon: "pause", title: "Hold or pass", text: "Anything uncertain or still visible waits for a human instead of leaving." },
  { icon: "shieldCheck", title: "Outbound check", text: "The outgoing text is scanned again; any ID still visible blocks the call." },
  { icon: "sparkle", title: "LLM", text: "Sees placeholders only, and is told to keep them exactly as written.", outside: true },
  { icon: "restore", title: "Restore", text: "Placeholders in the reply are swapped back, for the restore role only, with an audit row." },
];

const GUARANTEES: { icon: IconName; title: string; text: string }[] = [
  { icon: "shield", title: "Fails closed", text: "A timeout, a bug or an unclear ID keeps the text masked. A mistyped ID is still masked on its shape." },
  { icon: "globe", title: "Only placeholders leave", text: "Every outgoing prompt is re-scanned. If an identifier is still visible, the call is blocked." },
  { icon: "lock", title: "Restore is privileged", text: "Only the restore role gets real values back. Every restore and every review action is audited." },
  { icon: "eyeOff", title: "Logs never hold values", text: "Logs carry request ids, types, counts and timings. Never the letter, a value or the vault." },
  { icon: "alert", title: "Invented tokens are flagged", text: "A placeholder the model made up, or one without a number, is reported and never guessed." },
  { icon: "chart", title: "Measured honestly", text: "Recall by type and language with intervals, against a plain-rules baseline. The test split stays sealed until the final run." },
];

export function About({ info }: { info: DemoInfo | null }) {
  return (
    <div className={styles.page}>
      <section className={styles.hero}>
        <div className={ui.eyebrow}>How it works</div>
        <h1 className={styles.h1}>A privacy filter that runs inside your network</h1>
        <p className={styles.lede}>
          Banks and insurers want frontier LLMs to read customer letters, but those letters carry names, PAN and Aadhaar numbers, IBANs and addresses. India&apos;s
          DPDP Act and the EU&apos;s GDPR make sending them to an outside service risky. The gateway sends the model the letter&apos;s meaning, never the person.
        </p>
      </section>

      <section className={`${ui.card} ${styles.flowCard}`} aria-label="Request flow">
        <div className={styles.zones} aria-hidden="true">
          <span className={styles.zoneIn}>
            <Icon name="lock" size={13} /> Inside the network
          </span>
          <span className={styles.zoneOut}>
            <Icon name="globe" size={13} /> {info?.llm.where === "outside the network" ? "Outside" : "Any LLM"}
          </span>
          <span className={`${styles.zoneIn} ${styles.zoneBack}`}>
            <Icon name="lock" size={13} /> Inside
          </span>
        </div>
        <ol className={styles.flow}>
          {FLOW.map((f, i) => (
            <li key={f.title} className={`${styles.step} ${f.outside ? styles.outside : ""}`} style={{ animationDelay: `${i * 60}ms` }}>
              <span className={styles.icon}>
                <Icon name={f.icon} size={18} />
              </span>
              <strong>{f.title}</strong>
              {f.outside && <span className={styles.outTag}>Outside the network</span>}
              <p>{f.text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-label="Guarantees">
        <h2 className={styles.h2}>What the design guarantees</h2>
        <div className={styles.grid}>
          {GUARANTEES.map((g, i) => (
            <article key={g.title} className={`${ui.card} ${styles.tile}`} style={{ animationDelay: `${i * 50}ms` }}>
              <span className={styles.tileIcon}>
                <Icon name={g.icon} size={18} />
              </span>
              <h3>{g.title}</h3>
              <p>{g.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className={`${ui.card} ${ui.cardPad}`} aria-label="Systems compared">
        <h2 className={styles.h2Small}>The systems we compare</h2>
        <div className={styles.systems}>
          {[
            ["A", "Rules", "Patterns, checksums (Verhoeff, Luhn, mod-97, ISO 7064, mod-23) and cue words. The simple baseline every claim is measured against.", "built"],
            ["B", "Model", `A small local NER model${info ? ` (${info.model.id.split("/").pop()})` : ""} on its own, CPU only.`, "built"],
            ["C", "Hybrid", "Rules for structured IDs, the model for names, addresses and dates of birth, merged.", "built"],
            ["D", "Hybrid + local LLM check", "C, plus a local Qwen model double-checking only the uncertain spans. It can only unmask; any failure keeps the mask.", "built"],
          ].map(([id, name, text, state]) => (
            <div key={id} className={styles.system}>
              <span className={styles.sysId}>{id}</span>
              <div>
                <strong>{name}</strong>
                <p>{text}</p>
              </div>
              <span className={`${ui.pill} ${state === "built" ? ui.pillOk : ui.pillNeutral}`}>{state === "built" ? "Built" : "Planned"}</span>
            </div>
          ))}
        </div>
      </section>

      <section className={`${ui.card} ${ui.cardPad} ${styles.limits}`} aria-label="Limitations">
        <h2 className={styles.h2Small}>Limitations, stated plainly</h2>
        <ul>
          <li>
            <strong>Placeholders are still personal data under GDPR.</strong> They can be reversed with the vault. The encrypted vault is a design choice, not a
            compliance claim.
          </li>
          <li>
            <strong>Indirect identifiers are out of scope.</strong> A rare job title plus a small town can identify someone without any labelled detail.
          </li>
          <li>
            <strong>All data is synthetic.</strong> Results are not evidence of performance on real customer traffic.
          </li>
          <li>
            <strong>Drift.</strong> New ID formats or new letter types need re-testing before anyone relies on these numbers.
          </li>
          <li>
            <strong>This POC&apos;s vault lives in memory.</strong> The planned design is Postgres with AES-256-GCM per value and a 24-hour expiry job.
          </li>
        </ul>
      </section>
    </div>
  );
}
