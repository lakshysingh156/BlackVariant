import { Suspense, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import type { ProjectAccess, Role } from "../api/types";
import { Badge, Button, DropdownMenu, DropdownTrigger, ThemeToggle, Wordmark } from "../design";
import { useAuth } from "../lib/auth";
import shared from "../styles/console.module.css";
import styles from "./AppShell.module.css";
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

function SessionLoading() {
  return (
    <div className={styles.gatePage}>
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
      <header className={styles.gateHeader}>
        <Wordmark />
        <ThemeToggle />
      </header>
      <main className={styles.gateMain}>
        <section className={styles.gatePanel} aria-labelledby="no-project-title">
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
    <div className={styles.projectBlock}>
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
  const { status, user, projects, activeProject, activeProjectId, selectProject, signOut } =
    useAuth();
  const location = useLocation();
  const mainRef = useRef<HTMLElement>(null);
  const previousPathnameRef = useRef(location.pathname);
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    if (previousPathnameRef.current === location.pathname) return;
    previousPathnameRef.current = location.pathname;
    mainRef.current?.focus({ preventScroll: true });
  }, [location.pathname]);

  async function handleSignOut() {
    if (signingOut) return;
    setSigningOut(true);
    await signOut();
  }

  if (status === "loading") {
    return <SessionLoading />;
  }

  if (status === "anonymous" || user === null) {
    return <LoginScreen />;
  }

  if (activeProject === null) {
    return <NoProjectScreen />;
  }

  const isOwner = activeProject.role === "owner";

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

        <ProjectSwitcher
          projects={projects}
          activeProject={activeProject}
          onSelect={selectProject}
        />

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
          {isOwner ? (
            <NavLink
              to="/settings"
              className={({ isActive }) =>
                isActive ? `${styles.navItem} ${styles.navItemActive}` : styles.navItem
              }
            >
              Settings
            </NavLink>
          ) : null}
        </nav>

        <div className={styles.footer}>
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
            Sign out
          </Button>
          <Link to="/__design" className={styles.designLink}>
            Design language
          </Link>
        </div>
      </aside>
      <main id="main-content" ref={mainRef} tabIndex={-1} className={styles.main}>
        <div className={styles.content} key={activeProjectId ?? "no-project"}>
          <Suspense fallback={<div className={shared.pageFallback}>Loading page…</div>}>
            <Outlet />
          </Suspense>
        </div>
      </main>
    </div>
  );
}
