import { cx } from "../lib/cx";
import styles from "./Logo.module.css";

export interface LogoMarkProps {
  size?: number;
  className?: string;
}

/**
 * The BlackVariant mark: two overlapping rounded tiles. The outlined tile is
 * the baseline run, the solid tile is the variant under test.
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
        x="2.4"
        y="2.4"
        width="13.2"
        height="13.2"
        rx="4"
        stroke="currentColor"
        strokeOpacity="0.55"
        strokeWidth="1.7"
      />
      <rect x="8.4" y="8.4" width="13.2" height="13.2" rx="4" fill="currentColor" />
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
