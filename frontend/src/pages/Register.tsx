import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";
import { ErrorNote } from "../components/ui";
import { PasswordInput } from "../components/PasswordInput";

/** Mismas reglas que valida el servidor (el servidor es quien decide; esto es solo guía). */
const RULES: { label: string; test: (p: string) => boolean }[] = [
  { label: "Al menos 8 caracteres", test: (p) => p.length >= 8 },
  { label: "Combina letras y números", test: (p) => /[A-Za-zÁÉÍÓÚáéíóúÑñ]/.test(p) && /\d/.test(p) },
  { label: "Sin espacios al inicio o al final", test: (p) => p === p.trim() },
];
const EMAIL_OK = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$/;
const INPUT = "mt-1 w-full rounded-xl border border-brand-200 bg-white px-3.5 py-2.5 outline-none transition focus:border-brand-600 focus:ring-2 focus:ring-brand-600/20";

export default function Register({ onBack }: { onBack: () => void }) {
  const { register } = useAuth();
  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [city, setCity] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const emailOk = EMAIL_OK.test(email.trim());
  const rulesOk = RULES.every((r) => r.test(password));
  const passMatches = password.length > 0 && password === confirm;
  const ready = fullName.trim().length >= 3 && /^[A-Za-z0-9_.-]{3,50}$/.test(username.trim()) && emailOk
    && city.trim().length >= 2 && rulesOk && passMatches;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      // Al terminar, la sesión queda iniciada y App muestra el portal de la familia.
      await register({ full_name: fullName.trim(), username: username.trim(), email: email.trim(), city: city.trim(), password });
    } catch (err) { setError(err instanceof Error ? err.message : "No se pudo crear la cuenta"); }
    finally { setBusy(false); }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-6 py-10">
      <div className="w-full max-w-md">
        <button type="button" onClick={onBack} className="mb-6 text-sm text-ink/60 hover:text-brand-700">← Volver a ingresar</button>
        <h1 className="font-display text-3xl font-bold">Crear cuenta de familia</h1>
        <p className="mt-1 text-ink/70">Usa un correo que sí puedas abrir: ahí te enviaremos la bienvenida y, si olvidas tu contraseña, el enlace para crear una nueva.</p>

        <form onSubmit={submit} className="mt-6 space-y-4">
          <label className="block">
            <span className="label">Nombre de la familia</span>
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} required minLength={3} maxLength={120} autoFocus
              placeholder="Familia Pérez Gómez" className={INPUT} />
          </label>
          <label className="block">
            <span className="label">Ciudad</span>
            <input value={city} onChange={(e) => setCity(e.target.value)} required minLength={2} maxLength={60}
              placeholder="La Paz" className={INPUT} />
          </label>
          <label className="block">
            <span className="label">Usuario</span>
            <input value={username} onChange={(e) => setUsername(e.target.value)} required minLength={3} maxLength={50} autoComplete="username"
              placeholder="perezgomez" className={INPUT} />
            <span className="mt-1 block text-xs text-ink/60">Letras, números, punto, guion o guion bajo. Sin espacios.</span>
          </label>
          <label className="block">
            <span className="label">Correo electrónico</span>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email"
              placeholder="nombre@gmail.com" className={INPUT} />
          </label>
          {email.length > 0 && !emailOk && <p className="text-sm text-bad">Escribe un correo válido, por ejemplo nombre@gmail.com.</p>}

          <label className="block">
            <span className="label">Contraseña</span>
            <div className="mt-1"><PasswordInput value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" required /></div>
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
          {confirm.length > 0 && !passMatches && <p className="text-sm text-bad">Las contraseñas no coinciden.</p>}

          <ErrorNote message={error} />
          <button className="btn-primary w-full py-3 text-base" disabled={busy || !ready}>{busy ? "Creando cuenta…" : "Crear cuenta"}</button>
          <p className="text-xs text-ink/60">Las cuentas creadas aquí son siempre de familia postulante. El personal institucional lo asigna el equipo técnico.</p>
        </form>
      </div>
    </main>
  );
}
