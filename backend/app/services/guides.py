"""Guías de obtención de los documentos del expediente (La Paz, Bolivia).

Informa a las familias postulantes DÓNDE acudir (institución y oficina) y QUÉ
requisitos se piden para sacar cada documento del expediente de adopción.

IMPORTANTE: es información de referencia (revisada en noviembre de 2026); las
instituciones pueden actualizar requisitos, costos y horarios, así que debe
confirmarse con cada emisora antes de usarse en producción.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GuideInfo:
    """Guía práctica de dónde y cómo obtener un documento (orientación para la familia)."""

    issuer: str                         # institución que emite el documento
    office: str = ""                    # oficina o lugar concreto donde acudir
    address: str = ""                   # dirección u ubicación de referencia
    hours: str = ""                     # horario de atención
    requirements: tuple[str, ...] = ()  # requisitos para sacar el documento
    cost: str = ""                      # costo aproximado
    delivery: str = ""                  # tiempo de entrega
    online: str = ""                    # canales virtuales disponibles
    validity: str = ""                  # vigencia recomendada del documento
    note: str = ""                      # aclaraciones útiles
    updated: str = ""                   # fecha de la última revisión de la información

    def as_dict(self) -> dict:
        return {
            "issuer": self.issuer,
            "office": self.office,
            "address": self.address,
            "hours": self.hours,
            "requirements": list(self.requirements),
            "cost": self.cost,
            "delivery": self.delivery,
            "online": self.online,
            "validity": self.validity,
            "note": self.note,
            "updated": self.updated,
        }


# El certificado de domicilio (vivienda) lleva la guía completa; los demás, la
# referencia institucional básica.
GUIDES: dict[str, GuideInfo] = {
    "certificado_domicilio": GuideInfo(
        issuer="Gobierno Autónomo Municipal de La Paz (GAMLP)",
        office="Subalcaldía de tu macrodistrito o cualquier Punto de Atención al Ciudadano (PAC)",
        address="Subalcaldías de Cotahuma, Max Paredes, Centro, Periférica, San Antonio, Sur, Mallasa, Zongo y Hampaturi, además de los PAC distribuidos en la ciudad; se tramita en la del distrito donde vive la familia",
        hours="Lunes a viernes en horario de oficina (aprox. 8:30 a 16:30); confirma el horario de tu subalcaldía en la Línea 155",
        requirements=(
            "Cédula de identidad vigente del solicitante (original y fotocopia).",
            "Pago del derecho de trámite (tasa municipal) en ventanilla recaudadora o banco autorizado; conserva el comprobante.",
            "Croquis de ubicación de la vivienda (varias subalcaldías lo piden para agilizar la verificación).",
            "Recibo de un servicio básico (energía eléctrica, agua o impuesto AAT) o contrato de alquiler que acredite la dirección, cuando la subalcaldía lo solicita.",
            "Si la vivienda no está a nombre del postulante: fotocopia de la cédula del titular, contrato de alquiler vigente o autorización del propietario.",
        ),
        cost="Tasa municipal aproximada de Bs 10 por certificado (el monto exacto se confirma al pagar)",
        delivery="Habitualmente el mismo día; puede demorar 24 a 72 horas si la subalcaldía realiza una verificación domiciliaria",
        online="También se puede iniciar por los canales virtuales del GAMLP (www.lapaz.bo, aplicación y WhatsApp de la Línea 155) y retirarse en ventanilla",
        validity="Que no tenga más de 6 meses de emitido (la plataforma usa una vigencia de referencia de 180 días)",
        note="El SEDEGES también valora el certificado de la junta vecinal de tu zona cuando no se cuenta con el municipal; el equipo técnico define si es suficiente. No se necesitan gestores ni intermediarios.",
        updated="Información revisada en noviembre de 2026; confirma los requisitos vigentes en la Línea 155 del GAMLP o en www.lapaz.bo",
    ),
    "cedula_identidad": GuideInfo(
        issuer="SEGIP (Servicio General de Identificación Personal)",
        office="Oficinas del SEGIP en La Paz (El Tejar, Vilco, Centro, Periférica, entre otras)",
        requirements=(
            "Partida de nacimiento o cédula de identidad anterior (para renovación o duplicado).",
            "Pago del trámite según el tarifario vigente del SEGIP.",
        ),
        online="Turnos y requisitos en el portal del SEGIP (www.segip.gob.bo)",
        updated="Referencia revisada en noviembre de 2026.",
    ),
    "certificado_matrimonio": GuideInfo(
        issuer="Oficialía de Registro Civil (SERECI) del municipio donde se celebró el matrimonio",
        office="En La Paz: oficialías de Registro Civil del Gobierno Autónomo Municipal de La Paz",
        requirements=(
            "Cédulas de identidad de ambos cónyuges o de quien solicita la copia.",
            "Datos del acta o libreta de matrimonio (número, lugar y fecha de celebración).",
            "Pago del derecho de emisión de copia certificada.",
        ),
        updated="Referencia revisada en noviembre de 2026.",
    ),
    "antecedentes_penales": GuideInfo(
        issuer="REJAP (Registro Judicial de Antecedentes Penales) – Corte Departamental de Justicia de La Paz",
        office="Oficinas del REJAP de la Corte Departamental de Justicia de La Paz",
        requirements=(
            "Cédula de identidad vigente (original).",
            "Pago del certificado en banco autorizado o en línea.",
            "Registro de huella digital cuando el sistema lo solicita.",
        ),
        online="El certificado también se solicita en línea (rejap.cdj.gob.bo) y se retira presentando la cédula",
        note="En esta plataforma el equipo técnico consulta el REJAP directamente; el certificado físico sirve de respaldo del expediente.",
        updated="Referencia revisada en noviembre de 2026.",
    ),
    "certificado_salud": GuideInfo(
        issuer="Centro de salud público (red municipal/departamental) o clínica privada",
        office="Centro de salud más cercano a tu domicilio; el SEDEGES indica si exige una institución específica",
        requirements=(
            "Cédula de identidad.",
            "Evaluación de salud física y mental firmada por un médico con registro profesional (algunos centros piden laboratorio o valoración psicológica).",
            "Pago del certificado, si corresponde.",
        ),
        validity="Vigencia de referencia en la plataforma: 180 días",
        updated="Referencia revisada en noviembre de 2026.",
    ),
    "informe_socioeconomico": GuideInfo(
        issuer="Servicio Departamental de Gestión Social (SEDEGES) La Paz",
        office="Oficina central del SEDEGES La Paz",
        address="Calle Final Almirante Grau N.º 796, esq. Rigoberto Paredes, zona San Pedro · Teléfonos: (2) 2488191 – 2488222",
        note="Lo elabora el equipo técnico del SEDEGES mediante entrevista y visita; la familia no lo tramita por su cuenta.",
        updated="Revisado en noviembre de 2026 con datos de www.sedegeslapaz.gob.bo",
    ),
}
