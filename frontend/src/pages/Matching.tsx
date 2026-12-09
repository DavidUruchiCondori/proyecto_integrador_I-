import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Badge, ErrorNote, fmtDate } from "../components/ui";
import type { Child, Decision, Interest, Match } from "../types";

const NEEDS = ["Sin necesidades especiales", "Necesidades leves", "Necesidades altas"];

export default function Matching() {
  const { user } = useAuth();
  const canDecide = user?.role === "tecnico" || user?.role === "supervisor";
  const [children, setChildren] = useState<Child[]>([]);
  const [childId, setChildId] = useState<number | null>(null);
  const [matches, setMatches] = useState<Match[]>([]);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [interests, setInterests] = useState<Interest[]>([]);
  const [open, setOpen] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.children().then((c) => { setChildren(c); if (c[0]) setChildId(c[0].id); }).catch((e) => setError(e.message));
    api.decisions().then(setDecisions).catch(() => {});
    api.interests().then(setInterests).catch(() => {});
  }, []);

  useEffect(() => {
    if (childId === null) return;
    setLoading(true); setOpen(null); setError(null);
    api.matches(childId).then(setMatches).catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, [childId]);

  const child = children.find((c) => c.id === childId);
  const interestsFor = interests.filter((i) => i.child_code === child?.code);
  const decisionFor = (familyId: number) => decisions.find((d) => d.child_id === childId && d.family_id === familyId);

  async function decide(m: Match, decision: "validada" | "descartada") {
    if (!child) return;
    setError(null);
    try {
      await api.decide({ family_id: m.family_id, child_id: child.id, decision, note });
      setDecisions(await api.decisions()); setNote("");
    } catch (e) { setError(e instanceof Error ? e.message : "Error"); }
  }

  return (
    <div className="space-y-5">
      <header>
        <h2 className="font-display text-2xl font-bold">Compatibilidad familia · niña, niño o adolescente</h2>
        <p className="text-sm text-ink/70">Solo participan familias con expediente auditado y REJAP sin antecedentes. El puntaje es una sugerencia: la vinculación la decide el profesional.</p>
      </header>
      <ErrorNote message={error} />

      <div className="grid gap-6 lg:grid-cols-[18rem_1fr]">
        <aside className="space-y-2">
          {children.map((c) => (
            <button key={c.id} onClick={() => setChildId(c.id)}
              className={`card w-full p-3 text-left hover:border-brand-600 ${childId === c.id ? "border-brand-600 ring-1 ring-brand-600" : ""}`}>
              <p className="font-semibold">{c.code} · {c.alias}</p>
              <p className="text-xs text-ink/60">{c.age} años · {c.gender === "f" ? "niña" : "niño"}{c.has_sibling_group ? " · grupo de hermanos" : ""}</p>
              <p className="text-xs text-ink/60">{NEEDS[c.special_needs_level]}</p>
            </button>
          ))}
        </aside>

        <section className="space-y-3">
          {interestsFor.length > 0 && (
            <div className="rounded-2xl border border-sun-500/30 bg-sun-50 p-4">
              <p className="font-bold text-sun-600">{interestsFor.length} {interestsFor.length === 1 ? "familia manifestó" : "familias manifestaron"} interés en este perfil</p>
              <ul className="mt-2 space-y-1 text-sm">
                {interestsFor.map((i) => (
                  <li key={i.id}><span className="font-semibold">{i.family_name}</span> <span className="text-ink/60">({i.family_code}) · {fmtDate(i.created_at)}</span>{i.note && <span className="block text-ink/70">“{i.note}”</span>}</li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-ink/60">El interés es informativo: la vinculación la decide el equipo técnico.</p>
            </div>
          )}
          {loading && <p className="text-ink/60">Calculando compatibilidad…</p>}
          {!loading && matches.length === 0 && <p className="card p-6 text-ink/60">No hay familias elegibles.</p>}
          {matches.map((m, i) => {
            const dec = decisionFor(m.family_id);
            return (
              <article key={m.family_id} className="card p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-semibold">#{i + 1} {m.family_name}</p>
                    <p className="text-xs text-ink/60">{m.family_code} · {m.city} · similitud de perfil {m.profile_similarity}%</p>
                  </div>
                  <div className="flex items-center gap-3">
                    {m.requires_review && <Badge tone="warn">Requiere revisión</Badge>}
                    {dec && <Badge tone={dec.decision === "validada" ? "ok" : "neutral"}>{dec.decision === "validada" ? "Validada" : "Descartada"}</Badge>}
                    <p className="font-display text-3xl font-bold text-brand-700">{Math.round(m.score)}<span className="text-base">%</span></p>
                  </div>
                </div>
                <button className="mt-2 text-sm text-brand-700 underline" onClick={() => setOpen(open === m.family_id ? null : m.family_id)}>
                  {open === m.family_id ? "Ocultar factores" : "¿Por qué este puntaje?"}
                </button>
                {open === m.family_id && (
                  <div className="mt-3 space-y-2">
                    {m.factors.map((f) => (
                      <div key={f.key}>
                        <div className="flex justify-between text-sm"><span>{f.label} <span className="text-xs text-ink/40">(peso {Math.round(f.weight * 100)}%)</span></span><span>{Math.round(f.score * 100)}%</span></div>
                        <div className="h-2 rounded bg-brand-50"><div className={`h-2 rounded ${f.score < 0.5 ? "bg-bad" : f.score < 1 ? "bg-warn" : "bg-ok"}`} style={{ width: `${f.score * 100}%` }} /></div>
                        <p className="text-xs text-ink/60">{f.detail}</p>
                      </div>
                    ))}
                    {canDecide && !dec && (
                      <div className="mt-3 space-y-2 border-t border-brand-50 pt-3">
                        <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} placeholder="Fundamento profesional de la decisión (opcional)"
                          className="w-full rounded-lg border border-brand-200 p-2 text-sm" rows={2} />
                        <div className="flex gap-2">
                          <button className="btn-primary" onClick={() => decide(m, "validada")}>Validar sugerencia</button>
                          <button className="btn-danger" onClick={() => decide(m, "descartada")}>Descartar</button>
                        </div>
                      </div>
                    )}
                    {dec && <p className="text-xs text-ink/60">Decisión de {dec.decided_by} · {fmtDate(dec.decided_at)}{dec.note ? ` · “${dec.note}”` : ""}</p>}
                  </div>
                )}
              </article>
            );
          })}
        </section>
      </div>
    </div>
  );
}
