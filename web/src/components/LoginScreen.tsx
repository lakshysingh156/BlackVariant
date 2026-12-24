import { useId, useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import { Button, Field, Input, ThemeToggle, Wordmark } from "../design";
import { useAuth } from "../lib/auth";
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

export function LoginScreen() {
  const { signIn, sessionExpired, bootstrapError, retryBootstrap } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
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
      <header className={styles.header}>
        <Wordmark />
        <ThemeToggle />
      </header>
      <main className={styles.main}>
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

          <p className={styles.footnote}>
            Agents and CI use project API keys with the CLI, not this screen. Console sessions are
            kept in an HttpOnly cookie, never in browser storage.
          </p>
        </section>
      </main>
    </div>
  );
}
