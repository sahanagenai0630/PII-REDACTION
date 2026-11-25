import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { checkGateway, roundtrip, type Gateway } from "./api";
import styles from "./App.module.css";
import { EntityTable } from "./components/EntityTable";
import { FlowBoard } from "./components/FlowBoard";
import { buildLive } from "./live";
import { buildPreview, SAMPLE_GOLD, SAMPLE_LETTER, SYSTEMS, type PreviewSystem, type View } from "./preview";

const STEP_MS = 520;

function systemFromUrl(): PreviewSystem {
  const s = new URLSearchParams(window.location.search).get("system")?.toUpperCase();
  return SYSTEMS.some((x) => x.id === s) ? (s as PreviewSystem) : "C";
}

export default function App() {
  const [system, setSystem] = useState<PreviewSystem>(systemFromUrl);
  const [stage, setStage] = useState(0);
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [gateway, setGateway] = useState<Gateway>({ state: "checking", stub: false });
  const [mode, setMode] = useState<"preview" | "live">("preview");
  const [live, setLive] = useState<View | null>(null);
  const [liveError, setLiveError] = useState<string | null>(null);
  const timers = useRef<number[]>([]);

  const preview = useMemo(() => buildPreview(system), [system]);
  const isLive = mode === "live" && live !== null;
  const view = isLive ? live : preview;
  const current = SYSTEMS.find((s) => s.id === system)!;

  const play = useCallback(() => {
    timers.current.forEach(clearTimeout);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      setStage(4);
      return;
    }
    setStage(0);
    timers.current = [1, 2, 3, 4].map((s) => window.setTimeout(() => setStage(s), 120 + (s - 1) * STEP_MS));
  }, []);

  useEffect(() => {
    play();
    const url = new URL(window.location.href);
    url.searchParams.set("system", system);
    window.history.replaceState(null, "", url);
    return () => timers.current.forEach(clearTimeout);
  }, [system, play]);

  useEffect(() => {
    checkGateway().then(setGateway);
  }, []);

  useEffect(() => {
    if (mode !== "live") return;
    let cancelled = false;
    setLiveError(null);
    roundtrip(SAMPLE_LETTER, system, "draft_reply")
      .then((resp) => {
        if (cancelled) return;
        setLive(buildLive(SAMPLE_LETTER, SAMPLE_GOLD, resp, gateway.stub));
        play();
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        setLive(null);
        setLiveError(e instanceof Error ? e.message : "the gateway did not answer");
      });
    return () => {
      cancelled = true;
    };
  }, [mode, system, gateway.stub, play]);

  const crossed = view.stats.crossed;

  return (
    <div className={styles.app}>
      <header className={styles.topbar}>
        <div className={styles.topInner}>
          <img src="/logo.png" alt="genai protos" className={styles.logo} />
          <span className={styles.divider} aria-hidden="true" />
          <div className={styles.product}>
            <strong>Privacy Filter</strong>
            <span>PII redaction before LLM</span>
          </div>
          {gateway.state === "online" && (
            <div className={styles.modeSwitch} role="radiogroup" aria-label="Data source">
              {(["preview", "live"] as const).map((m) => (
                <button
                  key={m}
                  role="radio"
                  aria-checked={mode === m}
                  className={mode === m ? styles.modeSwitchOn : ""}
                  onClick={() => setMode(m)}
                >
                  {m === "preview" ? "Preview" : "Live run"}
                </button>
              ))}
            </div>
          )}
          <span
            className={`${styles.mode} ${isLive ? styles.modeLive : ""}`}
            title="Where the data on this page comes from"
          >
            <span className={styles.modeDot} />
            {isLive
              ? gateway.stub
                ? "Live · gateway stub pipeline, not the real detector"
                : "Live · gateway"
              : "Preview · expected output, not a live run"}
          </span>
        </div>
      </header>

      <main>
        <section className={styles.hero}>
          <div className={styles.container}>
            <p className={styles.eyebrow}>Use case 4 · Proof of concept</p>
            <h1 className={styles.title}>
              Real details stay inside.
              <br />
              Only <span className={styles.titleBlue}>placeholders</span> leave.
            </h1>
            <p className={styles.lede}>
              A filter inside the bank's network finds personal details in a customer letter, swaps them for
              placeholders, and puts them back into the AI's reply. Switch systems to see what each one catches. Hover
              any detail to follow it through every step.
            </p>

            <div className={styles.controls}>
              <div className={styles.switch} role="radiogroup" aria-label="Detection system">
                {SYSTEMS.map((s) => (
                  <button
                    key={s.id}
                    role="radio"
                    aria-checked={s.id === system}
                    className={`${styles.option} ${s.id === system ? styles.optionOn : ""}`}
                    onClick={() => setSystem(s.id)}
                  >
                    <span className={styles.optionLetter}>{s.id}</span>
                    <span className={styles.optionName}>{s.name}</span>
                  </button>
                ))}
              </div>
              <button className={styles.replay} onClick={play}>
                Replay the round trip <span aria-hidden="true">→</span>
              </button>
            </div>
            <p className={styles.blurb}>
              <strong>System {current.id}.</strong> {current.blurb}
            </p>
          </div>
        </section>

        <section className={styles.stats} aria-label="Summary for this system">
          <div className={`${styles.container} ${styles.statsGrid}`}>
            <div className={styles.stat}>
              <strong>{view.stats.inLetter}</strong>
              <span>personal details in the letter</span>
            </div>
            <div className={styles.stat}>
              <strong>{view.stats.found}</strong>
              <span>caught by system {system}</span>
            </div>
            <div className={`${styles.stat} ${crossed ? styles.statBad : styles.statGood}`}>
              <strong>{crossed}</strong>
              <span>{crossed ? "crossed the boundary in clear" : "crossed the boundary"}</span>
            </div>
            <div className={styles.stat}>
              <strong>{view.stats.restored}</strong>
              <span>placeholders put back in the reply</span>
            </div>
          </div>
          <p className={`${styles.container} ${styles.statsNote}`}>
            {liveError && mode === "live"
              ? `Live run failed (${liveError}). Showing the preview instead.`
              : isLive
                ? gateway.stub
                  ? "Live run of the sample letter through the gateway's stub pipeline. The stub ignores the system switch and only knows PAN, phone and email patterns, so names, the Aadhaar and the account number are expected to leak. Not a measured result."
                  : "Live run of the sample letter through the gateway. Counted against the sample's hand labels. One letter, not a measured result."
                : "Expected output for the sample letter in the explain-back. Not a measured result."}
          </p>
        </section>

        <section className={styles.section}>
          <div className={styles.container}>
            <FlowBoard view={view} stage={stage} activeKey={activeKey} onTrace={setActiveKey} />
          </div>
        </section>

        <section className={styles.section}>
          <div className={styles.container}>
            <div className={styles.sectionHead}>
              <h2>Every personal detail in the letter</h2>
              <p>
                Rules check ID numbers with checksums. The model finds names. Anything not caught is shown in red,
                because it would have left the network.
              </p>
            </div>
            <EntityTable rows={view.rows} activeKey={activeKey} onTrace={setActiveKey} />
          </div>
        </section>
      </main>

      <footer className={styles.footer}>
        <div className={`${styles.container} ${styles.footerInner}`}>
          <span>Get started with AI. Experiment fast. Invest with clarity.</span>
          <span>All letters and values are synthetic. Internal proof of concept.</span>
        </div>
      </footer>
    </div>
  );
}
