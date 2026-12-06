import { download } from "../api";
import { Icon, type IconName } from "../components/Icon";
import ui from "../ui.module.css";
import flow from "./Flow.module.css";
import styles from "./Extension.module.css";

const USE: { icon: IconName; title: string; text: string }[] = [
  { icon: "shieldCheck", title: "Just press Send", text: "In ChatGPT, Gemini, Copilot or Claude, type as usual and press Send. Personal details become placeholders first, so the AI never sees them. If the gateway cannot be reached, nothing is sent." },
  { icon: "file", title: "Files and whole pages too", text: "Drop a PDF, Word, Excel or text file into the extension for a safe copy to attach. Or let it take the text of the page you are on, such as an open email." },
  { icon: "restore", title: "Get the real details back", text: "Select the AI's answer, right-click and choose Put the real details back. The answer opens with the real names and numbers in place." },
];

const INSTALL = [
  "Download the extension and unzip it.",
  "In Chrome or Edge, open the Extensions page and turn on Developer mode.",
  "Choose Load unpacked and select the unzipped privacy-gateway-extension folder.",
];

export function Extension() {
  return (
    <div className={flow.page}>
      <header className={flow.head}>
        <div>
          <h1 className={flow.title}>Browser extension</h1>
          <p className={flow.sub}>Use any AI tool in the browser without sending it personal details. Works in Chrome and Edge.</p>
        </div>
        <button type="button" className={`${ui.btn} ${ui.primary}`} onClick={() => void download("/v2/extension.zip", "privacy-gateway-extension.zip")}>
          <Icon name="download" size={16} /> Download the extension
        </button>
      </header>

      <div className={styles.use}>
        {USE.map((u) => (
          <article key={u.title} className={`${ui.card} ${styles.useCard}`}>
            <span className={styles.icon}>
              <Icon name={u.icon} size={18} />
            </span>
            <h2>{u.title}</h2>
            <p>{u.text}</p>
          </article>
        ))}
      </div>

      <section className={`${ui.card} ${styles.mock}`} aria-label="What it looks like">
        <div className={styles.chat}>
          <div className={styles.chatBar}>
            <span />
            <span />
            <span />
            <em>Any AI chat</em>
          </div>
          <div className={styles.chatBody}>
            <div className={styles.msg}>
              Write a reply to <b className={styles.tok}>[NAME_1]</b> about the charge on card ending <b className={styles.tok}>[CARD_1]</b>. Their phone is{" "}
              <b className={styles.tok}>[PHONE_1]</b>.
            </div>
            <div className={styles.box}>
              <span>Message the AI…</span>
              <span className={styles.protect}>
                <Icon name="shieldCheck" size={13} /> Protect
              </span>
            </div>
          </div>
        </div>
        <div className={styles.mockText}>
          <h2>Hidden in place, the moment you press Send</h2>
          <p>The AI tool only ever receives placeholders. The real details are kept, encrypted, by your company's own gateway for 24 hours, so they can go back into the answer.</p>
          <p className={styles.promise}>
            <Icon name="lock" size={14} /> The extension talks only to your company's gateway. Nothing is sent to GenAI Protos or anyone else.
          </p>
        </div>
      </section>

      <section className={`${ui.card} ${ui.cardPad}`} aria-label="Install">
        <h2 className={styles.h2}>Install in one minute</h2>
        <ol className={styles.install}>
          {INSTALL.map((t, i) => (
            <li key={t}>
              <span className={styles.num}>{i + 1}</span>
              {t}
            </li>
          ))}
        </ol>
        <p className={styles.note}>
          On this demo computer it connects to the gateway by itself. In a company, IT sets the gateway address once, or rolls the extension out to everyone
          through the browser's policy settings. Putting real details back needs a key with permission, and every time is logged.
        </p>
      </section>
    </div>
  );
}
