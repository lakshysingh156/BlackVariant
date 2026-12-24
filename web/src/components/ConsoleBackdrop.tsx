import styles from "./ConsoleBackdrop.module.css";

/**
 * Ambient console backdrop: a dot matrix that fades down the page and a soft
 * top accent wash. Built from inline SVG surfaces so the CSS guard against
 * gradients, shadows and blur stays intact.
 */
export function ConsoleBackdrop() {
  return (
    <div className={styles.backdrop} aria-hidden="true">
      <svg className={styles.glow} viewBox="0 0 1200 640" preserveAspectRatio="none">
        <defs>
          <radialGradient id="bv-backdrop-glow" cx="50%" cy="0%" r="78%">
            <stop offset="0%" stopColor="var(--bv-accent)" stopOpacity="0.2" />
            <stop offset="48%" stopColor="var(--bv-accent)" stopOpacity="0.07" />
            <stop offset="100%" stopColor="var(--bv-accent)" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect width="1200" height="640" fill="url(#bv-backdrop-glow)" />
      </svg>
      <svg className={styles.dots}>
        <defs>
          <pattern id="bv-backdrop-dots" width="22" height="22" patternUnits="userSpaceOnUse">
            <circle cx="1" cy="1" r="1" fill="var(--bv-grid-dot)" />
          </pattern>
          <linearGradient id="bv-backdrop-dots-fade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity="0.95" />
            <stop offset="45%" stopColor="#fff" stopOpacity="0.32" />
            <stop offset="100%" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
          <mask id="bv-backdrop-dots-mask">
            <rect width="100%" height="100%" fill="url(#bv-backdrop-dots-fade)" />
          </mask>
        </defs>
        <rect
          width="100%"
          height="100%"
          fill="url(#bv-backdrop-dots)"
          mask="url(#bv-backdrop-dots-mask)"
        />
      </svg>
    </div>
  );
}
