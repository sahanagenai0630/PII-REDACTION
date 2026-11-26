import { useCallback, useEffect, useRef, useState } from "react";
import { api, setRole, startSession, type Role } from "./api";
import styles from "./App.module.css";
import { Icon, type IconName } from "./components/Icon";
import { About } from "./pages/About";
import { Live } from "./pages/Live";
import { Results } from "./pages/Results";
import { Review } from "./pages/Review";
import type { DemoInfo } from "./types";
import ui from "./ui.module.css";

export type Tab = "live" | "review" | "results" | "about";

const TABS: { id: Tab; label: string; icon: IconName }[] = [
  { id: "live", label: "Live redaction", icon: "shieldCheck" },
  { id: "review", label: "Review queue", icon: "inbox" },
  { id: "results", label: "Results", icon: "chart" },
  { id: "about", label: "How it works", icon: "book" },
];

function tabFromHash(): Tab {
  const h = window.location.hash.replace(/^#\/?/, "");
  return TABS.some((t) => t.id === h) ? (h as Tab) : "live";
}

export default function App() {
  const [tab, setTab] = useState<Tab>(tabFromHash);
  const [role, setRoleState] = useState<Role>("officer");
  const [session, setSession] = useState<"pending" | "ready" | "none">("pending");
  const [info, setInfo] = useState<DemoInfo | null>(null);
  const [offline, setOffline] = useState(false);
  const misses = useRef(0);

  // Two missed polls in a row before saying "offline": a busy local LLM can slow one status call.
  const refreshInfo = useCallback(async () => {
    try {
      setInfo(await api.info());
      misses.current = 0;
      setOffline(false);
    } catch {
      misses.current += 1;
      if (misses.current >= 2) setOffline(true);
    }
  }, []);

  useEffect(() => {
    startSession().then((ok) => {
      setSession(ok ? "ready" : "none");
      void refreshInfo();
    });
    const t = window.setInterval(() => void refreshInfo(), 8000);
    return () => window.clearInterval(t);
  }, [refreshInfo]);

  useEffect(() => {
    const onHash = () => setTab(tabFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const go = useCallback((t: Tab) => {
    window.location.hash = `/${t}`;
    setTab(t);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  const switchRole = (r: Role) => {
    setRole(r);
    setRoleState(r);
    void refreshInfo();
  };

  const llmOk = info && info.llm.provider !== "stub";
  const held = info?.review.held ?? 0;

  return (
    <div className={styles.app}>
      <header className={styles.topbar}>
        <div className={styles.topInner}>
          <a className={styles.brand} href="#/live" onClick={() => go("live")} aria-label="Privacy Gateway home">
            <img src="/logo.png" alt="genai protos" className={styles.logo} />
            <span className={styles.divider} aria-hidden="true" />
            <span className={styles.product}>
              Privacy Gateway <span className={styles.poc}>POC</span>
            </span>
          </a>

          <nav className={styles.nav} aria-label="Sections">
            {TABS.map((t) => (
              <a
                key={t.id}
                href={`#/${t.id}`}
                className={styles.navItem}
                aria-current={tab === t.id ? "page" : undefined}
                title={t.label}
                onClick={(e) => {
                  e.preventDefault();
                  go(t.id);
                }}
              >
                <Icon name={t.icon} size={16} />
                <span className={styles.navLabel}>{t.label}</span>
                {t.id === "review" && held > 0 && <span className={styles.count}>{held}</span>}
              </a>
            ))}
          </nav>

          <div className={styles.right}>
            <span
              className={`${ui.pill} ${offline ? ui.pillErr : llmOk ? ui.pillOk : ui.pillWarn}`}
              title={info ? `LLM: ${info.llm.label}` : "Gateway status"}
            >
              <span className={`${ui.dot} ${!offline ? ui.dotPulse : ""}`} />
              {offline ? "Gateway offline" : info ? (llmOk ? info.llm.label.replace(/^local · /, "") : "Offline stub LLM") : "Connecting…"}
            </span>
            {session === "ready" && (
              <div className={styles.role} role="group" aria-label="Signed in as">
                <button type="button" aria-pressed={role === "officer"} onClick={() => switchRole("officer")} title="Restore role: sees real values">
                  <Icon name="unlock" size={14} /> Case officer
                </button>
                <button type="button" aria-pressed={role === "viewer"} onClick={() => switchRole("viewer")} title="Redact role: never sees real values">
                  <Icon name="lock" size={14} /> Viewer
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      {offline && (
        <div className={styles.offline} role="status">
          <Icon name="alert" size={16} /> The gateway is not answering. Start it with <code>make demo</code>, then this page reconnects by itself.
        </div>
      )}

      <main className={styles.main} key={tab}>
        {tab === "live" && <Live info={info} role={role} onOpenReview={() => go("review")} onChanged={refreshInfo} />}
        {tab === "review" && <Review role={role} onChanged={refreshInfo} onTryLive={() => go("live")} />}
        {tab === "results" && <Results />}
        {tab === "about" && <About info={info} />}
      </main>

      <footer className={styles.footer}>
        <div className={styles.footInner}>
          <span>
            <Icon name="info" size={14} /> Synthetic data only. Every name and ID here was generated; results are not evidence of performance on real
            traffic.
          </span>
          <span className={styles.footMeta}>
            {info ? `Detector ${info.model.id.split("/").pop()} · ${info.model.loaded ? "loaded" : "loading"}` : ""}
          </span>
        </div>
      </footer>
    </div>
  );
}
