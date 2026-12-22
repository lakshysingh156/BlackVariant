import { useId, type InputHTMLAttributes, type ReactNode } from "react";

import { cx } from "../lib/cx";
import styles from "./Input.module.css";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  inputSize?: "sm" | "md" | "lg";
  leading?: ReactNode;
}

export function Input({ inputSize = "md", leading, className, ...rest }: InputProps) {
  const input = (
    <input
      className={cx(styles.input, inputSize !== "md" && styles[inputSize], className)}
      {...rest}
    />
  );
  if (!leading) {
    return input;
  }
  return (
    <div className={styles.withPrefix}>
      <span className={styles.prefix} aria-hidden="true">
        {leading}
      </span>
      {input}
    </div>
  );
}

export interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
  required?: boolean;
  children: (props: { id: string; describedBy?: string; invalid: boolean }) => ReactNode;
}

export function Field({ label, hint, error, required = false, children }: FieldProps) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;
  return (
    <div className={styles.field}>
      <label className={styles.label} htmlFor={id}>
        {label}
        {required ? <span aria-hidden="true"> *</span> : null}
      </label>
      {children({ id, describedBy, invalid: Boolean(error) })}
      {hint ? (
        <span className={styles.hint} id={hintId}>
          {hint}
        </span>
      ) : null}
      {error ? (
        <span className={styles.error} id={errorId} role="alert">
          {error}
        </span>
      ) : null}
    </div>
  );
}
