import { useEffect, useState } from "react";
import { api } from "../api";
import { ErrorNote, Stat, statusLabel } from "../components/ui";
import type { Metrics } from "../types";

export default function Dashboard() {
  const [m, setM] = useState<Metrics | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api.metrics().then(setM).catch((e) => setError(e.message)); }, []);

  if (error) return <ErrorNote message={error} />;
  if (!m) return <p className="text-ink/60">Cargando métricas…</p>;

  const base = m.tiempo_base_manual_min;
  const plat = m.tiempo_promedio_plataforma_min;
  const max = Math.max(base, plat ?? 0, 1);

  return (
    <div className="space-y-6">
      <header>
        <h2 className="font-display text-2xl font-bold">Panel de eficiencia</h2>
        <p className="text-sm text-ink/70">Responde a la pregunta de investigación: ¿cuánto se reduce el tiempo de auditoría?</p>
      </header>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Expedientes" value={m.expedientes_total} />
        <Stat label="Auditorías completas" value={m.auditorias_completadas} />
        <Stat label="Reducción de tiempo" value={m.reduccion_pct !== null ? `${m.reduccion_pct}%` : "—"} hint="vs. línea base manual" />
        <Stat label="Vinculaciones validadas" value={m.vinculaciones_validadas} hint={`${m.vinculaciones_descartadas} descartadas`} />
      </div>

      <section className="card p-5">
        <h3 className="font-semibold">Tiempo de auditoría por expediente (minutos)</h3>
        <div className="mt-4 space-y-4">
          {[
            { name: "Proceso manual (línea base)", v: base, color: "bg-ink/30" },
            { name: "Con la plataforma (promedio)", v: plat, color: "bg-brand-600" },
          ].map((row) => (
            <div key={row.name}>
              <div className="flex justify-between text-sm">
                <span>{row.name}</span><span className="font-semibold">{row.v !== null ? `${Math.round(row.v)} min` : "—"}</span>
              </div>
              <div className="mt-1 h-4 rounded bg-brand-50">
                <div className={`h-4 rounded ${row.color}`} style={{ width: `${((row.v ?? 0) / max) * 100}%` }} />
              </div>
            </div>
          ))}
        </div>
        <p className="mt-4 rounded-lg bg-amber-50 p-3 text-xs text-warn">{m.nota}</p>
      </section>

      <section className="grid gap-4 md:grid-cols-2">
        <Breakdown title="Expedientes por estado" data={m.por_estado} />
        <Breakdown title="Consulta REJAP (simulada)" data={m.por_rejap} />
      </section>
    </div>
  );
}

function Breakdown({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data);
  return (
    <div className="card p-5">
      <h3 className="font-semibold">{title}</h3>
      <ul className="mt-3 space-y-2 text-sm">
        {entries.map(([k, v]) => (
          <li key={k} className="flex justify-between"><span>{statusLabel[k] ?? k}</span><span className="font-semibold">{v}</span></li>
        ))}
        {entries.length === 0 && <li className="text-ink/60">Sin datos</li>}
      </ul>
    </div>
  );
}
