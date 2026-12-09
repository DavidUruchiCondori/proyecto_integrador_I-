import type {
  AuditEntry, AuditFilters, AuditSummary, ReportSection, Child, ChildProfile, Decision, FamilyAccess, Interest, ExpedienteDetail, ExpedienteSummary, Family, IdvSession, IdvStarted, IdvStatusOut, Match, Metrics, RequirementInfo, User, VerifyResult,
} from "./types";

const TOKEN_KEY = "sedeges_token";

export const tokenStore = {
  get: () => { try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set: (t: string) => { try { sessionStorage.setItem(TOKEN_KEY, t); } catch { /* sin almacenamiento */ } },
  clear: () => { try { sessionStorage.removeItem(TOKEN_KEY); } catch { /* sin almacenamiento */ } },
};

let onUnauthorized: () => void = () => {};
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn; };

/** `detail` puede ser texto o una lista de errores de validación; siempre se devuelve algo legible. */
export function errorDetail(body: unknown, fallback: string): string {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d.length) return d.map((i) => (typeof i?.msg === "string" ? i.msg : "dato no válido")).join("; ");
  return fallback;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`/api${path}`, { ...init, headers });
  if (res.status === 401 && path !== "/auth/login") onUnauthorized();
  if (!res.ok) {
    let detail = `Error ${res.status}`;
    try {
      detail = errorDetail(await res.json(), detail);
    } catch { /* sin cuerpo JSON */ }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

/** Descarga un archivo autenticado (el token va en la cabecera, por eso no sirve un enlace simple). */
async function download(path: string, fallbackName: string): Promise<void> {
  const headers = new Headers();
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`/api${path}`, { headers });
  if (res.status === 401) onUnauthorized();
  if (!res.ok) {
    let detail = `Error ${res.status}`;
    try { detail = errorDetail(await res.json(), detail); } catch { /* sin cuerpo */ }
    throw new ApiError(res.status, detail);
  }
  const m = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url; a.download = m ? m[1] : fallbackName;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Obtiene una imagen autenticada como URL de objeto para mostrarla en <img> (p. ej. evidencia IDV). */
async function blobUrl(path: string): Promise<string> {
  const headers = new Headers();
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`/api${path}`, { headers });
  if (res.status === 401) onUnauthorized();
  if (!res.ok) {
    let detail = `Error ${res.status}`;
    try { detail = errorDetail(await res.json(), detail); } catch { /* sin cuerpo */ }
    throw new ApiError(res.status, detail);
  }
  return URL.createObjectURL(await res.blob());
}

const qs = (o: Record<string, string | number | undefined>) => {
  const p = new URLSearchParams();
  Object.entries(o).forEach(([k, v]) => { if (v !== undefined && v !== "") p.set(k, String(v)); });
  const s = p.toString();
  return s ? `?${s}` : "";
};

const json = (body: unknown): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

export interface RegisterData { full_name: string; username: string; email: string; city: string; password: string }

export const api = {
  register: (data: RegisterData) => request<{ access_token: string; user: User }>("/auth/register", json(data)),
  forgotPassword: (identifier: string) => request<{ message: string }>("/auth/forgot-password", json({ identifier })),
  resetPassword: (token: string, new_password: string) =>
    request<{ message: string }>("/auth/reset-password", json({ token, new_password })),
  login: (username: string, password: string) =>
    request<{ access_token: string; user: User }>("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ username, password }),
    }),
  me: () => request<User>("/auth/me"),
  families: () => request<Family[]>("/families"),
  requirements: () => request<RequirementInfo[]>("/requirements"),
  publicRequirements: () => request<RequirementInfo[]>("/public/requirements"),
  expedientes: () => request<ExpedienteSummary[]>("/expedientes"),
  expediente: (id: number) => request<ExpedienteDetail>(`/expedientes/${id}`),
  createExpediente: (family_id: number) => request<ExpedienteDetail>("/expedientes", json({ family_id })),
  uploadDocument: (id: number, doc_type: string, file: File) => {
    const form = new FormData();
    form.append("doc_type", doc_type);
    form.append("file", file);
    return request<ExpedienteDetail>(`/expedientes/${id}/documents`, { method: "POST", body: form });
  },
  verifyDocument: (doc_type: string, file: File) => {
    const form = new FormData();
    form.append("doc_type", doc_type);
    form.append("file", file);
    return request<VerifyResult>("/documents/verify", { method: "POST", body: form });
  },
  checkRejap: (id: number) => request<ExpedienteDetail>(`/expedientes/${id}/rejap`, { method: "POST" }),
  validate: (id: number) => request<ExpedienteDetail>(`/expedientes/${id}/validate`, { method: "POST" }),
  children: () => request<Child[]>("/children"),
  matches: (childId: number) => request<Match[]>(`/children/${childId}/matches`),
  decide: (body: { family_id: number; child_id: number; decision: "validada" | "descartada"; note: string }) =>
    request<Decision>("/matches/decision", json(body)),
  decisions: () => request<Decision[]>("/matches/decisions"),
  metrics: () => request<Metrics>("/metrics"),
  familyStatus: () => request<FamilyAccess>("/family/status"),
  familyChildren: () => request<ChildProfile[]>("/family/children"),
  expressInterest: (code: string, note: string) =>
    request<{ ok: boolean; message: string }>(`/family/children/${code}/interest`, json({ note })),
  interests: () => request<Interest[]>("/interests"),
  // Verificación de identidad (IDV)
  idvStatus: () => request<IdvStatusOut>("/idv/status"),
  idvStart: (anverso: File, reverso: File, selfie: File, livenessSignals: Record<string, string>) => {
    const form = new FormData();
    form.append("anverso", anverso);
    form.append("reverso", reverso);
    form.append("selfie", selfie);
    form.append("liveness_signals", JSON.stringify(livenessSignals));
    return request<IdvStarted>("/idv/sessions", { method: "POST", body: form });
  },
  idvSessions: (limit = 50) => request<IdvSession[]>(`/idv/sessions${qs({ limit })}`),
  idvArtifact: (sessionId: string, kind: string) => blobUrl(`/idv/sessions/${sessionId}/artifacts/${kind}`),
  idvDecide: (sessionId: string, decision: "approved" | "rejected", reason: string) =>
    request<IdvSession>(`/idv/sessions/${sessionId}/decision`, json({ decision, reason })),
  logout: () => request<{ message: string }>("/auth/logout", { method: "POST" }),
  auditLog: async (f: AuditFilters, beforeId?: number, limit = 50) => {
    const res = await fetch(`/api/audit-log${qs({ ...f, limit, antes_de: beforeId })}`, {
      headers: { Authorization: `Bearer ${tokenStore.get() ?? ""}` },
    });
    if (res.status === 401) onUnauthorized();
    if (!res.ok) {
      let detail = `Error ${res.status}`;
      try { detail = errorDetail(await res.json(), detail); } catch { /* sin cuerpo */ }
      throw new ApiError(res.status, detail);
    }
    return { rows: (await res.json()) as AuditEntry[], total: Number(res.headers.get("X-Total-Count") ?? 0) };
  },
  auditSummary: (f: AuditFilters) => request<AuditSummary>(`/audit-log/resumen${qs({ ...f })}`),
  reportCatalog: () => request<ReportSection[]>("/reports"),
  downloadReport: (section: string, formato: "xlsx" | "pdf", opts: AuditFilters = {}) =>
    download(`/reports/${section}${qs({ formato, ...opts })}`, `reporte_${section}.${formato}`),
  downloadGeneral: (formato: "xlsx" | "pdf", desde?: string, hasta?: string) =>
    download(`/reports/general${qs({ formato, desde, hasta })}`, `reporte_general.${formato}`),
  downloadExpedientePdf: (id: number) => download(`/reports/expedientes/${id}/pdf`, `expediente_${id}.pdf`),
};
