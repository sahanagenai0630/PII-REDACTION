import { useCallback, useEffect, useRef, useState } from "react";
import { api, startSession, v2 } from "./api";
import styles from "./App.module.css";
import { Icon, type IconName } from "./components/Icon";
import { About } from "./pages/About";
import { Analyse } from "./pages/Analyse";
import { Batch } from "./pages/Batch";
import { Evals } from "./pages/Evals";
import { Terms } from "./pages/Terms";
import { Live } from "./pages/Live";
import { Results } from "./pages/Results";
import { Review } from "./pages/Review";
import type { DemoInfo } from "./types";

export type Tab = "analyse" | "batch" | "terms" | "evals" | "live" | "review" | "results" | "about";

const TABS: { id: Tab; label: string; hint: string; icon: IconName; group: "product" | "poc" }[] = [
  { id: "analyse", label: "Analyse", hint: "Text or a file", icon: "shieldCheck", group: "product" },
  { id: "batch", label: "Many at once", hint: "Reviews, complaints", icon: "list", group: "product" },
  { id: "terms", label: "Private terms", hint: "Your own words", icon: "tag", group: "product" },
  { id: "evals", label: "How well it works", hint: "Measured results", icon: "chart", group: "product" },
  { id: "live", label: "Redact", hint: "Run a letter", icon: "shield", group: "poc" },
  { id: "review", label: "Review", hint: "Held letters", icon: "inbox", group: "poc" },
  { id: "results", label: "Results", hint: "What we found", icon: "chart", group: "poc" },
  { id: "about", label: "How it works", hint: "Design and limits", icon: "book", group: "poc" },
];
const GROUPS = [
  { id: "product", title: "Workspace" },
  { id: "poc", title: "Proof of concept" },
] as const;

function tabFromHash(): Tab {
  const h = window.location.hash.replace(/^#\/?/, "");
  return TABS.some((t) => t.id === h) ? (h as Tab) : "analyse";
}

export default function App() {
  const [tab, setTab] = useState<Tab>(tabFromHash);
  const [info, setInfo] = useState<DemoInfo | null>(null);
  const [offline, setOffline] = useState(false);
  const [preset, setPreset] = useState<string | null>(null); // a sample to open and run on Redact (from Review)
  const [ready, setReady] = useState(false); // pages wait for the access key, so no request goes out without it
  const misses = useRef(0);
  const [canEdit, setCanEdit] = useState(false);

  // Three missed polls in a row before saying "offline": while the local LLM writes a reply on a busy CPU,
  // a status call can take more than 10 s (seen while screen-recording the demo, 1 Dec).
  const refreshInfo = useCallback(async () => {
    try {
      setInfo(await api.info());
      misses.current = 0;
      setOffline(false);
    } catch {
      misses.current += 1;
      if (misses.current >= 3) setOffline(true);
    }
  }, []);

  useEffect(() => {
    void startSession().then(() => {
      setReady(true);
      void refreshInfo();
      void v2
        .info()
        .then((i) => setCanEdit(i.caller.can_restore))
        .catch(() => setCanEdit(false));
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
    window.scrollTo({ top: 0 });
  }, []);

  const llmOk = Boolean(info && info.llm.provider !== "stub");
  const held = info?.review.held ?? 0;
  const llmName = info ? info.llm.label.replace(/^(local|external) · /, "") : "Connecting";

  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar}>
        <a className={styles.brand} href="#/analyse" onClick={() => go("analyse")} aria-label="Privacy Gateway">
          <img src="/logo.png" alt="genai protos" className={styles.logo} />
          <span className={styles.product}>
            Privacy Gateway <span className={styles.poc}>MVP</span>
          </span>
        </a>

        <nav className={styles.nav} aria-label="Sections">
          {GROUPS.map((g) => (
            <div key={g.id} className={styles.navGroup}>
              <div className={styles.navGroupTitle}>{g.title}</div>
              {TABS.filter((t) => t.group === g.id).map((t) => (
                <a
                  key={t.id}
                  href={`#/${t.id}`}
                  className={styles.navItem}
                  aria-current={tab === t.id ? "page" : undefined}
                  onClick={(e) => {
                    e.preventDefault();
                    go(t.id);
                  }}
                >
                  <Icon name={t.icon} size={18} />
                  <span className={styles.navText}>
                    <span className={styles.navLabel}>{t.label}</span>
                    <span className={styles.navHint}>{t.hint}</span>
                  </span>
                  {t.id === "review" && held > 0 && <span className={styles.count}>{held}</span>}
                </a>
              ))}
            </div>
          ))}
        </nav>

        <div className={styles.status} aria-label="System status">
          <div className={styles.statusTitle}>System</div>
          <StatusRow ok={!offline} label="Gateway" value={offline ? "offline" : "running"} />
          <StatusRow ok={Boolean(info?.model.loaded)} label="Detector" value={info?.model.loaded ? "loaded" : "loading"} />
          <StatusRow ok={llmOk && !offline} label="AI model" value={offline ? "–" : llmName} />
          <div className={styles.synthetic}>
            <Icon name="info" size={13} /> Synthetic data only
          </div>
        </div>
      </aside>

      <div className={styles.workspace}>
        {offline && (
          <div className={styles.offline} role="status">
            <Icon name="alert" size={15} /> The gateway is not answering. Start it with <code>python scripts/demo.py</code>; this page reconnects by itself.
          </div>
        )}
        <main className={styles.main} key={tab}>
          {!ready && (
            <div className={styles.loading} role="status">
              <span className={styles.spinner} /> Connecting to the gateway…
            </div>
          )}
          {ready && tab === "analyse" && <Analyse aiLabel={llmOk ? llmName : "The offline stand-in"} />}
          {ready && tab === "batch" && <Batch />}
          {ready && tab === "terms" && <Terms canEdit={canEdit} />}
          {ready && tab === "evals" && <Evals />}
          {ready && tab === "live" && <Live info={info} onOpenReview={() => go("review")} onChanged={refreshInfo} preset={preset} onPresetUsed={() => setPreset(null)} />}
          {ready && tab === "review" && <Review onChanged={refreshInfo} onTryLive={() => {
                setPreset("held");
                go("live");
              }} />}
          {ready && tab === "results" && <Results />}
          {ready && tab === "about" && <About />}
        </main>
      </div>
    </div>
  );
}

function StatusRow({ ok, label, value }: { ok: boolean; label: string; value: string }) {
  return (
    <div className={styles.statusRow}>
      <span className={`${styles.dot} ${ok ? styles.dotOk : styles.dotWarn}`} />
      <span className={styles.statusLabel}>{label}</span>
      <span className={styles.statusValue} title={value}>
        {value}
      </span>
    </div>
  );
}
