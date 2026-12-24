import urllib3
import requests
from typing import Any, Dict, List

from src.extractors.base import BaseExtractor
from src.schema import RegistroHospitalHomologado

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

API_PLAN_SEGURO = "https://directorio.planseguro.com.mx:447/Directorio/HospitalesPage"


def _armar_direccion(item: Dict[str, Any]) -> str:
    """Construye una dirección limpia a partir de los campos de Plan Seguro."""
    calle = (item.get("SN_CALLE") or "").strip()
    num_ext = (item.get("SN_NO_EXT") or "").strip()
    num_int = (item.get("SN_NO_INT") or "").strip()
    colonia = (item.get("SN_COLONIA") or "").strip()
    ciudad = (item.get("SN_CIUDAD") or "").strip()
    estado = (item.get("SN_ESTADO") or "").strip()
    cp = (item.get("SN_CP") or "").strip()

    partes = []
    linea_calle = " ".join(p for p in [calle, num_ext, f"Int. {num_int}" if num_int else ""] if p)
    if linea_calle:
        partes.append(linea_calle)
    if colonia:
        partes.append(colonia)
    if ciudad and ciudad.lower() != estado.lower():
        partes.append(ciudad)
    if estado:
        partes.append(estado)
    if cp:
        partes.append(cp)

    return ", ".join(partes)


def _extraer_nivel(item: Dict[str, Any]) -> str:
    """Busca cualquier campo de nivel/plan/red en la respuesta JSON de Plan Seguro."""
    for key in (
        "SN_NIVEL_HOSPITALARIO",
        "SN_NIVEL",
        "SN_PLAN",
        "SN_RED",
        "SN_TIPO_RED",
        "SN_GAMA",
        "SERVICIOS",
    ):
        val = item.get(key)
        if val and str(val).strip():
            return str(val).strip()
    return "NO_ESPECIFICADO"


class PlanSeguroExtractor(BaseExtractor):
    """Extractor de Red Hospitalaria Plan Seguro vía API JSON directa."""

    def extraer(self) -> List[RegistroHospitalHomologado]:
        url = self.url_fuente or "https://directorio.planseguro.com.mx:447/Directorio/Hospitales"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        resp = requests.post(
            API_PLAN_SEGURO,
            json={},
            headers=headers,
            timeout=30,
            verify=False,
        )
        resp.raise_for_status()
        payload = resp.json()

        items = payload.get("response", []) if isinstance(payload, dict) else []
        registros: List[RegistroHospitalHomologado] = []
        vistos = set()

        for item in items:
            nombre = (
                item.get("SN_NOMBRE_COMERCIAL")
                or item.get("SN_NOMBRE")
                or item.get("SN_RAZON_SOCIAL")
                or ""
            ).strip()
            if not nombre:
                continue

            estado = (item.get("SN_ESTADO") or "").strip()
            ciudad = (item.get("SN_ALCALDIA") or item.get("SN_CIUDAD") or "").strip()
            direccion = _armar_direccion(item)
            telefono = str(item.get("LN_DATO_CONTACTO") or "").strip()
            nivel = _extraer_nivel(item)

            key = (nombre.upper(), direccion.upper(), nivel.upper())
            if key in vistos:
                continue
            vistos.add(key)

            registros.append(
                RegistroHospitalHomologado(
                    aseguradora=self.aseguradora,
                    url_fuente=url,
                    hospital_nombre_raw=nombre,
                    nivel_poliza_original=nivel,
                    estado_raw=estado,
                    ciudad_municipio_raw=ciudad,
                    direccion_completa=direccion,
                    telefono_raw=telefono,
                )
            )

        return registros
