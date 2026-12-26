import { useState } from "react";
import { Outlet } from "react-router-dom";
import { Sidebar } from "./Sidebar";
import { BackendModal } from "./BackendModal";
import { UpdateBanner } from "./UpdateBanner";
import { useBackendHeartbeat } from "../hooks/useBackend";
import { useBackendBootstrap } from "../hooks/useBackendBootstrap";
import { useAutoServiceSetup } from "../hooks/useAutoSetup";
import { useUpdateCheck } from "../hooks/useUpdateCheck";
import { useStore } from "../state/store";
import { labels, useLanguage } from "../i18n/labels";
import styles from "./AppLayout.module.css";

export function AppLayout() {
  // Choose the backend once at start, then keep checking it.
  useBackendBootstrap();
  useBackendHeartbeat();
  // Linux: set the service up (first start) and update it on its own.
  useAutoServiceSetup();
  // Look for a newer release (setting "Check for updates").
  useUpdateCheck();
  // Re-render the sidebar and dialogs in a new language (the screens subscribe themselves).
  useLanguage();
  const conn = useStore((s) => s.conn);
  const kind = useStore((s) => s.kind);

  // Mobile nav drawer (hidden on desktop via CSS). Closed on every navigation.
  const [navOpen, setNavOpen] = useState(false);

  // A service change in progress and a service that answered 401 (it gets a
  // fresh token on the next check) do not open the dialog.
  const showBackendModal = conn === "offline" || (conn === "unauthorized" && kind === "custom");

  return (
    <div className={styles.layout}>
      {navOpen && <div className={styles.backdrop} onClick={() => setNavOpen(false)} />}
      <Sidebar open={navOpen} onNavigate={() => setNavOpen(false)} />
      <div className={styles.main}>
        <header className={styles.topbar}>
          <button
            type="button"
            className={styles.menuBtn}
            aria-label={labels.common.menuOpen}
            aria-expanded={navOpen}
            onClick={() => setNavOpen((o) => !o)}
          >
            ☰
          </button>
          <span className={styles.topbarTitle}>RootMind</span>
        </header>
        <UpdateBanner />
        <main className={styles.content}>
          <Outlet />
        </main>
      </div>
      {showBackendModal && <BackendModal />}
    </div>
  );
}
