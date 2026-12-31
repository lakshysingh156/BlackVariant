import { useId, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "react-router-dom";

import { fetchOAuthProviders } from "../api/auth";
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

function oauthErrorMessage(code: string | null, signup: boolean): string | null {
  switch (code) {
    case "account_not_found":
      return "No Blackvariant account matches this verified email. Ask a project owner to provision your account.";
    case "signup_disabled":
      return "New accounts are not enabled for this installation. Ask the owner for access.";
    case "identity_conflict":
      return "This sign-in provider is already linked to another account. Contact your workspace owner.";
    case "invalid_state":
      return signup
        ? "This account creation attempt expired or could not be verified. Please try again."
        : "This sign-in attempt expired or could not be verified. Please try again.";
    case "cancelled":
      return signup ? "Account creation was cancelled." : "Sign-in was cancelled.";
    case "provider_unavailable":
      return signup
        ? "That account creation provider is not configured for this installation."
        : "That sign-in provider is not configured for this installation.";
    case "provider_failed":
      return signup
        ? "The provider could not complete account creation. Please try again."
        : "The provider could not complete sign-in. Please try again.";
    case "rate_limited":
      return signup
        ? "Too many account creation attempts. Wait a few minutes, then try again."
        : "Too many sign-in attempts. Wait a few minutes, then try again.";
    case "temporarily_unavailable":
      return signup
        ? "Account creation is temporarily unavailable. Please try again shortly."
        : "Sign-in is temporarily unavailable. Please try again shortly.";
    default:
      return code === null ? null : "Sign-in could not be completed. Please try again.";
  }
}

const PITCH_POINTS = [
  "Replay recorded runs with fake tools, so write-classified calls never reach real systems.",
  "Repeat each scenario for a statistical verdict: pass, regression, flaky or improved.",
  "Gate pull requests on behaviour, with reports in markdown, JSON, JUnit XML and CSV.",
];

export function LoginScreen() {
  const location = useLocation();
  const { pathname } = location;
  const isAccessRequest = pathname === "/signup";
  const providersQuery = useQuery({
    queryKey: ["oauth-providers"],
    queryFn: ({ signal }) => fetchOAuthProviders(signal),
    staleTime: 60_000,
  });
  const { signIn, sessionExpired, bootstrapError, retryBootstrap } = useAuth();
  const canCreateAccount =
    providersQuery.data?.signup_enabled === true &&
    (providersQuery.data.google || providersQuery.data.github);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [terminalTab, setTerminalTab] = useState<"compare" | "ci" | "guard">("compare");
  const formErrorId = useId();
  const providerNoticeId = useId();
  const oauthErrorCode = new URLSearchParams(location.search).get("auth_error");
  const oauthError = oauthErrorMessage(oauthErrorCode, isAccessRequest);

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
        <Link to="/" className={styles.brandLink} aria-label="Blackvariant home">
          <Wordmark />
        </Link>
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
            <dl className={styles.pitchChips} aria-label="How replays are handled">
              <div className={styles.pitchChip}>
                <dt>Storage</dt>
                <dd>Traces redacted before upload</dd>
              </div>
              <div className={styles.pitchChip}>
                <dt>Runtime</dt>
                <dd>Fake tools or fail closed</dd>
              </div>
              <div className={styles.pitchChip}>
                <dt>Session</dt>
                <dd>HttpOnly cookie, never browser storage</dd>
              </div>
            </dl>
          </section>

          <section className={styles.panel} aria-labelledby="login-title">
            <p className={styles.eyebrow}>{isAccessRequest ? "Workspace access" : "Console"}</p>
            <h1 id="login-title" className={styles.title}>
              {isAccessRequest
                ? providersQuery.isPending || canCreateAccount
                  ? "Create your account"
                  : "Request workspace access"
                : "Sign in to Blackvariant"}
            </h1>
            <p className={styles.copy}>
              {isAccessRequest
                ? canCreateAccount
                  ? "Create a private workspace with a verified Google or GitHub account."
                  : "Blackvariant access is managed by workspace owners. Ask your project owner to add your email."
                : "Review replay runs, scenario history and release verdicts for your project."}
            </p>

            {oauthError ? (
              <p className={styles.notice} role="alert">
                {oauthError}
              </p>
            ) : null}

            {!isAccessRequest && sessionExpired ? (
              <p className={styles.notice} role="status">
                Your session ended. Sign in again to continue.
              </p>
            ) : null}

            {!isAccessRequest && bootstrapError ? (
              <div className={styles.bootstrapError} role="alert">
                <p>{bootstrapError}</p>
                <Button size="sm" variant="secondary" onClick={retryBootstrap}>
                  Try again
                </Button>
              </div>
            ) : null}

            <>
              <div className={styles.providers} aria-label="Other sign-in options">
                {(["google", "github"] as const).map((provider) => {
                  const available = providersQuery.data?.[provider] === true;
                  const canUseProvider =
                    available && (!isAccessRequest || providersQuery.data?.signup_enabled === true);
                  const label = provider === "google" ? "Google" : "GitHub";
                  const Icon = provider === "google" ? GoogleIcon : GitHubIcon;
                  return canUseProvider ? (
                    <a
                      key={provider}
                      className={styles.providerButton}
                      href={`/v1/auth/oauth/${provider}/authorize?intent=${isAccessRequest ? "signup" : "login"}`}
                      aria-describedby={providerNoticeId}
                    >
                      <Icon />
                      Continue with {label}
                    </a>
                  ) : (
                    <button
                      key={provider}
                      type="button"
                      className={styles.providerButton}
                      disabled
                      aria-describedby={providerNoticeId}
                      title={`${label} ${isAccessRequest ? "account creation" : "sign-in"} is not available for this server.`}
                    >
                      <Icon />
                      Continue with {label}
                    </button>
                  );
                })}
              </div>
              <p id={providerNoticeId} className={styles.providerNotice}>
                {providersQuery.isPending
                  ? "Checking available sign-in providers…"
                  : providersQuery.isError
                    ? isAccessRequest
                      ? "Could not confirm account creation options. Try again shortly or ask a workspace owner for access."
                      : "Could not load provider availability. Email sign-in is still available."
                    : isAccessRequest
                      ? providersQuery.data?.signup_enabled &&
                        (providersQuery.data.google || providersQuery.data.github)
                        ? "Your workspace is private. Only you will have access until you invite members."
                        : "Account creation is not configured here. Ask a workspace owner for access."
                      : providersQuery.data?.google || providersQuery.data?.github
                        ? "Only providers configured by your workspace are enabled."
                        : "Google and GitHub sign-in aren’t configured for this server."}
              </p>
              {isAccessRequest ? (
                <div className={styles.accessRequest}>
                  {providersQuery.isError ? (
                    <Button
                      size="sm"
                      variant="secondary"
                      loading={providersQuery.isFetching}
                      onClick={() => void providersQuery.refetch()}
                    >
                      Retry provider check
                    </Button>
                  ) : null}
                  <Link to="/login" className={styles.returnLink}>
                    Back to sign in
                  </Link>
                </div>
              ) : (
                <>
                  <div className={styles.divider}>
                    <span>or continue with email</span>
                  </div>
                  <form
                    className={styles.form}
                    onSubmit={(event) => void handleSubmit(event)}
                    noValidate
                  >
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

                  <p className={styles.accessPrompt}>
                    Need an account? <Link to="/signup">Sign up</Link>
                  </p>
                </>
              )}
            </>

            {!isAccessRequest ? (
              <p className={styles.footnote}>
                Agents and CI use project API keys with the CLI, not this screen. Console sessions
                are kept in an HttpOnly cookie, never in browser storage.
              </p>
            ) : null}
          </section>
        </div>
      </main>
    </div>
  );
}

function GoogleIcon() {
  return (
    <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M21.35 12.23c0-.72-.06-1.42-.18-2.09H12v3.95h5.23a4.47 4.47 0 0 1-1.94 2.93v2.55h3.14c1.84-1.69 2.92-4.18 2.92-7.34Z"
      />
      <path
        fill="#34A853"
        d="M12 21.75c2.63 0 4.83-.87 6.44-2.36l-3.14-2.55c-.87.58-1.98.93-3.3.93-2.54 0-4.7-1.71-5.48-4.01H3.28v2.63A9.72 9.72 0 0 0 12 21.75Z"
      />
      <path
        fill="#FBBC05"
        d="M6.52 13.76a5.85 5.85 0 0 1 0-3.52V7.61H3.28a9.75 9.75 0 0 0 0 8.78l3.24-2.63Z"
      />
      <path
        fill="#EA4335"
        d="M12 6.23c1.43 0 2.71.49 3.72 1.46l2.79-2.79C16.82 3.31 14.63 2.25 12 2.25a9.72 9.72 0 0 0-8.72 5.36l3.24 2.63c.78-2.3 2.94-4.01 5.48-4.01Z"
      />
    </svg>
  );
}

function GitHubIcon() {
  return (
    <svg viewBox="0 0 24 24" width="17" height="17" fill="currentColor" aria-hidden="true">
      <path d="M12 .9a11.1 11.1 0 0 0-3.51 21.63c.55.1.76-.24.76-.53v-2.05c-3.1.68-3.76-1.31-3.76-1.31-.5-1.29-1.23-1.63-1.23-1.63-1.01-.7.08-.69.08-.69 1.12.08 1.71 1.15 1.71 1.15 1 .1.75 2.08 3.28 1.36.1-.73.39-1.23.7-1.51-2.47-.28-5.07-1.24-5.07-5.51 0-1.22.44-2.22 1.15-3-.12-.28-.5-1.43.11-2.98 0 0 .94-.3 3.06 1.15a10.62 10.62 0 0 1 5.57 0c2.12-1.45 3.06-1.15 3.06-1.15.61 1.55.23 2.7.11 2.98.72.78 1.15 1.78 1.15 3 0 4.28-2.6 5.23-5.08 5.5.4.35.75 1.02.75 2.06V22c0 .3.2.64.77.53A11.1 11.1 0 0 0 12 .9Z" />
    </svg>
  );
}
