import React from 'react';

function buildRibbonPaths(
  count: number,
  config: {
    baseY: number;
    spacing: number;
    freq1: number;
    freq2: number;
    amp1: number;
    amp2: number;
    slope: number;
    phaseShift: number;
    tilt: number;
  },
) {
  return Array.from({ length: count }, (_, i) => {
    const t = i / (count - 1);
    const yOffset = config.baseY + i * config.spacing;
    const phase = i * config.phaseShift;
    const steps = 64;
    const pts: string[] = [];

    for (let s = 0; s <= steps; s++) {
      const nx = s / steps;
      const x = nx * 1600;
      const wave1 = Math.sin(nx * Math.PI * config.freq1 + phase) * config.amp1;
      const wave2 = Math.cos(nx * Math.PI * config.freq2 - phase * 0.65) * config.amp2;
      const y = yOffset + nx * config.slope + (wave1 + wave2) * (0.55 + 0.45 * Math.sin(t * Math.PI)) + t * nx * config.tilt;
      pts.push(`${s === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`);
    }

    const edgeFade = Math.sin(t * Math.PI);
    const opacity = 0.12 + edgeFade * 0.48;
    return { id: i, d: pts.join(' '), opacity, strokeWidth: i === Math.floor(count / 2) ? 1.15 : 0.75 };
  });
}

const SLATE_RIBBON = buildRibbonPaths(26, {
  baseY: 210,
  spacing: 8.5,
  freq1: 2.15,
  freq2: 4.1,
  amp1: 68,
  amp2: 24,
  slope: 75,
  phaseShift: 0.055,
  tilt: 35,
});

const COPPER_RIBBON = buildRibbonPaths(22, {
  baseY: 365,
  spacing: 7.5,
  freq1: 1.85,
  freq2: 3.4,
  amp1: 86,
  amp2: 22,
  slope: -115,
  phaseShift: 0.065,
  tilt: -28,
});

export const AcousticBackdrop: React.FC = React.memo(() => (
  <div
    aria-hidden="true"
    className="pointer-events-none fixed inset-0 z-0 overflow-hidden select-none"
  >
    <div
      className="absolute -left-24 bottom-[10%] h-[420px] w-[620px] rounded-full blur-[88px] opacity-60 dark:opacity-100"
      style={{
        background:
          'radial-gradient(circle, rgba(164, 178, 196, 0.14) 0%, rgba(120, 134, 152, 0.04) 48%, transparent 74%)',
      }}
    />

    <div
      className="absolute -right-20 -bottom-24 h-[520px] w-[720px] rounded-full blur-[84px] opacity-75 dark:opacity-100"
      style={{
        background:
          'radial-gradient(ellipse 68% 60% at 62% 62%, rgba(226, 159, 110, 0.28) 0%, rgba(186, 104, 48, 0.14) 42%, transparent 74%)',
      }}
    />

    <div
      className="absolute bottom-[18%] left-[12%] h-[280px] w-[420px] rounded-full blur-[72px] opacity-40 dark:opacity-75"
      style={{
        background:
          'radial-gradient(circle, rgba(212, 136, 82, 0.16) 0%, transparent 70%)',
      }}
    />

    <svg
      viewBox="0 0 1600 620"
      preserveAspectRatio="none"
      className="absolute inset-x-0 bottom-0 h-[66vh] min-h-[400px] w-full"
    >
      <defs>
        <linearGradient id="slate-ribbon-dark" x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#94A3B8" stopOpacity="0.1" />
          <stop offset="25%" stopColor="#CBD5E1" stopOpacity="0.58" />
          <stop offset="65%" stopColor="#94A3B8" stopOpacity="0.46" />
          <stop offset="100%" stopColor="#CBD5E1" stopOpacity="0.18" />
        </linearGradient>
        <linearGradient id="copper-ribbon-dark" x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#C97E49" stopOpacity="0.08" />
          <stop offset="32%" stopColor="#E29F6E" stopOpacity="0.52" />
          <stop offset="72%" stopColor="#F5C99E" stopOpacity="0.92" />
          <stop offset="100%" stopColor="#D6874E" stopOpacity="0.35" />
        </linearGradient>
        <linearGradient id="slate-ribbon-light" x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#64748B" stopOpacity="0.06" />
          <stop offset="30%" stopColor="#475569" stopOpacity="0.34" />
          <stop offset="75%" stopColor="#64748B" stopOpacity="0.26" />
          <stop offset="100%" stopColor="#64748B" stopOpacity="0.08" />
        </linearGradient>
        <linearGradient id="copper-ribbon-light" x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#B86B35" stopOpacity="0.05" />
          <stop offset="40%" stopColor="#B86B35" stopOpacity="0.38" />
          <stop offset="75%" stopColor="#C87538" stopOpacity="0.55" />
          <stop offset="100%" stopColor="#B86B35" stopOpacity="0.15" />
        </linearGradient>
      </defs>

      <g className="hidden dark:block">
        {SLATE_RIBBON.map((line) => (
          <path
            key={`s-${line.id}`}
            d={line.d}
            fill="none"
            stroke="url(#slate-ribbon-dark)"
            strokeWidth={line.strokeWidth}
            strokeOpacity={line.opacity}
          />
        ))}
        {COPPER_RIBBON.map((line) => (
          <path
            key={`c-${line.id}`}
            d={line.d}
            fill="none"
            stroke="url(#copper-ribbon-dark)"
            strokeWidth={line.strokeWidth}
            strokeOpacity={line.opacity}
          />
        ))}
      </g>

      <g className="block dark:hidden">
        {SLATE_RIBBON.map((line) => (
          <path
            key={`sl-${line.id}`}
            d={line.d}
            fill="none"
            stroke="url(#slate-ribbon-light)"
            strokeWidth={line.strokeWidth}
            strokeOpacity={line.opacity * 0.85}
          />
        ))}
        {COPPER_RIBBON.map((line) => (
          <path
            key={`cl-${line.id}`}
            d={line.d}
            fill="none"
            stroke="url(#copper-ribbon-light)"
            strokeWidth={line.strokeWidth}
            strokeOpacity={line.opacity * 0.85}
          />
        ))}
      </g>
    </svg>

    <svg className="absolute inset-0 h-full w-full opacity-[0.03] mix-blend-overlay dark:opacity-[0.05]">
      <filter id="acoustic-grain">
        <feTurbulence
          type="fractalNoise"
          baseFrequency="0.8"
          numOctaves="3"
          stitchTiles="stitch"
        />
      </filter>
      <rect width="100%" height="100%" filter="url(#acoustic-grain)" />
    </svg>
  </div>
));
AcousticBackdrop.displayName = 'AcousticBackdrop';
