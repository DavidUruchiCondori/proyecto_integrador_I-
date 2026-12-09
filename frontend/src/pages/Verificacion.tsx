import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { CheckList, ConfidenceBar, ErrorNote, StatusBadge } from "../components/ui";
import type { VerifyResult } from "../types";

const FIELD_LABELS: Record<string, string> = {
  numero_ci: "Número de CI",
  fecha_documento: "Fecha de emisión",
  fecha_vencimiento: "Fecha de vencimiento",
  nombre: "Nombre",
};

export default function Verificacion() {
  const [types, setTypes] = useState<{ key: string; label: string }[]>([]);
  const [docType, setDocType] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<VerifyResult | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api.requirements().then((r) => { setTypes(r); if (r.length) setDocType(r[0].key); }).catch((e) => setError(e.message));
  }, []);

  async function run() {
    if (!file || !docType) return;
    setBusy(true); setError(null); setResult(null);
    try { setResult(await api.verifyDocument(docType, file)); }
    catch (e) { setError(e instanceof Error ? e.message : "Error al verificar"); }
    finally { setBusy(false); }
  }

  const typeLabel = (key: string) => types.find((t) => t.key === key)?.label ?? key;

  return (
    <div className="space-y-5">
      <header>
        <h2 className="font-display text-2xl font-bold">Probar verificación de documentos</h2>
        <p className="mt-1 max-w-3xl text-sm text-ink/70">
          Sube un archivo y mira qué lee la plataforma (OCR), qué campos extrae, con qué confianza y qué observaciones marca.
          <strong> No se guarda nada</strong> y no modifica ningún expediente: es solo una pre-verificación para el equipo técnico.
        </p>
      </header>

      <section className="card space-y-4 p-5">
        <div className="grid gap-4 md:grid-cols-2">
          <label className="block">
            <span className="label">Tipo de documento que se declara</span>
            <select className="mt-2 w-full rounded-lg border border-brand-200 px-2 py-2 text-sm" value={docType}
              onChange={(ev) => setDocType(ev.target.value)}>
              {types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
            </select>
          </label>
          <div>
            <span className="label">Archivo (PDF, JPG o PNG · máx. 10 MB)</span>
            <div className="mt-2 flex items-center gap-2">
              <button type="button" className="btn-ghost" onClick={() => fileRef.current?.click()}>Elegir archivo…</button>
              <span className="truncate text-sm text-ink/70">{file ? file.name : "Ninguno seleccionado"}</span>
            </div>
            <input ref={fileRef} type="file" hidden accept=".txt,.pdf,.png,.jpg,.jpeg,.tif,.tiff,.bmp"
              onChange={(ev) => { setFile(ev.target.files?.[0] ?? null); setResult(null); setError(null); }} />
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn-primary" disabled={!file || !docType || busy} onClick={run}>
            {busy ? "Leyendo documento…" : "Verificar documento"}
          </button>
          <p className="text-xs text-ink/60">
            Para generar archivos de ejemplo (válidos, vencidos, mal clasificados, borrosos, maliciosos): <code>python -m tools.make_samples</code> en <code>backend/</code>.
          </p>
        </div>
        <ErrorNote message={error} />
      </section>

      {result && (
        <>
          <section className="card p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h3 className="font-semibold">{result.filename}</h3>
                <p className="mt-1 text-sm text-ink/70">
                  Declarado como <strong>{result.declared_label}</strong>
                  {result.detected_type && result.detected_type !== result.declared_type
                    ? <> · la plataforma cree que es <strong>{result.detected_label}</strong></>
                    : result.detected_type ? <> · la plataforma coincide</> : <> · no se pudo identificar el tipo</>}
                </p>
              </div>
              <StatusBadge value={result.status} />
            </div>
            {result.checks.length > 0
              ? <div className="mt-3"><p className="label">Observaciones</p><CheckList checks={result.checks} /></div>
              : <p className="mt-3 text-sm text-ok">Sin observaciones: el documento cumple las comprobaciones automáticas.</p>}
            <p className="mt-3 text-xs text-ink/60">{result.note}</p>
          </section>

          <div className="grid gap-5 md:grid-cols-2">
            <section className="card p-5">
              <h3 className="font-semibold">Lectura (OCR)</h3>
              <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
                <dt className="text-ink/60">Motor</dt><dd>{result.ocr.engine}</dd>
                <dt className="text-ink/60">Confianza</dt><dd><ConfidenceBar value={result.ocr.confidence} low={0.6} /></dd>
                <dt className="text-ink/60">Páginas leídas</dt><dd>{result.ocr.pages}</dd>
                <dt className="text-ink/60">Caracteres</dt><dd>{result.ocr.characters}</dd>
                <dt className="text-ink/60">Huella SHA-256</dt><dd className="truncate font-mono text-xs" title={result.sha256}>{result.sha256.slice(0, 16)}…</dd>
              </dl>
            </section>

            <section className="card p-5">
              <h3 className="font-semibold">Campos extraídos</h3>
              {Object.keys(result.fields).length === 0
                ? <p className="mt-3 text-sm text-ink/60">No se detectó ningún campo.</p>
                : (
                  <ul className="mt-3 divide-y divide-brand-100 text-sm">
                    {Object.entries(result.fields).map(([k, v]) => (
                      <li key={k} className="flex items-center justify-between gap-3 py-2">
                        <div><p className="text-ink/60">{FIELD_LABELS[k] ?? k}</p><p className="font-medium">{v}</p></div>
                        {result.field_confidence[k] !== undefined && <ConfidenceBar value={result.field_confidence[k]} />}
                      </li>
                    ))}
                  </ul>
                )}
              <p className="mt-2 text-xs text-ink/60">Los campos con confianza baja (ámbar) deben confirmarse manualmente.</p>
            </section>
          </div>

          <section className="card p-5">
            <h3 className="font-semibold">¿Qué tipo de documento parece?</h3>
            <ul className="mt-3 space-y-1 text-sm">
              {Object.entries(result.type_scores).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
                <li key={k} className="flex items-center gap-3">
                  <span className="w-64 truncate">{typeLabel(k)}</span>
                  <span className="h-1.5 w-40 rounded-full bg-brand-100" aria-hidden="true">
                    <span className="block h-1.5 rounded-full bg-brand-500" style={{ width: `${Math.min(100, (v / 5) * 100)}%` }} />
                  </span>
                  <span className="text-xs tabular-nums text-ink/60">{v}</span>
                </li>
              ))}
            </ul>
          </section>

          <section className="card p-5">
            <h3 className="font-semibold">Texto leído</h3>
            <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-brand-50 p-3 text-xs">{result.ocr.text_preview || "(sin texto)"}</pre>
          </section>
        </>
      )}
    </div>
  );
}
