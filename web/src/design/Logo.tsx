import { cx } from "../lib/cx";
import styles from "./Logo.module.css";

export interface LogoMarkProps {
  size?: number;
  className?: string;
}

/**
 * The BlackVariant mark: a rounded frame split into two halves. The solid
 * half is the baseline run, the outlined half is the variant under test.
 */
export function LogoMark({ size = 18, className }: LogoMarkProps) {
  return (
    <svg
      className={cx(styles.mark, className)}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <rect
        x="2.8"
        y="2.8"
        width="18.4"
        height="18.4"
        rx="5"
        stroke="currentColor"
        strokeWidth="1.8"
      />
      <path
        d="M12 2.8h4.2a5 5 0 0 1 5 5v8.4a5 5 0 0 1-5 5H12V2.8Z"
        fill="currentColor"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function Wordmark({ muted = false }: { muted?: boolean }) {
  return (
    <span className={styles.wordmark}>
      <LogoMark />
      <span>
        Black<span className={muted ? styles.wordmarkMuted : undefined}>variant</span>
      </span>
    </span>
  );
}
