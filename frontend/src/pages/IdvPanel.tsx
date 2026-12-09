import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { ErrorNote, Stat, StatusBadge, fmtDate } from "../components/ui";
import { signalLabel } from "../idvLiveness";
import type { IdvSession } from "../types";

const ARTIFACT_LABEL: Record<string, string> = {
  anverso: "Anverso del documento",
  reverso: "Reverso del documento",
  selfie: "Selfie con prueba de vida",
};

export default function IdvPanel() {
  const { user } = useAuth();
  const canDecide = user?.role === "supervisor";
  const [rows, setRows] = useState<IdvSession[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null); // session_id desplegada
  const [images, setImages] = useState<Record<string, string>>({});
  const [loadingImages, setLoadingImages] = useState(false);
  const [reason, setReason] = useState("");
  const [busySid, setBusySid] = useState<string | null>(null);
  const urlsRef = useRef<string[]>([]); // para revocar todas las URLs al desmontar

  const load = useCallback(async () => {
    try {
      setRows(await api.idvSessions(100));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo cargar el listado");
    }
  }, []);

  useEffect(() => { load(); }, [load]);
  useEffect(() => () => urlsRef.current.forEach((u) => URL.revokeObjectURL(u)), []);

  /** Abre o cierra una sesión; al abrirla descarga cada evidencia (cada consulta queda en la bitácora). */
  async function toggle(row: IdvSession) {
    const next = open === row.session_id ? null : row.session_id;
    setOpen(next);
    if (!next) return;
    setError(null);
    setLoadingImages(true);
    for (const a of row.artifacts) {
      const key = `${row.session_id}/${a.kind}`;
      if (images[key]) continue;
      try {
        const url = await api.idvArtifact(row.session_id, a.kind);
        urlsRef.current.push(url);
        setImages((m) => ({ ...m, [key]: url }));
      } catch (e) {
        setError(e instanceof Error ? e.message : "No se pudo cargar la evidencia");
      }
    }
    setLoadingImages(false);
  }

  async function decide(sid: string, decision: "approved" | "rejected") {
    setBusySid(sid);
    setError(null);
    try {
      const updated = await api.idvDecide(sid, decision, reason.trim());
      setRows((rs) => rs?.map((r) => (r.session_id === sid ? updated : r)) ?? rs);
      setReason("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo registrar la decisión");
    } finally {
      setBusySid(null);
    }
  }

  const count = (st: string) => (rows ?? []).filter((r) => r.status === st).length;

  return (
    <div className="space-y-5">
      <header>
        <h2 className="font-display text-2xl font-bold">Verificación de identidad</h2>
        <p className="mt-1 text-sm text-ink/60">
          Sesiones de documento + prueba de vida. Las imágenes solo se cargan al abrir una sesión y cada consulta
          de evidencia queda registrada en la bitácora. La aprobación o el rechazo corresponde a supervisión.
        </p>
      </header>

      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Sesiones" value={rows?.length ?? "—"} />
        <Stat label="En revisión" value={rows ? count("in_review") : "—"} />
        <Stat label="Verificadas" value={rows ? count("approved") : "—"} />
        <Stat label="Rechazadas" value={rows ? count("rejected") : "—"} />
      </div>

      {error && <ErrorNote message={error} />}

      <section className="card p-2 sm:p-4">
        {rows === null ? (
          <p className="p-4 text-sm text-ink/60">Cargando sesiones…</p>
        ) : rows.length === 0 ? (
          <p className="p-4 text-sm text-ink/60">Todavía no hay sesiones de verificación de identidad.</p>
        ) : (
          <ul className="divide-y divide-brand-100">
            {rows.map((row) => (
              <li key={row.session_id} className="p-4 sm:p-5">
                <button type="button" className="flex w-full flex-wrap items-center justify-between gap-3 text-left" onClick={() => toggle(row)}>
                  <div>
                    <p className="font-medium">{row.username}</p>
                    <p className="text-xs text-ink/60">Sesión {row.session_id.slice(0, 8)}… · iniciada el {fmtDate(row.created_at)} · proveedor: {row.provider}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge value={row.status} />
                    <span aria-hidden="true" className="text-ink/40">{open === row.session_id ? "▲" : "▼"}</span>
                  </div>
                </button>

                {open === row.session_id && (
                  <div className="mt-4 space-y-4">
                    {loadingImages && <p className="text-sm text-ink/60">Cargando evidencia…</p>}
                    <div className="grid gap-3 sm:grid-cols-3">
                      {row.artifacts.map((a) => (
                        <figure key={a.kind} className="rounded-xl border border-brand-100 p-3">
                          <figcaption className="text-xs font-medium text-ink/70">{ARTIFACT_LABEL[a.kind] ?? a.kind}</figcaption>
                          <p className="text-[11px] text-ink/50">{a.filename} · {Math.round(a.size / 1024)} KB</p>
                          {images[`${row.session_id}/${a.kind}`] && (
                            <img src={images[`${row.session_id}/${a.kind}`]} alt={`${ARTIFACT_LABEL[a.kind] ?? a.kind} de ${row.username}`}
                              className="mt-2 max-h-56 w-full rounded-lg border border-brand-100 bg-brand-50 object-contain" />
                          )}
                        </figure>
                      ))}
                    </div>

                    <div>
                      <p className="label">Prueba de vida declarada</p>
                      <ul className="mt-1 space-y-0.5 text-sm text-ink/70">
                        {Object.keys(row.liveness).length === 0
                          ? <li>Sin señales automáticas: la revisión humana evalúa la evidencia.</li>
                          : Object.entries(row.liveness).map(([k, v]) => <li key={k}>{signalLabel(k)}: <strong>{v}</strong></li>)}
                      </ul>
                    </div>

                    {row.status === "in_review" ? (
                      canDecide ? (
                        <div className="rounded-xl border border-brand-100 p-4">
                          <label className="label" htmlFor={`motivo-${row.session_id}`}>Motivo de la decisión (opcional)</label>
                          <textarea id={`motivo-${row.session_id}`} rows={2} maxLength={300}
                            value={reason} onChange={(e) => setReason(e.target.value)}
                            placeholder="P. ej.: «El rostro coincide con la cédula» o «La cédula se lee borrosa»"
                            className="mt-1 w-full rounded-lg border border-brand-100 px-3 py-2 text-sm focus:border-brand-600 focus:outline-none" />
                          <div className="mt-3 flex flex-wrap gap-2">
                            <button className="btn-primary" disabled={busySid !== null} onClick={() => decide(row.session_id, "approved")}>
                              {busySid === row.session_id ? "Registrando…" : "Aprobar identidad"}
                            </button>
                            <button className="btn-ghost text-bad" disabled={busySid !== null} onClick={() => decide(row.session_id, "rejected")}>
                              Rechazar
                            </button>
                          </div>
                        </div>
                      ) : (
                        <p className="text-sm text-ink/60">La aprobación o el rechazo corresponde al rol supervisor.</p>
                      )
                    ) : (
                      <p className="text-sm text-ink/60">
                        Decisión: <StatusBadge value={row.status} />{row.decided_by ? ` por ${row.decided_by}` : ""} · {fmtDate(row.decided_at)}
                        {row.reason ? ` — «${row.reason}»` : ""}
                      </p>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}