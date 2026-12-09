/** Avatar ilustrado y genérico (no son fotos reales: protege la identidad de niñas, niños y adolescentes). */

const PASTELS = ["#bde0ff", "#c8f4e2", "#ffefb8", "#ffdde4", "#e0daff", "#dbeeff"];
const HAIR = ["#4a3b2b", "#2b2b3a", "#7a4a2a", "#a0662f", "#1f1f2e"];
const BODY = ["#2f8cec", "#2fc99a", "#ffbf1f", "#ff6b8b", "#7c6cf0"];

function hash(text: string): number {
  let h = 0;
  for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) >>> 0;
  return h;
}

export default function Avatar({ seed, gender, age, size = 72 }: { seed: string; gender: string; age: number; size?: number }) {
  const h = hash(seed);
  const bg = PASTELS[h % PASTELS.length];
  const hair = HAIR[(h >> 3) % HAIR.length];
  const body = BODY[(h >> 5) % BODY.length];
  const baby = age <= 2;
  const headR = baby ? 21 : 17;
  const bodyH = baby ? 22 : 26 + Math.min(age, 14) * 0.8;
  const headY = 78 - bodyH - headR + 6;

  return (
    <svg width={size} height={size} viewBox="0 0 100 100" role="img" aria-label="Ilustración de perfil">
      <circle cx="50" cy="50" r="50" fill={bg} />
      <clipPath id={`av-${seed}`}><circle cx="50" cy="50" r="50" /></clipPath>
      <g clipPath={`url(#av-${seed})`}>
        <rect x={50 - 22} y={78 - bodyH} width="44" height={bodyH + 30} rx="18" fill={body} />
        {gender === "f" && !baby && (
          <>
            <circle cx={50 - headR + 1} cy={headY + 10} r="6" fill={hair} />
            <circle cx={50 + headR - 1} cy={headY + 10} r="6" fill={hair} />
          </>
        )}
        <circle cx="50" cy={headY} r={headR} fill="#ffd9b8" />
        <path d={`M ${50 - headR} ${headY - 1} a ${headR} ${headR} 0 0 1 ${headR * 2} 0 q ${-headR} ${-headR * 0.5} ${-headR * 2} 0 z`} fill={hair} />
        <circle cx="44" cy={headY + 2} r="1.8" fill="#1b2a41" />
        <circle cx="56" cy={headY + 2} r="1.8" fill="#1b2a41" />
        <path d={`M 45 ${headY + 8} q 5 4 10 0`} stroke="#1b2a41" strokeWidth="1.6" fill="none" strokeLinecap="round" />
        {baby && <circle cx="50" cy={headY - headR - 1} r="3" fill={hair} />}
      </g>
    </svg>
  );
}
