import { useEffect, useId, useRef } from "react";

import styles from "./ConsoleBackdrop.module.css";

const SIGNAL_MARKS = [
  { u: 0.135, v: 0.132, width: 18, phase: 0.4 },
  { u: 0.836, v: 0.036, width: 16, phase: 2.1 },
  { u: 0.796, v: 0.131, width: 14, phase: 3.8 },
  { u: 0.43, v: 0.236, width: 20, phase: 5.2 },
  { u: 0.711, v: 0.243, width: 15, phase: 1.3 },
  { u: 0.882, v: 0.296, width: 17, phase: 4.6 },
  { u: 0.265, v: 0.393, width: 13, phase: 0.9 },
  { u: 0.526, v: 0.502, width: 19, phase: 3.1 },
  { u: 0.921, v: 0.441, width: 16, phase: 5.8 },
  { u: 0.102, v: 0.552, width: 15, phase: 2.7 },
  { u: 0.351, v: 0.634, width: 14, phase: 4.2 },
] as const;

type Palette = {
  ink: string;
  accent: string;
};

function hash3(x: number, y: number, z: number, seed: number): number {
  let h =
    Math.imul(x, 374761393) ^
    Math.imul(y, 668265263) ^
    Math.imul(z, 1274126177) ^
    Math.imul(seed, 1442695041);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
}

function smooth(step: number): number {
  return step * step * (3 - 2 * step);
}

function mix(a: number, b: number, amount: number): number {
  return a + (b - a) * amount;
}

function noise3(x: number, y: number, z: number, seed: number): number {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const zi = Math.floor(z);
  const xf = smooth(x - xi);
  const yf = smooth(y - yi);
  const zf = smooth(z - zi);

  const x00 = mix(hash3(xi, yi, zi, seed), hash3(xi + 1, yi, zi, seed), xf);
  const x10 = mix(hash3(xi, yi + 1, zi, seed), hash3(xi + 1, yi + 1, zi, seed), xf);
  const x01 = mix(hash3(xi, yi, zi + 1, seed), hash3(xi + 1, yi, zi + 1, seed), xf);
  const x11 = mix(hash3(xi, yi + 1, zi + 1, seed), hash3(xi + 1, yi + 1, zi + 1, seed), xf);
  return mix(mix(x00, x10, yf), mix(x01, x11, yf), zf);
}

function fbm3(x: number, y: number, z: number, seed: number, octaves: number): number {
  let amplitude = 0.56;
  let frequency = 1;
  let total = 0;
  let norm = 0;
  for (let octave = 0; octave < octaves; octave += 1) {
    total += amplitude * noise3(x * frequency, y * frequency, z * frequency, seed + octave * 97);
    norm += amplitude;
    amplitude *= 0.5;
    frequency *= 2.04;
  }
  return total / norm;
}

function blockValue(cellX: number, cellY: number, time: number): number {
  const u = cellX * 0.112;
  const v = cellY * 0.138;
  const warp = (noise3(u * 0.9 + 3.1, v * 0.9, time * 0.045, 17) - 0.5) * 1.4;
  const mass = fbm3(u + warp, v, time * 0.04, 37, 3);
  const chunk = noise3(
    Math.floor(cellX / 2) * 0.27,
    Math.floor(cellY / 2) * 0.31,
    time * 0.03,
    101,
  );
  const detail = noise3(cellX * 0.37, cellY * 0.33, time * 0.06, 73);
  return mass * 0.58 + chunk * 0.26 + detail * 0.16;
}

function tokenToRgb(value: string, fallback: string): string {
  const hex = value.trim();
  if (/^#[0-9a-f]{6}$/i.test(hex)) {
    const red = parseInt(hex.slice(1, 3), 16);
    const green = parseInt(hex.slice(3, 5), 16);
    const blue = parseInt(hex.slice(5, 7), 16);
    return `${red},${green},${blue}`;
  }
  return fallback;
}

function readPalette(): Palette {
  const computed = getComputedStyle(document.documentElement);
  const light = document.documentElement.dataset.theme === "light";
  return {
    ink: tokenToRgb(
      computed.getPropertyValue("--bv-backdrop-ink"),
      light ? "21,23,29" : "244,245,248",
    ),
    accent: tokenToRgb(
      computed.getPropertyValue("--bv-backdrop-hot"),
      light ? "192,52,62" : "255,82,102",
    ),
  };
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

interface FlameClusterProps {
  x: number;
  y: number;
  scale: number;
  flip?: boolean;
  delay: string;
  amberId: string;
  coreId: string;
  glowAmberId: string;
  glowCoreId: string;
  softBlurId: string;
  coreBlurId: string;
}

function FlameCluster({
  x,
  y,
  scale,
  flip = false,
  delay,
  amberId,
  coreId,
  glowAmberId,
  glowCoreId,
  softBlurId,
  coreBlurId,
}: FlameClusterProps) {
  return (
    <g transform={`translate(${x} ${y}) scale(${flip ? -scale : scale} ${scale})`}>
      <g className={styles.flameCluster} style={{ animationDelay: delay }}>
        <ellipse
          cx="0"
          cy="-96"
          rx="248"
          ry="182"
          fill={`url(#${glowAmberId})`}
          filter={`url(#${softBlurId})`}
        />
        <ellipse cx="-12" cy="-76" rx="96" ry="96" fill={`url(#${glowCoreId})`} />
        <g filter={`url(#${softBlurId})`}>
          <path
            className={styles.tongueBack}
            d="M -36 6 C -56 -50 -26 -96 -36 -152 C -42 -196 -18 -226 -10 -278 C -2 -236 16 -218 16 -178 C 28 -204 46 -198 44 -148 C 42 -90 60 -50 40 6 Z"
            fill={`url(#${amberId})`}
          />
          <path
            className={styles.tongueSide}
            d="M -88 6 C -118 -44 -100 -90 -114 -138 C -120 -168 -100 -188 -90 -218 C -74 -180 -56 -158 -62 -116 C -68 -74 -48 -34 -60 6 Z"
            fill={`url(#${amberId})`}
          />
          <path
            className={styles.tongueSideAlt}
            d="M 54 6 C 62 -42 84 -76 78 -124 C 74 -154 94 -176 108 -208 C 118 -170 128 -150 122 -106 C 116 -64 128 -34 112 6 Z"
            fill={`url(#${amberId})`}
          />
        </g>
        <g filter={`url(#${coreBlurId})`}>
          <path
            className={styles.tongueCore}
            d="M -16 4 C -28 -40 -12 -82 -16 -126 C -18 -156 -4 -180 2 -222 C 12 -184 26 -168 22 -132 C 18 -88 34 -44 20 4 Z"
            fill={`url(#${coreId})`}
          />
        </g>
      </g>
    </g>
  );
}

export function ConsoleBackdrop({ variant = "ambient" }: { variant?: "ambient" | "hero" }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const rawId = useId();
  const uid = rawId.replace(/[^a-zA-Z0-9_-]/g, "");
  const className =
    variant === "hero" ? `${styles.backdrop} ${styles.heroBackdrop}` : styles.backdrop;

  useEffect(() => {
    const container = canvasRef.current?.parentElement;
    const canvas = canvasRef.current;
    if (!container || !canvas || typeof ResizeObserver === "undefined") return;

    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let context: CanvasRenderingContext2D | null = null;
    let palette = readPalette();
    let width = 0;
    let height = 0;
    let cellSize = 25;
    let columns = 0;
    let rows = 0;
    let frame = 0;
    let looping = false;
    let lastFrame = -Infinity;
    let cancelled = false;

    function getContext(): CanvasRenderingContext2D | null {
      if (context) return context;
      try {
        context = canvas?.getContext("2d") ?? null;
      } catch {
        context = null;
      }
      return context;
    }

    function draw(time: number) {
      const ctx = getContext();
      if (!ctx || width === 0 || height === 0) return;
      ctx.clearRect(0, 0, width, height);

      const cell = cellSize;
      const dotStep = cell / 4.65;
      const dot = clamp(cell * 0.062, 1.05, 1.7);
      const inset = (cell - (dotStep * 3 + dot)) / 2;
      const scanY = 0.48 + 0.34 * Math.sin(time * 0.07);
      const threshold = 0.5;

      for (let row = 0; row < rows; row += 1) {
        const vNorm = (row + 0.5) / rows;
        const scanLift = 1 + 0.38 * Math.exp(-Math.pow((vNorm - scanY) * 5, 2));
        for (let col = 0; col < columns; col += 1) {
          const value = blockValue(col, row, time);
          if (value <= threshold) continue;

          const intensity = clamp((value - threshold) * 3.1, 0, 1);
          const twinkle = 0.9 + 0.1 * Math.sin(time * 0.85 + hash3(col, row, 0, 9) * 6.283);
          const alpha = clamp((0.06 + intensity * 0.17) * scanLift * twinkle, 0.04, 0.3);
          const x0 = col * cell + inset;
          const y0 = row * cell + inset;

          ctx.fillStyle = `rgb(${palette.ink})`;
          ctx.globalAlpha = alpha;
          for (let dy = 0; dy < 4; dy += 1) {
            const y = y0 + dy * dotStep;
            for (let dx = 0; dx < 4; dx += 1) {
              ctx.fillRect(x0 + dx * dotStep, y, dot, dot);
            }
          }
        }
      }

      const scale = clamp(Math.min(width, height) / 900, 0.78, 1.15);
      const barGap = 4.2 * scale;
      const barThickness = clamp(2 * scale, 1.6, 2.4);
      const widths = [1, 0.74, 0.46];
      ctx.fillStyle = `rgb(${palette.accent})`;
      for (const mark of SIGNAL_MARKS) {
        const pulse = 0.55 + 0.32 * Math.sin(time * 0.72 + mark.phase);
        const length = mark.width * scale;
        const x = mark.u * width;
        const y = mark.v * height;
        ctx.globalAlpha = clamp(pulse, 0.3, 0.88);
        for (let index = 0; index < widths.length; index += 1) {
          ctx.fillRect(x, y + index * barGap, length * (widths[index] ?? 1), barThickness);
        }
      }
      ctx.globalAlpha = 1;
    }

    function stopLoop() {
      looping = false;
      window.cancelAnimationFrame(frame);
      frame = 0;
    }

    function tick(now: number) {
      if (cancelled || !looping) return;
      if (!motionQuery.matches && now - lastFrame >= 88) {
        lastFrame = now;
        draw(now / 1000);
      }
      frame = window.requestAnimationFrame(tick);
    }

    function startLoop() {
      if (looping || cancelled || motionQuery.matches || width === 0) return;
      looping = true;
      lastFrame = -Infinity;
      frame = window.requestAnimationFrame(tick);
    }

    function resize() {
      if (!container || !canvas) return;
      const nextWidth = container.clientWidth;
      const nextHeight = container.clientHeight;
      if (nextWidth === 0 || nextHeight === 0) return;
      width = nextWidth;
      height = nextHeight;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);

      const ctx = getContext();
      if (!ctx) return;
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);

      cellSize = width < 620 ? 16 : width < 1024 ? 21 : 25;
      columns = Math.ceil(width / cellSize);
      rows = Math.ceil(height / cellSize);
      draw(motionQuery.matches ? 4.2 : performance.now() / 1000);
      startLoop();
    }

    const resizeObserver = new ResizeObserver(() => {
      resize();
    });
    resizeObserver.observe(container);

    const onThemeChange = () => {
      palette = readPalette();
      draw(motionQuery.matches ? 4.2 : performance.now() / 1000);
    };
    const themeObserver = new MutationObserver(onThemeChange);
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });

    const onMotionChange = () => {
      stopLoop();
      if (motionQuery.matches) {
        draw(4.2);
      } else {
        startLoop();
      }
    };
    motionQuery.addEventListener("change", onMotionChange);

    resize();

    return () => {
      cancelled = true;
      stopLoop();
      resizeObserver.disconnect();
      themeObserver.disconnect();
      motionQuery.removeEventListener("change", onMotionChange);
    };
  }, []);

  const gridId = `${uid}-grid`;
  const dotsId = `${uid}-dots`;
  const vignetteId = `${uid}-vignette`;
  const shadeId = `${uid}-shade`;
  const veilId = `${uid}-veil`;
  const amberId = `${uid}-amber`;
  const coreId = `${uid}-core`;
  const glowAmberId = `${uid}-glow-amber`;
  const glowCoreId = `${uid}-glow-core`;
  const softBlurId = `${uid}-soft-blur`;
  const coreBlurId = `${uid}-core-blur`;

  return (
    <div className={className} aria-hidden="true" data-testid="console-backdrop">
      <svg
        className={`${styles.layer} ${styles.grid}`}
        viewBox="0 0 1600 1000"
        preserveAspectRatio="none"
      >
        <defs>
          <pattern id={dotsId} width="24" height="24" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r="1.05" fill="var(--bv-grid-dot)" />
          </pattern>
          <radialGradient id={vignetteId} cx="50%" cy="42%" r="74%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.9" />
            <stop offset="58%" stopColor="#ffffff" stopOpacity="0.42" />
            <stop offset="100%" stopColor="#ffffff" stopOpacity="0" />
          </radialGradient>
          <mask id={gridId}>
            <rect width="1600" height="1000" fill={`url(#${vignetteId})`} />
          </mask>
        </defs>
        <rect width="1600" height="1000" fill={`url(#${dotsId})`} mask={`url(#${gridId})`} />
      </svg>

      <canvas ref={canvasRef} className={`${styles.layer} ${styles.terrain}`} />

      <svg
        className={`${styles.layer} ${styles.aura}`}
        viewBox="0 0 1600 1000"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id={amberId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--bv-flame-amber)" stopOpacity="0" />
            <stop offset="46%" stopColor="var(--bv-flame-amber)" stopOpacity="0.5" />
            <stop offset="100%" stopColor="var(--bv-flame-pale)" stopOpacity="0.9" />
          </linearGradient>
          <linearGradient id={coreId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--bv-flame-core)" stopOpacity="0" />
            <stop offset="54%" stopColor="var(--bv-flame-core)" stopOpacity="0.52" />
            <stop offset="100%" stopColor="var(--bv-flame-core)" stopOpacity="0.95" />
          </linearGradient>
          <radialGradient id={glowAmberId} cx="50%" cy="58%" r="54%">
            <stop offset="0%" stopColor="var(--bv-flame-amber)" stopOpacity="0.62" />
            <stop offset="48%" stopColor="var(--bv-flame-amber)" stopOpacity="0.2" />
            <stop offset="100%" stopColor="var(--bv-flame-amber)" stopOpacity="0" />
          </radialGradient>
          <radialGradient id={glowCoreId} cx="50%" cy="60%" r="54%">
            <stop offset="0%" stopColor="var(--bv-flame-core)" stopOpacity="0.36" />
            <stop offset="52%" stopColor="var(--bv-flame-core)" stopOpacity="0.1" />
            <stop offset="100%" stopColor="var(--bv-flame-core)" stopOpacity="0" />
          </radialGradient>
          <filter id={softBlurId} x="-60%" y="-60%" width="220%" height="220%">
            <feGaussianBlur stdDeviation="16" />
          </filter>
          <filter id={coreBlurId} x="-60%" y="-60%" width="220%" height="220%">
            <feGaussianBlur stdDeviation="4" />
          </filter>
        </defs>
        <FlameCluster
          x={44}
          y={1004}
          scale={0.74}
          delay="-0.8s"
          amberId={amberId}
          coreId={coreId}
          glowAmberId={glowAmberId}
          glowCoreId={glowCoreId}
          softBlurId={softBlurId}
          coreBlurId={coreBlurId}
        />
        <FlameCluster
          x={1498}
          y={302}
          scale={0.76}
          flip
          delay="-4.2s"
          amberId={amberId}
          coreId={coreId}
          glowAmberId={glowAmberId}
          glowCoreId={glowCoreId}
          softBlurId={softBlurId}
          coreBlurId={coreBlurId}
        />
        <FlameCluster
          x={1344}
          y={1006}
          scale={0.6}
          delay="-6.3s"
          amberId={amberId}
          coreId={coreId}
          glowAmberId={glowAmberId}
          glowCoreId={glowCoreId}
          softBlurId={softBlurId}
          coreBlurId={coreBlurId}
        />
      </svg>

      <svg
        className={`${styles.layer} ${styles.shade}`}
        viewBox="0 0 1600 1000"
        preserveAspectRatio="none"
      >
        <defs>
          <radialGradient id={shadeId} cx="50%" cy="50%" r="54%">
            <stop offset="0%" stopColor="var(--bv-flame-shadow)" stopOpacity="0.82" />
            <stop offset="58%" stopColor="var(--bv-flame-shadow)" stopOpacity="0.3" />
            <stop offset="100%" stopColor="var(--bv-flame-shadow)" stopOpacity="0" />
          </radialGradient>
          <radialGradient id={veilId} cx="50%" cy="50%" r="54%">
            <stop offset="0%" stopColor="var(--bv-flame-core)" stopOpacity="0.4" />
            <stop offset="52%" stopColor="var(--bv-flame-core)" stopOpacity="0.1" />
            <stop offset="100%" stopColor="var(--bv-flame-core)" stopOpacity="0" />
          </radialGradient>
        </defs>
        <g className={styles.voidLayer}>
          <ellipse cx="742" cy="596" rx="560" ry="310" fill={`url(#${shadeId})`} />
          <ellipse cx="1286" cy="702" rx="360" ry="250" fill={`url(#${shadeId})`} />
        </g>
        <g className={styles.veilLayer}>
          <ellipse cx="742" cy="16" rx="720" ry="232" fill={`url(#${veilId})`} />
          <ellipse cx="664" cy="978" rx="540" ry="190" fill={`url(#${veilId})`} />
        </g>
      </svg>
    </div>
  );
}
