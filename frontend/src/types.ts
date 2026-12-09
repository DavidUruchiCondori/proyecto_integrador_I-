export type Role = "tecnico" | "supervisor" | "auditor" | "familia";

export interface User { id: number; username: string; full_name: string; role: Role; family_id: number | null }

export interface Family {
  id: number; code: string; display_name: string; city: string;
  pref_age_min: number; pref_age_max: number; accepts_siblings: boolean;
  special_needs_openness: number; experience_years: number; has_children: boolean;
  household_size: number; home_stability: number; pref_gender: string;
}

export interface Child {
  id: number; code: string; alias: string; age: number; gender: string;
  has_sibling_group: boolean; special_needs_level: number;
  needs_experienced_family: number; needs_stability: number; years_institutionalized: number;
  city: string; bio: string; interests: string;
}

export interface RequirementsSummary {
  total: number; cumple: number; revisar: number; falta: number; progress: number; complete: boolean;
}

export interface ExpedienteSummary {
  id: number; family: Family; status: string; rejap_status: string;
  created_at: string; requirements: RequirementsSummary;
}

export type CheckLevel = "error" | "warn" | "info";
export interface Check { code: string; level: CheckLevel; message: string }

/** Guía práctica de dónde y cómo obtener un documento (La Paz, Bolivia). */
export interface RequirementGuide {
  issuer: string; office: string; address: string; hours: string;
  requirements: string[]; cost: string; delivery: string; online: string;
  validity: string; note: string; updated: string;
}

export interface RequirementInfo { key: string; label: string; guide: RequirementGuide | null }

export interface RequirementResult {
  key: string; label: string; status: "cumple" | "revisar" | "falta";
  issues: string[]; document_id: number | null; confidence: number | null;
  fields: Record<string, string>;
  checks?: Check[]; detected_type?: string | null;
}

export interface VerifyResult {
  filename: string; sha256: string; size: number;
  declared_type: string; declared_label: string;
  detected_type: string | null; detected_label: string | null;
  type_scores: Record<string, number>;
  ocr: { engine: string; confidence: number; pages: number; characters: number; text_preview: string };
  fields: Record<string, string>; field_confidence: Record<string, number>;
  checks: Check[]; status: "cumple" | "revisar"; note: string;
}

export interface DocumentOut {
  id: number; doc_type: string; filename: string; confidence: number; ocr_engine: string;
  extracted_fields: Record<string, string>; extracted_text: string;
  uploaded_at: string; uploaded_by: string;
  verification?: { detected_type?: string | null; field_confidence?: Record<string, number>; ocr_pages?: number } | null;
}

export interface ExpedienteDetail extends ExpedienteSummary {
  requirement_results: RequirementResult[]; documents: DocumentOut[];
  rejap_reference: string | null; rejap_checked_at: string | null;
  audit_started_at: string | null; audit_completed_at: string | null;
  validated_by: string | null; validated_at: string | null;
}

export interface Factor { key: string; label: string; score: number; weight: number; detail: string }

export interface Match {
  family_id: number; family_code: string; family_name: string; city: string;
  score: number; profile_similarity: number; factors: Factor[];
  alerts: string[]; requires_review: boolean;
}

export interface Decision {
  id: number; family_id: number; child_id: number; score: number;
  decision: "validada" | "descartada"; note: string; decided_by: string; decided_at: string;
}

export interface Metrics {
  expedientes_total: number; por_estado: Record<string, number>; por_rejap: Record<string, number>;
  auditorias_completadas: number; tiempo_promedio_plataforma_min: number | null;
  tiempo_base_manual_min: number; reduccion_pct: number | null;
  vinculaciones_validadas: number; vinculaciones_descartadas: number; nota: string;
}

export interface AuditEntry {
  id: number; created_at: string; username: string; action: string; detail: string;
  role: string | null; ip: string | null; category: "evento" | "http"; method: string | null; path: string | null;
  status_code: number | null; duration_ms: number | null; request_id: string | null; level: "info" | "warn" | "error";
  actor: string; titulo: string; descripcion: string;
}
export interface AuditSummary {
  total: number; por_nivel: Record<"info" | "warn" | "error", number>;
  top_acciones: [string, number][]; top_usuarios: [string, number][]; acciones: { codigo: string; etiqueta: string }[]; usuarios: string[];
}
export interface AuditFilters {
  q?: string; usuario?: string; accion?: string; categoria?: string; nivel?: string; desde?: string; hasta?: string;
}
export interface ReportSection { key: string; title: string; supports_period: boolean; restricted: boolean }

export interface ChildProfile {
  code: string; alias: string; age: number; gender: string; has_sibling_group: boolean;
  special_needs_level: number; years_waiting: number; city: string; bio: string;
  interests: string[]; fits_preferences: boolean; interest_sent: boolean;
}

export interface FamilyAccess { enabled: boolean; reason: string }

export interface Interest {
  id: number; family_code: string; family_name: string; child_code: string; child_alias: string;
  note: string; status: string; created_at: string;
}

// --- Verificación de identidad (IDV) ---------------------------------------

export type IdvStatus = "pending" | "in_review" | "approved" | "rejected";

export interface IdvStatusOut {
  idv_status: IdvStatus; provider: string | null; session_id: string | null;
  decided_at: string | null; reason: string | null;
}

export interface IdvArtifact {
  kind: "anverso" | "reverso" | "selfie"; filename: string; size: number; sha256: string;
}

/** Metadatos de una sesión: el backend jamás incluye las imágenes en el listado. */
export interface IdvSession {
  id: number; session_id: string; user_id: number; username: string;
  provider: string; status: IdvStatus; reason: string | null;
  decided_by: string | null; decided_at: string | null; created_at: string;
  artifacts: IdvArtifact[]; liveness: Record<string, string>;
}

export interface IdvStarted { session_id: string; status: string; idv_status: string }
