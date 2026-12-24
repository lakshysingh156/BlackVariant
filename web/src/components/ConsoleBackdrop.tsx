import { useEffect, useId, useRef } from "react";

import styles from "./ConsoleBackdrop.module.css";

const GLYPHS = ["·", ":", "-", "=", "+", "*", "#", "%", "@"] as const;

const HOT_SPOTS = [
  { u: 0.068, v: 0.61, vertical: true, size: 20, phase: 0.4 },
  { u: 0.82, v: 0.235, vertical: false, size: 32, phase: 2.1 },
  { u: 0.705, v: 0.79, vertical: true, size: 16, phase: 3.8 },
  { u: 0.318, v: 0.16, vertical: false, size: 22, phase: 5.2 },
  { u: 0.936, v: 0.57, vertical: true, size: 14, phase: 1.3 },
] as const;

const FLAME_LAYERS = [
  { className: styles.flameAmber, delay: "-1.6s", duration: "13s" },
  { className: styles.flameAmber, delay: "-6.4s", duration: "17s" },
  { className: styles.flameEmerald, delay: "-3.2s", duration: "15s" },
  { className: styles.flameEmerald, delay: "-8.1s", duration: "19s" },
  { className: styles.flameCrimson, delay: "-2.2s", duration: "12s" },
  { className: styles.flameCrimson, delay: "-7.3s", duration: "16s" },
  { className: styles.flameAzure, delay: "-4.4s", duration: "14s" },
  { className: styles.flameAzure, delay: "-9.2s", duration: "18s" },
] as const;

type Palette = {
  ink: string;
  hot: string;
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

function terrainDensity(u: number, v: number, time: number): number {
  const warpX = (noise3(u * 2.1, v * 2.1, time * 0.11, 13) - 0.5) * 0.46;
  const warpY = (noise3(u * 2.1 + 4.7, v * 2.1, time * 0.1, 31) - 0.5) * 0.34;
  const x = u + warpX;
  const y = v + warpY;

  const mass = fbm3(x * 2.25, y * 2.85, time * 0.07, 43, 3);
  const ridge = 1 - Math.abs(fbm3(x * 4.3 + 2.4, y * 5.2 + 0.7, time * 0.085, 71, 3) * 2 - 1);

  const lowerBand = Math.exp(-Math.pow((v - (0.64 + 0.1 * Math.sin(u * 5.1 + 0.6))) * 2.6, 2));
  const upperBand = Math.exp(-Math.pow((v - (0.08 + 0.06 * Math.sin(u * 6.4 + 1.9))) * 3.6, 2));
  const band = Math.max(lowerBand, upperBand * 0.62, 0.28);

  const centerCalm = Math.exp(-Math.pow((u - 0.5) * 1.45, 2) - Math.pow((v - 0.47) * 2.15, 2));
  const elevation = mass + 0.14 * Math.sin(u * Math.PI * 2 + 0.4) * Math.cos(v * Math.PI * 1.3);

  const body = Math.max(0, elevation - 0.43) * 2.55;
  const texture = 0.55 + 0.45 * Math.pow(ridge, 1.8);
  const grain = 0.82 + 0.36 * noise3(u * 21, v * 26, time * 0.19, 113);
  const density = body * texture * grain * band * (1 - centerCalm * 0.42);
  return density;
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
    hot: tokenToRgb(
      computed.getPropertyValue("--bv-backdrop-hot"),
      light ? "192,52,62" : "255,82,102",
    ),
  };
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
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

    let context: CanvasRenderingContext2D | null;
    try {
      context = canvas.getContext("2d");
    } catch {
      return;
    }
    if (!context) return;

    const ctx = context;
    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let palette = readPalette();
    let width = 0;
    let height = 0;
    let cellWidth = 12;
    let cellHeight = 16;
    let columns = 0;
    let rows = 0;
    let frame = 0;
    let lastFrame = -Infinity;
    let cancelled = false;

    function draw(time: number) {
      if (!ctx || width === 0 || height === 0) return;
      ctx.clearRect(0, 0, width, height);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const fontSize = clamp(cellWidth * 0.94, 8.5, 12.5);
      ctx.font = `500 ${fontSize}px "Geist Mono Variable", "Geist Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`;

      const scanY = 0.56 + 0.24 * Math.sin(time * 0.085);
      const threshold = 0.16;

      for (let row = 0; row < rows; row += 1) {
        const v = (row + 0.5) / rows;
        const screenY = (row + 0.5) * cellHeight;
        for (let col = 0; col < columns; col += 1) {
          const u = (col + 0.5) / columns;
          const density = terrainDensity(u, v, time);
          if (density <= threshold) continue;

          const scanLift = 1 + 0.45 * Math.exp(-Math.pow((v - scanY) * 8, 2));
          const twinkle = 0.86 + 0.14 * Math.sin(time * 1.05 + hash3(col, row, 0, 7) * 6.283);
          const alpha = clamp((density - threshold) * 1.55 * scanLift * twinkle, 0.04, 0.7);
          const glyphIndex = clamp(
            Math.floor(((density - threshold) * 4.3 * GLYPHS.length) / scanLift),
            0,
            GLYPHS.length - 1,
          );

          ctx.fillStyle = `rgb(${palette.ink})`;
          ctx.globalAlpha = alpha;
          ctx.fillText(GLYPHS[glyphIndex] ?? ".", (col + 0.5) * cellWidth, screenY);
        }
      }

      for (const spot of HOT_SPOTS) {
        const x = spot.u * width;
        const y = spot.v * height;
        const pulse = 0.52 + 0.34 * Math.sin(time * 0.82 + spot.phase);
        const length = spot.size * clamp(Math.min(width, height) / 820, 0.7, 1.25);
        ctx.fillStyle = `rgb(${palette.hot})`;
        ctx.globalAlpha = clamp(pulse, 0.25, 0.9);
        if (spot.vertical) {
          ctx.fillRect(x - 0.8, y - length / 2, 1.6, length);
          ctx.fillRect(x - length * 0.18, y - length / 2, length * 0.36, 1.6);
        } else {
          ctx.fillRect(x - length / 2, y - 0.8, length, 1.6);
          ctx.fillRect(x + length / 2 - 1.6, y - length * 0.18, 1.6, length * 0.36);
        }
      }
      ctx.globalAlpha = 1;
    }

    function resize() {
      if (!container || !canvas) return;
      width = container.clientWidth;
      height = container.clientHeight;
      if (width === 0 || height === 0) return;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);

      cellWidth = width < 620 ? 10.5 : width < 1080 ? 12 : 13.5;
      cellHeight = cellWidth * 1.34;
      columns = Math.ceil(width / cellWidth);
      rows = Math.ceil(height / cellHeight);
      draw(motionQuery.matches ? 4.2 : performance.now() / 1000);
    }

    function tick(now: number) {
      if (cancelled) return;
      if (!motionQuery.matches && now - lastFrame >= 64) {
        lastFrame = now;
        draw(now / 1000);
      }
      frame = window.requestAnimationFrame(tick);
    }

    function restart() {
      window.cancelAnimationFrame(frame);
      if (motionQuery.matches) {
        draw(4.2);
        return;
      }
      lastFrame = -Infinity;
      frame = window.requestAnimationFrame(tick);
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
      restart();
    };
    motionQuery.addEventListener("change", onMotionChange);

    resize();
    restart();
    void document.fonts?.ready.then(() => {
      if (cancelled) return;
      draw(motionQuery.matches ? 4.2 : performance.now() / 1000);
    });

    return () => {
      cancelled = true;
      window.cancelAnimationFrame(frame);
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
  const emeraldId = `${uid}-emerald`;
  const crimsonId = `${uid}-crimson`;
  const azureId = `${uid}-azure`;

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

      <svg
        className={`${styles.layer} ${styles.aura}`}
        viewBox="0 0 1600 1000"
        preserveAspectRatio="none"
      >
        <defs>
          <radialGradient id={amberId} cx="50%" cy="58%" r="55%">
            <stop offset="0%" stopColor="var(--bv-flame-amber)" stopOpacity="0.88" />
            <stop offset="42%" stopColor="var(--bv-flame-amber)" stopOpacity="0.28" />
            <stop offset="100%" stopColor="var(--bv-flame-amber)" stopOpacity="0" />
          </radialGradient>
          <radialGradient id={emeraldId} cx="50%" cy="52%" r="56%">
            <stop offset="0%" stopColor="var(--bv-flame-emerald)" stopOpacity="0.8" />
            <stop offset="45%" stopColor="var(--bv-flame-emerald)" stopOpacity="0.24" />
            <stop offset="100%" stopColor="var(--bv-flame-emerald)" stopOpacity="0" />
          </radialGradient>
          <radialGradient id={crimsonId} cx="50%" cy="58%" r="56%">
            <stop offset="0%" stopColor="var(--bv-flame-crimson)" stopOpacity="0.78" />
            <stop offset="46%" stopColor="var(--bv-flame-crimson)" stopOpacity="0.22" />
            <stop offset="100%" stopColor="var(--bv-flame-crimson)" stopOpacity="0" />
          </radialGradient>
          <radialGradient id={azureId} cx="50%" cy="54%" r="56%">
            <stop offset="0%" stopColor="var(--bv-flame-azure)" stopOpacity="0.78" />
            <stop offset="44%" stopColor="var(--bv-flame-azure)" stopOpacity="0.22" />
            <stop offset="100%" stopColor="var(--bv-flame-azure)" stopOpacity="0" />
          </radialGradient>
        </defs>
        <g
          className={FLAME_LAYERS[0].className}
          style={{
            animationDelay: FLAME_LAYERS[0].delay,
            animationDuration: FLAME_LAYERS[0].duration,
          }}
        >
          <ellipse cx="168" cy="860" rx="470" ry="330" fill={`url(#${amberId})`} />
        </g>
        <g
          className={FLAME_LAYERS[1].className}
          style={{
            animationDelay: FLAME_LAYERS[1].delay,
            animationDuration: FLAME_LAYERS[1].duration,
          }}
        >
          <ellipse cx="112" cy="586" rx="150" ry="338" fill={`url(#${amberId})`} />
        </g>
        <g
          className={FLAME_LAYERS[2].className}
          style={{
            animationDelay: FLAME_LAYERS[2].delay,
            animationDuration: FLAME_LAYERS[2].duration,
          }}
        >
          <ellipse cx="1452" cy="196" rx="430" ry="294" fill={`url(#${emeraldId})`} />
        </g>
        <g
          className={FLAME_LAYERS[3].className}
          style={{
            animationDelay: FLAME_LAYERS[3].delay,
            animationDuration: FLAME_LAYERS[3].duration,
          }}
        >
          <ellipse cx="1532" cy="388" rx="152" ry="330" fill={`url(#${emeraldId})`} />
        </g>
        <g
          className={FLAME_LAYERS[4].className}
          style={{
            animationDelay: FLAME_LAYERS[4].delay,
            animationDuration: FLAME_LAYERS[4].duration,
          }}
        >
          <ellipse cx="1204" cy="898" rx="374" ry="274" fill={`url(#${crimsonId})`} />
        </g>
        <g
          className={FLAME_LAYERS[5].className}
          style={{
            animationDelay: FLAME_LAYERS[5].delay,
            animationDuration: FLAME_LAYERS[5].duration,
          }}
        >
          <ellipse cx="104" cy="112" rx="252" ry="206" fill={`url(#${crimsonId})`} />
        </g>
        <g
          className={FLAME_LAYERS[6].className}
          style={{
            animationDelay: FLAME_LAYERS[6].delay,
            animationDuration: FLAME_LAYERS[6].duration,
          }}
        >
          <ellipse cx="306" cy="496" rx="310" ry="272" fill={`url(#${azureId})`} />
        </g>
        <g
          className={FLAME_LAYERS[7].className}
          style={{
            animationDelay: FLAME_LAYERS[7].delay,
            animationDuration: FLAME_LAYERS[7].duration,
          }}
        >
          <ellipse cx="1374" cy="646" rx="270" ry="312" fill={`url(#${azureId})`} />
        </g>
      </svg>

      <canvas ref={canvasRef} className={`${styles.layer} ${styles.terrain}`} />

      <svg
        className={`${styles.layer} ${styles.shade}`}
        viewBox="0 0 1600 1000"
        preserveAspectRatio="none"
      >
        <defs>
          <radialGradient id={shadeId} cx="50%" cy="50%" r="54%">
            <stop offset="0%" stopColor="var(--bv-flame-shadow)" stopOpacity="0.86" />
            <stop offset="58%" stopColor="var(--bv-flame-shadow)" stopOpacity="0.34" />
            <stop offset="100%" stopColor="var(--bv-flame-shadow)" stopOpacity="0" />
          </radialGradient>
          <radialGradient id={veilId} cx="50%" cy="50%" r="54%">
            <stop offset="0%" stopColor="var(--bv-flame-veil)" stopOpacity="0.52" />
            <stop offset="52%" stopColor="var(--bv-flame-veil)" stopOpacity="0.14" />
            <stop offset="100%" stopColor="var(--bv-flame-veil)" stopOpacity="0" />
          </radialGradient>
        </defs>
        <g className={styles.voidLayer}>
          <ellipse cx="566" cy="652" rx="520" ry="296" fill={`url(#${shadeId})`} />
          <ellipse cx="1092" cy="430" rx="430" ry="252" fill={`url(#${shadeId})`} />
          <ellipse cx="1468" cy="826" rx="310" ry="220" fill={`url(#${shadeId})`} />
        </g>
        <g className={styles.veilLayer}>
          <ellipse cx="742" cy="18" rx="720" ry="252" fill={`url(#${veilId})`} />
          <ellipse cx="864" cy="958" rx="560" ry="206" fill={`url(#${veilId})`} />
        </g>
      </svg>
    </div>
  );
}
