from pathlib import Path
from typing import Dict, Any

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_PBI_DIR = BASE_DIR / "data" / "powerbi"

ARCHIVO_VIGENTE = DATA_PBI_DIR / "dim_red_hospitalaria_vigente.csv"
ARCHIVO_CAMBIOS = DATA_PBI_DIR / "fact_cambios_red_diarios.csv"
ARCHIVO_SALUD = DATA_PBI_DIR / "fact_salud_extraccion.csv"

# Catálogo oficial de las 9 aseguradoras para Insureza
ASEGURADORAS_CONFIG: Dict[str, Dict[str, Any]] = {
    "GNP": {
        "nombre_display": "GNP",
        "url_fuente": "https://www.gnp.com.mx/directorio-proveedores-medicos",
        "modulo": "src.extractors.gnp",
        "requiere_browser": True,
    },
    "AXA": {
        "nombre_display": "AXA",
        "url_fuente": "https://axa.mx/servicios/buscador-de-servicios",
        "modulo": "src.extractors.axa",
        "requiere_browser": True,
    },
    "MetLife": {
        "nombre_display": "MetLife",
        "url_fuente": "https://www.metlife.com.mx/tramites-y-servicios/directorio-medico/",
        "modulo": "src.extractors.metlife",
        "requiere_browser": True,
    },
    "BUPA": {
        "nombre_display": "BUPA",
        "url_fuente": "https://www.bupasalud.com.mx/red-de-salud",
        "modulo": "src.extractors.bupa",
        "requiere_browser": True,
    },
    "Prevem": {
        "nombre_display": "Prevem",
        "url_fuente": "https://www.prevemseguros.com.mx/directorio-medico-hospitales",
        "modulo": "src.extractors.prevem",
        "requiere_browser": True,
    },
    "La Latino": {
        "nombre_display": "Seguros La Latino",
        "url_fuente": "https://solicitud.latinoseguros.com.mx/Directorio/VistaExternos/DirectorioApeEx.aspx",
        "modulo": "src.extractors.la_latino",
        "requiere_browser": True,
    },
    "Sura": {
        "nombre_display": "Sura",
        "url_fuente": "https://www.segurossura.com.mx/red-medica/",
        "modulo": "src.extractors.sura",
        "requiere_browser": True,
    },
    "Mapfre": {
        "nombre_display": "Mapfre",
        "url_fuente": "https://www.mapfre.com.mx/servicios-cliente/red-medica/hospitales/",
        "modulo": "src.extractors.mapfre",
        "requiere_browser": True,
    },
    "Plan Seguro": {
        "nombre_display": "Plan Seguro",
        "url_fuente": "https://directorio.planseguro.com.mx:447/Directorio/Hospitales",
        "modulo": "src.extractors.plan_seguro",
        "requiere_browser": True,
    },
}
