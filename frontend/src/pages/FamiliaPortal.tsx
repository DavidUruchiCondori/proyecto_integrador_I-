import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import DocGuide from "../components/DocGuide";
import IdvFamilyCard from "../components/IdvFamilyCard";
import { ErrorNote, ProgressBar, StatusBadge, fmtDate } from "../components/ui";
import type { ExpedienteDetail, RequirementGuide } from "../types";

const STATUS_MESSAGE: Record<string, { title: string; text: string; box: string }> = {
  en_auditoria: {
    title: "Estamos recibiendo tus documentos",
    text: "Sube los requisitos que faltan. Cuando estén completos, el equipo técnico continuará con la revisión.",
    box: "border-amber-200 bg-amber-50 text-warn",
  },
  auditado: {
    title: "Tu documentación está completa",
    text: "El equipo técnico realizará la validación final. No necesitas hacer nada más por ahora.",
    box: "border-brand-600/20 bg-brand-50 text-brand-700",
  },
  validado: {
    title: "Tu expediente fue validado",
    text: "El equipo técnico se pondrá en contacto contigo para los siguientes pasos.",
    box: "border-green-200 bg-green-50 text-ok",
  },
  observado: {
    title: "El equipo técnico necesita revisar tu expediente",
    text: "Un profesional se comunicará contigo. Mientras tanto no necesitas subir nada adicional.",
    box: "border-red-200 bg-red-50 text-bad",
  },
};

export default function FamiliaPortal() {
  const { user } = useAuth();
  const [exp, setExp] = useState<ExpedienteDetail | null>(null);
  const [state, setState] = useState<"loading" | "none" | "ready">("loading");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [dragKey, setDragKey] = useState<string | null>(null);
  const [pendingKey, setPendingKey] = useState<string | null>(null);
  const [guides, setGuides] = useState<Record<string, RequirementGuide | null>>({});
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const list = await api.expedientes();
      if (list.length === 0) { setState("none"); return; }
      setExp(await api.expediente(list[0].id));
      setState("ready");
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo cargar tu expediente");
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Guías de obtención (institución, oficina, requisitos y nota de actualización) por requisito
  useEffect(() => {
    api.requirements()
      .then((list) => setGuides(Object.fromEntries(list.map((x) => [x.key, x.guide]))))
      .catch(() => { /* la lista de documentos sigue funcionando sin las guías */ });
  }, []);

  async function start() {
    if (user?.family_id == null) return;
    setBusy("create"); setError(null);
    try { setExp(await api.createExpediente(user.family_id)); setState("ready"); }
    catch (e) { setError(e instanceof Error ? e.message : "No se pudo abrir el expediente"); }
    finally { setBusy(null); }
  }

  async function upload(key: string, file: File) {
    if (!exp) return;
    setBusy(key); setError(null); setNotice(null);
    try {
      const d = await api.uploadDocument(exp.id, key, file);
      setExp(d);
      const r = d.requirement_results.find((x) => x.key === key);
      setNotice(r?.status === "cumple"
        ? `Recibimos «${file.name}» y cumple el requisito.`
        : `Recibimos «${file.name}». Revisa las observaciones de ese requisito.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo subir el documento");
    } finally { setBusy(null); }
  }

  if (error && !exp && state === "loading") return <ErrorNote message={error} />;
  if (state === "loading") return <p className="text-ink/60">Cargando tu expediente…</p>;

  if (state === "none" || !exp) {
    return (
      <div className="mx-auto max-w-xl space-y-4">
        <IdvFamilyCard />
        <div className="card p-8 text-center">
          <h2 className="font-display text-2xl font-bold">Hola, {user?.full_name}</h2>
          <p className="mt-2 text-ink/70">Aún no iniciaste tu expediente. Ábrelo para comenzar a subir tus documentos.</p>
          <button className="btn-primary mt-6 px-5 py-3" onClick={start} disabled={busy === "create"}>
            {busy === "create" ? "Abriendo…" : "Iniciar mi expediente"}
          </button>
        </div>
        <ErrorNote message={error} />
      </div>
    );
  }

  const locked = exp.status === "validado";
  const msg = STATUS_MESSAGE[exp.status] ?? STATUS_MESSAGE.en_auditoria;

  return (
    <div className="space-y-6">
      <header className="card p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="label text-brand-700">Mi expediente</p>
            <h2 className="font-display text-2xl font-bold">{exp.family.display_name}</h2>
            <p className="text-sm text-ink/60">{exp.family.code} · {exp.family.city} · abierto el {fmtDate(exp.created_at)}</p>
          </div>
          <StatusBadge value={exp.status} />
        </div>
        <div className="mt-5"><ProgressBar value={exp.requirements.progress} /></div>
        <p className="mt-2 text-sm text-ink/70">
          {exp.requirements.cumple} de {exp.requirements.total} requisitos cumplidos
          {exp.requirements.revisar > 0 && ` · ${exp.requirements.revisar} por revisar`}
          {exp.requirements.falta > 0 && ` · ${exp.requirements.falta} pendientes`}
        </p>
        <div className={`mt-4 rounded-xl border p-4 ${msg.box}`}>
          <p className="font-semibold">{msg.title}</p>
          <p className="mt-1 text-sm">{msg.text}</p>
        </div>
      </header>

      {error && <ErrorNote message={error} />}
      {notice && <p role="status" className="rounded-lg border border-brand-600/20 bg-brand-50 px-3 py-2 text-sm text-brand-700">{notice}</p>}

      <section className="card p-6">
        <h3 className="font-semibold">Tus documentos</h3>
        <p className="mt-1 text-sm text-ink/60">Arrastra un archivo sobre el requisito o usa el botón. Formatos: PDF, imagen o texto · máximo 10 MB.</p>
        <ul className="mt-4 space-y-3">
          {exp.requirement_results.map((r) => {
            const doc = exp.documents.find((d) => d.id === r.document_id);
            return (
              <li key={r.key}
                onDragOver={(e) => { if (!locked) { e.preventDefault(); setDragKey(r.key); } }}
                onDragLeave={() => setDragKey((k) => (k === r.key ? null : k))}
                onDrop={(e) => {
                  e.preventDefault(); setDragKey(null);
                  const f = e.dataTransfer.files?.[0];
                  if (f && !locked) upload(r.key, f);
                }}
                className={`rounded-xl border p-4 transition ${dragKey === r.key ? "border-brand-600 bg-brand-50" : "border-brand-100"}`}>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-medium">{r.label}</p>
                    {doc && <p className="text-xs text-ink/60">{doc.filename} · subido el {fmtDate(doc.uploaded_at)}</p>}
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge value={r.status} />
                    {!locked && (
                      <button className="btn-ghost" disabled={busy !== null}
                        onClick={() => { setPendingKey(r.key); fileRef.current?.click(); }}>
                        {busy === r.key ? "Procesando…" : r.status === "falta" ? "Subir" : "Reemplazar"}
                      </button>
                    )}
                  </div>
                </div>
                {r.issues.length > 0 && r.status !== "falta" && (
                  <ul className="mt-2 list-disc pl-5 text-sm text-warn">{r.issues.map((i) => <li key={i}>{i}</li>)}</ul>
                )}
                <DocGuide guide={guides[r.key] ?? null} />
              </li>
            );
          })}
        </ul>
        <input ref={fileRef} type="file" hidden accept=".txt,.pdf,.png,.jpg,.jpeg,.tif,.tiff,.bmp"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f && pendingKey) upload(pendingKey, f);
            e.target.value = "";
          }} />
      </section>

      <IdvFamilyCard />

      <section className="grid gap-4 md:grid-cols-2">
        <div className="card p-5">
          <h3 className="font-semibold">Verificación de antecedentes</h3>
          <p className="mt-1 text-sm text-ink/70">La consulta de antecedentes la gestiona directamente el equipo técnico. Su resultado es reservado y no se muestra en esta pantalla.</p>
        </div>
        <div className="card p-5">
          <h3 className="font-semibold">Tu privacidad</h3>
          <p className="mt-1 text-sm text-ink/70">Solo tú y el equipo técnico autorizado pueden ver tu expediente. Cada acceso queda registrado.</p>
        </div>
      </section>
    </div>
  );
}
