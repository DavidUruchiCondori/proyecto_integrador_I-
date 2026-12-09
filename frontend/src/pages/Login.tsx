import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";
import { ErrorNote } from "../components/ui";
import { PasswordInput } from "../components/PasswordInput";
import { ROLE_INFO } from "../permissions";
import type { Role } from "../types";

type Mode = "familia" | "staff";

const ACCOUNTS: Record<Mode, { u: string; role: Role; hint: string }[]> = {
  familia: [
    { u: "familia1", role: "familia", hint: "Expediente incompleto" },
    { u: "familia2", role: "familia", hint: "Aún sin expediente" },
    { u: "familia3", role: "familia", hint: "Expediente validado · ve perfiles" },
  ],
  staff: [
    { u: "tecnico", role: "tecnico", hint: "Audita y propone" },
    { u: "supervisor", role: "supervisor", hint: "Valida y supervisa" },
    { u: "auditor", role: "auditor", hint: "Solo lectura" },
  ],
};

export default function Login({ initialMode, initialUser, onBack, onForgot, onRegister }: { initialMode: Mode; initialUser?: string; onBack: () => void; onForgot: (identifier: string) => void; onRegister: () => void }) {
  const { login } = useAuth();
  const [mode, setMode] = useState<Mode>(initialMode);
  const [username, setUsername] = useState(initialUser ?? ACCOUNTS[initialMode][0].u);
  const [password, setPassword] = useState("demo1234");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function switchMode(next: Mode) {
    setMode(next);
    setUsername(ACCOUNTS[next][0].u);
    setPassword("demo1234");
    setError(null);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try { await login(username.trim(), password); }
    catch (err) { setError(err instanceof Error ? err.message : "No se pudo iniciar sesión"); }
    finally { setBusy(false); }
  }

  const selected = ACCOUNTS[mode].find((a) => a.u === username);
  const info = selected ? ROLE_INFO[selected.role] : null;

  return (
    <main className="grid min-h-screen lg:grid-cols-[0.9fr_1.1fr]">
      <aside className="relative hidden overflow-hidden bg-gradient-to-br from-brand-700 via-brand-600 to-violet-600 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-white/5" />
        <div className="pointer-events-none absolute -bottom-32 -left-16 h-96 w-96 rounded-full bg-white/5" />
        <p className="relative font-display text-xl font-bold">Adopciones · Prototipo</p>
        <div className="relative">
          <h1 className="font-display text-4xl font-bold leading-tight">Un proceso claro, seguro y centrado en las personas</h1>
          <ul className="mt-8 space-y-3 text-brand-50/90">
            <li className="flex gap-3"><span aria-hidden="true">✓</span>Sube tus documentos y sigue tu avance</li>
            <li className="flex gap-3"><span aria-hidden="true">✓</span>Cada cuenta ve solo lo que le corresponde</li>
            <li className="flex gap-3"><span aria-hidden="true">✓</span>La decisión final siempre es de un profesional</li>
          </ul>
        </div>
        <p className="relative text-xs text-brand-50/70">Prototipo de demostración · Datos sintéticos</p>
      </aside>

      <section className="flex items-center justify-center px-6 py-10">
        <div className="w-full max-w-md">
          <button type="button" onClick={onBack} className="mb-6 text-sm text-ink/60 hover:text-brand-700">← Volver al inicio</button>
          <h2 className="font-display text-3xl font-bold">Bienvenida/o</h2>
          <p className="mt-1 text-ink/70">Ingresa para continuar.</p>

          <div role="tablist" aria-label="Tipo de acceso" className="mt-6 grid grid-cols-2 rounded-xl bg-brand-100/70 p-1 text-sm font-medium">
            {([["familia", "Familias"], ["staff", "Personal institucional"]] as const).map(([m, label]) => (
              <button key={m} role="tab" type="button" aria-selected={mode === m} onClick={() => switchMode(m)}
                className={`rounded-lg px-3 py-2 transition ${mode === m ? "bg-white text-brand-700 shadow-sm" : "text-ink/70 hover:text-ink"}`}>
                {label}
              </button>
            ))}
          </div>

          <form onSubmit={submit} className="mt-6 space-y-4">
            <label className="block">
              <span className="label">Usuario</span>
              <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required
                className="mt-1 w-full rounded-xl border border-brand-200 bg-white px-3.5 py-2.5 outline-none transition focus:border-brand-600 focus:ring-2 focus:ring-brand-600/20" />
            </label>
            <label className="block">
              <span className="label">Contraseña</span>
              <div className="mt-1">
                <PasswordInput value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
              </div>
            </label>
            <div className="text-right">
              <button type="button" onClick={() => onForgot(username.trim())}
                className="text-sm font-medium text-brand-700 hover:underline">¿Olvidaste tu contraseña?</button>
            </div>
            <ErrorNote message={error} />
            <button className="btn-primary w-full py-3 text-base" disabled={busy}>{busy ? "Ingresando…" : "Ingresar"}</button>
          </form>

          {mode === "familia" && (
            <p className="mt-4 text-center text-sm text-ink/70">
              ¿Aún no tienes cuenta?{" "}
              <button type="button" onClick={onRegister} className="font-medium text-brand-700 hover:underline">Regístrate con tu correo</button>
            </p>
          )}

          <div className="mt-8 rounded-xl border border-dashed border-brand-200 p-4">
            <p className="label">Cuentas de demostración · contraseña <code className="normal-case">demo1234</code></p>
            <div className="mt-3 flex flex-wrap gap-2">
              {ACCOUNTS[mode].map((a) => (
                <button key={a.u} type="button" onClick={() => { setUsername(a.u); setPassword("demo1234"); setError(null); }}
                  className={`rounded-lg border px-3 py-1.5 text-left text-sm transition ${username === a.u ? "border-brand-600 bg-brand-50" : "border-brand-100 bg-white hover:border-brand-600"}`}>
                  <span className="font-semibold">{a.u}</span>
                  <span className="block text-xs text-ink/60">{a.hint}</span>
                </button>
              ))}
            </div>
            {info && (
              <div className="mt-4 grid gap-3 text-xs sm:grid-cols-2">
                <div>
                  <p className="font-semibold text-ok">Podrá</p>
                  <ul className="mt-1 space-y-1 text-ink/70">{info.can.slice(0, 3).map((t) => <li key={t}>✓ {t}</li>)}</ul>
                </div>
                <div>
                  <p className="font-semibold text-bad">No podrá</p>
                  <ul className="mt-1 space-y-1 text-ink/70">{info.cannot.slice(0, 3).map((t) => <li key={t}>✕ {t}</li>)}</ul>
                </div>
              </div>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
