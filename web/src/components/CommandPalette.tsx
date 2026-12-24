import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import {
  ActivityIcon,
  BookOpenIcon,
  Dialog,
  Kbd,
  LayersIcon,
  MoonIcon,
  PlusIcon,
  SlidersIcon,
  SunIcon,
  TerminalIcon,
  TrendingUpIcon,
} from "../design";
import { cx } from "../lib/cx";
import { useTheme } from "../lib/theme";
import styles from "./CommandPalette.module.css";

interface CommandItem {
  id: string;
  group: "Navigate" | "CLI" | "Appearance";
  title: string;
  subtitle: string;
  shortcut?: string;
  run: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  isOwner: boolean;
  canWrite: boolean;
}

function CommandIcon({
  group,
  id,
  theme,
}: {
  group: CommandItem["group"];
  id: string;
  theme: "dark" | "light";
}) {
  if (id === "nav-overview") return <TerminalIcon className={styles.itemIcon} />;
  if (id === "nav-runs") return <ActivityIcon className={styles.itemIcon} />;
  if (id === "nav-scenarios") return <LayersIcon className={styles.itemIcon} />;
  if (id === "nav-new-scenario") return <PlusIcon className={styles.itemIcon} />;
  if (id === "nav-trends") return <TrendingUpIcon className={styles.itemIcon} />;
  if (id === "nav-settings") return <SlidersIcon className={styles.itemIcon} />;
  if (id === "nav-design") return <BookOpenIcon className={styles.itemIcon} />;
  if (group === "Appearance") {
    return theme === "dark" ? (
      <SunIcon className={styles.itemIcon} />
    ) : (
      <MoonIcon className={styles.itemIcon} />
    );
  }
  return <TerminalIcon className={styles.itemIcon} />;
}

export function CommandPalette({ open, onOpenChange, isOwner, canWrite }: CommandPaletteProps) {
  const navigate = useNavigate();
  const { theme, toggleTheme } = useTheme();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        onOpenChange(!open);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, onOpenChange]);

  useEffect(() => {
    if (!open) {
      setQuery("");
      setActiveIndex(0);
      setCopiedId(null);
    }
  }, [open]);

  const items = useMemo<CommandItem[]>(() => {
    const go = (to: string) => () => {
      onOpenChange(false);
      void navigate(to);
    };
    const copyCli = (id: string, cmd: string) => () => {
      if (navigator.clipboard) {
        void navigator.clipboard.writeText(cmd);
      }
      setCopiedId(id);
      window.setTimeout(() => onOpenChange(false), 450);
    };

    const list: CommandItem[] = [
      {
        id: "nav-overview",
        group: "Navigate",
        title: "Overview",
        subtitle: "Mission control, telemetry & quickstart",
        shortcut: "G O",
        run: go("/overview"),
      },
      {
        id: "nav-runs",
        group: "Navigate",
        title: "Runs",
        subtitle: "Replay runs and release verdicts",
        shortcut: "G R",
        run: go("/runs"),
      },
      {
        id: "nav-scenarios",
        group: "Navigate",
        title: "Scenarios",
        subtitle: "Versioned YAML regression scenarios",
        shortcut: "G S",
        run: go("/scenarios"),
      },
      {
        id: "nav-trends",
        group: "Navigate",
        title: "Trends",
        subtitle: "Scenario pass-rate history across runs",
        shortcut: "G T",
        run: go("/trends"),
      },
    ];

    if (canWrite) {
      list.push({
        id: "nav-new-scenario",
        group: "Navigate",
        title: "New scenario",
        subtitle: "Create a versioned scenario from YAML",
        run: go("/scenarios/new"),
      });
    }
    if (isOwner) {
      list.push({
        id: "nav-settings",
        group: "Navigate",
        title: "Settings",
        subtitle: "Spend limits, members, provider keys & audit",
        run: go("/settings"),
      });
    }
    list.push({
      id: "nav-design",
      group: "Navigate",
      title: "Design language",
      subtitle: "Tokens, contrast & canonical primitives",
      run: go("/__design"),
    });

    list.push(
      {
        id: "cli-compare",
        group: "CLI",
        title: "Copy `bv compare` command",
        subtitle: "uv run bv compare scenario.yaml --repeats 5",
        run: copyCli(
          "cli-compare",
          "uv run bv compare src/blackvariant/examples/refund_scenario.yaml --baseline-agent blackvariant.examples.refund_agent:replay_entrypoint --candidate-agent blackvariant.examples.refund_agent:replay_entrypoint --baseline-fakes blackvariant.examples.refund_fakes:make_fake_world --candidate-fakes blackvariant.examples.refund_fakes:make_fake_world --repeats 5",
        ),
      },
      {
        id: "cli-benchmark",
        group: "CLI",
        title: "Copy `bv benchmark` command",
        subtitle: "uv run bv benchmark (240-case planted regression suite)",
        run: copyCli("cli-benchmark", "uv run bv benchmark"),
      },
      {
        id: "cli-init",
        group: "CLI",
        title: "Copy `bv init` command",
        subtitle: "uv run bv init (scaffold scenario + GitHub Action)",
        run: copyCli("cli-init", "uv run bv init"),
      },
      {
        id: "theme-toggle",
        group: "Appearance",
        title: "Toggle color theme",
        subtitle: "Switch between dark and light surface palette",
        run: () => {
          toggleTheme();
          onOpenChange(false);
        },
      },
    );

    return list;
  }, [canWrite, isOwner, navigate, onOpenChange, toggleTheme]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        item.title.toLowerCase().includes(q) ||
        item.subtitle.toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q),
    );
  }, [items, query]);

  const clampedIndex = filtered.length === 0 ? 0 : Math.min(activeIndex, filtered.length - 1);

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Command palette"
      description="Jump to a console view, copy a CLI command, or switch theme."
      hideHeader
      className={styles.panel}
    >
      <div className={styles.searchRow}>
        <TerminalIcon className={styles.searchIcon} width={15} height={15} />
        <input
          ref={inputRef}
          type="text"
          className={styles.searchInput}
          placeholder="Type a command or search…"
          aria-label="Search commands"
          value={query}
          autoFocus
          onChange={(event) => {
            setQuery(event.target.value);
            setActiveIndex(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setActiveIndex((prev) => (filtered.length === 0 ? 0 : (prev + 1) % filtered.length));
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setActiveIndex((prev) =>
                filtered.length === 0 ? 0 : (prev - 1 + filtered.length) % filtered.length,
              );
            } else if (event.key === "Enter" && filtered[clampedIndex]) {
              event.preventDefault();
              filtered[clampedIndex].run();
            }
          }}
        />
        <Kbd>ESC</Kbd>
      </div>

      <div className={styles.list} role="listbox" aria-label="Commands">
        {filtered.length === 0 ? (
          <div className={styles.empty}>No commands match &ldquo;{query}&rdquo;.</div>
        ) : (
          filtered.map((item, idx) => {
            const prevGroup = idx > 0 ? filtered[idx - 1]?.group : null;
            const showGroup = prevGroup !== item.group;
            return (
              <div key={item.id}>
                {showGroup ? <div className={styles.groupLabel}>{item.group}</div> : null}
                <button
                  type="button"
                  role="option"
                  aria-selected={idx === clampedIndex}
                  className={cx(styles.item, idx === clampedIndex && styles.itemActive)}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={item.run}
                >
                  <span className={styles.itemMain}>
                    <CommandIcon group={item.group} id={item.id} theme={theme} />
                    <span className={styles.itemTitle}>{item.title}</span>
                    <span className={styles.itemSubtitle}>{item.subtitle}</span>
                  </span>
                  <span className={styles.itemMeta}>
                    {copiedId === item.id ? (
                      <Kbd>Copied</Kbd>
                    ) : item.shortcut ? (
                      <Kbd>{item.shortcut}</Kbd>
                    ) : null}
                  </span>
                </button>
              </div>
            );
          })
        )}
      </div>

      <div className={styles.footer}>
        <span className={styles.footerHints}>
          <span className={styles.footerHint}>
            <Kbd>↑</Kbd>
            <Kbd>↓</Kbd> navigate
          </span>
          <span className={styles.footerHint}>
            <Kbd>↵</Kbd> select
          </span>
        </span>
        <span>Blackvariant Console</span>
      </div>
    </Dialog>
  );
}
