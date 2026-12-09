import type { ReactNode } from "react";

/* ---------- Iconos (trazo simple, heredan el color con currentColor) ---------- */

const PATHS: Record<string, ReactNode> = {
  user: <><circle cx="12" cy="8" r="4" /><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7" /></>,
  users: <><circle cx="9" cy="8" r="3.5" /><path d="M2 20c0-3.6 3-6 7-6s7 2.4 7 6" /><circle cx="17.5" cy="9" r="2.5" /><path d="M17 14c3 .2 5 2 5 5" /></>,
  upload: <><path d="M12 16V4" /><path d="m7 9 5-5 5 5" /><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></>,
  chart: <><path d="M4 20V10" /><path d="M10 20V4" /><path d="M16 20v-8" /><path d="M22 20H2" /></>,
  shield: <><path d="M12 3 4 6v6c0 5 3.4 8.3 8 9 4.6-.7 8-4 8-9V6l-8-3Z" /><path d="m9 12 2 2 4-4" /></>,
  heart: <path d="M12 21s-7-4.5-9.3-9A5.3 5.3 0 0 1 12 6.6 5.3 5.3 0 0 1 21.3 12C19 16.5 12 21 12 21Z" />,
  home: <><path d="m3 11 9-8 9 8" /><path d="M5 10v10h14V10" /><path d="M10 20v-6h4v6" /></>,
  file: <><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" /><path d="M14 3v5h5" /></>,
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  star: <path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9L12 3Z" />,
  lock: <><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></>,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  check: <path d="m5 12 5 5 9-10" />,
  pin: <><path d="M12 21s7-6 7-11a7 7 0 0 0-14 0c0 5 7 11 7 11Z" /><circle cx="12" cy="10" r="2.5" /></>,
};

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 24, className = "" }: { name: IconName; size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      {PATHS[name]}
    </svg>
  );
}

/* ---------- Personas estilizadas (originales, genéricas) ---------- */

interface PersonProps { x: number; y: number; h: number; body: string; hair: string; skin?: string }

function Person({ x, y, h, body, hair, skin = "#ffd9b8" }: PersonProps) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect x={-h * 0.24} y={-h * 0.56} width={h * 0.48} height={h * 0.56} rx={h * 0.18} fill={body} />
      <circle cx={0} cy={-h * 0.72} r={h * 0.21} fill={skin} />
      <path d={`M ${-h * 0.21} ${-h * 0.75} a ${h * 0.21} ${h * 0.21} 0 0 1 ${h * 0.42} 0 z`} fill={hair} />
      <circle cx={-h * 0.07} cy={-h * 0.71} r={h * 0.018} fill="#1b2a41" />
      <circle cx={h * 0.07} cy={-h * 0.71} r={h * 0.018} fill="#1b2a41" />
      <path d={`M ${-h * 0.06} ${-h * 0.65} q ${h * 0.06} ${h * 0.05} ${h * 0.12} 0`} stroke="#1b2a41" strokeWidth={h * 0.015} fill="none" strokeLinecap="round" />
    </g>
  );
}

/** Escena de portada: casa, árbol, nubes y una familia. Todo es ilustración original. */
export function HeroScene({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 520 420" className={className} role="img" aria-label="Ilustración de una familia frente a su hogar">
      <defs>
        <linearGradient id="hs-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#bde0ff" />
          <stop offset="1" stopColor="#fdeaf0" />
        </linearGradient>
        <linearGradient id="hs-hill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#8fe3c6" />
          <stop offset="1" stopColor="#5fd0a8" />
        </linearGradient>
      </defs>
      <rect width="520" height="420" rx="36" fill="url(#hs-sky)" />

      <g className="animate-pulse-soft" style={{ transformOrigin: "420px 90px" }}>
        <circle cx="420" cy="90" r="46" fill="#ffe08a" />
        <circle cx="420" cy="90" r="64" fill="#ffe08a" opacity="0.28" />
      </g>

      <g className="animate-drift" opacity="0.95">
        <ellipse cx="110" cy="80" rx="48" ry="17" fill="#fff" />
        <ellipse cx="140" cy="68" rx="30" ry="15" fill="#fff" />
        <ellipse cx="86" cy="70" rx="24" ry="12" fill="#fff" />
      </g>
      <g className="animate-drift" style={{ animationDelay: "-9s" }} opacity="0.9">
        <ellipse cx="300" cy="138" rx="38" ry="13" fill="#fff" />
        <ellipse cx="322" cy="128" rx="24" ry="12" fill="#fff" />
      </g>

      <path d="M0 300 Q130 230 260 292 T520 270 V420 H0 Z" fill="#b9ecd9" />
      <path d="M0 340 Q160 290 300 332 T520 322 V420 H0 Z" fill="url(#hs-hill)" />

      {/* Casa */}
      <g transform="translate(70 168)">
        <rect x="0" y="62" width="150" height="104" rx="6" fill="#fff4e0" />
        <path d="M-14 66 75 -2l89 68z" fill="#ff7d96" />
        <rect x="58" y="108" width="34" height="58" rx="6" fill="#55acf7" />
        <circle cx="86" cy="138" r="2.6" fill="#fff" />
        <rect x="14" y="88" width="30" height="28" rx="5" fill="#bde0ff" />
        <rect x="106" y="88" width="30" height="28" rx="5" fill="#bde0ff" />
        <path d="M29 88v28M14 102h30M121 88v28M106 102h30" stroke="#fff" strokeWidth="2" />
        <rect x="108" y="14" width="18" height="30" rx="3" fill="#e5506d" />
      </g>

      {/* Árbol */}
      <g transform="translate(400 250)">
        <rect x="-7" y="30" width="14" height="60" rx="5" fill="#b9825a" />
        <circle cx="0" cy="12" r="44" fill="#3fc79a" />
        <circle cx="-26" cy="34" r="26" fill="#2fb98c" />
        <circle cx="28" cy="30" r="28" fill="#4fd3a8" />
        <circle cx="-10" cy="4" r="5" fill="#ffbf1f" /><circle cx="22" cy="18" r="5" fill="#ff6b8b" /><circle cx="-26" cy="26" r="4" fill="#ffbf1f" />
      </g>

      {/* Familia */}
      <Person x={262} y={356} h={104} body="#7c6cf0" hair="#4a3b2b" />
      <Person x={318} y={356} h={98} body="#ff6b8b" hair="#2b2b3a" />
      <Person x={290} y={358} h={64} body="#ffbf1f" hair="#7a4a2a" />
      <Person x={350} y={358} h={56} body="#2fc99a" hair="#2b2b3a" />

      <g className="animate-float" style={{ transformOrigin: "300px 160px" }}>
        <path d="M300 178s-26-16-34-33a19 19 0 0 1 34-14 19 19 0 0 1 34 14c-8 17-34 33-34 33Z" fill="#ff6b8b" />
      </g>
      <g className="animate-float-slow" style={{ transformOrigin: "360px 190px" }}>
        <path d="M360 204s-12-7-16-15a9 9 0 0 1 16-7 9 9 0 0 1 16 7c-4 8-16 15-16 15Z" fill="#ffbf1f" />
      </g>
    </svg>
  );
}
