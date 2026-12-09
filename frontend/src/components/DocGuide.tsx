import { useState } from "react";
import { Icon } from "./Illustrations";
import type { RequirementGuide } from "../types";

/**
 * Guía práctica de dónde y cómo obtener un documento: institución emisora,
 * oficina donde acudir, requisitos, costo aproximado y tiempo de entrega.
 * Se muestra en la portada (Documentos que necesitas) y en el portal de la familia.
 */
export default function DocGuide({ guide }: { guide: RequirementGuide | null }) {
  const [open, setOpen] = useState(false);
  if (!guide) return null;
  const rows = ([
    ["Institución", guide.issuer],
    ["Dónde acudir", guide.office],
    ["Dirección", guide.address],
    ["Horario", guide.hours],
    ["Costo", guide.cost],
    ["Entrega", guide.delivery],
    ["En línea", guide.online],
    ["Vigencia", guide.validity],
  ] as [string, string][]).filter(([, v]) => v);
  return (
    <div className="mt-3 rounded-xl border border-brand-100 bg-brand-50/60">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm font-semibold text-brand-700 hover:bg-brand-100/60">
        <Icon name="pin" size={16} className="shrink-0 text-coral-500" />
        ¿Dónde se obtiene y qué piden?
        <span className="ml-auto text-xs font-normal text-ink/50">{open ? "ocultar" : "ver"}</span>
      </button>
      {open && (
        <div className="border-t border-brand-100 px-3 py-3 text-sm">
          <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-2">
            {rows.map(([k, v]) => (
              <div key={k}>
                <dt className="text-xs font-bold uppercase tracking-wide text-ink/50">{k}</dt>
                <dd className="text-ink/80">{v}</dd>
              </div>
            ))}
          </dl>
          {guide.requirements.length > 0 && (
            <div className="mt-3">
              <p className="text-xs font-bold uppercase tracking-wide text-ink/50">Requisitos para sacarlo</p>
              <ul className="mt-1 space-y-1">
                {guide.requirements.map((r) => (
                  <li key={r} className="flex gap-2 text-ink/80">
                    <Icon name="check" size={14} className="mt-0.5 shrink-0 text-mint-600" />{r}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {guide.note && <p className="mt-3 text-xs text-ink/60">{guide.note}</p>}
          {guide.updated && <p className="mt-1 text-xs text-ink/50">{guide.updated}</p>}
        </div>
      )}
    </div>
  );
}
