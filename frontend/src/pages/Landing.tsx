import { useEffect, useState } from "react";
import { api } from "../api";
import Avatar from "../components/Avatar";
import DocGuide from "../components/DocGuide";
import { HeroScene, Icon, type IconName } from "../components/Illustrations";
import Reveal from "../components/Reveal";
import { ROLE_INFO, ROLE_ORDER } from "../permissions";
import type { RequirementInfo, Role } from "../types";

type Mode = "familia" | "staff";

const FALLBACK_REQUIREMENTS: RequirementInfo[] = [
  { key: "cedula_identidad", label: "Cédula de identidad", guide: null },
  { key: "certificado_matrimonio", label: "Certificado de matrimonio o unión libre", guide: null },
  { key: "antecedentes_penales", label: "Certificado de antecedentes penales (REJAP)", guide: null },
  { key: "certificado_salud", label: "Certificado de salud física y mental", guide: null },
  { key: "informe_socioeconomico", label: "Informe socioeconómico", guide: null },
  { key: "certificado_domicilio", label: "Certificado de domicilio", guide: null },
];

const DOC_COLORS = [
  "bg-brand-100 text-brand-700", "bg-coral-100 text-coral-600", "bg-sun-100 text-sun-600",
  "bg-mint-100 text-mint-600", "bg-violet-100 text-violet-600", "bg-brand-100 text-brand-700",
];

const STEPS: { icon: IconName; title: string; text: string; tone: string }[] = [
  { icon: "user", title: "Ingresa a tu cuenta", text: "Tu cuenta está ligada únicamente a tu familia. Nadie más ve tu información.", tone: "bg-brand-500" },
  { icon: "upload", title: "Sube tus documentos", text: "Carga cada requisito desde tu computadora o celular. Te avisamos al instante si algo falta.", tone: "bg-mint-500" },
  { icon: "chart", title: "Mira tu avance", text: "Un semáforo te muestra qué requisitos cumplen, cuáles faltan y cuáles conviene revisar.", tone: "bg-sun-500" },
  { icon: "heart", title: "El equipo técnico decide", text: "Profesionales revisan, verifican antecedentes y validan. La tecnología asiste; las personas deciden.", tone: "bg-coral-500" },
];

const SECURITY: { icon: IconName; title: string; text: string; tone: string }[] = [
  { icon: "lock", title: "Cada familia ve solo lo suyo", text: "Los expedientes están aislados: una familia nunca puede abrir el de otra.", tone: "bg-brand-100 text-brand-700" },
  { icon: "users", title: "Acceso por roles", text: "Familias, personal técnico, supervisores y auditores tienen permisos distintos, verificados en el servidor.", tone: "bg-violet-100 text-violet-600" },
  { icon: "clock", title: "Todo queda registrado", text: "Cada acceso, consulta y decisión se anota en un registro de auditoría.", tone: "bg-sun-100 text-sun-600" },
  { icon: "shield", title: "Decisión humana", text: "Manifestar interés o recibir una sugerencia no vincula a nadie: un profesional decide y deja su fundamento.", tone: "bg-mint-100 text-mint-600" },
];

const ROLE_STYLE: Record<Role, { icon: IconName; chip: string }> = {
  familia: { icon: "home", chip: "bg-coral-100 text-coral-600" },
  tecnico: { icon: "file", chip: "bg-brand-100 text-brand-700" },
  supervisor: { icon: "shield", chip: "bg-violet-100 text-violet-600" },
  auditor: { icon: "search", chip: "bg-sun-100 text-sun-600" },
};

// Perfiles de ejemplo (ilustrados; no son personas reales)
const SAMPLE_CHILDREN = [
  { code: "NNA-108", alias: "A.Q.", age: 4, gender: "f", tag: "Sociable y conversadora", wait: 2 },
  { code: "NNA-109", alias: "T.C.", age: 6, gender: "m", tag: "Curioso, ama la ciencia", wait: 3 },
  { code: "NNA-112", alias: "N.S.", age: 15, gender: "f", tag: "Madura y creativa", wait: 7 },
];

export default function Landing({ onLogin }: { onLogin: (mode: Mode, username?: string) => void }) {
  const [requirements, setRequirements] = useState<RequirementInfo[]>(FALLBACK_REQUIREMENTS);

  useEffect(() => {
    api.publicRequirements().then((r) => { if (r.length) setRequirements(r); }).catch(() => {});
  }, []);

  return (
    <div className="min-h-screen overflow-x-hidden">
      <header className="sticky top-0 z-20 border-b border-brand-100 bg-white/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-3">
          <p className="flex items-center gap-2 text-lg font-bold text-brand-700">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-coral-500 to-sun-500 text-white"><Icon name="heart" size={18} /></span>
            Adopciones
          </p>
          <nav className="flex items-center gap-1 text-sm font-semibold">
            <a href="#como-funciona" className="hidden rounded-lg px-3 py-1.5 text-ink/70 hover:bg-brand-50 sm:block">Cómo funciona</a>
            <a href="#documentos" className="hidden rounded-lg px-3 py-1.5 text-ink/70 hover:bg-brand-50 sm:block">Documentos</a>
            <a href="#ejemplo" className="hidden rounded-lg px-3 py-1.5 text-ink/70 hover:bg-brand-50 md:block">Familia ejemplo</a>
            <a href="#permisos" className="hidden rounded-lg px-3 py-1.5 text-ink/70 hover:bg-brand-50 md:block">Quién ve qué</a>
            <button className="btn-primary ml-2" onClick={() => onLogin("familia")}>Ingresar</button>
          </nav>
        </div>
      </header>

      {/* HERO */}
      <section className="relative bg-gradient-to-br from-brand-100 via-violet-50 to-coral-50">
        <div className="pointer-events-none absolute -left-20 top-10 h-64 w-64 rounded-full bg-brand-300/30 blur-3xl animate-float-slow" />
        <div className="pointer-events-none absolute -right-16 bottom-0 h-72 w-72 rounded-full bg-coral-500/20 blur-3xl animate-float" />
        <div className="relative mx-auto grid max-w-6xl items-center gap-10 px-6 py-14 md:grid-cols-[1.05fr_0.95fr] md:py-20">
          <div className="animate-fade-up">
            <span className="inline-flex items-center gap-2 rounded-full bg-white/80 px-3 py-1 text-xs font-bold uppercase tracking-wider text-brand-700 shadow-sm">
              <span className="h-2 w-2 rounded-full bg-mint-500 animate-pulse-soft" /> Gestión de adopciones · Bolivia
            </span>
            <h1 className="mt-4 text-4xl font-extrabold leading-tight md:text-5xl">
              Un camino más claro hacia{" "}
              <span className="bg-gradient-to-r from-brand-600 via-violet-500 to-coral-500 bg-clip-text text-transparent">una familia</span>
            </h1>
            <p className="mt-5 max-w-xl text-lg text-ink/70">
              Sube tus documentos en línea, conoce al instante qué te falta y sigue el avance de tu expediente.
              Cuando estés validada/o, conoce a las niñas y niños que esperan. La tecnología asiste; las personas deciden.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <button className="btn-primary px-6 py-3 text-base" onClick={() => onLogin("familia")}>Soy una familia postulante</button>
              <button className="btn-accent px-6 py-3 text-base" onClick={() => onLogin("familia", "familia3")}>Ver familia de ejemplo</button>
              <button className="btn-ghost px-6 py-3 text-base" onClick={() => onLogin("staff")}>Acceso del personal</button>
            </div>
            <ul className="mt-8 flex flex-wrap gap-3 text-sm font-semibold">
              {[["6 requisitos claros", "bg-brand-100 text-brand-700"], ["100% en línea", "bg-mint-100 text-mint-600"], ["Decisión humana", "bg-coral-100 text-coral-600"]].map(([t, c]) => (
                <li key={t} className={`rounded-full px-3 py-1 ${c}`}>{t}</li>
              ))}
            </ul>
          </div>
          <div className="animate-pop"><HeroScene className="w-full drop-shadow-xl" /></div>
        </div>
      </section>

      {/* CÓMO FUNCIONA */}
      <section id="como-funciona" className="mx-auto max-w-6xl scroll-mt-16 px-6 py-16">
        <Reveal><h2 className="text-3xl font-extrabold">Cómo funciona</h2></Reveal>
        <ol className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((s, i) => (
            <li key={s.title}>
              <Reveal delay={i * 120}>
                <div className="card card-hover relative h-full p-5">
                  <span className={`flex h-12 w-12 items-center justify-center rounded-2xl text-white shadow-md ${s.tone}`}><Icon name={s.icon} size={24} /></span>
                  <span className="absolute right-4 top-3 text-5xl font-extrabold text-brand-100">{i + 1}</span>
                  <h3 className="mt-4 font-bold">{s.title}</h3>
                  <p className="mt-1 text-sm text-ink/70">{s.text}</p>
                </div>
              </Reveal>
            </li>
          ))}
        </ol>
      </section>

      {/* DOCUMENTOS */}
      <section id="documentos" className="scroll-mt-16 bg-gradient-to-b from-white to-brand-50 py-16">
        <div className="mx-auto grid max-w-6xl gap-10 px-6 md:grid-cols-[0.8fr_1.2fr]">
          <Reveal>
            <h2 className="text-3xl font-extrabold">Documentos que necesitas</h2>
            <p className="mt-3 text-ink/70">
              Prepáralos antes de ingresar. Puedes subirlos en PDF, imagen o texto (hasta 10 MB cada uno).
              Algunos tienen vigencia máxima y el sistema te avisa si uno parece vencido.
            </p>
            <p className="mt-3 text-ink/70">
              En cada documento toca <strong>«¿Dónde se obtiene y qué piden?»</strong> para ver en La Paz la institución,
              la oficina donde acudir, los requisitos, el costo y la nota de actualización de la información.
            </p>
            <p className="mt-3 text-xs text-ink/60">
              La lista y las vigencias son de referencia en este prototipo y deben confirmarse con la normativa vigente y el SEDEGES.
            </p>
          </Reveal>
          <ul className="grid gap-3 sm:grid-cols-2">
            {requirements.map((req, i) => (
              <li key={req.key}>
                <Reveal delay={i * 80}>
                  <div className="card card-hover h-full p-4">
                    <div className="flex items-center gap-3">
                      <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${DOC_COLORS[i % DOC_COLORS.length]}`}><Icon name="file" size={22} /></span>
                      <span className="font-semibold leading-snug">{req.label}</span>
                    </div>
                    <DocGuide guide={req.guide} />
                  </div>
                </Reveal>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* FAMILIA EJEMPLO */}
      <section id="ejemplo" className="mx-auto max-w-6xl scroll-mt-16 px-6 py-16">
        <Reveal>
          <p className="label text-coral-600">Ejemplo</p>
          <h2 className="mt-1 text-3xl font-extrabold">Una familia que ya cumplió todos los requisitos</h2>
          <p className="mt-3 max-w-2xl text-ink/70">
            Así se ve la cuenta de una familia con expediente validado: checklist completo y acceso a los perfiles de niñas, niños y adolescentes que esperan una familia.
          </p>
        </Reveal>

        <div className="mt-8 grid gap-6 lg:grid-cols-[0.9fr_1.1fr]">
          <Reveal>
            <div className="card h-full p-6">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xl font-bold">Familia Rojas Vargas</p>
                  <p className="text-sm text-ink/60">Cochabamba · cuenta de ejemplo</p>
                </div>
                <span className="rounded-full bg-mint-100 px-3 py-1 text-xs font-bold text-mint-600">Expediente validado</span>
              </div>
              <div className="mt-4 h-2.5 rounded-full bg-brand-100"><div className="bar-fill h-2.5 w-full rounded-full bg-gradient-to-r from-brand-500 to-mint-500" /></div>
              <p className="mt-1 text-sm text-ink/70">6 de 6 requisitos cumplidos</p>
              <ul className="mt-4 space-y-2 text-sm">
                {requirements.map((r) => (
                  <li key={r.key} className="flex items-center gap-2 rounded-xl bg-mint-50 px-3 py-2">
                    <Icon name="check" size={18} className="shrink-0 text-mint-600" /> {r.label}
                  </li>
                ))}
              </ul>
              <button className="btn-primary mt-5 w-full" onClick={() => onLogin("familia", "familia3")}>Probar como familia validada</button>
            </div>
          </Reveal>

          <Reveal delay={150}>
            <div className="card h-full p-6">
              <p className="font-bold">Perfiles que puede conocer</p>
              <p className="text-sm text-ink/60">Ilustraciones de ejemplo, no son personas reales.</p>
              <div className="mt-4 grid gap-3 sm:grid-cols-3">
                {SAMPLE_CHILDREN.map((c) => (
                  <div key={c.code} className="card-hover rounded-2xl border border-brand-100 bg-brand-50/50 p-3 text-center">
                    <div className="flex justify-center"><Avatar seed={c.code} gender={c.gender} age={c.age} size={72} /></div>
                    <p className="mt-2 font-bold">{c.alias} · {c.age} años</p>
                    <p className="text-xs text-ink/60">{c.tag}</p>
                    <p className="mt-2 inline-block rounded-full bg-sun-100 px-2 py-0.5 text-xs font-bold text-sun-600">Espera hace {c.wait} años</p>
                  </div>
                ))}
              </div>

              <div className="mt-5 rounded-2xl bg-gradient-to-r from-sun-50 to-coral-50 p-4">
                <p className="flex items-center gap-2 font-bold"><Icon name="star" size={18} className="text-sun-600" /> Mayores de 2 años: quienes más esperan</p>
                <p className="mt-1 text-sm text-ink/70">
                  Las niñas y niños mayores de 2 años suelen esperar más tiempo una familia. Por eso la plataforma los destaca primero y
                  ofrece filtros por edad, hermanos, necesidades, ciudad e intereses para encontrar el perfil que mejor encaje con tu hogar.
                </p>
              </div>
              <p className="mt-3 text-xs text-ink/60">Manifestar interés no vincula: el equipo técnico evalúa cada caso y decide.</p>
            </div>
          </Reveal>
        </div>
      </section>

      {/* SEGURIDAD */}
      <section className="bg-white py-16">
        <div className="mx-auto max-w-6xl px-6">
          <Reveal><h2 className="text-3xl font-extrabold">Tu privacidad y seguridad</h2></Reveal>
          <div className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {SECURITY.map((s, i) => (
              <Reveal key={s.title} delay={i * 100}>
                <div className="card card-hover h-full p-5">
                  <span className={`flex h-11 w-11 items-center justify-center rounded-xl ${s.tone}`}><Icon name={s.icon} size={22} /></span>
                  <h3 className="mt-3 font-bold">{s.title}</h3>
                  <p className="mt-1 text-sm text-ink/70">{s.text}</p>
                </div>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      {/* QUIÉN VE QUÉ (tarjetas, sin tablas) */}
      <section id="permisos" className="mx-auto max-w-6xl scroll-mt-16 px-6 py-16">
        <Reveal>
          <h2 className="text-3xl font-extrabold">Quién puede ver y hacer qué</h2>
          <p className="mt-3 max-w-2xl text-ink/70">Cada perfil tiene permisos distintos, verificados en el servidor.</p>
        </Reveal>
        <div className="mt-8 grid gap-5 md:grid-cols-2 lg:grid-cols-4">
          {ROLE_ORDER.map((r, i) => (
            <Reveal key={r} delay={i * 100}>
              <article className="card card-hover h-full p-5">
                <span className={`flex h-11 w-11 items-center justify-center rounded-xl ${ROLE_STYLE[r].chip}`}><Icon name={ROLE_STYLE[r].icon} size={22} /></span>
                <h3 className="mt-3 font-bold">{ROLE_INFO[r].label}</h3>
                <p className="mt-1 text-sm text-ink/70">{ROLE_INFO[r].summary}</p>
                <ul className="mt-3 space-y-1.5 text-sm">
                  {ROLE_INFO[r].can.slice(0, 2).map((t) => (
                    <li key={t} className="flex gap-2"><Icon name="check" size={16} className="mt-0.5 shrink-0 text-ok" />{t}</li>
                  ))}
                  {ROLE_INFO[r].cannot.slice(0, 1).map((t) => (
                    <li key={t} className="flex gap-2 text-ink/60"><Icon name="lock" size={16} className="mt-0.5 shrink-0 text-bad" />{t}</li>
                  ))}
                </ul>
              </article>
            </Reveal>
          ))}
        </div>
      </section>

      <section className="bg-gradient-to-r from-brand-600 via-violet-500 to-coral-500 bg-[length:200%_200%] animate-gradient px-6 py-16 text-center text-white">
        <h2 className="text-3xl font-extrabold">¿Lista/o para comenzar?</h2>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <button className="btn bg-white px-6 py-3 text-base text-brand-700 hover:-translate-y-0.5 hover:shadow-lg" onClick={() => onLogin("familia")}>Ingresar como familia</button>
          <button className="btn border border-white/60 px-6 py-3 text-base text-white hover:bg-white/10" onClick={() => onLogin("staff")}>Acceso del personal</button>
        </div>
      </section>

      <footer className="py-6 text-center text-xs text-ink/60">
        Prototipo de demostración · Datos sintéticos e ilustraciones originales · REJAP simulado · La IA sugiere; la decisión es siempre del profesional.
      </footer>
    </div>
  );
}
