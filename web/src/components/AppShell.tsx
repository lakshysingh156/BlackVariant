import { Suspense, useEffect, useRef } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { Button, ThemeToggle, Wordmark } from "../design";
import { useAuth } from "../lib/auth";
import { maskKey } from "../lib/format";
import shared from "../styles/console.module.css";
import styles from "./AppShell.module.css";
import { ConnectScreen } from "./ConnectScreen";

export function AppShell() {
  const { apiKey, disconnect } = useAuth();
  const location = useLocation();
  const mainRef = useRef<HTMLElement>(null);
  const previousPathnameRef = useRef(location.pathname);

  useEffect(() => {
    if (previousPathnameRef.current === location.pathname) return;
    previousPathnameRef.current = location.pathname;
    mainRef.current?.focus({ preventScroll: true });
  }, [location.pathname]);

  if (apiKey === null) {
    return <ConnectScreen />;
  }

  return (
    <div className={styles.shell}>
      <a href="#main-content" className={styles.skipLink}>
        Skip to content
      </a>
      <aside className={styles.sidebar} aria-label="Workspace">
        <div className={styles.brandRow}>
          <Link to="/runs" className={styles.brandLink} aria-label="Blackvariant home">
            <Wordmark />
          </Link>
          <ThemeToggle />
        </div>
        <nav className={styles.nav} aria-label="Project">
          <NavLink
            to="/runs"
            className={({ isActive }) =>
              isActive ? `${styles.navItem} ${styles.navItemActive}` : styles.navItem
            }
          >
            Runs
          </NavLink>
          <NavLink
            to="/scenarios"
            className={({ isActive }) =>
              isActive ? `${styles.navItem} ${styles.navItemActive}` : styles.navItem
            }
          >
            Scenarios
          </NavLink>
          <NavLink
            to="/trends"
            className={({ isActive }) =>
              isActive ? `${styles.navItem} ${styles.navItemActive}` : styles.navItem
            }
          >
            Trends
          </NavLink>
        </nav>
        <div className={styles.footer}>
          <div className={styles.connection} title="Connected project API key">
            <span className={styles.connectionDot} aria-hidden="true" />
            <span className={styles.connectionText}>
              <span className={styles.connectionLabel}>API key</span>
              <span className={`bv-mono ${styles.connectionKey}`}>{maskKey(apiKey)}</span>
            </span>
          </div>
          <Button
            variant="ghost"
            size="sm"
            className={styles.disconnectButton}
            onClick={disconnect}
          >
            Disconnect
          </Button>
          <Link to="/__design" className={styles.designLink}>
            Design language
          </Link>
        </div>
      </aside>
      <main id="main-content" ref={mainRef} tabIndex={-1} className={styles.main}>
        <div className={styles.content}>
          <Suspense fallback={<div className={shared.pageFallback}>Loading page…</div>}>
            <Outlet />
          </Suspense>
        </div>
      </main>
    </div>
  );
}
