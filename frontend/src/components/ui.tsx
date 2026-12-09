import type { ReactNode } from "react";
import type { Check } from "../types";

const TONES: Record<string, string> = {
  ok: "bg-green-50 text-ok border-green-200",
  warn: "bg-amber-50 text-warn border-amber-200",
  bad: "bg-red-50 text-bad border-red-200",
  neutral: "bg-brand-50 text-ink/70 border-brand-100",
  info: "bg-brand-50 text-brand-700 border-brand-600/20",
};

export function Badge({ tone = "neutral", children }: { tone?: keyof typeof TONES; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium ${TONES[tone]}`}>
      {children}
    </span>
  );
}

export const statusTone: Record<string, keyof typeof TONES> = {
  en_auditoria: "warn", auditado: "info", validado: "ok", observado: "bad",
  cumple: "ok", revisar: "warn", falta: "bad",
  sin_antecedentes: "ok", con_antecedentes: "bad", pendiente: "neutral", no_disponible: "warn", reservado: "neutral",
  // Verificación de identidad (IDV)
  pending: "neutral", in_review: "warn", approved: "ok", rejected: "bad",
};

export const statusLabel: Record<string, string> = {
  en_auditoria: "En auditoría", auditado: "Auditado", validado: "Validado", observado: "Observado",
  cumple: "Cumple", revisar: "Revisar", falta: "Falta",
  sin_antecedentes: "Sin antecedentes", con_antecedentes: "Con antecedentes",
  pendiente: "Pendiente", no_disponible: "Servicio no disponible", reservado: "Gestionado por el equipo",
  // Verificación de identidad (IDV)
  pending: "Pendiente", in_review: "En revisión", approved: "Verificada", rejected: "Rechazada",
};

export function StatusBadge({ value }: { value: string }) {
  return <Badge tone={statusTone[value] ?? "neutral"}>{statusLabel[value] ?? value}</Badge>;
}

export function ProgressBar({ value }: { value: number }) {
  return (
    <div className="h-2 w-full rounded-full bg-brand-100" role="progressbar" aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}>
      <div className="bar-fill h-2 rounded-full bg-gradient-to-r from-brand-500 to-mint-500 transition-all" style={{ width: `${Math.round(value * 100)}%` }} />
    </div>
  );
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  return <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-bad">{message}</p>;
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="card p-4">
      <p className="label">{label}</p>
      <p className="mt-1 font-display text-3xl font-bold">{value}</p>
      {hint && <p className="mt-1 text-xs text-ink/60">{hint}</p>}
    </div>
  );
}

export const fmtDate = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("es-BO", { dateStyle: "medium", timeStyle: "short" }) : "—";

const CHECK_STYLE: Record<Check["level"], { icon: string; cls: string; label: string }> = {
  error: { icon: "✕", cls: "text-bad", label: "Problema" },
  warn: { icon: "!", cls: "text-warn", label: "Revisar" },
  info: { icon: "i", cls: "text-brand-700", label: "Información" },
};

/** Lista de comprobaciones de verificación (problema / revisar / información). */
export function CheckList({ checks }: { checks: Check[] }) {
  if (checks.length === 0) return null;
  return (
    <ul className="mt-1 space-y-1 text-sm">
      {checks.map((c) => {
        const st = CHECK_STYLE[c.level];
        return (
          <li key={c.code + c.message} className={`flex gap-2 ${st.cls}`}>
            <span aria-label={st.label} className="mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-current text-[10px] font-bold">{st.icon}</span>
            <span>{c.message}</span>
          </li>
        );
      })}
    </ul>
  );
}

/** Barra fina de confianza (0..1) con el porcentaje; marca en ámbar lo que conviene confirmar. */
export function ConfidenceBar({ value, low = 0.75 }: { value: number; low?: number }) {
  const pct = Math.round(value * 100);
  return (
    <span className="inline-flex items-center gap-2" title={`Confianza ${pct}%`}>
      <span className="h-1.5 w-20 rounded-full bg-brand-100" aria-hidden="true">
        <span className={`block h-1.5 rounded-full ${value < low ? "bg-warn" : "bg-ok"}`} style={{ width: `${pct}%` }} />
      </span>
      <span className="text-xs tabular-nums text-ink/70">{pct}%</span>
    </span>
  );
}
