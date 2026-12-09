import type { Role } from "./types";

export interface RoleInfo {
  label: string;
  summary: string;
  can: string[];
  cannot: string[];
}

// Estas reglas se APLICAN en el servidor (FastAPI); aquí solo se muestran al usuario.
export const ROLE_INFO: Record<Role, RoleInfo> = {
  familia: {
    label: "Familia postulante",
    summary: "Completa su expediente y, cuando es validado, conoce perfiles en espera.",
    can: [
      "Ver y subir los documentos de su propio expediente",
      "Seguir el semáforo de requisitos y el estado del proceso",
      "Con expediente validado: ver perfiles generales de niñas, niños y adolescentes y manifestar interés",
      "Verificar su identidad: subir anverso y reverso de su cédula y una selfie con prueba de vida",
    ],
    cannot: [
      "Ver expedientes de otras familias",
      "Ver el resultado de la verificación de antecedentes (REJAP)",
      "Ver datos internos de evaluación ni vincularse por su cuenta con un perfil (decide el equipo técnico)",
      "Ver métricas ni el registro de accesos",
      "Ver las verificaciones de identidad de otras personas (solo personal interno)",
    ],
  },
  tecnico: {
    label: "Personal técnico",
    summary: "Audita expedientes y propone vinculaciones.",
    can: [
      "Abrir expedientes y subir documentos",
      "Consultar el REJAP (simulado)",
      "Ver compatibilidad, validar o descartar sugerencias y ver familias que manifestaron interés",
      "Ver el panel de eficiencia",
      "Consultar las sesiones de verificación de identidad y su evidencia (sin decidir)",
      "Descargar reportes operativos en Excel y PDF (expedientes, documentos, familias, perfiles, vinculaciones, intereses, eficiencia)",
    ],
    cannot: [
      "Validar expedientes (solo el supervisor)",
      "Ver el registro de accesos ni descargar los reportes de usuarios y bitácora",
      "Aprobar o rechazar verificaciones de identidad (decide el supervisor)",
    ],
  },
  supervisor: {
    label: "Supervisor",
    summary: "Valida expedientes y supervisa la trazabilidad.",
    can: [
      "Todo lo que hace el personal técnico",
      "Validar expedientes auditados con REJAP sin antecedentes",
      "Aprobar o rechazar verificaciones de identidad (documento + prueba de vida)",
      "Ver la bitácora completa de accesos y acciones (la única que puede verla) y exportarla",
      "Descargar todos los reportes, incluidos usuarios y bitácora, y la ficha PDF detallada con trazabilidad",
    ],
    cannot: ["Modificar un expediente ya validado", "Revocar una verificación de identidad ya decidida (es definitiva)"],
  },
  auditor: {
    label: "Auditor",
    summary: "Revisa el proceso en modo solo lectura.",
    can: [
      "Consultar expedientes, compatibilidad y eficiencia (solo lectura)",
      "Consultar las sesiones de verificación de identidad y su evidencia (solo lectura)",
      "Descargar reportes operativos en Excel y PDF",
    ],
    cannot: [
      "Ver el registro de accesos (reservado al supervisor)",
      "Subir documentos o abrir expedientes",
      "Consultar el REJAP",
      "Validar expedientes ni decidir vinculaciones",
      "Decidir verificaciones de identidad (decide el supervisor)",
    ],
  },
};

export const ROLE_ORDER: Role[] = ["familia", "tecnico", "supervisor", "auditor"];
