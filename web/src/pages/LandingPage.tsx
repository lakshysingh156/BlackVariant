import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { ConsoleBackdrop } from "../components/ConsoleBackdrop";
import { Tabs, TabsContent, TabsList, TabsTrigger, ThemeToggle, Wordmark } from "../design";
import styles from "./LandingPage.module.css";

const REPLAY_ROWS = [
  { name: "refund_duplicate_guard", baseline: "5 / 5", candidate: "1 / 5", verdict: "Regression" },
  { name: "calendar_no_slots", baseline: "5 / 5", candidate: "5 / 5", verdict: "Pass" },
  { name: "write_tool_guard", baseline: "5 / 5", candidate: "5 / 5", verdict: "Pass" },
] as const;

const TRACE_STEPS = [
  { index: "01", kind: "USER TURN", value: "Please refund order ORD-1842", state: "Captured" },
  { index: "02", kind: "TOOL CALL", value: "refund_order(amount=48.00)", state: "Faked" },
  {
    index: "03",
    kind: "ASSERTION",
    value: "Refund matches the original order total",
    state: "Passed",
  },
] as const;

const STACK = ["Python 3.12", "FastAPI", "React 19", "TypeScript", "PostgreSQL", "Docker"];

const VERDICT_GUIDE = [
  { label: "Pass", description: "Checks held", verdict: "pass" },
  { label: "Regression", description: "Candidate failed", verdict: "regression" },
  { label: "Flaky", description: "Baseline quarantined", verdict: "flaky" },
  { label: "Improved", description: "Candidate got better", verdict: "improved" },
] as const;

const STATS = [
  { value: "100%", label: "Regression detection" },
  { value: "0%", label: "False-alarm rate" },
  { value: "0", label: "Real side effects" },
  { value: "240", label: "Benchmark cases" },
] as const;

const COMMAND_LINES = [
  "$ bv compare scenarios/refund.yaml --baseline v1 --candidate v2",
  "repeats 5 · deterministic fakes · no network",
] as const;

function ArrowIcon() {
  return (
    <svg viewBox="0 0 16 16" width="14" height="14" fill="none" aria-hidden="true">
      <path d="M3 8h9M8 3l5 5-5 5" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}

function ReplayPreview() {
  const [previewTab, setPreviewTab] = useState("results");

  return (
    <section className={styles.preview} aria-label="Illustrative replay report">
      <div className={styles.previewBar}>
        <div className={styles.windowDots} aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <span className={styles.previewPath}>RUN / 0142 · REFUND AGENT</span>
        <span className={styles.exampleTag}>Illustrative data</span>
      </div>
      <div className={styles.previewBody}>
        <div className={styles.previewHeading}>
          <div>
            <p className={styles.previewEyebrow}>CANDIDATE · PROMPT-V2</p>
            <h2>Behavioral replay</h2>
          </div>
          <span className={styles.repeatLabel}>5 REPEATS / SCENARIO</span>
        </div>
        <Tabs
          value={previewTab}
          onValueChange={(value) => setPreviewTab(value)}
          className={styles.previewTabs}
        >
          <TabsList aria-label="Replay report views" className={styles.previewTabList}>
            <TabsTrigger value="results">Results</TabsTrigger>
            <TabsTrigger value="trace">Tool trace</TabsTrigger>
            <TabsTrigger value="gate">CI gate</TabsTrigger>
          </TabsList>
          <TabsContent value="results" className={styles.previewPanel}>
            <div className={styles.commandBlock}>
              {COMMAND_LINES.map((line) => (
                <span key={line} className={styles.commandLine}>
                  <i />
                  {line}
                </span>
              ))}
            </div>
            <div className={styles.tableWrap}>
              <table className={styles.replayTable} aria-label="Illustrative replay verdicts">
                <thead>
                  <tr>
                    <th scope="col">Scenario</th>
                    <th scope="col">Baseline</th>
                    <th scope="col">Candidate</th>
                    <th scope="col">Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {REPLAY_ROWS.map((row) => (
                    <tr key={row.name}>
                      <th scope="row">{row.name}</th>
                      <td>{row.baseline}</td>
                      <td>{row.candidate}</td>
                      <td>
                        <span
                          className={row.verdict === "Regression" ? styles.regression : styles.pass}
                        >
                          <span className={styles.verdictDot} aria-hidden="true" />
                          {row.verdict}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className={styles.previewResult}>
              <span className={styles.resultMark} aria-hidden="true">
                !
              </span>
              <div>
                <strong>Regression found</strong>
                <p>One scenario changed beyond the expected noise margin.</p>
              </div>
              <span className={styles.blockedLabel}>Release blocked</span>
            </div>
          </TabsContent>
          <TabsContent value="trace" className={styles.previewPanel}>
            <div className={styles.traceHeader}>
              <span>SCENARIO / REFUND-1842</span>
              <span>3 EVENTS</span>
            </div>
            <ol className={styles.traceList}>
              {TRACE_STEPS.map((step) => (
                <li key={step.index} className={styles.traceStep}>
                  <span className={styles.traceIndex}>{step.index}</span>
                  <span className={styles.traceRail} aria-hidden="true" />
                  <span className={styles.traceCopy}>
                    <span className={styles.traceKind}>{step.kind}</span>
                    <span className={styles.traceValue}>{step.value}</span>
                  </span>
                  <span className={styles.traceState}>{step.state}</span>
                </li>
              ))}
            </ol>
            <p className={styles.traceNote}>Tool responses are replayed from the fake world.</p>
          </TabsContent>
          <TabsContent value="gate" className={styles.previewPanel}>
            <div className={styles.gateReport}>
              <div className={styles.gateReportTop}>
                <span>REQUIRED CHECK</span>
                <span>EXIT CODE 1</span>
              </div>
              <div className={styles.gateDecision}>
                <span className={styles.gateDecisionMark} aria-hidden="true">
                  !
                </span>
                <div>
                  <strong>Release blocked</strong>
                  <p>1 regression across 4 scenarios</p>
                </div>
              </div>
              <div className={styles.gateArtifacts}>
                <span>REPORTS WRITTEN</span>
                <span>markdown</span>
                <span>junit.xml</span>
                <span>report.json</span>
              </div>
            </div>
          </TabsContent>
        </Tabs>
      </div>
      <div className={styles.previewFoot}>
        <span>DETERMINISTIC REPLAY</span>
        <span>FAKE TOOLS · ISOLATED EXECUTION</span>
      </div>
    </section>
  );
}

function SectionArrow() {
  return (
    <span className={styles.sectionArrow} aria-hidden="true">
      <ArrowIcon />
    </span>
  );
}

function VerdictTicker() {
  return (
    <section className={styles.tickerBand} aria-label="Verdict outcomes">
      <p className="bv-visually-hidden">
        Four possible outcomes: pass, regression, flaky and improved.
      </p>
      <p className={styles.tickerLabel}>Four outcomes, clearly explained</p>
      <div className={styles.tickerViewport}>
        <ul className={styles.tickerList} data-reveal>
          {VERDICT_GUIDE.map((item) => (
            <li key={item.verdict} className={styles.tickerItem}>
              <span className={`${styles.tickerVerdict} ${styles[`verdict_${item.verdict}`]}`}>
                {item.label}
              </span>
              <span className={styles.tickerDescription}>{item.description}</span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function StatsBand() {
  return (
    <section className={styles.statsBand} aria-label="Benchmark results">
      <div className={styles.statsIntro}>
        <p>Planted-regression benchmark</p>
        <p>Deterministic example agents · not live LLM traffic</p>
      </div>
      <div className={styles.statsGrid} data-reveal>
        {STATS.map((stat) => (
          <div key={stat.label} className={styles.stat}>
            <span className={styles.statValue}>{stat.value}</span>
            <span className={styles.statLabel}>{stat.label}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

function MenuIcon({ open }: { open: boolean }) {
  return (
    <svg viewBox="0 0 20 20" width="18" height="18" fill="none" aria-hidden="true">
      {open ? (
        <path d="m5 5 10 10M15 5 5 15" stroke="currentColor" strokeWidth="1.5" />
      ) : (
        <path d="M3 5.5h14M3 10h14M3 14.5h14" stroke="currentColor" strokeWidth="1.5" />
      )}
    </svg>
  );
}

export function LandingPage() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const pageRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const page = pageRef.current;
    if (!page) return;

    const targets = Array.from(page.querySelectorAll<HTMLElement>("[data-reveal]"));
    if (
      typeof IntersectionObserver === "undefined" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      targets.forEach((target) => target.setAttribute("data-visible", "true"));
      return;
    }

    const observer = new IntersectionObserver(
      (entries, currentObserver) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.setAttribute("data-visible", "true");
          currentObserver.unobserve(entry.target);
        });
      },
      { rootMargin: "0px 0px -48px 0px", threshold: 0.12 },
    );
    targets.forEach((target) => observer.observe(target));

    return () => observer.disconnect();
  }, []);

  return (
    <div className={styles.page} ref={pageRef}>
      <ConsoleBackdrop variant="hero" />
      <a className={styles.skipLink} href="#main-content">
        Skip to content
      </a>
      <header className={styles.header}>
        <Link to="/" className={styles.brand} aria-label="Blackvariant home">
          <Wordmark />
        </Link>
        <nav
          className={styles.nav}
          id="main-navigation"
          aria-label="Main navigation"
          data-open={mobileNavOpen}
        >
          <a href="#product" onClick={() => setMobileNavOpen(false)}>
            Product
          </a>
          <a href="#workflow" onClick={() => setMobileNavOpen(false)}>
            How it works
          </a>
          <a href="#engineering" onClick={() => setMobileNavOpen(false)}>
            Engineering
          </a>
          <a
            href="https://github.com/lakshysingh156/BlackVariant"
            target="_blank"
            rel="noreferrer"
            onClick={() => setMobileNavOpen(false)}
          >
            GitHub <span aria-hidden="true">↗</span>
          </a>
        </nav>
        <div className={styles.headerActions}>
          <ThemeToggle />
          <Link to="/login" className={styles.signInLink}>
            Sign in
          </Link>
          <Link to="/signup" className={styles.headerCta}>
            Get started <ArrowIcon />
          </Link>
        </div>
        <button
          type="button"
          className={styles.mobileNavToggle}
          aria-label={mobileNavOpen ? "Close navigation" : "Open navigation"}
          aria-controls="main-navigation"
          aria-expanded={mobileNavOpen}
          onClick={() => setMobileNavOpen((open) => !open)}
        >
          <MenuIcon open={mobileNavOpen} />
        </button>
      </header>

      <main id="main-content">
        <section className={styles.hero} aria-labelledby="hero-title">
          <div className={styles.heroCopy} data-reveal>
            <p className={styles.eyebrow}>
              <span className={styles.eyebrowMark} aria-hidden="true" />
              Open-source · agent regression testing
            </p>
            <h1 id="hero-title">
              Ship the change.
              <br />
              <span className={styles.heroTitleAccent}>See what breaks.</span>
            </h1>
            <p className={styles.heroDescription}>
              Replay agent behavior against a new prompt, model, or tool. Find the regression before
              it reaches production.
            </p>
            <div className={styles.heroActions}>
              <Link to="/signup" className={styles.primaryButton}>
                Create a workspace <ArrowIcon />
              </Link>
              <a
                href="https://github.com/lakshysingh156/BlackVariant"
                target="_blank"
                rel="noreferrer"
                className={styles.secondaryButton}
              >
                View source <span aria-hidden="true">↗</span>
              </a>
            </div>
            <p className={styles.heroFootnote}>
              <span className={styles.safeDot} aria-hidden="true" />
              Replays run locally. No live side effects.
            </p>
            <dl className={styles.heroChips} aria-label="How replays are handled">
              <div className={styles.heroChip}>
                <dt>Storage</dt>
                <dd>Traces redacted before they leave your runner</dd>
              </div>
              <div className={styles.heroChip}>
                <dt>Runtime</dt>
                <dd>Write tools resolve to fakes or the replay fails closed</dd>
              </div>
              <div className={styles.heroChip}>
                <dt>Verdict</dt>
                <dd>5 repeats per scenario, noise-aware decision rule</dd>
              </div>
            </dl>
          </div>
          <div className={styles.heroPreview} data-reveal>
            <ReplayPreview />
          </div>
        </section>

        <VerdictTicker />

        <StatsBand />

        <section className={styles.stackBand} aria-label="Built with" data-reveal>
          <p>Built with a production-minded stack</p>
          <ul>
            {STACK.map((technology) => (
              <li key={technology}>{technology}</li>
            ))}
          </ul>
        </section>

        <section className={styles.workflow} id="workflow" aria-labelledby="workflow-title">
          <div className={styles.sectionIntro} data-reveal>
            <p className={styles.eyebrow}>
              <span className={styles.eyebrowMark} aria-hidden="true" />A clearer release signal
            </p>
            <h2 id="workflow-title">
              Test what your agent does,
              <br />
              not just what its code looks like.
            </h2>
            <p>
              Keep your existing agent and tools. Blackvariant captures behavior, replays it in a
              controlled world, and gives your team a verdict it can act on.
            </p>
          </div>
          <div className={styles.workflowGrid}>
            <article className={styles.workflowCard} data-reveal>
              <span className={styles.stepNumber}>01</span>
              <div className={styles.stepGraphic} aria-hidden="true">
                <span className={styles.codeLine}>
                  <i /> user → agent
                </span>
                <span className={styles.codeLine}>
                  <i /> tool call → result
                </span>
                <span className={styles.codeLine}>
                  <i /> response recorded
                </span>
              </div>
              <div className={styles.stepCopy}>
                <h3>Capture real behavior</h3>
                <p>
                  Record agent runs and turn important flows into versioned YAML scenarios with
                  explicit checks.
                </p>
                <SectionArrow />
              </div>
            </article>
            <article className={styles.workflowCard} data-reveal>
              <span className={styles.stepNumber}>02</span>
              <div className={styles.stepGraphic} aria-hidden="true">
                <span className={styles.replayNode}>baseline</span>
                <span className={styles.replayConnector} />
                <span className={styles.replayNode}>candidate</span>
                <span className={styles.repeatBadge}>× 5</span>
              </div>
              <div className={styles.stepCopy}>
                <h3>Replay in fake worlds</h3>
                <p>
                  Compare a proposed change with controlled fake tools, then repeat runs to tell a
                  genuine shift from flaky behavior.
                </p>
                <SectionArrow />
              </div>
            </article>
            <article className={styles.workflowCard} data-reveal>
              <span className={styles.stepNumber}>03</span>
              <div className={styles.stepGraphic} aria-hidden="true">
                <span className={styles.gateLine}>
                  <i /> pass
                </span>
                <span className={styles.gateLine}>
                  <i /> flaky · quarantined
                </span>
                <span className={`${styles.gateLine} ${styles.gateFailure}`}>
                  <i /> regression · block
                </span>
              </div>
              <div className={styles.stepCopy}>
                <h3>Gate on evidence</h3>
                <p>
                  Add the CLI to CI. Publish Markdown, JSON, JUnit XML, or CSV reports and block
                  only on a regression.
                </p>
                <SectionArrow />
              </div>
            </article>
          </div>
        </section>

        <section className={styles.safety} id="product" aria-labelledby="safety-title">
          <div className={styles.safetyCopy} data-reveal>
            <p className={styles.eyebrow}>
              <span className={styles.eyebrowMark} aria-hidden="true" />
              Safety is part of the design
            </p>
            <h2 id="safety-title">A test environment that cannot call production.</h2>
            <p>
              Replay stays in your process or CI runner. Write-classified tools must resolve to a
              fake; if a real implementation is reachable, the replay fails closed.
            </p>
            <Link to="/overview" className={styles.textLink}>
              See the console <ArrowIcon />
            </Link>
          </div>
          <div className={styles.boundary} aria-label="Execution boundary" data-reveal>
            <div className={styles.boundaryColumn}>
              <span className={styles.boundaryLabel}>Your process / CI</span>
              <div className={styles.boundaryNode}>
                <span className={styles.nodeSymbol}>01</span>
                <span>Agent under test</span>
              </div>
              <div className={styles.boundaryNode}>
                <span className={styles.nodeSymbol}>02</span>
                <span>Fake tool world</span>
              </div>
              <div className={styles.boundaryNote}>
                <span className={styles.safeDot} aria-hidden="true" />
                Replay executes here
              </div>
            </div>
            <div className={styles.boundaryDivider} aria-hidden="true">
              <span>trace evidence only</span>
              <span className={styles.dividerLine} />
            </div>
            <div className={styles.boundaryColumn}>
              <span className={styles.boundaryLabel}>Blackvariant server</span>
              <div className={styles.serverNode}>
                <span className={styles.nodeSymbol}>03</span>
                <span>Validate · store · analyze</span>
              </div>
              <p className={styles.serverNote}>
                The server never imports or executes your agent code.
              </p>
            </div>
          </div>
        </section>

        <section
          className={styles.engineering}
          id="engineering"
          aria-labelledby="engineering-title"
        >
          <div className={styles.engineeringHead} data-reveal>
            <p className={styles.eyebrow}>
              <span className={styles.eyebrowMark} aria-hidden="true" />
              The engineering behind the product
            </p>
            <h2 id="engineering-title">Thoughtful systems, end to end.</h2>
          </div>
          <div className={styles.engineeringGrid}>
            <article data-reveal>
              <span className={styles.engineeringIndex}>01 / Reliability</span>
              <h3>Verdicts with statistical context</h3>
              <p>
                Repeated scenario runs distinguish regressions from noise; flaky baselines are
                quarantined instead of treated as release blockers.
              </p>
            </article>
            <article data-reveal>
              <span className={styles.engineeringIndex}>02 / Security</span>
              <h3>Built around clear boundaries</h3>
              <p>
                Redacted traces, role-based access, hashed API keys, CSRF-protected sessions, and
                encrypted provider secrets.
              </p>
            </article>
            <article data-reveal>
              <span className={styles.engineeringIndex}>03 / Delivery</span>
              <h3>Useful from laptop to CI</h3>
              <p>
                A Python CLI, typed API, PostgreSQL-backed service, and React console work together
                as one release-confidence workflow.
              </p>
            </article>
          </div>
          <div className={styles.skillLine} data-reveal>
            <span>Engineering skills</span>
            <ul>
              <li>API design</li>
              <li>Database modeling</li>
              <li>RBAC</li>
              <li>Security controls</li>
              <li>Accessible UI</li>
              <li>CI / CD</li>
              <li>Statistical testing</li>
              <li>Containerization</li>
            </ul>
          </div>
        </section>

        <section className={styles.finalCta} aria-labelledby="final-title" data-reveal>
          <p className={styles.eyebrow}>
            <span className={styles.eyebrowMark} aria-hidden="true" />
            Make the next change with confidence
          </p>
          <h2 id="final-title">See the evidence for yourself.</h2>
          <p>Create a private workspace or explore the source on GitHub.</p>
          <div className={styles.finalActions}>
            <Link to="/signup" className={styles.primaryButton}>
              Get started <ArrowIcon />
            </Link>
            <a
              href="https://github.com/lakshysingh156/BlackVariant"
              target="_blank"
              rel="noreferrer"
              className={styles.secondaryButton}
            >
              Read the source <span aria-hidden="true">↗</span>
            </a>
          </div>
        </section>
      </main>

      <footer className={styles.footer}>
        <Link to="/" className={styles.brand} aria-label="Blackvariant home">
          <Wordmark />
        </Link>
        <p>Deterministic replay and regression testing for AI agents.</p>
        <div className={styles.footerLinks}>
          <a href="https://github.com/lakshysingh156/BlackVariant" target="_blank" rel="noreferrer">
            GitHub
          </a>
          <a
            href="https://github.com/lakshysingh156/BlackVariant/blob/main/SECURITY.md"
            target="_blank"
            rel="noreferrer"
          >
            Security
          </a>
          <Link to="/login">Console sign in</Link>
        </div>
      </footer>
    </div>
  );
}
