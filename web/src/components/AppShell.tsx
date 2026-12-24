import { Suspense, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import type { ProjectAccess, Role } from "../api/types";
import {
  ActivityIcon,
  Badge,
  BookOpenIcon,
  Button,
  DropdownMenu,
  DropdownTrigger,
  Kbd,
  LayersIcon,
  LogOutIcon,
  SlidersIcon,
  TerminalIcon,
  ThemeToggle,
  TrendingUpIcon,
  Wordmark,
} from "../design";
import { useAuth } from "../lib/auth";
import { cx } from "../lib/cx";
import shared from "../styles/console.module.css";
import styles from "./AppShell.module.css";
import { CommandPalette } from "./CommandPalette";
import { ConsoleBackdrop } from "./ConsoleBackdrop";
import { LoginScreen } from "./LoginScreen";

const ROLE_LABELS: Record<Role, string> = {
  owner: "Owner",
  member: "Member",
  viewer: "Viewer",
};

function roleTone(role: Role): "accent" | "neutral" | "warning" {
  if (role === "owner") return "accent";
  if (role === "viewer") return "warning";
  return "neutral";
}

function initials(name: string): string {
  const parts = name
    .trim()
    .split(/\s+/)
    .filter((part) => part.length > 0);
  if (parts.length === 0) return "?";
  const first = parts[0]?.[0] ?? "";
  const last = parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "";
  return `${first}${last}`.toUpperCase();
}

function navClass({ isActive }: { isActive: boolean }): string {
  return cx(styles.navItem, isActive && styles.navItemActive);
}

function SessionLoading() {
  return (
    <div className={styles.gatePage}>
      <ConsoleBackdrop />
      <header className={styles.gateHeader}>
        <Wordmark />
        <ThemeToggle />
      </header>
      <main className={styles.gateMain}>
        <div role="status" aria-busy="true" className={styles.gateStatus}>
          <span className={styles.gateSpinner} aria-hidden="true" />
          Restoring your session…
        </div>
      </main>
    </div>
  );
}

function NoProjectScreen() {
  const { user, signOut } = useAuth();
  const [signingOut, setSigningOut] = useState(false);

  async function handleSignOut() {
    setSigningOut(true);
    await signOut();
  }

  return (
    <div className={styles.gatePage}>
      <ConsoleBackdrop />
      <header className={styles.gateHeader}>
        <Wordmark />
        <ThemeToggle />
      </header>
      <main className={styles.gateMain}>
        <section className={styles.gatePanel} aria-labelledby="no-project-title">
          <span className={styles.gateEyebrow}>Workspace</span>
          <h1 id="no-project-title" className={styles.gateTitle}>
            No project access yet
          </h1>
          <p className={styles.gateCopy}>
            {user
              ? `${user.email} is signed in, but this account is not a member of any project.`
              : "This account is not a member of any project."}{" "}
            Ask a project owner to add your account under Settings, then sign in again.
          </p>
          <div className={styles.gateActions}>
            <Button variant="secondary" loading={signingOut} onClick={() => void handleSignOut()}>
              Sign out
            </Button>
            <Link to="/__design" className={styles.gateLink}>
              Design language
            </Link>
          </div>
        </section>
      </main>
    </div>
  );
}

function ProjectSwitcher({
  projects,
  activeProject,
  onSelect,
}: {
  projects: ProjectAccess[];
  activeProject: ProjectAccess;
  onSelect: (projectId: string) => void;
}) {
  const role = activeProject.role;
  return (
    <div className={styles.projectCard}>
      <div className={styles.projectMeta}>
        <span className={styles.projectLabel}>Project</span>
        <Badge tone={roleTone(role)}>{ROLE_LABELS[role]}</Badge>
      </div>
      {projects.length > 1 ? (
        <DropdownMenu
          label="Switch project"
          align="start"
          selectionMode="radio"
          selectedId={activeProject.project_id}
          trigger={
            <DropdownTrigger
              className={styles.projectTrigger}
              aria-label={`Switch project, current ${activeProject.name}`}
            >
              {activeProject.name}
            </DropdownTrigger>
          }
          items={projects.map((project) => ({
            id: project.project_id,
            label: `${project.name} · ${ROLE_LABELS[project.role]}`,
            onSelect: () => onSelect(project.project_id),
          }))}
        />
      ) : (
        <span className={styles.projectName} title={activeProject.name}>
          {activeProject.name}
        </span>
      )}
      <span className={`bv-mono ${styles.projectSlug}`}>/{activeProject.slug}</span>
    </div>
  );
}

export function AppShell() {
  const {
    status,
    user,
    projects,
    activeProject,
    activeProjectId,
    selectProject,
    signOut,
    guest,
    showSignIn,
    canWrite,
  } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const mainRef = useRef<HTMLElement>(null);
  const previousPathnameRef = useRef(location.pathname);
  const [signingOut, setSigningOut] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  useEffect(() => {
    if (previousPathnameRef.current === location.pathname) return;
    previousPathnameRef.current = location.pathname;
    mainRef.current?.focus({ preventScroll: true });
  }, [location.pathname]);

  useEffect(() => {
    let pendingG = false;
    let timer: number | null = null;
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === "g" && !pendingG) {
        pendingG = true;
        if (timer !== null) window.clearTimeout(timer);
        timer = window.setTimeout(() => {
          pendingG = false;
        }, 700);
        return;
      }
      if (pendingG) {
        pendingG = false;
        if (timer !== null) window.clearTimeout(timer);
        if (key === "o") void navigate("/overview");
        else if (key === "r") void navigate("/runs");
        else if (key === "s") void navigate("/scenarios");
        else if (key === "t") void navigate("/trends");
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      if (timer !== null) window.clearTimeout(timer);
    };
  }, [navigate]);

  async function handleSignOut() {
    if (signingOut) return;
    setSigningOut(true);
    await signOut();
  }

  if (status === "loading") {
    return <SessionLoading />;
  }

  if (status === "anonymous" || (user === null && !guest)) {
    return <LoginScreen />;
  }

  if (activeProject === null) {
    return <NoProjectScreen />;
  }

  const isOwner = activeProject.role === "owner";

  return (
    <div className={styles.shell}>
      <ConsoleBackdrop />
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

        <ProjectSwitcher
          projects={projects}
          activeProject={activeProject}
          onSelect={selectProject}
        />

        <button
          type="button"
          className={styles.commandTrigger}
          onClick={() => setPaletteOpen(true)}
          aria-label="Open command palette"
        >
          <span className={styles.commandTriggerLabel}>Quick jump…</span>
          <Kbd>Ctrl K</Kbd>
        </button>

        <nav className={styles.nav} aria-label="Project">
          <span className={styles.navGroupLabel}>Monitor</span>
          <NavLink to="/overview" className={navClass}>
            <TerminalIcon className={styles.navIcon} />
            <span>Overview</span>
          </NavLink>
          <NavLink to="/runs" className={navClass}>
            <ActivityIcon className={styles.navIcon} />
            <span>Runs</span>
          </NavLink>
          <NavLink to="/scenarios" className={navClass}>
            <LayersIcon className={styles.navIcon} />
            <span>Scenarios</span>
          </NavLink>
          <NavLink to="/trends" className={navClass}>
            <TrendingUpIcon className={styles.navIcon} />
            <span>Trends</span>
          </NavLink>
          {isOwner ? (
            <>
              <span className={styles.navGroupLabel}>Workspace</span>
              <NavLink to="/settings" className={navClass}>
                <SlidersIcon className={styles.navIcon} />
                <span>Settings</span>
              </NavLink>
            </>
          ) : null}
        </nav>

        <div className={styles.footer}>
          {guest || user === null ? (
            <>
              <div className={styles.userCard} title="Read-only preview">
                <span className={styles.avatar} aria-hidden="true">
                  G
                </span>
                <span className={styles.userText}>
                  <span className={styles.userName}>Read-only preview</span>
                  <span className={styles.userEmail}>Sign in to edit</span>
                </span>
              </div>
              <Button
                variant="ghost"
                size="sm"
                className={styles.signOutButton}
                onClick={showSignIn}
              >
                Sign in
              </Button>
            </>
          ) : (
            <>
              <div className={styles.userCard} title={`${user.name} · ${user.email}`}>
                <span className={styles.avatar} aria-hidden="true">
                  {initials(user.name)}
                </span>
                <span className={styles.userText}>
                  <span className={styles.userName}>{user.name}</span>
                  <span className={styles.userEmail}>{user.email}</span>
                </span>
              </div>
              <Button
                variant="ghost"
                size="sm"
                className={styles.signOutButton}
                loading={signingOut}
                onClick={() => void handleSignOut()}
              >
                <LogOutIcon className={styles.signOutIcon} />
                Sign out
              </Button>
            </>
          )}
          <Link to="/__design" className={styles.designLink}>
            <BookOpenIcon className={styles.designIcon} />
            Design language
          </Link>
        </div>
      </aside>
      <div className={styles.main}>
        <main id="main-content" ref={mainRef} tabIndex={-1} className={styles.mainInner}>
          <div className={styles.content} key={activeProjectId ?? "no-project"}>
            <Suspense fallback={<div className={shared.pageFallback}>Loading page…</div>}>
              <Outlet />
            </Suspense>
          </div>
        </main>
      </div>
      <CommandPalette
        open={paletteOpen}
        onOpenChange={setPaletteOpen}
        isOwner={isOwner}
        canWrite={canWrite}
      />
    </div>
  );
}
