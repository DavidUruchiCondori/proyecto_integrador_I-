import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { Badge, ErrorNote, Stat, fmtDate } from "../components/ui";
import { periodProblem, todayLocal } from "../dates";
import type { AuditEntry, AuditFilters, AuditSummary } from "../types";

const PAGE = 50;
const INPUT = "rounded-lg border border-brand-200 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-600/20";
const LEVEL_TONE = { info: "neutral", warn: "warn", error: "bad" } as const;
const LEVEL_LABEL = { info: "Info", warn: "Alerta", error: "Error" } as const;

/** Bitácora completa: solo la ve el rol más alto (el servidor lo impone; aquí solo se muestra). */
export default function AuditLog() {
  const [draft, setDraft] = useState<AuditFilters>({});
  const [filters, setFilters] = useState<AuditFilters>({});
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [summary, setSummary] = useState<AuditSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState<string | null>(null);

  const load = useCallback(async (f: AuditFilters) => {
    setBusy(true); setError(null);
    try {
      const [page, sum] = await Promise.all([api.auditLog(f, undefined, PAGE), api.auditSummary(f)]);
      setRows(page.rows); setTotal(page.total); setSummary(sum);
    } catch (e) { setError(e instanceof Error ? e.message : "No se pudo cargar la bitácora"); }
    finally { setBusy(false); }
  }, []);

  useEffect(() => { load(filters); }, [filters, load]);

  async function more() {
    if (rows.length === 0) return;
    setBusy(true);
    try {
      // Cursor (no desplazamiento): sigue estable aunque entren registros nuevos mientras lees.
      const page = await api.auditLog(filters, rows[rows.length - 1].id, PAGE);
      setRows((r) => [...r, ...page.rows]);
    } catch (e) { setError(e instanceof Error ? e.message : "Error"); }
    finally { setBusy(false); }
  }

  async function exportAs(fmt: "xlsx" | "pdf") {
    setExporting(fmt); setError(null);
    try { await api.downloadReport("bitacora", fmt, filters); }
    catch (e) { setError(e instanceof Error ? e.message : "No se pudo generar el reporte"); }
    finally { setExporting(null); }
  }

  const set = (k: keyof AuditFilters) => (v: string) => setDraft((d) => ({ ...d, [k]: v || undefined }));
  const rangeProblem = periodProblem(draft.desde, draft.hasta);
  const invalidRange = rangeProblem !== null;
  const today = todayLocal();

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="font-display text-2xl font-bold">Bitácora de accesos y acciones</h2>
          <p className="max-w-3xl text-sm text-ink/70">
            Trazabilidad Zero-Trust: se registra <strong>toda</strong> petición al sistema (quién, desde qué IP, qué ruta y qué respondió el servidor)
            además de cada acción importante. Nunca se guardan contraseñas, tokens ni números de cédula completos. Visible solo para el supervisor.
          </p>
        </div>
        <div className="flex gap-2">
          <button className="btn-ghost" disabled={!!exporting || invalidRange} onClick={() => exportAs("xlsx")}>{exporting === "xlsx" ? "Generando…" : "Excel"}</button>
          <button className="btn-primary" disabled={!!exporting || invalidRange} onClick={() => exportAs("pdf")}>{exporting === "pdf" ? "Generando…" : "PDF"}</button>
        </div>
      </header>

      {summary && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label="Registros" value={summary.total} hint="con los filtros actuales" />
          <Stat label="Informativos" value={summary.por_nivel.info} />
          <Stat label="Alertas" value={summary.por_nivel.warn} hint="accesos denegados, ingresos fallidos, errores 4xx" />
          <Stat label="Errores del servidor" value={summary.por_nivel.error} />
        </div>
      )}

      <form className="card flex flex-wrap items-end gap-3 p-4" onSubmit={(e) => { e.preventDefault(); if (!invalidRange) setFilters(draft); }}>
        <label className="block"><span className="label">Buscar</span>
          <input className={`${INPUT} mt-1 w-48`} maxLength={100} placeholder="usuario, ruta, IP, detalle…" value={draft.q ?? ""} onChange={(e) => set("q")(e.target.value)} /></label>
        <label className="block"><span className="label">Usuario</span>
          <select className={`${INPUT} mt-1`} value={draft.usuario ?? ""} onChange={(e) => set("usuario")(e.target.value)}>
            <option value="">Todos</option>{summary?.usuarios.map((u) => <option key={u} value={u}>{u === "anonimo" ? "Sin sesión" : u}</option>)}</select></label>
        <label className="block"><span className="label">Acción</span>
          <select className={`${INPUT} mt-1`} value={draft.accion ?? ""} onChange={(e) => set("accion")(e.target.value)}>
            <option value="">Todas</option>{summary?.acciones.map((a) => <option key={a.codigo} value={a.codigo}>{a.etiqueta}</option>)}</select></label>
        <label className="block"><span className="label">Tipo</span>
          <select className={`${INPUT} mt-1`} value={draft.categoria ?? ""} onChange={(e) => set("categoria")(e.target.value)}>
            <option value="">Todos</option><option value="evento">Eventos</option><option value="http">Peticiones HTTP</option></select></label>
        <label className="block"><span className="label">Nivel</span>
          <select className={`${INPUT} mt-1`} value={draft.nivel ?? ""} onChange={(e) => set("nivel")(e.target.value)}>
            <option value="">Todos</option><option value="info">Info</option><option value="warn">Alerta</option><option value="error">Error</option></select></label>
        <label className="block"><span className="label">Desde</span>
          <input type="date" className={`${INPUT} mt-1`} max={draft.hasta || today} value={draft.desde ?? ""} onChange={(e) => set("desde")(e.target.value)} /></label>
        <label className="block"><span className="label">Hasta</span>
          <input type="date" className={`${INPUT} mt-1`} min={draft.desde || undefined} max={today} value={draft.hasta ?? ""} onChange={(e) => set("hasta")(e.target.value)} /></label>
        <button className="btn-primary" disabled={busy || invalidRange}>Filtrar</button>
        <button type="button" className="btn-ghost" onClick={() => { setDraft({}); setFilters({}); }}>Limpiar</button>
        {rangeProblem && <p role="alert" className="w-full text-sm text-bad">{rangeProblem}</p>}
      </form>

      <ErrorNote message={error} />
      <div className="card overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-brand-100 text-xs uppercase text-ink/60">
            <tr><th className="p-3">Fecha</th><th className="p-3">Usuario</th><th className="p-3">Qué hizo</th>
              <th className="p-3">Descripción</th><th className="p-3">IP</th><th className="p-3">Nivel</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="border-b border-brand-50 align-top last:border-0">
                <td className="whitespace-nowrap p-3 text-ink/60">{fmtDate(r.created_at)}</td>
                <td className="p-3">{r.actor}{r.role && <span className="block text-xs text-ink/50">{r.role}</span>}</td>
                <td className={`p-3 font-medium ${r.level !== "info" ? "text-bad" : ""}`}>
                  {r.titulo}
                  <span className="block text-xs font-normal text-ink/50">{r.category === "http" ? "Petición" : "Evento"}</span>
                </td>
                <td className="max-w-md p-3 text-ink/80">
                  {r.descripcion}
                  <details className="mt-1 text-xs text-ink/50">
                    <summary className="cursor-pointer">Detalle técnico</summary>
                    <p className="mt-1 break-all font-mono">{r.action}{r.detail ? ` · ${r.detail}` : ""}</p>
                  </details>
                </td>
                <td className="whitespace-nowrap p-3 text-xs text-ink/60">{r.ip ?? "—"}</td>
                <td className="p-3"><Badge tone={LEVEL_TONE[r.level]}>{LEVEL_LABEL[r.level]}</Badge></td>
              </tr>
            ))}
            {rows.length === 0 && !busy && <tr><td colSpan={6} className="p-6 text-center text-ink/60">Sin registros para estos filtros.</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between text-sm text-ink/70">
        <span>Mostrando {rows.length} de {total}</span>
        {rows.length < total && <button className="btn-ghost" disabled={busy} onClick={more}>{busy ? "Cargando…" : "Cargar más"}</button>}
      </div>
    </div>
  );
}
