from dataclasses import dataclass, field, asdict
from datetime import datetime
from zoneinfo import ZoneInfo
import hashlib
import re
import unicodedata
from typing import Optional, List, Dict, Any

CDMX_TZ = ZoneInfo("America/Mexico_City")

COLUMNAS_HOMOLOGADAS: List[str] = [
    # Llaves y trazabilidad
    "id_hospital_ubicacion",
    "hash_estado_nivel",
    "aseguradora",
    "url_fuente",
    "fecha_extraccion",
    "estatus_red",               # ACTIVO | BAJA_DETECTADA | CAMBIO_NIVEL | SIN_CAMBIO

    # Datos del hospital / sede
    "hospital_nombre_raw",
    "hospital_nombre_norm",

    # Nivel / plan de póliza
    "nivel_poliza_original",
    "nivel_poliza_homologado",   # BASICO_ESENCIAL | INTERMEDIO | AMPLIO_ALTO | DIAMANTE_PREMIUM | NO_ESPECIFICADO

    # Ubicación y contacto
    "estado_raw",
    "estado_norm",
    "ciudad_municipio_raw",
    "ciudad_municipio_norm",
    "direccion_completa",
    "codigo_postal",
    "telefono_limpio",
]


def normalizar_texto(valor: Optional[str]) -> str:
    """Limpia espacios, acentos, puntuación básica y unifica a minúsculas."""
    if not valor or not isinstance(valor, str):
        return ""
    texto = valor.strip().lower()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
    texto = re.sub(r"\s+", " ", texto)
    return texto.strip()


def extraer_cp(direccion: Optional[str]) -> str:
    """Extrae un código postal mexicano de 5 dígitos si existe en la dirección."""
    if not direccion:
        return ""
    match = re.search(r"\b(\d{5})\b", direccion)
    return match.group(1) if match else ""


def limpiar_telefono(telefono: Optional[str]) -> str:
    """Conserva dígitos y separadores simples para lectura limpia en Power BI."""
    if not telefono:
        return ""
    digits = re.findall(r"\d+", telefono)
    return " / ".join(digits) if digits else telefono.strip()


def homologar_nivel(aseguradora: str, nivel_raw: Optional[str]) -> str:
    """Mapea niveles heterogéneos por aseguradora a una escala analítica común."""
    n = normalizar_texto(nivel_raw)
    if not n:
        return "NO_ESPECIFICADO"

    # Reglas generales y por familia de plan
    if any(k in n for k in ["esencial", "basico", "básico", "economico", "económico", "100", "ambar", "ámbar", "bronze", "bronce"]):
        return "BASICO_ESENCIAL"
    if any(k in n for k in ["intermedio", "200", "cuarzo", "plata", "silver", "tradicional", "estandar", "estándar"]):
        return "INTERMEDIO"
    if any(k in n for k in ["amplia", "amplio", "300", "indigo", "índigo", "oro", "gold", "plus"]):
        return "AMPLIO_ALTO"
    if any(k in n for k in ["diamante", "premium", "400", "elite", "élite", "platino", "platinum", "signature", "black"]):
        return "DIAMANTE_PREMIUM"

    return "NO_ESPECIFICADO"


def sha256_canonico(partes: List[str]) -> str:
    """Genera un hash SHA-256 determinístico a partir de campos normalizados."""
    payload = "|".join(normalizar_texto(p) for p in partes)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class RegistroHospitalHomologado:
    aseguradora: str
    url_fuente: str
    hospital_nombre_raw: str
    nivel_poliza_original: str = ""
    estado_raw: str = ""
    ciudad_municipio_raw: str = ""
    direccion_completa: str = ""
    telefono_raw: str = ""
    estatus_red: str = "ACTIVO"
    fecha_extraccion: str = field(
        default_factory=lambda: datetime.now(CDMX_TZ).strftime("%Y-%m-%d %H:%M:%S")
    )

    # Campos calculados
    id_hospital_ubicacion: str = field(init=False)
    hash_estado_nivel: str = field(init=False)
    hospital_nombre_norm: str = field(init=False)
    nivel_poliza_homologado: str = field(init=False)
    estado_norm: str = field(init=False)
    ciudad_municipio_norm: str = field(init=False)
    codigo_postal: str = field(init=False)
    telefono_limpio: str = field(init=False)

    def __post_init__(self) -> None:
        self.aseguradora = self.aseguradora.strip()
        self.hospital_nombre_raw = (self.hospital_nombre_raw or "").strip()
        self.nivel_poliza_original = (self.nivel_poliza_original or "").strip()
        self.estado_raw = (self.estado_raw or "").strip()
        self.ciudad_municipio_raw = (self.ciudad_municipio_raw or "").strip()
        self.direccion_completa = re.sub(r"\s+", " ", (self.direccion_completa or "").strip())
        self.codigo_postal = extraer_cp(self.direccion_completa)
        self.telefono_limpio = limpiar_telefono(self.telefono_raw)

        self.hospital_nombre_norm = normalizar_texto(self.hospital_nombre_raw)
        self.estado_norm = normalizar_texto(self.estado_raw)
        self.ciudad_municipio_norm = normalizar_texto(self.ciudad_municipio_raw)
        self.nivel_poliza_homologado = homologar_nivel(self.aseguradora, self.nivel_poliza_original)

        # Identidad estable del hospital en una ubicación y aseguradora
        self.id_hospital_ubicacion = sha256_canonico([
            self.aseguradora,
            self.hospital_nombre_norm,
            self.estado_norm,
            self.ciudad_municipio_norm,
            self.codigo_postal or normalizar_texto(self.direccion_completa),
        ])

        # Huella del estado actual (nivel, dirección y teléfono)
        self.hash_estado_nivel = sha256_canonico([
            self.id_hospital_ubicacion,
            self.nivel_poliza_original,
            self.nivel_poliza_homologado,
            normalizar_texto(self.direccion_completa),
            self.telefono_limpio,
            self.estatus_red,
        ])

    def to_row(self) -> Dict[str, Any]:
        data = asdict(self)
        return {col: data.get(col, "") for col in COLUMNAS_HOMOLOGADAS}
