import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import Avatar from "../components/Avatar";
import { Icon } from "../components/Illustrations";
import { ErrorNote } from "../components/ui";
import type { ChildProfile } from "../types";

const AGE_GROUPS = [
  { id: "0-2", label: "0 a 2 años", min: 0, max: 2 },
  { id: "3-5", label: "3 a 5 años", min: 3, max: 5 },
  { id: "6-9", label: "6 a 9 años", min: 6, max: 9 },
  { id: "10-14", label: "10 a 14 años", min: 10, max: 14 },
  { id: "15+", label: "15 años o más", min: 15, max: 99 },
];

const NEEDS = ["Sin necesidades especiales", "Necesidades leves", "Necesidades altas"];

const ageText = (age: number) => (age === 1 ? "1 año" : `${age} años`);
const kind = (c: ChildProfile) => (c.age >= 13 ? "Adolescente" : c.gender === "f" ? "Niña" : "Niño");

/** Orden «Recomendados»: impulsa a niñas y niños mayores de 2 años y a quienes llevan más tiempo esperando. */
const recommendedScore = (c: ChildProfile) =>
  (c.age > 2 ? 100 : 0) + c.years_waiting * 3 + (c.fits_preferences ? 10 : 0) + Math.min(c.age, 17) * 0.5;

type Sort = "recomendados" | "espera" | "menor" | "mayor";

export default function ChildrenBrowser() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [reason, setReason] = useState("");
  const [profiles, setProfiles] = useState<ChildProfile[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [open, setOpen] = useState<ChildProfile | null>(null);
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);

  // Filtros
  const [text, setText] = useState("");
  const [ages, setAges] = useState<string[]>([]);
  const [gender, setGender] = useState<"" | "f" | "m">("");
  const [olderThan2, setOlderThan2] = useState(false);
  const [siblings, setSiblings] = useState<"" | "si" | "no">("");
  const [needs, setNeeds] = useState<"" | "0" | "1" | "2">("");
  const [city, setCity] = useState("");
  const [onlyFits, setOnlyFits] = useState(false);
  const [sort, setSort] = useState<Sort>("recomendados");

  useEffect(() => {
    api.familyStatus()
      .then(async (s) => {
        setEnabled(s.enabled); setReason(s.reason);
        if (s.enabled) setProfiles(await api.familyChildren());
      })
      .catch((e) => setError(e instanceof Error ? e.message : "No se pudo cargar"));
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(null); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const cities = useMemo(() => [...new Set(profiles.map((p) => p.city).filter(Boolean))].sort(), [profiles]);
  const olderCount = profiles.filter((p) => p.age > 2).length;

  const results = useMemo(() => {
    const q = text.trim().toLowerCase();
    const list = profiles.filter((c) => {
      if (olderThan2 && c.age <= 2) return false;
      if (ages.length && !AGE_GROUPS.some((g) => ages.includes(g.id) && c.age >= g.min && c.age <= g.max)) return false;
      if (gender && c.gender !== gender) return false;
      if (siblings === "si" && !c.has_sibling_group) return false;
      if (siblings === "no" && c.has_sibling_group) return false;
      if (needs !== "" && c.special_needs_level !== Number(needs)) return false;
      if (city && c.city !== city) return false;
      if (onlyFits && !c.fits_preferences) return false;
      if (q && !`${c.alias} ${c.bio} ${c.city} ${c.interests.join(" ")}`.toLowerCase().includes(q)) return false;
      return true;
    });
    const sorters: Record<Sort, (a: ChildProfile, b: ChildProfile) => number> = {
      recomendados: (a, b) => recommendedScore(b) - recommendedScore(a),
      espera: (a, b) => b.years_waiting - a.years_waiting || b.age - a.age,
      menor: (a, b) => a.age - b.age,
      mayor: (a, b) => b.age - a.age,
    };
    return [...list].sort(sorters[sort]);
  }, [profiles, text, ages, gender, olderThan2, siblings, needs, city, onlyFits, sort]);

  const hasFilters = Boolean(text || ages.length || gender || olderThan2 || siblings || needs !== "" || city || onlyFits);

  function clear() {
    setText(""); setAges([]); setGender(""); setOlderThan2(false); setSiblings("");
    setNeeds(""); setCity(""); setOnlyFits(false);
  }

  const toggleAge = (id: string) => setAges((a) => (a.includes(id) ? a.filter((x) => x !== id) : [...a, id]));

  async function sendInterest(c: ChildProfile) {
    setSending(true); setError(null);
    try {
      const r = await api.expressInterest(c.code, note);
      setProfiles((ps) => ps.map((p) => (p.code === c.code ? { ...p, interest_sent: true } : p)));
      setOpen(null); setNote(""); setNotice(r.message);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo enviar tu interés");
    } finally { setSending(false); }
  }

  if (error && enabled === null) return <ErrorNote message={error} />;
  if (enabled === null) return <p className="text-ink/60">Cargando…</p>;

  if (!enabled) {
    return (
      <div className="mx-auto max-w-xl animate-fade-up">
        <div className="card p-8 text-center">
          <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-2xl bg-violet-100 text-violet-600"><Icon name="lock" size={30} /></span>
          <h2 className="mt-4 text-2xl font-bold">Perfiles aún no disponibles</h2>
          <p className="mt-2 text-ink/70">{reason}</p>
          <p className="mt-2 text-sm text-ink/60">Completa los 6 requisitos de tu expediente. Cuando el equipo técnico lo valide, aquí podrás conocer a las niñas, niños y adolescentes que esperan una familia.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <header className="relative overflow-hidden rounded-3xl bg-gradient-to-r from-brand-600 via-violet-500 to-coral-500 p-6 text-white animate-fade-up">
        <div className="pointer-events-none absolute -right-10 -top-10 h-44 w-44 rounded-full bg-white/10 animate-float-slow" />
        <h2 className="text-2xl font-extrabold">Niñas, niños y adolescentes que esperan una familia</h2>
        <p className="mt-1 max-w-2xl text-white/90">
          {profiles.length} perfiles · {olderCount} tienen más de 2 años y suelen esperar más tiempo. Usa los filtros para encontrar el perfil que mejor encaje con tu hogar.
        </p>
        <button className={`mt-4 ${olderThan2 ? "btn bg-white text-brand-700" : "btn border border-white/70 text-white hover:bg-white/10"}`} onClick={() => setOlderThan2((v) => !v)} aria-pressed={olderThan2}>
          <Icon name="star" size={18} /> {olderThan2 ? "Mostrando mayores de 2 años" : "Ver solo mayores de 2 años"}
        </button>
      </header>

      {notice && <p role="status" className="rounded-xl border border-mint-500/30 bg-mint-50 px-4 py-3 text-sm font-semibold text-mint-600">{notice}</p>}
      {error && <ErrorNote message={error} />}

      <section className="card space-y-4 p-5" aria-label="Filtros">
        <div className="grid gap-3 md:grid-cols-[1fr_auto_auto]">
          <label className="relative block">
            <span className="sr-only">Buscar</span>
            <Icon name="search" size={18} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-brand-500" />
            <input className="field pl-10" placeholder="Buscar por intereses, ciudad o descripción…" value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <label className="block">
            <span className="sr-only">Ordenar por</span>
            <select className="field" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
              <option value="recomendados">Orden: recomendados</option>
              <option value="espera">Mayor tiempo de espera</option>
              <option value="menor">Edad: menor a mayor</option>
              <option value="mayor">Edad: mayor a menor</option>
            </select>
          </label>
          <button className="btn-ghost" onClick={clear} disabled={!hasFilters}>Limpiar filtros</button>
        </div>

        <div>
          <p className="label mb-2">Edad</p>
          <div className="flex flex-wrap gap-2">
            {AGE_GROUPS.map((g) => (
              <button key={g.id} type="button" aria-pressed={ages.includes(g.id)} onClick={() => toggleAge(g.id)}
                className={`chip ${ages.includes(g.id) ? "chip-on" : "chip-off"}`}>
                {g.id !== "0-2" && <Icon name="star" size={14} />} {g.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block">
            <span className="label">Género</span>
            <select className="field mt-1" value={gender} onChange={(e) => setGender(e.target.value as "" | "f" | "m")}>
              <option value="">Todos</option><option value="f">Niñas</option><option value="m">Niños</option>
            </select>
          </label>
          <label className="block">
            <span className="label">Grupo de hermanos</span>
            <select className="field mt-1" value={siblings} onChange={(e) => setSiblings(e.target.value as "" | "si" | "no")}>
              <option value="">Indistinto</option><option value="si">Solo con hermanos</option><option value="no">Sin hermanos</option>
            </select>
          </label>
          <label className="block">
            <span className="label">Necesidades especiales</span>
            <select className="field mt-1" value={needs} onChange={(e) => setNeeds(e.target.value as "" | "0" | "1" | "2")}>
              <option value="">Cualquiera</option>
              {NEEDS.map((n, i) => <option key={n} value={String(i)}>{n}</option>)}
            </select>
          </label>
          <label className="block">
            <span className="label">Ciudad</span>
            <select className="field mt-1" value={city} onChange={(e) => setCity(e.target.value)}>
              <option value="">Todas</option>
              {cities.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
        </div>

        <label className="flex cursor-pointer items-center gap-2 text-sm font-semibold">
          <input type="checkbox" className="h-4 w-4 accent-brand-600" checked={onlyFits} onChange={(e) => setOnlyFits(e.target.checked)} />
          Solo perfiles que coinciden con mis preferencias
        </label>
      </section>

      <p className="text-sm font-semibold text-ink/70" aria-live="polite">{results.length} {results.length === 1 ? "perfil" : "perfiles"}</p>

      {results.length === 0 ? (
        <div className="card p-8 text-center text-ink/70">Ningún perfil coincide con esos filtros. Prueba quitando alguno.</div>
      ) : (
        <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {results.map((c, i) => (
            <li key={c.code} className="animate-fade-up" style={{ animationDelay: `${Math.min(i, 8) * 60}ms` }}>
              <article className="card card-hover flex h-full flex-col p-5">
                <div className="flex items-center gap-4">
                  <Avatar seed={c.code} gender={c.gender} age={c.age} size={72} />
                  <div>
                    <h3 className="text-lg font-bold">{c.alias} · {ageText(c.age)}</h3>
                    <p className="text-sm text-ink/60">{kind(c)} · {c.city}</p>
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap gap-1.5 text-xs font-bold">
                  {c.age > 2 && <span className="rounded-full bg-sun-100 px-2.5 py-1 text-sun-600">Espera hace {c.years_waiting} {c.years_waiting === 1 ? "año" : "años"}</span>}
                  {c.fits_preferences && <span className="rounded-full bg-mint-100 px-2.5 py-1 text-mint-600">Coincide con tu perfil</span>}
                  {c.has_sibling_group && <span className="rounded-full bg-violet-100 px-2.5 py-1 text-violet-600">Grupo de hermanos</span>}
                  {c.special_needs_level > 0 && <span className="rounded-full bg-coral-100 px-2.5 py-1 text-coral-600">{NEEDS[c.special_needs_level]}</span>}
                </div>
                <p className="mt-3 line-clamp-3 flex-1 text-sm text-ink/80">{c.bio}</p>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {c.interests.slice(0, 3).map((t) => <span key={t} className="rounded-full bg-brand-50 px-2.5 py-0.5 text-xs font-semibold text-brand-700">{t}</span>)}
                </div>
                <button className={`mt-4 ${c.interest_sent ? "btn-ghost" : "btn-primary"}`} onClick={() => { setOpen(c); setNote(""); }}>
                  {c.interest_sent ? "Interés enviado · ver perfil" : "Conocer perfil"}
                </button>
              </article>
            </li>
          ))}
        </ul>
      )}

      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4 backdrop-blur-sm" onClick={() => setOpen(null)}>
          <div role="dialog" aria-modal="true" aria-label={`Perfil de ${open.alias}`} onClick={(e) => e.stopPropagation()}
            className="card max-h-[90vh] w-full max-w-lg animate-pop overflow-y-auto p-6">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-4">
                <Avatar seed={open.code} gender={open.gender} age={open.age} size={88} />
                <div>
                  <h3 className="text-2xl font-bold">{open.alias} · {ageText(open.age)}</h3>
                  <p className="flex items-center gap-1 text-sm text-ink/60"><Icon name="pin" size={14} /> {kind(open)} · {open.city}</p>
                </div>
              </div>
              <button className="rounded-lg p-1 text-ink/50 hover:bg-brand-50" onClick={() => setOpen(null)} aria-label="Cerrar">✕</button>
            </div>
            <p className="mt-4 text-ink/80">{open.bio}</p>
            <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
              <div className="rounded-xl bg-brand-50 p-3"><dt className="label">Tiempo de espera</dt><dd className="font-bold">{open.years_waiting} {open.years_waiting === 1 ? "año" : "años"}</dd></div>
              <div className="rounded-xl bg-brand-50 p-3"><dt className="label">Hermanos</dt><dd className="font-bold">{open.has_sibling_group ? "Forma parte de un grupo" : "No"}</dd></div>
              <div className="col-span-2 rounded-xl bg-brand-50 p-3"><dt className="label">Necesidades</dt><dd className="font-bold">{NEEDS[open.special_needs_level]}</dd></div>
            </dl>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {open.interests.map((t) => <span key={t} className="rounded-full bg-brand-100 px-2.5 py-0.5 text-xs font-semibold text-brand-700">{t}</span>)}
            </div>

            {open.interest_sent ? (
              <p className="mt-5 rounded-xl bg-mint-50 p-3 text-sm font-semibold text-mint-600">Ya enviaste tu interés. El equipo técnico lo evaluará y se pondrá en contacto contigo.</p>
            ) : (
              <div className="mt-5 space-y-3">
                <label className="block">
                  <span className="label">Mensaje para el equipo técnico (opcional)</span>
                  <textarea className="field mt-1" rows={3} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Cuéntanos por qué te interesa este perfil…" />
                </label>
                <button className="btn-accent w-full py-3" disabled={sending} onClick={() => sendInterest(open)}>{sending ? "Enviando…" : "Manifestar interés"}</button>
                <p className="text-xs text-ink/60">Manifestar interés no vincula ni reserva a nadie: un equipo de profesionales evalúa cada caso y toma la decisión.</p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
