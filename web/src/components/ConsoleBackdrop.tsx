import styles from "./ConsoleBackdrop.module.css";

const LOG_ROWS = Array.from({ length: 34 }, (_, index) => ({
  x: 54 + ((index * 97) % 540),
  y: 58 + index * 20,
  width: 120 + ((index * 71) % 480),
  detail: 26 + ((index * 19) % 112),
  alert: index % 9 === 3,
}));

const SIGNAL_BARS = [18, 30, 22, 38, 26, 48, 34, 62, 42, 72, 50, 88, 59, 44, 71, 96, 63, 40];

export function ConsoleBackdrop({ variant = "ambient" }: { variant?: "ambient" | "hero" }) {
  const className =
    variant === "hero" ? `${styles.backdrop} ${styles.heroBackdrop}` : styles.backdrop;

  return (
    <div className={className} aria-hidden="true" data-testid="console-backdrop">
      <svg className={styles.glow} viewBox="0 0 1200 640" preserveAspectRatio="none">
        <defs>
          <radialGradient id="bv-backdrop-glow" cx="70%" cy="20%" r="80%">
            <stop offset="0%" stopColor="var(--bv-accent)" stopOpacity="0.11" />
            <stop offset="58%" stopColor="var(--bv-accent)" stopOpacity="0.025" />
            <stop offset="100%" stopColor="var(--bv-accent)" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect width="1200" height="640" fill="url(#bv-backdrop-glow)" />
      </svg>
      <svg className={styles.dots} viewBox="0 0 1200 760" preserveAspectRatio="xMidYMid slice">
        <defs>
          <pattern id="bv-backdrop-dots" width="22" height="22" patternUnits="userSpaceOnUse">
            <circle cx="1" cy="1" r="1" fill="var(--bv-grid-dot)" />
          </pattern>
          <linearGradient id="bv-backdrop-dots-fade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity="0.92" />
            <stop offset="45%" stopColor="#fff" stopOpacity="0.3" />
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
      <svg
        className={styles.signalField}
        viewBox="0 0 1440 760"
        preserveAspectRatio="xMidYMid slice"
      >
        <defs>
          <linearGradient id="bv-log-fade" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#fff" stopOpacity="0.02" />
            <stop offset="34%" stopColor="#fff" stopOpacity="0.12" />
            <stop offset="72%" stopColor="#fff" stopOpacity="0.92" />
            <stop offset="100%" stopColor="#fff" stopOpacity="0.7" />
          </linearGradient>
          <mask id="bv-log-mask">
            <rect width="1440" height="760" fill="url(#bv-log-fade)" />
          </mask>
          <pattern id="bv-signal-grid" width="24" height="24" patternUnits="userSpaceOnUse">
            <circle cx="1" cy="1" r="0.9" fill="var(--bv-grid-dot)" />
          </pattern>
        </defs>
        <rect width="1440" height="760" fill="url(#bv-signal-grid)" opacity="0.52" />
        <g mask="url(#bv-log-mask)">
          {LOG_ROWS.map((row, index) => (
            <g
              key={row.y}
              className={row.alert ? `${styles.logRow} ${styles.logRowAlert}` : styles.logRow}
              style={{ animationDelay: `${index * -0.41}s` }}
            >
              <circle
                cx={row.x - 12}
                cy={row.y + 1}
                r="2"
                fill={row.alert ? "var(--bv-danger)" : "var(--bv-accent)"}
              />
              <rect
                x={row.x}
                y={row.y}
                width={row.width}
                height="2"
                rx="1"
                fill={row.alert ? "var(--bv-danger)" : "var(--bv-fg)"}
              />
              <rect
                x={row.x + row.width + 10}
                y={row.y}
                width={row.detail}
                height="2"
                rx="1"
                fill="var(--bv-fg)"
                opacity="0.45"
              />
              <rect
                x={row.x + row.width + row.detail + 22}
                y={row.y}
                width="18"
                height="2"
                rx="1"
                fill="var(--bv-fg)"
                opacity="0.22"
              />
            </g>
          ))}
        </g>
        <g className={styles.signalGraph}>
          <path
            d="M806 492h80l22-17 18 31 25-8 22-44 20 24 24-9 22 5 24-29 17 42 23-5 20-23 23 10 18-14 17 7 22-38 19 43 23-10 18-13 29 6"
            fill="none"
            stroke="var(--bv-fg)"
            strokeWidth="1.5"
            opacity="0.72"
          />
          <path
            d="M806 516h585"
            fill="none"
            stroke="var(--bv-border-strong)"
            strokeWidth="1"
            strokeDasharray="2 8"
          />
          {SIGNAL_BARS.map((height, index) => (
            <rect
              key={index}
              x={890 + index * 24}
              y={694 - height}
              width="8"
              height={height}
              rx="1"
              fill={index === 11 || index === 15 ? "var(--bv-danger)" : "var(--bv-fg)"}
              opacity={index === 11 || index === 15 ? "0.68" : "0.23"}
            />
          ))}
          <g className={styles.anomalyMark}>
            <rect
              x="1124"
              y="312"
              width="150"
              height="106"
              fill="var(--bv-danger-soft)"
              opacity="0.48"
            />
            <rect
              x="1140"
              y="329"
              width="118"
              height="72"
              fill="none"
              stroke="var(--bv-danger)"
              strokeWidth="1"
              strokeDasharray="3 5"
              opacity="0.75"
            />
            <path
              d="M1132 346h18m-18 0v18m134-18h18m0 0v18m-152 37h18m-18 0v-18m134 18h18m0 0v-18"
              fill="none"
              stroke="var(--bv-danger)"
              strokeWidth="1.5"
              opacity="0.9"
            />
          </g>
        </g>
        <path
          className={styles.scanner}
          d="M980 0v760"
          fill="none"
          stroke="var(--bv-danger)"
          strokeWidth="1"
        />
      </svg>
    </div>
  );
}
