import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { ErrorNote } from "../components/ui";
import { monthRange, periodProblem, todayLocal } from "../dates";
import type { ReportSection } from "../types";

const DESCRIPTION: Record<string, string> = {
  expedientes: "Estado, REJAP, avance de requisitos y tiempos de auditoría de cada expediente.",
  documentos: "Cada documento cargado: tipo declarado y detectado, motor OCR, confianza y alertas.",
  familias: "Familias postulantes con sus preferencias y el estado de su expediente.",
  ninos: "Perfiles de niñas, niños y adolescentes en espera (solo iniciales y rasgos generales).",
  vinculaciones: "Decisiones humanas de vinculación: validadas y descartadas, con quién decidió.",
  intereses: "Familias que manifestaron interés en un perfil, para el equipo técnico.",
  eficiencia: "Indicadores de tiempo de auditoría frente a la línea base manual.",
  usuarios: "Cuentas, roles, estado y último ingreso (correos enmascarados).",
  bitacora: "Todos los accesos y acciones del sistema. Filtros avanzados en «Registro de accesos».",
};

const INPUT = "rounded-lg border border-brand-200 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-600/20";

export default function Reportes() {
  const { user } = useAuth();
  const [sections, setSections] = useState<ReportSection[]>([]);
  const [desde, setDesde] = useState("");
  const [hasta, setHasta] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const rangeProblem = periodProblem(desde, hasta);
  const invalidRange = rangeProblem !== null;
  const today = todayLocal();

  useEffect(() => { api.reportCatalog().then(setSections).catch((e) => setError(e.message)); }, []);

  async function run(id: string, job: () => Promise<void>) {
    setBusy(id); setError(null);
    try { await job(); }
    catch (e) { setError(e instanceof Error ? e.message : "No se pudo generar el reporte"); }
    finally { setBusy(null); }
  }

  const period = (supports: boolean) => (supports ? { desde: desde || undefined, hasta: hasta || undefined } : {});

  return (
    <div className="space-y-6">
      <header>
        <h2 className="font-display text-2xl font-bold">Reportes</h2>
        <p className="max-w-3xl text-sm text-ink/70">
          Descarga cada apartado en <strong>Excel</strong> (para filtrar y analizar) o en <strong>PDF</strong> (para presentar).
          Los números de cédula salen enmascarados y cada descarga queda en la bitácora.
        </p>
      </header>
      <ErrorNote message={error} />

      <section className="card space-y-3 p-5">
        <h3 className="font-semibold">Período (opcional)</h3>
        <p className="text-sm text-ink/70">Filtra los apartados que tienen fecha (solo días que ya pasaron, hasta hoy). Para un reporte mensual, elige el mes y descarga el reporte general.</p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="block"><span className="label">Desde</span><input type="date" className={`${INPUT} mt-1`} max={hasta || today} value={desde} onChange={(e) => setDesde(e.target.value)} /></label>
          <label className="block"><span className="label">Hasta</span><input type="date" className={`${INPUT} mt-1`} min={desde || undefined} max={today} value={hasta} onChange={(e) => setHasta(e.target.value)} /></label>
          <button className="btn-ghost" onClick={() => { const [a, b] = monthRange(0); setDesde(a); setHasta(b); }}>Este mes</button>
          <button className="btn-ghost" onClick={() => { const [a, b] = monthRange(-1); setDesde(a); setHasta(b); }}>Mes anterior</button>
          <button className="btn-ghost" onClick={() => { setDesde(""); setHasta(""); }}>Todo</button>
        </div>
        {rangeProblem && <p role="alert" className="text-sm text-bad">{rangeProblem}</p>}
        <div className="flex flex-wrap items-center gap-2 border-t border-brand-100 pt-3">
          <span className="text-sm font-semibold">Reporte general (todas las secciones)</span>
          <button className="btn-ghost" disabled={!!busy || invalidRange} onClick={() => run("g-x", () => api.downloadGeneral("xlsx", desde || undefined, hasta || undefined))}>{busy === "g-x" ? "Generando…" : "Excel"}</button>
          <button className="btn-primary" disabled={!!busy || invalidRange} onClick={() => run("g-p", () => api.downloadGeneral("pdf", desde || undefined, hasta || undefined))}>{busy === "g-p" ? "Generando…" : "PDF detallado"}</button>
        </div>
      </section>

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {sections.map((s) => (
          <article key={s.key} className="card flex flex-col justify-between p-5">
            <div>
              <h3 className="font-semibold">{s.title}</h3>
              <p className="mt-1 text-sm text-ink/70">{DESCRIPTION[s.key]}</p>
              <p className="mt-2 text-xs text-ink/50">{s.restricted ? "Reservado al supervisor · " : ""}{s.supports_period ? "Admite período" : "Sin filtro de período"}</p>
            </div>
            <div className="mt-4 flex gap-2">
              {(["xlsx", "pdf"] as const).map((fmt) => (
                <button key={fmt} className={fmt === "pdf" ? "btn-primary" : "btn-ghost"} disabled={!!busy || invalidRange}
                  onClick={() => run(`${s.key}-${fmt}`, () => api.downloadReport(s.key, fmt, period(s.supports_period)))}>
                  {busy === `${s.key}-${fmt}` ? "Generando…" : fmt === "xlsx" ? "Excel" : "PDF"}
                </button>
              ))}
            </div>
          </article>
        ))}
      </div>
      {user?.role !== "supervisor" && (
        <p className="text-xs text-ink/60">Los reportes de usuarios y de la bitácora completa están reservados al supervisor.</p>
      )}
    </div>
  );
}
