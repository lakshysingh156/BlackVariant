import { useEffect, useState } from "react";

import {
  Badge,
  Button,
  Dialog,
  DropdownMenu,
  DropdownTrigger,
  Field,
  Input,
  Kbd,
  Table,
  TBody,
  Td,
  Th,
  THead,
  ThemeToggle,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Tooltip,
  Tr,
  Wordmark,
  type BadgeTone,
} from "../design";
import { useTheme } from "../lib/theme";
import { ConsoleBackdrop } from "../components/ConsoleBackdrop";
import styles from "./DesignLanguage.module.css";

const SWATCH_GROUPS: { label: string; tokens: string[] }[] = [
  {
    label: "Surfaces",
    tokens: ["--bv-bg", "--bv-surface", "--bv-surface-2", "--bv-surface-3", "--bv-surface-hover"],
  },
  {
    label: "Ink",
    tokens: ["--bv-fg", "--bv-muted", "--bv-subtle", "--bv-disabled"],
  },
  {
    label: "Lines and atmosphere",
    tokens: ["--bv-border", "--bv-border-strong", "--bv-highlight", "--bv-grid-dot"],
  },
  {
    label: "Accent",
    tokens: [
      "--bv-accent",
      "--bv-accent-hover",
      "--bv-accent-soft",
      "--bv-accent-glow",
      "--bv-accent-ink",
    ],
  },
  {
    label: "Semantic",
    tokens: [
      "--bv-success",
      "--bv-success-soft",
      "--bv-warning",
      "--bv-warning-soft",
      "--bv-danger",
      "--bv-danger-hover",
      "--bv-danger-ink",
      "--bv-danger-soft",
      "--bv-neutral-soft",
    ],
  },
  {
    label: "Action and focus",
    tokens: [
      "--bv-primary-bg",
      "--bv-primary-bg-hover",
      "--bv-primary-fg",
      "--bv-focus-ring",
      "--bv-selection",
      "--bv-overlay",
    ],
  },
];

const ALL_TOKENS = SWATCH_GROUPS.flatMap((group) => group.tokens);

const PRINCIPLES = [
  {
    title: "An instrument-panel canvas",
    copy: "Near-black surfaces sit inside a slow signal grid, with hairline borders and a warm ember edge instead of generic shadows.",
  },
  {
    title: "A warm signal accent",
    copy: "A restrained amber accent marks active navigation, links and primary actions. Semantic colours stay reserved for verdicts and status.",
  },
  {
    title: "Tracked mono for meta only",
    copy: "Eyebrows, stat labels and sidebar group labels use 10px uppercase mono with wide tracking. Everything else is natural-case Inter.",
  },
  {
    title: "Motion with a reason",
    copy: "The terrain drifts behind the workspace while route entrances and landing reveals make state changes legible. Reduced-motion turns it off.",
  },
];

const TYPE_SCALE = [
  {
    spec: "34px / 600 / -0.025em",
    sample: "Know what your agent will break",
    size: "--bv-text-3xl",
  },
  {
    spec: "26px / 600 / -0.02em",
    sample: "Replay runs against a change",
    size: "--bv-text-2xl",
    weight: 600,
  },
  { spec: "20px / 600 / -0.015em", sample: "Scenario results", size: "--bv-text-xl" },
  { spec: "16px / 600 / -0.015em", sample: "Refund agent", size: "--bv-text-lg", weight: 600 },
  { spec: "14px / 500", sample: "Verdict summary", size: "--bv-text-md", weight: 500 },
  { spec: "13px / 400", sample: "Body copy, table cells, inputs.", size: "--bv-text-sm" },
  { spec: "12px / 500", sample: "Labels, tab triggers, hints", size: "--bv-text-xs", weight: 500 },
  { spec: "11px / 500", sample: "Badges, metadata", size: "--bv-text-2xs", weight: 500 },
];

const SAMPLE_RUNS: {
  id: string;
  scenario: string;
  verdict: "pass" | "regression" | "flaky" | "improved";
  passRate: string;
  tokens: string;
  duration: string;
}[] = [
  {
    id: "run_01",
    scenario: "refund - duplicate refund",
    verdict: "pass",
    passRate: "100%",
    tokens: "1,842",
    duration: "2.4s",
  },
  {
    id: "run_02",
    scenario: "refund - amount over limit",
    verdict: "regression",
    passRate: "41%",
    tokens: "2,310",
    duration: "2.9s",
  },
  {
    id: "run_03",
    scenario: "refund - order not found",
    verdict: "flaky",
    passRate: "83%",
    tokens: "1,204",
    duration: "1.8s",
  },
  {
    id: "run_04",
    scenario: "refund - partial refund",
    verdict: "improved",
    passRate: "96%",
    tokens: "1,593",
    duration: "2.1s",
  },
];

const VERDICT_TONE: Record<(typeof SAMPLE_RUNS)[number]["verdict"], BadgeTone> = {
  pass: "success",
  regression: "danger",
  flaky: "warning",
  improved: "accent",
};

const VERDICT_LABEL: Record<(typeof SAMPLE_RUNS)[number]["verdict"], string> = {
  pass: "Pass",
  regression: "Regression",
  flaky: "Flaky",
  improved: "Improved",
};

function useTokenValues(theme: string): Record<string, string> {
  const [values, setValues] = useState<Record<string, string>>({});

  useEffect(() => {
    const computed = getComputedStyle(document.documentElement);
    const next: Record<string, string> = {};
    for (const token of ALL_TOKENS) {
      next[token] = computed.getPropertyValue(token).trim();
    }
    setValues(next);
  }, [theme]);

  return values;
}

export default function DesignLanguage() {
  const { theme, toggleTheme } = useTheme();
  const tokenValues = useTokenValues(theme);

  return (
    <div className={styles.page} data-testid="design-sheet">
      <ConsoleBackdrop />
      <header className={styles.topbar}>
        <div className={styles.topbarInner}>
          <div className={styles.topbarLeft}>
            <Wordmark />
            <span className={styles.topbarDivider} aria-hidden="true" />
            <span className={styles.topbarTitle}>Design language</span>
          </div>
          <ThemeToggle theme={theme} onToggle={toggleTheme} />
        </div>
      </header>

      <main className={styles.main}>
        <section className={styles.hero}>
          <p className={styles.eyebrow}>Living reference</p>
          <h1 className={styles.heroTitle}>Design language</h1>
          <p className={styles.heroCopy}>
            Every token and primitive in the product rendered from the real modules. If a change is
            not visible on this page, it did not happen. The written contract lives in
            web/DESIGN.md.
          </p>
        </section>

        <section className={styles.section} aria-labelledby="principles-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="principles-heading">
              Principles
            </h2>
          </div>
          <div className={styles.principles}>
            {PRINCIPLES.map((principle, index) => (
              <div key={principle.title} className={styles.principle}>
                <div className={styles.principleIndex}>{String(index + 1).padStart(2, "0")}</div>
                <div className={styles.principleTitle}>{principle.title}</div>
                <p className={styles.principleCopy}>{principle.copy}</p>
              </div>
            ))}
          </div>
        </section>

        <section className={styles.section} aria-labelledby="color-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="color-heading">
              Colour
            </h2>
            <span className={styles.sectionNote}>
              Live values for the {theme} theme. Contrast is enforced by tokens.test.ts.
            </span>
          </div>
          <div className={styles.swatchGroups}>
            {SWATCH_GROUPS.map((group) => (
              <div key={group.label}>
                <div className={styles.swatchGroupLabel}>{group.label}</div>
                <div className={styles.swatches}>
                  {group.tokens.map((token) => (
                    <div key={token} className={styles.swatch}>
                      <span
                        className={styles.swatchChip}
                        style={{ background: `var(${token})` }}
                        aria-hidden="true"
                      />
                      <span className={styles.swatchMeta}>
                        <span className={styles.swatchName}>{token.replace("--bv-", "")}</span>
                        <span className={styles.swatchValue}>{tokenValues[token] ?? "…"}</span>
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className={styles.section} aria-labelledby="type-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="type-heading">
              Typography
            </h2>
            <span className={styles.sectionNote}>
              Inter for the interface, Geist Mono for ids, arguments and diffs.
            </span>
          </div>
          <div className={styles.typeRows}>
            {TYPE_SCALE.map((row) => (
              <div key={row.spec} className={styles.typeRow}>
                <span className={styles.typeSpec}>{row.spec}</span>
                <span
                  style={{
                    fontSize: `var(${row.size})`,
                    fontWeight: row.weight ?? 400,
                    lineHeight: 1.25,
                  }}
                >
                  {row.sample}
                </span>
              </div>
            ))}
            <div className={styles.typeRow}>
              <span className={styles.typeSpec}>mono / tabular</span>
              <span>
                <span className="bv-mono">run_4f2a9c1d</span>{" "}
                <span className="bv-mono bv-tnum">1,842 tokens · 2.4s · $0.0041</span>
              </span>
            </div>
          </div>
        </section>

        <section className={styles.section} aria-labelledby="actions-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="actions-heading">
              Actions
            </h2>
          </div>
          <div className={styles.stackColumn}>
            <div>
              <div className={styles.rowLabel}>variants · md</div>
              <div className={styles.stack}>
                <Button variant="primary">Replay run</Button>
                <Button variant="secondary">Compare</Button>
                <Button variant="ghost">Cancel</Button>
                <Button variant="danger">Delete scenario</Button>
              </div>
            </div>
            <div>
              <div className={styles.rowLabel}>sizes</div>
              <div className={styles.stack}>
                <Button size="sm">Small</Button>
                <Button size="md">Medium</Button>
                <Button size="lg">Large</Button>
              </div>
            </div>
            <div>
              <div className={styles.rowLabel}>states</div>
              <div className={styles.stack}>
                <Button variant="primary" loading>
                  Replaying
                </Button>
                <Button disabled>Disabled</Button>
                <Button variant="primary" loading={false}>
                  Primary
                </Button>
              </div>
            </div>
          </div>
        </section>

        <section className={styles.section} aria-labelledby="fields-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="fields-heading">
              Fields
            </h2>
          </div>
          <div className={styles.fieldGrid}>
            <Field label="Search runs" hint="Matches run id, scenario or model.">
              {({ id, describedBy }) => (
                <Input id={id} aria-describedby={describedBy} placeholder="run_4f2a…" leading="⌘" />
              )}
            </Field>
            <Field label="Project slug" error="Slug must be lowercase letters and hyphens.">
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  aria-describedby={describedBy}
                  aria-invalid={invalid}
                  defaultValue="Refund Agent"
                />
              )}
            </Field>
            <Field label="Model" hint="The model every run is replayed against.">
              {({ id, describedBy }) => (
                <Input id={id} aria-describedby={describedBy} defaultValue="claude-sonnet-4-5" />
              )}
            </Field>
            <Field label="Max cost per run">
              {({ id, describedBy }) => (
                <Input id={id} aria-describedby={describedBy} inputSize="lg" defaultValue="$0.25" />
              )}
            </Field>
          </div>
        </section>

        <section className={styles.section} aria-labelledby="status-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="status-heading">
              Status
            </h2>
            <span className={styles.sectionNote}>
              Muted semantic tones. Dot mode for live state.
            </span>
          </div>
          <div className={styles.stack}>
            <Badge tone="neutral">Neutral</Badge>
            <Badge tone="accent">Improved</Badge>
            <Badge tone="success">Pass</Badge>
            <Badge tone="warning">Flaky</Badge>
            <Badge tone="danger">Regression</Badge>
            <Badge tone="success" mono>
              gpt-4.1
            </Badge>
          </div>
          <div className={styles.stack} style={{ marginTop: "var(--bv-space-3)" }}>
            <Badge tone="neutral" dot>
              Queued
            </Badge>
            <Badge tone="accent" dot>
              Running
            </Badge>
            <Badge tone="success" dot>
              Pass
            </Badge>
            <Badge tone="warning" dot>
              Flaky
            </Badge>
            <Badge tone="danger" dot>
              Regression
            </Badge>
          </div>
        </section>

        <section className={styles.section} aria-labelledby="data-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="data-heading">
              Data display
            </h2>
            <span className={styles.sectionNote}>
              Dense rows, hairline dividers, no zebra stripes.
            </span>
          </div>
          <Table label="Sample scenario results">
            <THead>
              <Tr>
                <Th>Run</Th>
                <Th>Scenario</Th>
                <Th>Verdict</Th>
                <Th align="right">Pass rate</Th>
                <Th align="right">Tokens</Th>
                <Th align="right">Duration</Th>
              </Tr>
            </THead>
            <TBody>
              {SAMPLE_RUNS.map((run) => (
                <Tr key={run.id}>
                  <Td mono>{run.id}</Td>
                  <Td>{run.scenario}</Td>
                  <Td>
                    <Badge tone={VERDICT_TONE[run.verdict]} dot>
                      {VERDICT_LABEL[run.verdict]}
                    </Badge>
                  </Td>
                  <Td align="right" numeric>
                    {run.passRate}
                  </Td>
                  <Td align="right" numeric>
                    {run.tokens}
                  </Td>
                  <Td align="right" numeric>
                    {run.duration}
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
          <p className={styles.sampleNote}>
            Sample rows rendered from fixed strings to review the table primitive. They are not
            measured results.
          </p>
        </section>

        <section className={styles.section} aria-labelledby="selection-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="selection-heading">
              Selection
            </h2>
            <span className={styles.sectionNote}>
              No track, no shadow. Arrow keys move between tabs.
            </span>
          </div>
          <Tabs defaultValue="runs">
            <TabsList aria-label="Run views">
              <TabsTrigger value="runs">Runs</TabsTrigger>
              <TabsTrigger value="scenarios">Scenarios</TabsTrigger>
              <TabsTrigger value="usage">Usage</TabsTrigger>
            </TabsList>
            <TabsContent value="runs">
              <div className={styles.tabPanel}>
                Runs panel. Each replay is one row in this list.
              </div>
            </TabsContent>
            <TabsContent value="scenarios">
              <div className={styles.tabPanel}>
                Scenarios panel. Checks are YAML files committed beside the agent.
              </div>
            </TabsContent>
            <TabsContent value="usage">
              <div className={styles.tabPanel}>
                Usage panel. Token counts and cost come from provider usage fields.
              </div>
            </TabsContent>
          </Tabs>
        </section>

        <section className={styles.section} aria-labelledby="overlays-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="overlays-heading">
              Overlays
            </h2>
          </div>
          <div className={styles.stack}>
            <Dialog
              trigger={<Button variant="primary">Open dialog</Button>}
              title="Delete scenario"
              description="The scenario and its recorded checks are removed from this project."
              footer={
                <>
                  <Button variant="ghost">Cancel</Button>
                  <Button variant="danger">Delete scenario</Button>
                </>
              }
            >
              <p>Runs that already completed stay in history. This action cannot be undone.</p>
            </Dialog>
            <DropdownMenu
              label="Model"
              selectionMode="radio"
              selectedId="sonnet"
              trigger={
                <DropdownTrigger aria-label="Choose model">claude-sonnet-4-5</DropdownTrigger>
              }
              items={[
                { id: "sonnet", label: "claude-sonnet-4-5", shortcut: "⌘1" },
                { id: "haiku", label: "claude-haiku-4-5", shortcut: "⌘2" },
                "separator",
                { id: "archive", label: "Archive project", danger: true },
              ]}
            />
            <Tooltip
              content="Replays the last run against the current prompt and tools."
              delayDuration={0}
            >
              <Button variant="secondary">Hover or focus me</Button>
            </Tooltip>
          </div>
        </section>

        <section className={styles.section} aria-labelledby="keys-heading">
          <div className={styles.sectionHead}>
            <h2 className={styles.sectionTitle} id="keys-heading">
              Keys and code
            </h2>
          </div>
          <div className={styles.stack}>
            <span>
              Replay <Kbd>R</Kbd>
            </span>
            <span>
              Command menu <Kbd>⌘</Kbd> <Kbd>K</Kbd>
            </span>
            <span>
              Close overlay <Kbd>Esc</Kbd>
            </span>
          </div>
          <pre className={styles.codeBlock} style={{ marginTop: "var(--bv-space-4)" }}>
            {`blackvariant replay --run run_4f2a9c1d --against pull/128`}
          </pre>
        </section>

        <footer className={styles.footer}>
          <span>Blackvariant product interface</span>
          <span>Paired with web/DESIGN.md</span>
        </footer>
      </main>
    </div>
  );
}
