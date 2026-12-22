import type { HTMLAttributes, ReactNode } from "react";

import { cx } from "../lib/cx";
import styles from "./Badge.module.css";

export type BadgeTone = "neutral" | "accent" | "success" | "warning" | "danger";

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
  dot?: boolean;
  mono?: boolean;
  children: ReactNode;
}

export function Badge({
  tone = "neutral",
  dot = false,
  mono = false,
  className,
  children,
  ...rest
}: BadgeProps) {
  return (
    <span
      className={cx(styles.badge, styles[tone], dot && styles.dot, mono && styles.mono, className)}
      {...rest}
    >
      {dot ? <span className={styles.dotMark} aria-hidden="true" /> : null}
      {children}
    </span>
  );
}
