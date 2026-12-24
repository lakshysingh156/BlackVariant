import { useId, useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import { Button, CheckIcon, Field, Input, ThemeToggle, Wordmark } from "../design";
import { useAuth } from "../lib/auth";
import { ConsoleBackdrop } from "./ConsoleBackdrop";
import styles from "./LoginScreen.module.css";

function loginErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.detail;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "Could not sign in. Try again.";
}

const PITCH_POINTS = [
  "Replay recorded runs with fake tools, so write-classified calls never reach real systems.",
  "Repeat each scenario for a statistical verdict: pass, regression, flaky or improved.",
  "Gate pull requests on behaviour, with reports in markdown, JSON, JUnit XML and CSV.",
];

export function LoginScreen() {
  const {
    signIn,
    sessionExpired,
    bootstrapError,
    retryBootstrap,
    previewProject,
    resumeGuestPreview,
  } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [terminalTab, setTerminalTab] = useState<"compare" | "ci" | "guard">("compare");
  const formErrorId = useId();

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await signIn(email, password);
    } catch (caught) {
      setError(loginErrorMessage(caught));
      setBusy(false);
    }
  }

  return (
    <div className={styles.page}>
      <ConsoleBackdrop />
      <header className={styles.header}>
        <Wordmark />
        <ThemeToggle />
      </header>
      <main className={styles.main}>
        <div className={styles.layout}>
          <section className={styles.pitch} aria-label="About Blackvariant">
            <p className={styles.pitchEyebrow}>Regression testing for AI agents</p>
            <p className={styles.pitchTitle}>
              Know what your agent will break before you ship the change.
            </p>
            <p className={styles.pitchCopy}>
              Replay real runs against a prompt, model or tool change and block the pull request
              when behaviour breaks.
            </p>
            <ul className={styles.points}>
              {PITCH_POINTS.map((point) => (
                <li key={point} className={styles.point}>
                  <span className={styles.pointMark} aria-hidden="true">
                    <CheckIcon width={12} height={12} />
                  </span>
                  <span>{point}</span>
                </li>
              ))}
            </ul>
            <div className={styles.terminal}>
              <div className={styles.terminalBar}>
                <span className={styles.terminalDot} aria-hidden="true" />
                <span className={styles.terminalDot} aria-hidden="true" />
                <span className={styles.terminalDot} aria-hidden="true" />
                <span className={styles.terminalTitle}>replay · {terminalTab}</span>
                <div className={styles.terminalTabs} role="group" aria-label="CLI preview">
                  <button
                    type="button"
                    className={styles.terminalTab}
                    aria-pressed={terminalTab === "compare"}
                    onClick={() => setTerminalTab("compare")}
                  >
                    compare
                  </button>
                  <button
                    type="button"
                    className={styles.terminalTab}
                    aria-pressed={terminalTab === "ci"}
                    onClick={() => setTerminalTab("ci")}
                  >
                    ci
                  </button>
                  <button
                    type="button"
                    className={styles.terminalTab}
                    aria-pressed={terminalTab === "guard"}
                    onClick={() => setTerminalTab("guard")}
                  >
                    guard
                  </button>
                </div>
              </div>
              {terminalTab === "compare" ? (
                <pre className={styles.terminalBody}>
                  <span className={styles.prompt}>$</span> bv compare scenario.yaml \{"\n"}
                  {"  "}--baseline-agent pkg:baseline \{"\n"}
                  {"  "}--candidate-agent pkg:candidate{"\n\n"}
                  <span className={styles.verdict}>REGRESSION</span> refund_duplicate_guard{"\n"}
                  <span className={styles.muted}>3/5 baseline pass → 1/5 candidate pass</span>
                </pre>
              ) : terminalTab === "ci" ? (
                <pre className={styles.terminalBody}>
                  <span className={styles.prompt}>$</span> bv ci scenarios/ --markdown pr.md
                  {"\n\n"}
                  <span className={styles.verdictPass}>PASS</span> 19 scenarios ·{" "}
                  <span className={styles.verdict}>1 REGRESSION</span>
                  {"\n"}
                  <span className={styles.muted}>
                    PR comment updated · exit 1 (release blocked)
                  </span>
                </pre>
              ) : (
                <pre className={styles.terminalBody}>
                  <span className={styles.prompt}>$</span> bv benchmark{"\n\n"}
                  <span className={styles.verdictPass}>100%</span> detection (120/120 regressions)
                  {"\n"}
                  <span className={styles.muted}>0.0% false alarms · 0 real side effects</span>
                </pre>
              )}
            </div>
            <div className={styles.metricsStrip}>
              <span className={styles.metricItem}>
                <strong>240</strong> benchmark cases
              </span>
              <span className={styles.metricItem}>
                <strong>0</strong> live side effects
              </span>
              <span className={styles.metricItem}>
                <strong>4</strong> report formats
              </span>
            </div>
          </section>

          <section className={styles.panel} aria-labelledby="login-title">
            <p className={styles.eyebrow}>Console</p>
            <h1 id="login-title" className={styles.title}>
              Sign in to Blackvariant
            </h1>
            <p className={styles.copy}>
              Review replay runs, scenario history and release verdicts for your project.
            </p>

            {sessionExpired ? (
              <p className={styles.notice} role="status">
                Your session ended. Sign in again to continue.
              </p>
            ) : null}

            {bootstrapError ? (
              <div className={styles.bootstrapError} role="alert">
                <p>{bootstrapError}</p>
                <Button size="sm" variant="secondary" onClick={retryBootstrap}>
                  Try again
                </Button>
              </div>
            ) : null}

            <form className={styles.form} onSubmit={(event) => void handleSubmit(event)} noValidate>
              <Field label="Email">
                {({ id, describedBy, invalid }) => (
                  <Input
                    id={id}
                    inputSize="lg"
                    type="email"
                    value={email}
                    onChange={(event) => {
                      setEmail(event.target.value);
                      if (error !== null) setError(null);
                    }}
                    placeholder="you@company.com"
                    autoComplete="username"
                    autoFocus
                    aria-describedby={error ? formErrorId : describedBy}
                    aria-invalid={invalid || undefined}
                  />
                )}
              </Field>
              <Field label="Password">
                {({ id, describedBy, invalid }) => (
                  <Input
                    id={id}
                    inputSize="lg"
                    type="password"
                    value={password}
                    onChange={(event) => {
                      setPassword(event.target.value);
                      if (error !== null) setError(null);
                    }}
                    autoComplete="current-password"
                    aria-describedby={error ? formErrorId : describedBy}
                    aria-invalid={invalid || undefined}
                  />
                )}
              </Field>
              {error ? (
                <p id={formErrorId} className={styles.formError} role="alert">
                  {error}
                </p>
              ) : null}
              <div className={styles.actions}>
                <Button type="submit" variant="primary" size="lg" loading={busy}>
                  {busy ? "Signing in" : "Sign in"}
                </Button>
              </div>
            </form>

            {previewProject ? (
              <div className={styles.preview}>
                <p className={styles.previewCopy}>
                  No account needed to look around. The public project is open read-only.
                </p>
                <Button
                  type="button"
                  variant="secondary"
                  size="lg"
                  className={styles.previewButton}
                  onClick={resumeGuestPreview}
                >
                  Browse {previewProject.name} read-only
                </Button>
              </div>
            ) : null}

            <p className={styles.footnote}>
              Agents and CI use project API keys with the CLI, not this screen. Console sessions are
              kept in an HttpOnly cookie, never in browser storage.
            </p>
          </section>
        </div>
      </main>
    </div>
  );
}
