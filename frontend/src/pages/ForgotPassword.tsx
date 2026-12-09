import { useState, type FormEvent } from "react";
import { api } from "../api";
import { ErrorNote } from "../components/ui";

export default function ForgotPassword({ initialIdentifier, onBack }: { initialIdentifier: string; onBack: () => void }) {
  const [identifier, setIdentifier] = useState(initialIdentifier);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try { setSent((await api.forgotPassword(identifier.trim())).message); }
    catch (err) { setError(err instanceof Error ? err.message : "No se pudo enviar la solicitud"); }
    finally { setBusy(false); }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-6 py-10">
      <div className="w-full max-w-md">
        <button type="button" onClick={onBack} className="mb-6 text-sm text-ink/60 hover:text-brand-700">← Volver a ingresar</button>
        <h1 className="font-display text-3xl font-bold">Recuperar contraseña</h1>
        <p className="mt-1 text-ink/70">Escribe tu usuario o tu correo y te enviaremos un enlace para crear una nueva contraseña.</p>

        {sent ? (
          <div className="mt-6 space-y-4">
            <p role="status" className="rounded-xl border border-green-200 bg-green-50 px-4 py-3 text-sm text-ok">{sent}</p>
            <p className="text-xs text-ink/60">
              Revisa tu bandeja de entrada y la carpeta de spam. Si el sistema corre en modo de pruebas (sin correo real), los mensajes se ven en{" "}
              <a className="font-medium text-brand-700 underline" href="http://localhost:8025" target="_blank" rel="noreferrer">http://localhost:8025</a>.
            </p>
            <button type="button" className="btn-ghost w-full" onClick={onBack}>Volver a ingresar</button>
          </div>
        ) : (
          <form onSubmit={submit} className="mt-6 space-y-4">
            <label className="block">
              <span className="label">Usuario o correo</span>
              <input value={identifier} onChange={(e) => setIdentifier(e.target.value)} required minLength={3} autoComplete="username" autoFocus
                className="mt-1 w-full rounded-xl border border-brand-200 bg-white px-3.5 py-2.5 outline-none transition focus:border-brand-600 focus:ring-2 focus:ring-brand-600/20" />
            </label>
            <ErrorNote message={error} />
            <button className="btn-primary w-full py-3 text-base" disabled={busy || identifier.trim().length < 3}>
              {busy ? "Enviando…" : "Enviarme el enlace"}
            </button>
          </form>
        )}
      </div>
    </main>
  );
}
