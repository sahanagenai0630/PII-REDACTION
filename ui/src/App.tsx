import { useCallback, useEffect, useRef, useState } from "react";
import { api, hasSession, startSession, v2 } from "./api";
import styles from "./App.module.css";
import { Icon, type IconName } from "./components/Icon";
import { About } from "./pages/About";
import { Check } from "./pages/Check";
import { Extension } from "./pages/Extension";
import { Protect } from "./pages/Protect";
import { Results } from "./pages/Results";
import { Terms } from "./pages/Terms";
import type { DemoInfo } from "./types";

export type Tab = "protect" | "check" | "words" | "results" | "how" | "extension";

/** Four places to go, in the order people use them. How it works and the extension sit on the right. */
const TABS: { id: Tab; label: string; icon: IconName }[] = [
  { id: "protect", label: "Protect", icon: "shieldCheck" },
  { id: "check", label: "To check", icon: "inbox" },
  { id: "words", label: "Your words", icon: "tag" },
  { id: "results", label: "Results", icon: "chart" },
];
/** Behind the divider in the dock: learn more. */
const MORE: { id: Tab; label: string; icon: IconName }[] = [
  { id: "how", label: "How it works", icon: "book" },
  { id: "extension", label: "Extension", icon: "globe" },
];

/** Old links keep working. */
const ALIAS: Record<string, Tab> = {
  analyse: "protect",
  live: "protect",
  batch: "protect",
  many: "protect",
  review: "check",
  terms: "words",
  evals: "results",
  about: "how",
};

function tabFromHash(): Tab {
  const h = window.location.hash.replace(/^#\/?/, "").split("?")[0] ?? "";
  if (h === "extension" || h === "how" || TABS.some((t) => t.id === h)) return h as Tab;
  return ALIAS[h] ?? "protect";
}

export default function App() {
  const [tab, setTab] = useState<Tab>(tabFromHash);
  const [info, setInfo] = useState<DemoInfo | null>(null);
  const [offline, setOffline] = useState(false);
  const [ready, setReady] = useState(false); // pages wait for the access key, so no request goes out without it
  const [canEdit, setCanEdit] = useState(false);
  const [held, setHeld] = useState(0);
  const misses = useRef(0);

  // Three missed polls in a row before saying "offline": while the local AI writes an answer on a busy
  // laptop, a status call can take more than 10 s.
  const refresh = useCallback(async () => {
    // Without a key (the gateway was busy or restarting when the page opened), sign in again as the case
    // officer, so the full role is the default whenever the demo runs locally.
    if (!hasSession() && (await startSession())) {
      void v2
        .info()
        .then((i) => setCanEdit(i.caller.can_restore))
        .catch(() => undefined);
    }
    try {
      setInfo(await api.info());
      misses.current = 0;
      setOffline(false);
    } catch {
      misses.current += 1;
      if (misses.current >= 3) setOffline(true);
    }
    v2.held()
      .then((h) => setHeld(h.length))
      .catch(() => setHeld(0));
  }, []);

  useEffect(() => {
    void startSession().then(() => {
      setReady(true);
      void refresh();
      void v2
        .info()
        .then((i) => setCanEdit(i.caller.can_restore))
        .catch(() => setCanEdit(false));
    });
    const t = window.setInterval(() => void refresh(), 8000);
    return () => window.clearInterval(t);
  }, [refresh]);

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

  const aiLive = Boolean(info && info.llm.provider !== "stub");
  const aiName = aiLive ? "The AI" : "The offline stand-in";
  const allOk = !offline && Boolean(info?.model.loaded);
  const statusDetail = offline
    ? "The gateway is not answering"
    : !info
      ? "Connecting"
      : [
          info.model.loaded ? "Finder ready" : "Finder loading",
          aiLive ? `AI: ${info.llm.label.replace(/^(local|external) · /, "")}` : "AI: offline stand-in",
        ].join(" · ");

  const link = (t: Tab) => ({
    href: `#/${t}`,
    "aria-current": tab === t ? ("page" as const) : undefined,
    onClick: (e: React.MouseEvent) => {
      e.preventDefault();
      go(t);
    },
  });

  return (
    <div className={styles.shell}>
      <a className={styles.brand} {...link("protect")} aria-current={undefined} aria-label="Privacy Gateway, home">
        <img src="/logo.png" alt="genai protos" className={styles.logo} />
        <span className={styles.product}>Privacy Gateway</span>
      </a>

      {/* a floating dock instead of a header or a sidebar */}
      <nav className={styles.dock} aria-label="Sections">
        {[...TABS, ...MORE].map((t, i) => (
          <span key={t.id} className={styles.dockSlot}>
            {i === TABS.length && <span className={styles.divider} aria-hidden="true" />}
            <a className={styles.dockItem} {...link(t.id)}>
              <span className={styles.dockIcon}>
                <Icon name={t.icon} size={20} />
                {t.id === "check" && held > 0 && (
                  <span className={styles.count} aria-label={`${held} waiting`}>
                    {held}
                  </span>
                )}
              </span>
              <span className={styles.dockLabel}>{t.label}</span>
            </a>
          </span>
        ))}
        <span className={`${styles.dot} ${allOk ? styles.dotOk : styles.dotWarn}`} title={`${statusDetail} · synthetic data only`} aria-label={`Status: ${statusDetail}`} role="img" />
      </nav>

      <div className={styles.workspace}>
        {offline && (
          <div className={styles.offline} role="status">
            <Icon name="alert" size={15} /> The gateway is not answering. Start it with <code>python scripts/demo.py</code>; this page reconnects by itself.
          </div>
        )}
        <main className={styles.main} key={tab}>
          {!ready && (
            <div className={styles.loading} role="status">
              <span className={styles.spinner} /> Connecting…
            </div>
          )}
          {ready && tab === "protect" && <Protect aiName={aiName} onHeld={() => void refresh()} onOpenCheck={() => go("check")} />}
          {ready && tab === "check" && <Check onChanged={() => void refresh()} onTry={() => go("protect")} />}
          {ready && tab === "words" && <Terms canEdit={canEdit} />}
          {ready && tab === "results" && <Results />}
          {ready && tab === "how" && <About onTry={() => go("protect")} />}
          {ready && tab === "extension" && <Extension />}
        </main>
      </div>
    </div>
  );
}
