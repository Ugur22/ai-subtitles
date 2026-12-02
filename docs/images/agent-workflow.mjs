// Source for the README agent-workflow diagram.
//
//   node docs/images/agent-workflow.mjs
//
// writes agent-workflow.svg (light) and agent-workflow-dark.svg (dark) next to
// this file. To refresh the PNGs, render each SVG at its native size
// (2700x1042) with Inter and Menlo/DejaVu Sans Mono installed, e.g.
//
//   npx @resvg/resvg-js-cli --font-dir <fonts> agent-workflow.svg agent-workflow.png
//
// or open the SVG in a browser and export it. No dependencies.
import { writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));

// Lucide (ISC) outline icons, 24x24, stroke-based
const LUCIDE = {
  'user': '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/> <circle cx="12" cy="7" r="4"/>',
  'square-terminal': '<path d="m7 11 2-2-2-2"/> <path d="M11 13h4"/> <rect width="18" height="18" x="3" y="3" rx="2" ry="2"/>',
  'bot': '<path d="M12 8V4H8"/> <rect width="16" height="12" x="4" y="8" rx="2"/> <path d="M2 14h2"/> <path d="M20 14h2"/> <path d="M15 13v2"/> <path d="M9 13v2"/>',
  'list-checks': '<path d="M13 5h8"/> <path d="M13 12h8"/> <path d="M13 19h8"/> <path d="m3 17 2 2 4-4"/> <path d="m3 7 2 2 4-4"/>',
  'brain': '<path d="M12 18V5"/> <path d="M15 13a4.17 4.17 0 01-3-4 4.17 4.17 0 01-3 4"/> <path d="M17.707 6.294A3 3 0 1012 5a3 3 0 10-5.707 1.294"/> <path d="M17.996 5.125a4 4 0 012.526 5.77"/> <path d="M18 18a4 4 0 002-7.465"/> <path d="M19.967 17.482a4 4 0 11-7.967.517 4 4 0 11-7.967-.517"/> <path d="M6 18a4 4 0 01-2-7.465"/> <path d="M6.004 5.125a4 4 0 00-2.526 5.77"/>',
  'gauge': '<path d="m12 14 4-4"/> <path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
  'scan-search': '<path d="M3 7V5a2 2 0 0 1 2-2h2"/> <path d="M17 3h2a2 2 0 0 1 2 2v2"/> <path d="M21 17v2a2 2 0 0 1-2 2h-2"/> <path d="M7 21H5a2 2 0 0 1-2-2v-2"/> <circle cx="12" cy="12" r="3"/> <path d="m16 16-1.9-1.9"/>',
  'git-pull-request': '<circle cx="18" cy="18" r="3"/> <circle cx="6" cy="6" r="3"/> <path d="M13 6h3a2 2 0 0 1 2 2v7"/> <line x1="6" x2="6" y1="9" y2="21"/>',
  'git-merge': '<circle cx="18" cy="18" r="3"/> <circle cx="6" cy="6" r="3"/> <path d="M6 21V9a9 9 0 0 0 9 9"/>',
  'rocket': '<path d="M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5"/> <path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09"/> <path d="M9 12a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.4 22.4 0 0 1-4 2z"/> <path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 .05 5 .05"/>',
  'box': '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/> <path d="m3.3 7 8.7 5 8.7-5"/> <path d="M12 22V12"/>',
  'user-check': '<path d="m16 11 2 2 4-4"/> <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/> <circle cx="9" cy="7" r="4"/>',
};

// Simple Icons (CC0) brand marks, 24x24, fill-based
const BRAND = {
  claude: 'm4.7144 15.9555 4.7174-2.6471.079-.2307-.079-.1275h-.2307l-.7893-.0486-2.6956-.0729-2.3375-.0971-2.2646-.1214-.5707-.1215-.5343-.7042.0546-.3522.4797-.3218.686.0608 1.5179.1032 2.2767.1578 1.6514.0972 2.4468.255h.3886l.0546-.1579-.1336-.0971-.1032-.0972L6.973 9.8356l-2.55-1.6879-1.3356-.9714-.7225-.4918-.3643-.4614-.1578-1.0078.6557-.7225.8803.0607.2246.0607.8925.686 1.9064 1.4754 2.4893 1.8336.3643.3035.1457-.1032.0182-.0728-.164-.2733-1.3539-2.4467-1.445-2.4893-.6435-1.032-.17-.6194c-.0607-.255-.1032-.4674-.1032-.7285L6.287.1335 6.6997 0l.9957.1336.419.3642.6192 1.4147 1.0018 2.2282 1.5543 3.0296.4553.8985.2429.8318.091.255h.1579v-.1457l.1275-1.706.2368-2.0947.2307-2.6957.0789-.7589.3764-.9107.7468-.4918.5828.2793.4797.686-.0668.4433-.2853 1.8517-.5586 2.9021-.3643 1.9429h.2125l.2429-.2429.9835-1.3053 1.6514-2.0643.7286-.8196.85-.9046.5464-.4311h1.0321l.759 1.1293-.34 1.1657-1.0625 1.3478-.8804 1.1414-1.2628 1.7-.7893 1.36.0729.1093.1882-.0183 2.8535-.607 1.5421-.2794 1.8396-.3157.8318.3886.091.3946-.3278.8075-1.967.4857-2.3072.4614-3.4364.8136-.0425.0304.0486.0607 1.5482.1457.6618.0364h1.621l3.0175.2247.7892.522.4736.6376-.079.4857-1.2142.6193-1.6393-.3886-3.825-.9107-1.3113-.3279h-.1822v.1093l1.0929 1.0686 2.0035 1.8092 2.5075 2.3314.1275.5768-.3218.4554-.34-.0486-2.2039-1.6575-.85-.7468-1.9246-1.621h-.1275v.17l.4432.6496 2.3436 3.5214.1214 1.0807-.17.3521-.6071.2125-.6679-.1214-1.3721-1.9246L14.38 17.959l-1.1414-1.9428-.1397.079-.674 7.2552-.3156.3703-.7286.2793-.6071-.4614-.3218-.7468.3218-1.4753.3886-1.9246.3157-1.53.2853-1.9004.17-.6314-.0121-.0425-.1397.0182-1.4328 1.9672-2.1796 2.9446-1.7243 1.8456-.4128.164-.7164-.3704.0667-.6618.4008-.5889 2.386-3.0357 1.4389-1.882.929-1.0868-.0062-.1579h-.0546l-6.3385 4.1164-1.1293.1457-.4857-.4554.0608-.7467.2307-.2429 1.9064-1.3114Z',
  github: 'M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12',
  githubactions: 'M10.984 13.836a.5.5 0 0 1-.353-.146l-.745-.743a.5.5 0 1 1 .706-.708l.392.391 1.181-1.18a.5.5 0 0 1 .708.707l-1.535 1.533a.504.504 0 0 1-.354.146zm9.353-.147l1.534-1.532a.5.5 0 0 0-.707-.707l-1.181 1.18-.392-.391a.5.5 0 1 0-.706.708l.746.743a.497.497 0 0 0 .706-.001zM4.527 7.452l2.557-1.585A1 1 0 0 0 7.09 4.17L4.533 2.56A1 1 0 0 0 3 3.406v3.196a1.001 1.001 0 0 0 1.527.85zm2.03-2.436L4 6.602V3.406l2.557 1.61zM24 12.5c0 1.93-1.57 3.5-3.5 3.5a3.503 3.503 0 0 1-3.46-3h-2.08a3.503 3.503 0 0 1-3.46 3 3.502 3.502 0 0 1-3.46-3h-.558c-.972 0-1.85-.399-2.482-1.042V17c0 1.654 1.346 3 3 3h.04c.244-1.693 1.7-3 3.46-3 1.93 0 3.5 1.57 3.5 3.5S13.43 24 11.5 24a3.502 3.502 0 0 1-3.46-3H8c-2.206 0-4-1.794-4-4V9.899A5.008 5.008 0 0 1 0 5c0-2.757 2.243-5 5-5s5 2.243 5 5a5.005 5.005 0 0 1-4.952 4.998A2.482 2.482 0 0 0 7.482 12h.558c.244-1.693 1.7-3 3.46-3a3.502 3.502 0 0 1 3.46 3h2.08a3.503 3.503 0 0 1 3.46-3c1.93 0 3.5 1.57 3.5 3.5zm-15 8c0 1.378 1.122 2.5 2.5 2.5s2.5-1.122 2.5-2.5-1.122-2.5-2.5-2.5S9 19.122 9 20.5zM5 9c2.206 0 4-1.794 4-4S7.206 1 5 1 1 2.794 1 5s1.794 4 4 4zm9 3.5c0-1.378-1.122-2.5-2.5-2.5S9 11.122 9 12.5s1.122 2.5 2.5 2.5 2.5-1.122 2.5-2.5zm9 0c0-1.378-1.122-2.5-2.5-2.5S18 11.122 18 12.5s1.122 2.5 2.5 2.5 2.5-1.122 2.5-2.5zm-13 8a.5.5 0 1 0 1 0 .5.5 0 0 0-1 0zm2 0a.5.5 0 1 0 1 0 .5.5 0 0 0-1 0zm12 0c0 1.93-1.57 3.5-3.5 3.5a3.503 3.503 0 0 1-3.46-3.002c-.007.001-.013.005-.021.005l-.506.017h-.017a.5.5 0 0 1-.016-.999l.506-.017c.018-.002.035.006.052.007A3.503 3.503 0 0 1 20.5 17c1.93 0 3.5 1.57 3.5 3.5zm-1 0c0-1.378-1.122-2.5-2.5-2.5S18 19.122 18 20.5s1.122 2.5 2.5 2.5 2.5-1.122 2.5-2.5z',
  netlify: 'm9.793 12.405 10.299 3.13c.347.106.561.053.775-.161l2.943-2.916a.616.616 0 0 0 0-.91l-2.943-2.915c-.214-.214-.428-.268-.776-.161l-10.298 3.13c-.428.133-.428.668 0 .802m-1.846 1.391L7.92 19.36c0 .562.107.855.374 1.123l3.29 3.316c.268.268.589.268.83 0l2.835-2.835c.268-.267.268-.562 0-.83l-6.607-6.606c-.294-.295-.695-.134-.695.267m0-3.585c-.027.402.401.562.696.268l6.607-6.607c.267-.268.267-.589 0-.83L12.415.18c-.24-.24-.562-.24-.83 0l-3.29 3.317c-.267.267-.374.481-.374.83zm-4.092 5.03c-.268.268-.562.268-.83 0L.19 12.405c-.267-.24-.267-.562 0-.83L3.025 8.74c.268-.267.562-.267.83 0l2.835 2.835c.267.268.267.589 0 .83z',
};

// ---------------------------------------------------------------------------
// Themes (colours measured from the original renders)
// ---------------------------------------------------------------------------
const THEMES = {
  light: {
    bg: '#f8fafd', grid: '#e4e8ec',
    title: '#192029', sub: '#6f757c', muted: '#535961', accent: '#0076ed',
    tile: '#ffffff', tileBorder: '#c3c8cf', icon: '#2b3340', shadow: 0.08,
    agent: { fill: '#f4f8fd', border: '#86bef5', title: '#0076ed' },
    github: { fill: '#f1f4f7', border: '#c3c8cf', title: '#323841' },
    owner: { fill: '#faf6f3', border: '#dd7b2b', title: '#a64b00' },
    headerTile: false,
  },
  dark: {
    bg: '#0e1217', grid: '#1b1f25',
    title: '#e8ebf1', sub: '#8a9098', muted: '#a0a5ac', accent: '#569fff',
    tile: '#ffffff', tileBorder: '#3c434c', icon: '#2b3340', shadow: 0.35,
    agent: { fill: '#121b25', border: '#345d92', title: '#569fff' },
    github: { fill: '#161b21', border: '#3c434c', title: '#c9ced4' },
    owner: { fill: '#1b1715', border: '#e0843e', title: '#f2a26a' },
    headerTile: true,
  },
};

// ---------------------------------------------------------------------------
// Layout (CSS px; rendered at 2x to 2700x1042)
// ---------------------------------------------------------------------------
const W = 1350, H = 521, GRID = 24, TILE = 60, R1 = 180, R2 = 360;
const SANS = "Inter, 'SF Pro Text', -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif";
const MONO = "'DejaVu Sans Mono', Menlo, 'SF Mono', Consolas, monospace";

const NODES = {
  you:      { x: 55,   y: R1, icon: 'user',             title: 'You',            sub: ['task · model'] },
  herdr:    { x: 170,  y: R1, icon: 'square-terminal',  title: 'Herdr',          sub: ['sessions · status'] },
  claude:   { x: 322,  y: R1, brand: 'claude',          title: 'Claude Code',    sub: ['lead · plans, edits'] },
  subs:     { x: 452,  y: R1, icon: 'bot',              title: 'Subagents',      sub: ['backend · frontend ·', 'fix'] },
  check:    { x: 582,  y: R1, icon: 'list-checks',      title: 'make check',     sub: ['lint · tests ·', 'ratchets'] },
  advisor:  { x: 322,  y: R2, icon: 'brain',            title: 'advisor',        sub: ['Opus · read-only'] },
  risk:     { x: 452,  y: R2, icon: 'gauge',            title: 'ai-risk',        sub: ['tier from the diff'] },
  reviewer: { x: 582,  y: R2, icon: 'scan-search',      title: 'reviewer',       sub: ['Sonnet · read-only'] },
  pr:       { x: 778,  y: R1, icon: 'git-pull-request', title: 'Pull request',   sub: ['agent/<topic>'] },
  actions:  { x: 908,  y: R1, brand: 'githubactions',   title: 'GitHub Actions', sub: ['CI · policy check'] },
  owner:    { x: 1170, y: R1, icon: 'git-merge',        title: 'You',            sub: ['approve · merge'] },
  cloudrun: { x: 1100, y: R2, icon: 'rocket',           title: 'Cloud Run',      sub: ['approved deploy job'] },
  netlify:  { x: 1240, y: R2, brand: 'netlify',         title: 'Netlify',        sub: ['frontend deploy'] },
};

const BOXES = [
  { kind: 'agent',  x: 232,  y: 90, w: 440, h: 390, icon: 'box',       label: 'Agent containers · bin/agent --slot a | b | c', stack: 2 },
  { kind: 'github', x: 702,  y: 90, w: 283, h: 208, brand: 'github',   label: 'GitHub' },
  { kind: 'owner',  x: 1015, y: 90, w: 310, h: 390, icon: 'user-check', label: 'Owner only' },
];

const BRAND_COLOR = { claude: '#d97757', github: '#181717', githubactions: '#2088ff', netlify: '#05bdba' };

// ---------------------------------------------------------------------------
// Rendering helpers
// ---------------------------------------------------------------------------
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const half = TILE / 2;

function iconSvg({ icon, brand }, cx, cy, size, color) {
  const s = size / 24, x = cx - size / 2, y = cy - size / 2;
  if (brand) {
    return `<path transform="translate(${x} ${y}) scale(${s})" d="${BRAND[brand]}" fill="${BRAND_COLOR[brand]}"/>`;
  }
  return `<g transform="translate(${x} ${y}) scale(${s})" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${LUCIDE[icon]}</g>`;
}

function node(n, t) {
  const x = n.x - half, y = n.y - half;
  let out = `<rect x="${x}" y="${y + 2}" width="${TILE}" height="${TILE}" rx="11" fill="#000" opacity="${t.shadow}" filter="url(#blur)"/>`;
  out += `<rect x="${x}" y="${y}" width="${TILE}" height="${TILE}" rx="11" fill="${t.tile}" stroke="${t.tileBorder}" stroke-width="1"/>`;
  out += iconSvg(n, n.x, n.y, n.brand ? 30 : 28, t.icon);
  const ty = n.y + half + 22;
  out += `<text x="${n.x}" y="${ty}" text-anchor="middle" font-family="${SANS}" font-weight="600" font-size="13" fill="${t.title}">${esc(n.title)}</text>`;
  n.sub.forEach((line, i) => {
    const sy = ty + 17 + i * 13;
    const w = line.length * 5.5 + 6;
    out += `<rect x="${n.x - w / 2}" y="${sy - 9.5}" width="${w}" height="13" rx="2" fill="${t.bg}" opacity="0.85"/>`;
    out += `<text x="${n.x}" y="${sy}" text-anchor="middle" font-family="${MONO}" font-size="9.2" fill="${t.sub}">${esc(line)}</text>`;
  });
  return out;
}

function box(b, t) {
  const c = t[b.kind];
  let out = '';
  for (let i = b.stack || 0; i >= 1; i--) {
    const o = i * 7;
    out += `<rect x="${b.x + o}" y="${b.y - o}" width="${b.w}" height="${b.h}" rx="12" fill="${c.fill}" stroke="${c.border}" stroke-width="1" opacity="${i === 1 ? 0.75 : 0.45}"/>`;
  }
  out += `<rect x="${b.x}" y="${b.y}" width="${b.w}" height="${b.h}" rx="12" fill="${c.fill}" stroke="${c.border}" stroke-width="1"/>`;
  const ix = b.x + 21, iy = b.y + 21;
  if (t.headerTile) {
    out += `<rect x="${ix - 9}" y="${iy - 9}" width="18" height="18" rx="4.5" fill="#ffffff"/>`;
    out += iconSvg(b, ix, iy, 12.5, '#2b3340');
  } else {
    out += iconSvg(b, ix, iy, 13, b.brand ? '#181717' : t.icon);
  }
  out += `<text x="${b.x + 36}" y="${iy + 4.5}" font-family="${SANS}" font-weight="600" font-size="12.5" fill="${c.title}">${esc(b.label)}</text>`;
  return out;
}

// Straight arrow from (x1,y1) to (x2,y2), arrowhead at the end (and start if both).
function arrow(x1, y1, x2, y2, { color, dashed, both, width = 1.3 }) {
  const dash = dashed ? ' stroke-dasharray="4 3.5"' : '';
  const head = (ax, ay, bx, by) => {
    const a = Math.atan2(by - ay, bx - ax), L = 8, Wd = 4.2;
    const p = (dx, dy) => `${bx - L * Math.cos(a) + dx * Math.sin(a)},${by - L * Math.sin(a) - dx * Math.cos(a) + dy}`;
    return `<path d="M${bx},${by} L${p(Wd, 0)} L${p(-Wd, 0)} Z" fill="${color}"/>`;
  };
  const a = Math.atan2(y2 - y1, x2 - x1), sh = 7;
  const ex = x2 - sh * Math.cos(a), ey = y2 - sh * Math.sin(a);
  const sx = both ? x1 + sh * Math.cos(a) : x1, sy = both ? y1 + sh * Math.sin(a) : y1;
  let out = `<line x1="${sx}" y1="${sy}" x2="${ex}" y2="${ey}" stroke="${color}" stroke-width="${width}"${dash}/>`;
  out += head(x1, y1, x2, y2);
  if (both) out += head(x2, y2, x1, y1);
  return out;
}

function label(x, y, text, color, anchor = 'middle') {
  return `<text x="${x}" y="${y}" text-anchor="${anchor}" font-family="${MONO}" font-size="10" fill="${color}">${esc(text)}</text>`;
}

// Horizontal arrow between two nodes on the same row, label above (or below).
function hEdge(a, b, text, t, { dy = 0, gap = 8, dashed, color, below, reverse } = {}) {
  const A = NODES[a], B = NODES[b];
  const dir = Math.sign(B.x - A.x);
  const x1 = A.x + dir * (half + gap), x2 = B.x - dir * (half + gap), y = A.y + dy;
  const c = color || t.accent;
  const [sx, ex] = reverse ? [x2, x1] : [x1, x2];
  return arrow(sx, y, ex, y, { color: c, dashed, width: dashed ? 1.1 : 1.3 }) +
    label((x1 + x2) / 2, below ? y + 15 : y - 7, text, c);
}

function edges(t) {
  const N = NODES;
  let out = '';
  // Main flow
  out += hEdge('you', 'herdr', 'task', t);
  out += hEdge('herdr', 'claude', 'launch', t, { dy: -8 });
  out += hEdge('herdr', 'claude', 'status', t, { dy: 9, dashed: true, below: true, reverse: true, color: t.muted });
  out += hEdge('claude', 'subs', 'delegate', t);
  out += hEdge('subs', 'check', 'diff', t);
  out += hEdge('check', 'pr', 'push + PR', t);
  out += hEdge('pr', 'actions', 'CI', t);
  out += hEdge('actions', 'owner', 'ready to merge', t);
  // Review loop inside the container
  out += arrow(N.claude.x, N.claude.y + 77, N.advisor.x, N.advisor.y - half - 6, { color: t.muted, both: true, width: 1.2 });
  out += label(N.claude.x + 10, 294, 'plan', t.muted, 'start');
  out += arrow(N.check.x, N.check.y + 83, N.reviewer.x, N.reviewer.y - half - 6, { color: t.muted, width: 1.2 });
  out += label(N.check.x - 10, 294, 'diff', t.muted, 'end');
  out += hEdge('risk', 'advisor', 'Sensitive', t, { dashed: true, color: t.muted });
  out += hEdge('risk', 'reviewer', 'Review+', t, { dashed: true, color: t.muted });
  // Owner split
  const o = N.owner, cr = N.cloudrun, nf = N.netlify, splitY = 300;
  out += `<path d="M${o.x},${o.y + 78} V${splitY} M${cr.x},${splitY} H${nf.x}" stroke="${t.accent}" stroke-width="1.3" fill="none"/>`;
  out += arrow(cr.x, splitY, cr.x, cr.y - half - 6, { color: t.accent });
  out += arrow(nf.x, splitY, nf.x, nf.y - half - 6, { color: t.accent });
  out += label((o.x + cr.x) / 2, splitY - 7, 'v* tag', t.accent);
  out += label((o.x + nf.x) / 2, splitY - 7, 'main', t.accent);
  return out;
}

function render(themeName) {
  const t = THEMES[themeName];
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W * 2}" height="${H * 2}" viewBox="0 0 ${W} ${H}">
<!-- Generated by agent-workflow.mjs (${themeName}). Edit the generator, not this file. -->
<defs>
  <pattern id="grid" width="${GRID}" height="${GRID}" patternUnits="userSpaceOnUse" x="-0.75" y="-0.75">
    <path d="M${GRID} 0 V${GRID} H0" fill="none" stroke="${t.grid}" stroke-width="1"/>
  </pattern>
  <filter id="blur" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="2.5"/></filter>
</defs>
<rect width="${W}" height="${H}" fill="${t.bg}"/>
<rect width="${W}" height="${H}" fill="url(#grid)"/>
${BOXES.map((b) => box(b, t)).join('\n')}
${edges(t)}
${Object.values(NODES).map((n) => node(n, t)).join('\n')}
</svg>
`;
}

for (const [name, file] of [['light', 'agent-workflow.svg'], ['dark', 'agent-workflow-dark.svg']]) {
  writeFileSync(join(HERE, file), render(name));
  console.log('wrote', file);
}
