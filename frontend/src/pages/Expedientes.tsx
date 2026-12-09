import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { CheckList, ErrorNote, ProgressBar, StatusBadge, fmtDate } from "../components/ui";
import type { ExpedienteDetail, ExpedienteSummary, Family } from "../types";

export default function Expedientes() {
  const { user } = useAuth();
  const [list, setList] = useState<ExpedienteSummary[]>([]);
  const [families, setFamilies] = useState<Family[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canEdit = user?.role === "tecnico" || user?.role === "supervisor";

  const reload = useCallback(() => {
    api.expedientes().then(setList).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    reload();
    api.families().then(setFamilies).catch(() => {});
  }, [reload]);

  const withoutExp = families.filter((f) => !list.some((e) => e.family.id === f.id));

  async function create(familyId: number) {
    setError(null);
    try { const d = await api.createExpediente(familyId); reload(); setSelected(d.id); }
    catch (e) { setError(e instanceof Error ? e.message : "Error"); }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
      <aside className="space-y-3">
        <h2 className="font-display text-2xl font-bold">Expedientes</h2>
        <ErrorNote message={error} />
        <ul className="space-y-2">
          {list.map((e) => (
            <li key={e.id}>
              <button onClick={() => setSelected(e.id)}
                className={`card w-full p-3 text-left hover:border-brand-600 ${selected === e.id ? "border-brand-600 ring-1 ring-brand-600" : ""}`}>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold">{e.family.display_name}</p>
                    <p className="text-xs text-ink/60">{e.family.code} · {e.family.city}</p>
                  </div>
                  <StatusBadge value={e.status} />
                </div>
                <div className="mt-2"><ProgressBar value={e.requirements.progress} /></div>
                <p className="mt-1 text-xs text-ink/60">{e.requirements.cumple}/{e.requirements.total} requisitos · REJAP: {e.rejap_status.replace("_", " ")}</p>
              </button>
            </li>
          ))}
        </ul>
        {canEdit && withoutExp.length > 0 && (
          <div className="card p-3">
            <p className="label">Abrir nuevo expediente</p>
            <select className="mt-2 w-full rounded-lg border border-brand-200 px-2 py-2 text-sm" defaultValue=""
              onChange={(ev) => { if (ev.target.value) create(Number(ev.target.value)); ev.target.value = ""; }}>
              <option value="">Seleccionar familia…</option>
              {withoutExp.map((f) => <option key={f.id} value={f.id}>{f.code} · {f.display_name}</option>)}
            </select>
          </div>
        )}
      </aside>
      <section>
        {selected ? <Detail id={selected} canEdit={canEdit} isSupervisor={user?.role === "supervisor"} onChanged={reload} />
          : <p className="card p-8 text-ink/60">Selecciona un expediente para ver su checklist, la consulta REJAP y los documentos.</p>}
      </section>
    </div>
  );
}

function Detail({ id, canEdit, isSupervisor, onChanged }: { id: number; canEdit: boolean; isSupervisor: boolean; onChanged: () => void }) {
  const [d, setD] = useState<ExpedienteDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploadKey, setUploadKey] = useState<string | null>(null);

  useEffect(() => { setD(null); setError(null); api.expediente(id).then(setD).catch((e) => setError(e.message)); }, [id]);

  async function run(label: string, fn: () => Promise<ExpedienteDetail>) {
    setBusy(label); setError(null);
    try { setD(await fn()); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : "Error"); }
    finally { setBusy(null); }
  }

  if (error && !d) return <ErrorNote message={error} />;
  if (!d) return <p className="text-ink/60">Cargando…</p>;

  const locked = d.status === "validado";

  return (
    <div className="space-y-5">
      <header className="card p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="font-display text-xl font-bold">{d.family.display_name}</h3>
            <p className="text-sm text-ink/60">{d.family.code} · {d.family.city} · creado {fmtDate(d.created_at)}</p>
          </div>
          <div className="flex items-center gap-2">
            <button className="btn-ghost" disabled={busy === "pdf"}
              onClick={async () => { setBusy("pdf"); setError(null); try { await api.downloadExpedientePdf(d.id); } catch (e) { setError(e instanceof Error ? e.message : "No se pudo generar el PDF"); } finally { setBusy(null); } }}>
              {busy === "pdf" ? "Generando…" : "Ficha PDF"}
            </button>
            <StatusBadge value={d.status} />
          </div>
        </div>
        <div className="mt-4"><ProgressBar value={d.requirements.progress} /></div>
        <p className="mt-1 text-sm text-ink/70">
          {d.requirements.cumple} cumplen · {d.requirements.revisar} por revisar · {d.requirements.falta} faltan
        </p>
        {d.status === "validado" && <p className="mt-2 text-sm text-ok">Validado por {d.validated_by} el {fmtDate(d.validated_at)}</p>}
        {d.status === "observado" && <p className="mt-2 text-sm text-bad">La consulta REJAP reportó antecedentes: el expediente queda observado y requiere revisión profesional.</p>}
      </header>

      <ErrorNote message={error} />

      <section className="card p-5">
        <h4 className="font-semibold">Checklist de requisitos (Ley 548)</h4>
        <ul className="mt-3 divide-y divide-brand-100">
          {d.requirement_results.map((r) => (
            <li key={r.key} className="py-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-medium">{r.label}</p>
                  {r.confidence !== null && <p className="text-xs text-ink/60">Confianza de lectura {Math.round(r.confidence * 100)}%{r.fields.numero_ci ? ` · CI ${r.fields.numero_ci}` : ""}{r.fields.fecha_documento ? ` · emitido ${r.fields.fecha_documento}` : ""}</p>}
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge value={r.status} />
                  {canEdit && !locked && (
                    <button className="btn-ghost" disabled={busy !== null}
                      onClick={() => { setUploadKey(r.key); fileRef.current?.click(); }}>
                      {r.status === "falta" ? "Subir" : "Reemplazar"}
                    </button>
                  )}
                </div>
              </div>
              {r.checks && r.checks.length > 0
                ? <CheckList checks={r.checks} />
                : r.issues.length > 0 && <ul className="mt-1 list-disc pl-5 text-sm text-warn">{r.issues.map((i) => <li key={i}>{i}</li>)}</ul>}
            </li>
          ))}
        </ul>
        <input ref={fileRef} type="file" hidden accept=".txt,.pdf,.png,.jpg,.jpeg,.tif,.tiff,.bmp"
          onChange={(ev) => {
            const f = ev.target.files?.[0];
            if (f && uploadKey) run("upload", () => api.uploadDocument(id, uploadKey, f));
            ev.target.value = "";
          }} />
        {busy === "upload" && <p className="mt-2 text-sm text-ink/60">Procesando documento (OCR)…</p>}
      </section>

      <section className="card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h4 className="font-semibold">Verificación REJAP <span className="text-xs font-normal text-ink/60">(servicio simulado)</span></h4>
            <p className="mt-1 text-sm text-ink/70">
              <StatusBadge value={d.rejap_status} />
              {d.rejap_reference && <span className="ml-2 text-xs text-ink/60">Ref. {d.rejap_reference} · {fmtDate(d.rejap_checked_at)}</span>}
            </p>
          </div>
          {canEdit && !locked && (
            <button className="btn-primary" disabled={busy !== null} onClick={() => run("rejap", () => api.checkRejap(id))}>
              {busy === "rejap" ? "Consultando…" : "Consultar REJAP"}
            </button>
          )}
        </div>
        <p className="mt-3 text-xs text-ink/60">Demo: cédula terminada en 9 → con antecedentes; terminada en 0 → servicio no disponible; otra → sin antecedentes.</p>
      </section>

      {isSupervisor && (
        <section className="card flex flex-wrap items-center justify-between gap-3 p-5">
          <div>
            <h4 className="font-semibold">Validación profesional</h4>
            <p className="text-sm text-ink/70">Requiere auditoría completa y REJAP sin antecedentes. La decisión es humana.</p>
          </div>
          <button className="btn-primary" disabled={d.status !== "auditado" || busy !== null}
            onClick={() => run("validate", () => api.validate(id))}>Validar expediente</button>
        </section>
      )}

      <section className="card p-5">
        <h4 className="font-semibold">Documentos cargados</h4>
        {d.documents.length === 0 && <p className="mt-2 text-sm text-ink/60">Aún no hay documentos.</p>}
        <ul className="mt-3 space-y-2">
          {d.documents.map((doc) => (
            <li key={doc.id} className="rounded-lg bg-brand-50 p-3 text-sm">
              <p className="font-medium">{doc.filename} <span className="text-xs text-ink/60">· motor {doc.ocr_engine} · {fmtDate(doc.uploaded_at)} · {doc.uploaded_by}</span></p>
              <p className="mt-1 line-clamp-2 whitespace-pre-line text-xs text-ink/60">{doc.extracted_text || "(sin texto extraído)"}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
