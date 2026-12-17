import hashlib
from src.schema import COLUMNAS_HOMOLOGADAS, normalizar_texto
import pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo

CDMX_TZ = ZoneInfo("America/Mexico_City")


def preparar_llave_fila(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["id_fila_red"] = df.apply(
        lambda r: hashlib.sha256(
            f"{r['id_hospital_ubicacion']}|{normalizar_texto(r['nivel_poliza_original'])}".encode("utf-8")
        ).hexdigest(),
        axis=1,
    )
    return df


def detectar_cambios_diarios(
    df_ayer: pd.DataFrame,
    df_hoy: pd.DataFrame,
    aseguradoras_ok_hoy: set[str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Devuelve:
      1. df_vigente_actualizado: catálogo vigente para Power BI (incluyendo bajas marcadas del día o reteniendo último estado válido).
      2. df_cambios_dia: bitácora puntual de lo que cambió hoy (altas, bajas, cambios de nivel o datos).
    """
    fecha_hoy = datetime.now(CDMX_TZ).strftime("%Y-%m-%d")
    ts_hoy = datetime.now(CDMX_TZ).strftime("%Y-%m-%d %H:%M:%S")

    ayer = preparar_llave_fila(df_ayer) if not df_ayer.empty else pd.DataFrame(columns=COLUMNAS_HOMOLOGADAS + ["id_fila_red"])
    hoy = preparar_llave_fila(df_hoy) if not df_hoy.empty else pd.DataFrame(columns=COLUMNAS_HOMOLOGADAS + ["id_fila_red"])

    # Si una aseguradora falló hoy, conservamos sus filas de ayer intactas
    ayer_ok = ayer[ayer["aseguradora"].isin(aseguradoras_ok_hoy)].copy()
    ayer_fallback = ayer[~ayer["aseguradora"].isin(aseguradoras_ok_hoy)].copy()
    if not ayer_fallback.empty:
        ayer_fallback["estatus_red"] = "SIN_CAMBIO_FALLO_FUENTE"

    map_ayer = {row["id_fila_red"]: row for _, row in ayer_ok.iterrows()}
    map_hoy = {row["id_fila_red"]: row for _, row in hoy.iterrows()}

    registros_vigentes = []
    eventos_cambio = []

    # 1. Evaluar registros presentes hoy
    for llave, r_hoy in map_hoy.items():
        fila = r_hoy.to_dict()
        if llave not in map_ayer:
            fila["estatus_red"] = "ALTA_NUEVA"
            eventos_cambio.append({
                "fecha_cambio": fecha_hoy,
                "timestamp_deteccion": ts_hoy,
                "tipo_cambio": "ALTA_NUEVA",
                "aseguradora": fila["aseguradora"],
                "hospital_nombre": fila["hospital_nombre_raw"],
                "estado": fila["estado_raw"],
                "ciudad_municipio": fila["ciudad_municipio_raw"],
                "nivel_anterior": "",
                "nivel_nuevo": fila["nivel_poliza_original"],
                "nivel_homologado_anterior": "",
                "nivel_homologado_nuevo": fila["nivel_poliza_homologado"],
                "detalle": "Hospital o nivel incorporado a la red vigente",
            })
        else:
            r_ayer = map_ayer[llave]
            if r_ayer["hash_estado_nivel"] == r_hoy["hash_estado_nivel"]:
                fila["estatus_red"] = "SIN_CAMBIO"
            elif r_ayer["nivel_poliza_original"] != r_hoy["nivel_poliza_original"] or r_ayer["nivel_poliza_homologado"] != r_hoy["nivel_poliza_homologado"]:
                fila["estatus_red"] = "CAMBIO_NIVEL"
                eventos_cambio.append({
                    "fecha_cambio": fecha_hoy,
                    "timestamp_deteccion": ts_hoy,
                    "tipo_cambio": "CAMBIO_NIVEL",
                    "aseguradora": fila["aseguradora"],
                    "hospital_nombre": fila["hospital_nombre_raw"],
                    "estado": fila["estado_raw"],
                    "ciudad_municipio": fila["ciudad_municipio_raw"],
                    "nivel_anterior": r_ayer["nivel_poliza_original"],
                    "nivel_nuevo": r_hoy["nivel_poliza_original"],
                    "nivel_homologado_anterior": r_ayer["nivel_poliza_homologado"],
                    "nivel_homologado_nuevo": r_hoy["nivel_poliza_homologado"],
                    "detalle": f"Cambio de nivel de '{r_ayer['nivel_poliza_original']}' a '{r_hoy['nivel_poliza_original']}'",
                })
            else:
                fila["estatus_red"] = "CAMBIO_DATOS"
                eventos_cambio.append({
                    "fecha_cambio": fecha_hoy,
                    "timestamp_deteccion": ts_hoy,
                    "tipo_cambio": "CAMBIO_DATOS",
                    "aseguradora": fila["aseguradora"],
                    "hospital_nombre": fila["hospital_nombre_raw"],
                    "estado": fila["estado_raw"],
                    "ciudad_municipio": fila["ciudad_municipio_raw"],
                    "nivel_anterior": r_ayer["nivel_poliza_original"],
                    "nivel_nuevo": r_hoy["nivel_poliza_original"],
                    "nivel_homologado_anterior": r_ayer["nivel_poliza_homologado"],
                    "nivel_homologado_nuevo": r_hoy["nivel_poliza_homologado"],
                    "detalle": "Actualización en dirección o teléfono",
                })
        registros_vigentes.append(fila)

    # 2. Detectar bajas de aseguradoras que sí respondieron hoy
    for llave, r_ayer in map_ayer.items():
        if llave not in map_hoy:
            eventos_cambio.append({
                "fecha_cambio": fecha_hoy,
                "timestamp_deteccion": ts_hoy,
                "tipo_cambio": "BAJA_DETECTADA",
                "aseguradora": r_ayer["aseguradora"],
                "hospital_nombre": r_ayer["hospital_nombre_raw"],
                "estado": r_ayer["estado_raw"],
                "ciudad_municipio": r_ayer["ciudad_municipio_raw"],
                "nivel_anterior": r_ayer["nivel_poliza_original"],
                "nivel_nuevo": "NO_DISPONIBLE",
                "nivel_homologado_anterior": r_ayer["nivel_poliza_homologado"],
                "nivel_homologado_nuevo": "BAJA",
                "detalle": "Ya no aparece en el directorio publicado por la aseguradora",
            })

    df_vigente = pd.DataFrame(registros_vigentes)
    if not ayer_fallback.empty:
        df_vigente = pd.concat([df_vigente, ayer_fallback], ignore_index=True)

    df_cambios = pd.DataFrame(eventos_cambio)
    return df_vigente, df_cambios
