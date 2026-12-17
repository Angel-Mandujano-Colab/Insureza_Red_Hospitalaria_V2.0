from datetime import datetime
from zoneinfo import ZoneInfo
import importlib
import inspect
import time
from typing import Dict, List, Optional, Set, Tuple
import pandas as pd

from src.config import (
    ARCHIVO_CAMBIOS,
    ARCHIVO_SALUD,
    ARCHIVO_VIGENTE,
    ASEGURADORAS_CONFIG,
)
from src.diff_engine import detectar_cambios_diarios
from src.extractors.base import BaseExtractor
from src.schema import COLUMNAS_HOMOLOGADAS, RegistroHospitalHomologado

CDMX_TZ = ZoneInfo("America/Mexico_City")

COLUMNAS_SALUD: List[str] = [
    "fecha_corrida",
    "timestamp_corrida",
    "aseguradora_clave",
    "aseguradora",
    "url_fuente",
    "estatus_corrida",   # OK | SIN_IMPLEMENTAR | VACIO | ERROR
    "total_registros",
    "duracion_seg",
    "mensaje_error",
]


def _cargar_clase_extractora(ruta_modulo: str) -> Optional[type[BaseExtractor]]:
    """Busca una subclase concreta de BaseExtractor dentro del módulo indicado."""
    try:
        modulo = importlib.import_module(ruta_modulo)
    except ModuleNotFoundError:
        return None

    for _, obj in inspect.getmembers(modulo, inspect.isclass):
        if issubclass(obj, BaseExtractor) and obj is not BaseExtractor:
            if not inspect.isabstract(obj):
                return obj
    return None


def _leer_csv_seguro(ruta, columnas_base: List[str]) -> pd.DataFrame:
    if ruta.exists() and ruta.stat().st_size > 0:
        try:
            df = pd.read_csv(ruta, dtype=str).fillna("")
        except pd.errors.EmptyDataError:
            return pd.DataFrame(columns=columnas_base)
        for col in columnas_base:
            if col not in df.columns:
                df[col] = ""
        return df
    return pd.DataFrame(columns=columnas_base)


def ejecutar_pipeline() -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    fecha_hoy = datetime.now(CDMX_TZ).strftime("%Y-%m-%d")
    ts_hoy = datetime.now(CDMX_TZ).strftime("%Y-%m-%d %H:%M:%S")

    ARCHIVO_VIGENTE.parent.mkdir(parents=True, exist_ok=True)

    df_ayer = _leer_csv_seguro(ARCHIVO_VIGENTE, COLUMNAS_HOMOLOGADAS)
    df_cambios_prev = _leer_csv_seguro(ARCHIVO_CAMBIOS, [])
    df_salud_prev = _leer_csv_seguro(ARCHIVO_SALUD, COLUMNAS_SALUD)

    filas_hoy: List[Dict] = []
    logs_salud: List[Dict] = []
    aseguradoras_ok_hoy: Set[str] = set()

    for clave, cfg in ASEGURADORAS_CONFIG.items():
        nombre_display = cfg.get("nombre_display", clave)
        url_fuente = cfg.get("url_fuente", "")
        modulo_ruta = cfg.get("modulo", "")
        t0 = time.perf_counter()

        extractor_cls = _cargar_clase_extractora(modulo_ruta)
        if extractor_cls is None:
            duracion = round(time.perf_counter() - t0, 2)
            logs_salud.append({
                "fecha_corrida": fecha_hoy,
                "timestamp_corrida": ts_hoy,
                "aseguradora_clave": clave,
                "aseguradora": nombre_display,
                "url_fuente": url_fuente,
                "estatus_corrida": "SIN_IMPLEMENTAR",
                "total_registros": 0,
                "duracion_seg": duracion,
                "mensaje_error": f"Extractor no encontrado o abstracto en '{modulo_ruta}'",
            })
            continue

        try:
            extractor = extractor_cls(aseguradora=nombre_display, url_fuente=url_fuente)
            registros: List[RegistroHospitalHomologado] = extractor.extraer()
            duracion = round(time.perf_counter() - t0, 2)

            if not registros:
                logs_salud.append({
                    "fecha_corrida": fecha_hoy,
                    "timestamp_corrida": ts_hoy,
                    "aseguradora_clave": clave,
                    "aseguradora": nombre_display,
                    "url_fuente": url_fuente,
                    "estatus_corrida": "VACIO",
                    "total_registros": 0,
                    "duracion_seg": duracion,
                    "mensaje_error": "La extracción devolvió 0 registros; se conserva último corte válido",
                })
                continue

            filas_aseg = [r.to_row() for r in registros]
            filas_hoy.extend(filas_aseg)
            aseguradoras_ok_hoy.add(nombre_display)

            logs_salud.append({
                "fecha_corrida": fecha_hoy,
                "timestamp_corrida": ts_hoy,
                "aseguradora_clave": clave,
                "aseguradora": nombre_display,
                "url_fuente": url_fuente,
                "estatus_corrida": "OK",
                "total_registros": len(filas_aseg),
                "duracion_seg": duracion,
                "mensaje_error": "",
            })
        except Exception as exc:
            duracion = round(time.perf_counter() - t0, 2)
            logs_salud.append({
                "fecha_corrida": fecha_hoy,
                "timestamp_corrida": ts_hoy,
                "aseguradora_clave": clave,
                "aseguradora": nombre_display,
                "url_fuente": url_fuente,
                "estatus_corrida": "ERROR",
                "total_registros": 0,
                "duracion_seg": duracion,
                "mensaje_error": str(exc)[:500],
            })

    df_hoy = pd.DataFrame(filas_hoy, columns=COLUMNAS_HOMOLOGADAS) if filas_hoy else pd.DataFrame(columns=COLUMNAS_HOMOLOGADAS)

    df_vigente, df_cambios_hoy = detectar_cambios_diarios(
        df_ayer=df_ayer,
        df_hoy=df_hoy,
        aseguradoras_ok_hoy=aseguradoras_ok_hoy,
    )

    # Ordenar columnas vigentes de forma limpia para Power BI
    cols_vigentes = [c for c in COLUMNAS_HOMOLOGADAS if c in df_vigente.columns]
    if "id_fila_red" in df_vigente.columns:
        cols_vigentes = ["id_fila_red"] + cols_vigentes
    df_vigente = df_vigente[cols_vigentes]

    # Acumular bitácora histórica de cambios y salud
    df_cambios_total = (
        pd.concat([df_cambios_prev, df_cambios_hoy], ignore_index=True)
        if not df_cambios_prev.empty or not df_cambios_hoy.empty
        else pd.DataFrame()
    )
    df_salud_hoy = pd.DataFrame(logs_salud, columns=COLUMNAS_SALUD)
    df_salud_total = (
        pd.concat([df_salud_prev, df_salud_hoy], ignore_index=True)
        if not df_salud_prev.empty
        else df_salud_hoy
    )

    df_vigente.to_csv(ARCHIVO_VIGENTE, index=False, encoding="utf-8-sig")
    df_cambios_total.to_csv(ARCHIVO_CAMBIOS, index=False, encoding="utf-8-sig")
    df_salud_total.to_csv(ARCHIVO_SALUD, index=False, encoding="utf-8-sig")

    print(
        f"[{ts_hoy}] Pipeline finalizado | Vigentes: {len(df_vigente)} | "
        f"Cambios hoy: {len(df_cambios_hoy)} | Aseguradoras OK: {len(aseguradoras_ok_hoy)}/{len(ASEGURADORAS_CONFIG)}"
    )
    return df_vigente, df_cambios_total, df_salud_total


if __name__ == "__main__":
    ejecutar_pipeline()
