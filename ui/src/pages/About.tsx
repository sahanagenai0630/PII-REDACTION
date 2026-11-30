import { Icon, type IconName } from "../components/Icon";
import ui from "../ui.module.css";
import styles from "./About.module.css";

const FLOW: { icon: IconName; title: string; text: string; outside?: boolean }[] = [
  { icon: "scan", title: "Find", text: "Rules and a small AI model find names, ID numbers, accounts, phones and addresses." },
  { icon: "tag", title: "Replace", text: "Each value becomes a placeholder such as [NAME_1]. Real values go to an encrypted store." },
  { icon: "shield", title: "Check", text: "Unsure letters wait for a person. A last scan blocks anything that still looks like an ID." },
  { icon: "sparkle", title: "AI", text: "The AI model writes its answer seeing placeholders only.", outside: true },
  { icon: "restore", title: "Restore", text: "Placeholders in the reply are swapped back to the real values for authorised staff." },
];

const SAFEGUARDS: { icon: IconName; title: string; text: string }[] = [
  { icon: "globe", title: "Only placeholders leave", text: "The outgoing text is scanned once more. If an ID number is still visible, nothing is sent." },
  { icon: "pause", title: "When unsure, it waits", text: "Errors, timeouts and unclear details keep the data hidden or hold the letter for a person." },
  { icon: "lock", title: "Real values are restricted", text: "Only authorised staff get the real values back, and every time is logged." },
  { icon: "eyeOff", title: "Nothing personal in logs", text: "Logs record ids, counts and timings only, never the letter or a value." },
];

const APPROACHES: [string, string, string][] = [
  ["A", "Rules only", "Patterns and check digits. The simple baseline."],
  ["B", "AI model only", "A small detection model running on this machine."],
  ["C", "Hybrid", "Rules for ID numbers, the model for names and addresses. Recommended."],
  ["D", "Hybrid + local check", "A small local AI double-checks details the model is unsure about."],
];

export function About() {
  return (
    <div className={styles.page}>
      <header>
        <h1 className={styles.title}>How it works</h1>
        <p className={styles.sub}>A privacy filter that runs inside the bank, between staff and an outside AI model.</p>
      </header>

      <section className={`${ui.card} ${styles.flowCard}`} aria-label="Flow">
        <div className={styles.zones} aria-hidden="true">
          <span className={styles.zoneIn}>
            <Icon name="lock" size={12} /> Inside the bank
          </span>
          <span className={styles.zoneOut}>
            <Icon name="globe" size={12} /> Outside
          </span>
          <span className={styles.zoneIn}>
            <Icon name="lock" size={12} /> Inside
          </span>
        </div>
        <ol className={styles.flow}>
          {FLOW.map((f, i) => (
            <li key={f.title} className={`${styles.step} ${f.outside ? styles.outside : ""}`} style={{ animationDelay: `${i * 70}ms` }}>
              <span className={styles.icon}>
                <Icon name={f.icon} size={17} />
              </span>
              <strong>
                {i + 1}. {f.title}
              </strong>
              <p>{f.text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-label="Safeguards">
        <h2 className={styles.h2}>Safeguards</h2>
        <div className={styles.grid}>
          {SAFEGUARDS.map((g, i) => (
            <article key={g.title} className={`${ui.card} ${styles.tile}`} style={{ animationDelay: `${i * 50}ms` }}>
              <span className={styles.tileIcon}>
                <Icon name={g.icon} size={17} />
              </span>
              <h3>{g.title}</h3>
              <p>{g.text}</p>
            </article>
          ))}
        </div>
      </section>

      <div className={styles.two}>
        <section className={`${ui.card} ${ui.cardPad}`} aria-label="Approaches compared">
          <h2 className={styles.h2Small}>Approaches compared</h2>
          <div className={styles.approaches}>
            {APPROACHES.map(([id, name, text]) => (
              <div key={id} className={styles.approach}>
                <span className={styles.sysId}>{id}</span>
                <div>
                  <strong>{name}</strong>
                  <p>{text}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className={`${ui.card} ${ui.cardPad} ${styles.limits}`} aria-label="Limits">
          <h2 className={styles.h2Small}>Limits</h2>
          <ul>
            <li>
              <b>Synthetic data only.</b> Results are not proof of performance on real customer letters.
            </li>
            <li>
              <b>Placeholders are still personal data</b> under GDPR, because they can be reversed. The encrypted store is a design choice, not a
              compliance claim.
            </li>
            <li>
              <b>Indirect clues are not covered,</b> such as a rare job title plus a small town.
            </li>
            <li>
              <b>New ID formats or letter types</b> need re-testing before anyone relies on these results.
            </li>
          </ul>
        </section>
      </div>
    </div>
  );
}
