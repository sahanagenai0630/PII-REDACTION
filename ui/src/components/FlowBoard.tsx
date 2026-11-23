import type { ReactNode } from "react";
import type { View } from "../preview";
import styles from "./FlowBoard.module.css";
import { RichText } from "./RichText";

interface Props {
  view: View;
  stage: number; // 0..4, how far the round trip has played
  activeKey: string | null;
  onTrace: (key: string | null) => void;
}

function Panel(props: {
  step: number;
  stage: number;
  zone: "inside" | "outside";
  title: string;
  note: string;
  area: string;
  children: ReactNode;
}) {
  const shown = props.stage >= props.step;
  return (
    <section
      className={`${styles.panel} ${styles[props.zone]} ${shown ? styles.shown : ""}`}
      style={{ gridArea: props.area }}
      aria-label={props.title}
    >
      <header className={styles.panelHead}>
        <span className={styles.step}>{props.step}</span>
        <div>
          <h3 className={styles.panelTitle}>{props.title}</h3>
          <p className={styles.panelNote}>{props.note}</p>
        </div>
        <span className={styles.zoneTag}>{props.zone === "inside" ? "Inside" : "Outside"}</span>
      </header>
      <div className={styles.panelBody}>{props.children}</div>
    </section>
  );
}

function Arrow({ dir, label, on }: { dir: "out" | "in"; label: string; on: boolean }) {
  return (
    <div className={`${styles.arrow} ${dir === "out" ? styles.arrowOut : styles.arrowIn} ${on ? styles.arrowOn : ""}`}>
      <svg viewBox="0 0 72 16" aria-hidden="true">
        <line x1="4" y1="8" x2="64" y2="8" />
        <polyline points="58,2 66,8 58,14" />
      </svg>
      <span>{label}</span>
    </div>
  );
}

export function FlowBoard({ view, stage, activeKey, onTrace }: Props) {
  const crossed = view.stats.crossed;
  const checked = stage >= 2;
  return (
    <div className={styles.board}>
      <div className={styles.zoneHead} style={{ gridArea: "hin" }}>
        <span className={styles.dot} /> Inside your network
        <small>Detection, vault and restore never touch the internet</small>
      </div>
      <div className={`${styles.zoneHead} ${styles.zoneHeadOut}`} style={{ gridArea: "hout" }}>
        <span className={`${styles.dot} ${styles.dotOut}`} /> Outside
        <small>External LLM (Gemini, synthetic data only)</small>
      </div>

      <div className={styles.boundary} aria-hidden="true">
        <div className={styles.boundaryLine} />
      </div>

      <div
        className={`${styles.check} ${checked ? (crossed ? styles.checkBad : styles.checkGood) : ""}`}
        style={{ gridArea: "check" }}
        role="status"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 2 4 5v6c0 5 3.4 9.4 8 11 4.6-1.6 8-6 8-11V5l-8-3Z" />
          {checked && !crossed && <polyline points="8,12 11,15 16,9" />}
          {checked && crossed > 0 && <path d="M12 7v6M12 16.5v.5" />}
        </svg>
        <strong>{checked ? crossed : "·"}</strong>
        <span>{checked ? (crossed === 1 ? "detail crossed" : "details crossed") : "boundary check"}</span>
      </div>

      <Panel step={1} stage={stage} zone="inside" area="p1" title="Original letter" note="Personal details found">
        <RichText pieces={view.original} activeKey={activeKey} onTrace={onTrace} />
      </Panel>

      <div style={{ gridArea: "a1" }} className={styles.arrowCell}>
        <Arrow dir="out" label="Redacted prompt" on={stage >= 2} />
      </div>

      <Panel step={2} stage={stage} zone="outside" area="p2" title="What the LLM sees" note="Only placeholders leave">
        <RichText pieces={view.sent} activeKey={activeKey} onTrace={onTrace} />
      </Panel>

      <Panel step={3} stage={stage} zone="outside" area="p3" title="LLM reply" note="Task: draft a reply">
        <RichText pieces={view.reply} activeKey={activeKey} onTrace={onTrace} />
      </Panel>

      <div style={{ gridArea: "a2" }} className={styles.arrowCell}>
        <Arrow dir="in" label="Reply" on={stage >= 4} />
      </div>

      <Panel step={4} stage={stage} zone="inside" area="p4" title="Restored reply" note="Real details put back, restore role only">
        <RichText pieces={view.restored} activeKey={activeKey} onTrace={onTrace} />
      </Panel>
    </div>
  );
}
