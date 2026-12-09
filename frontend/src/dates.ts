/** Fechas locales (AAAA-MM-DD) y validación del rango desde/hasta. El servidor repite estas reglas: aquí solo se guía a la persona. */
const pad = (n: number) => String(n).padStart(2, "0");
export const toISO = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const todayLocal = () => toISO(new Date());
const show = (iso: string) => iso.split("-").reverse().join("/");

export function periodProblem(desde?: string, hasta?: string): string | null {
  const today = todayLocal();
  if (desde && desde > today) return `La fecha «desde» (${show(desde)}) todavía no ha llegado: no se puede pedir información de días futuros (hoy es ${show(today)}).`;
  if (hasta && hasta > today) return `La fecha «hasta» (${show(hasta)}) todavía no ha llegado: no se puede pedir información de días futuros (hoy es ${show(today)}).`;
  if (desde && hasta && desde > hasta) return `La fecha «desde» (${show(desde)}) no puede ser posterior a «hasta» (${show(hasta)}).`;
  return null;
}

/** Rango de un mes completo; si es el mes actual, «hasta» se recorta a hoy (no hay días futuros). */
export function monthRange(offset = 0): [string, string] {
  const n = new Date();
  const first = new Date(n.getFullYear(), n.getMonth() + offset, 1);
  const last = new Date(n.getFullYear(), n.getMonth() + offset + 1, 0);
  const end = toISO(last) > todayLocal() ? todayLocal() : toISO(last);
  return [toISO(first), end];
}
