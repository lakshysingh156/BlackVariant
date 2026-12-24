import { cx } from "../lib/cx";
import styles from "./Logo.module.css";

export interface LogoMarkProps {
  size?: number;
  className?: string;
}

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
      <path d="M12 2.5 21 8.15l-3.45 12.1h-11.1L3 8.15 12 2.5Z" fill="currentColor" />
      <path
        d="M8.25 7v10M8.6 7.4h4.15a2.1 2.1 0 0 1 0 4.2H8.6m0 0h4.75a2.2 2.2 0 1 1 0 4.4H8.6"
        stroke="var(--bv-bg)"
        strokeWidth="1.75"
        strokeLinecap="round"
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
