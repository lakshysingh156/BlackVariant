import { useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import { Button, Field, Input, ThemeToggle, Wordmark } from "../design";
import { useAuth } from "../lib/auth";
import styles from "./ConnectScreen.module.css";

function connectErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.detail;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "Could not connect. Try again.";
}

export function ConnectScreen() {
  const { connect } = useAuth();
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await connect(key);
    } catch (caught) {
      setError(connectErrorMessage(caught));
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
        <section className={styles.panel} aria-labelledby="connect-title">
          <h1 id="connect-title" className={styles.title}>
            Connect your project
          </h1>
          <p className={styles.copy}>
            Paste a project API key to view runs. Create one on the server with{" "}
            <code className={styles.inlineCode}>bv keys create &lt;project-id&gt;</code>.
          </p>
          <form className={styles.form} onSubmit={(event) => void handleSubmit(event)} noValidate>
            <Field
              label="Project API key"
              hint="Stored in this browser tab only."
              error={error ?? undefined}
            >
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  value={key}
                  onChange={(event) => {
                    setKey(event.target.value);
                    if (error !== null) setError(null);
                  }}
                  placeholder="bv_…"
                  autoComplete="off"
                  spellCheck={false}
                  autoFocus
                  aria-describedby={describedBy}
                  aria-invalid={invalid}
                  className="bv-mono"
                />
              )}
            </Field>
            <div className={styles.actions}>
              <Button type="submit" variant="primary" loading={busy}>
                {busy ? "Checking key" : "Connect"}
              </Button>
            </div>
          </form>
        </section>
      </main>
    </div>
  );
}
