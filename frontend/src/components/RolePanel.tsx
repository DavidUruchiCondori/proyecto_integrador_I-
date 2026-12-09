import { Icon, type IconName } from "./Illustrations";
import { ROLE_INFO, ROLE_ORDER } from "../permissions";
import type { Role } from "../types";

const ROLE_STYLE: Record<Role, { icon: IconName; chip: string; ring: string }> = {
  familia: { icon: "home", chip: "bg-coral-100 text-coral-600", ring: "ring-coral-500" },
  tecnico: { icon: "file", chip: "bg-brand-100 text-brand-700", ring: "ring-brand-500" },
  supervisor: { icon: "shield", chip: "bg-violet-100 text-violet-600", ring: "ring-violet-500" },
  auditor: { icon: "search", chip: "bg-sun-100 text-sun-600", ring: "ring-sun-500" },
};

export default function RolePanel({ role }: { role: Role }) {
  const info = ROLE_INFO[role];
  return (
    <div className="space-y-8">
      <header className="card overflow-hidden bg-gradient-to-r from-brand-50 via-white to-violet-50 p-6 animate-fade-up">
        <p className="label">Tu rol actual</p>
        <h2 className="mt-1 flex items-center gap-3 text-2xl font-bold">
          <span className={`flex h-10 w-10 items-center justify-center rounded-xl ${ROLE_STYLE[role].chip}`}><Icon name={ROLE_STYLE[role].icon} /></span>
          {info.label}
        </h2>
        <p className="mt-1 text-ink/70">{info.summary}</p>
      </header>

      <div className="grid gap-4 md:grid-cols-2">
        <section className="card p-5">
          <h3 className="font-bold text-ok">Lo que puedes hacer</h3>
          <ul className="mt-3 space-y-2 text-sm">
            {info.can.map((t) => (
              <li key={t} className="flex gap-2"><Icon name="check" size={18} className="mt-0.5 shrink-0 text-ok" /><span>{t}</span></li>
            ))}
          </ul>
        </section>
        <section className="card p-5">
          <h3 className="font-bold text-bad">Lo que no puedes hacer ni ver</h3>
          <ul className="mt-3 space-y-2 text-sm">
            {info.cannot.map((t) => (
              <li key={t} className="flex gap-2"><Icon name="lock" size={18} className="mt-0.5 shrink-0 text-bad" /><span>{t}</span></li>
            ))}
          </ul>
        </section>
      </div>

      <section>
        <h3 className="mb-3 font-bold">Todos los roles de la plataforma</h3>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {ROLE_ORDER.map((r) => (
            <article key={r} className={`card card-hover p-4 ${r === role ? `ring-2 ${ROLE_STYLE[r].ring}` : ""}`}>
              <span className={`flex h-9 w-9 items-center justify-center rounded-xl ${ROLE_STYLE[r].chip}`}><Icon name={ROLE_STYLE[r].icon} size={20} /></span>
              <h4 className="mt-3 font-bold">{ROLE_INFO[r].label}{r === role && <span className="ml-2 text-xs font-semibold text-brand-600">(tú)</span>}</h4>
              <p className="mt-1 text-sm text-ink/70">{ROLE_INFO[r].summary}</p>
            </article>
          ))}
        </div>
        <p className="mt-3 text-xs text-ink/60">
          Estas restricciones se aplican en el servidor: aunque alguien intente llamar a la API directamente, recibirá un error 403/404 y el intento queda en el registro de accesos.
        </p>
      </section>
    </div>
  );
}
