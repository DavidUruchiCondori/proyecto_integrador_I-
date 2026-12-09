import { useState, type FormEvent } from "react";
import { api } from "../api";
import { ErrorNote } from "../components/ui";
import { PasswordInput } from "../components/PasswordInput";

/** Mismas reglas que valida el servidor (el servidor es quien decide; esto es solo guía). */
const RULES: { label: string; test: (p: string) => boolean }[] = [
  { label: "Al menos 8 caracteres", test: (p) => p.length >= 8 },
  { label: "Combina letras y números", test: (p) => /[A-Za-zÁÉÍÓÚáéíóúÑñ]/.test(p) && /\d/.test(p) },
];

export default function ResetPassword({ token, onDone }: { token: string; onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const rulesOk = RULES.every((r) => r.test(password));
  const matches = password.length > 0 && password === confirm;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try { setDone((await api.resetPassword(token, password)).message); }
    catch (err) { setError(err instanceof Error ? err.message : "No se pudo cambiar la contraseña"); }
    finally { setBusy(false); }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-6 py-10">
      <div className="w-full max-w-md">
        <h1 className="font-display text-3xl font-bold">Crea una nueva contraseña</h1>

        {done ? (
          <div className="mt-6 space-y-4">
            <p role="status" className="rounded-xl border border-green-200 bg-green-50 px-4 py-3 text-sm text-ok">{done}</p>
            <button type="button" className="btn-primary w-full py-3 text-base" onClick={onDone}>Ir a ingresar</button>
          </div>
        ) : (
          <form onSubmit={submit} className="mt-6 space-y-4">
            <label className="block">
              <span className="label">Nueva contraseña</span>
              <div className="mt-1"><PasswordInput value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" required autoFocus /></div>
            </label>
            <ul className="space-y-1 text-sm">
              {RULES.map((r) => (
                <li key={r.label} className={r.test(password) ? "text-ok" : "text-ink/60"}>{r.test(password) ? "✓" : "○"} {r.label}</li>
              ))}
            </ul>
            <label className="block">
              <span className="label">Repite la contraseña</span>
              <div className="mt-1"><PasswordInput value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" required /></div>
            </label>
            {confirm.length > 0 && !matches && <p className="text-sm text-bad">Las contraseñas no coinciden.</p>}
            <ErrorNote message={error} />
            <button className="btn-primary w-full py-3 text-base" disabled={busy || !rulesOk || !matches}>
              {busy ? "Guardando…" : "Guardar contraseña"}
            </button>
            <button type="button" className="w-full text-sm text-ink/60 hover:text-brand-700" onClick={onDone}>Cancelar</button>
          </form>
        )}
      </div>
    </main>
  );
}
