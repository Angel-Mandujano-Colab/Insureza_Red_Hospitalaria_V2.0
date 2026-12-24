import asyncio
import re
from datetime import datetime
from typing import Dict, List
import pandas as pd
from playwright.async_api import async_playwright

URL_MAPFRE = "https://www.mapfre.com.mx/servicios-cliente/red-medica/hospitales/"

# Valores del filtro oculto que no representan un nivel de póliza
FILTROS_NO_POLIZA = {"si", "sí", "no", "true", "false", ""}


def _parse_lat_lng(maps_url: str) -> tuple[str, str]:
    """Extrae latitud y longitud desde https://maps.google.com/?daddr=LAT%2CLNG."""
    if not maps_url:
        return "", ""
    m = re.search(r"daddr=([-\d.]+)(?:%2C|,)([-\d.]+)", maps_url)
    if m:
        return m.group(1), m.group(2)
    return "", ""


def _parse_cp(direccion: str) -> str:
    """Extrae el código postal (5 dígitos) si viene al final de la dirección."""
    if not direccion:
        return ""
    m = re.search(r"\b(\d{4,5})\b\s*$", direccion.strip())
    return m.group(1).zfill(5) if m else ""


def _split_nombre_y_nivel_titulo(titulo: str) -> tuple[str, str, str]:
    """
    Separa el título de la tarjeta en:
    (nombre_limpio, es_preferente, nivel_titulo)
    Ejemplo: 'Hospital Azura Satélite (Preferente) – Nivel Hospitario B / Óptima'
    """
    es_preferente = "SI" if "(preferente)" in titulo.lower() else "NO"
    partes = re.split(r"\s*[–—-]\s*Nivel\s+Hospit\w*\s*", titulo, maxsplit=1, flags=re.I)
    nombre = partes[0].strip()
    nivel_titulo = partes[1].strip() if len(partes) > 1 else ""
    return nombre, es_preferente, nivel_titulo


async def extract_mapfre(headless: bool = True) -> List[Dict]:
    """
    Extrae los ~474 hospitales de Mapfre México en una sola carga de página.
    Genera 1 fila independiente por (nombre_hospital, direccion, nivel_poliza)
    expandiendo el campo oculto `.mp-map__item-filters` para filtrado nativo en Power BI.
    """
    fecha_corte = datetime.now().strftime("%Y-%m-%d")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(
            locale="es-MX",
            viewport={"width": 1366, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        )
        page = await context.new_page()
        await page.goto(URL_MAPFRE, wait_until="domcontentloaded", timeout=60000)

        # Esperar a que carguen las tarjetas en el DOM
        await page.wait_for_function(
            "() => document.querySelectorAll('#mol-office-list .mp-map__item').length > 0",
            timeout=30000,
        )
        await page.wait_for_timeout(1500)

        raw_cards = await page.evaluate(
            """() => {
                const items = Array.from(document.querySelectorAll('#mol-office-list .mp-map__item'));
                return items.map(item => {
                    const titleEl = item.querySelector('.mp-map__item-title');
                    const addrEl = item.querySelector('.mp-map__item-address');
                    const filtEl = item.querySelector('.mp-map__item-filters');
                    const mapEl = item.querySelector('a[href*="maps.google.com"]');
                    const telEl = item.querySelector('a[href^="tel:"]');

                    return {
                        id_origen: item.id || '',
                        titulo: titleEl ? titleEl.innerText.trim() : '',
                        direccion: addrEl ? addrEl.innerText.trim() : '',
                        filtros_raw: filtEl ? filtEl.textContent.trim() : '',
                        maps_url: mapEl ? mapEl.href : '',
                        telefono: telEl ? telEl.getAttribute('href').replace(/^tel:/i, '').trim() : '',
                    };
                });
            }"""
        )
        await browser.close()

    registros: List[Dict] = []
    vistos = set()

    for c in raw_cards:
        nombre, es_preferente, nivel_titulo = _split_nombre_y_nivel_titulo(c["titulo"])
        lat, lng = _parse_lat_lng(c["maps_url"])
        cp = _parse_cp(c["direccion"])

        # Expandir filtros ocultos: 'Si,PMM Óptima,PMM Completa,PMM Amplia,B,A,AA,AP'
        niveles = [
            f.strip()
            for f in c["filtros_raw"].split(",")
            if f.strip().lower() not in FILTROS_NO_POLIZA
        ]

        # Si no viniera lista en filtros_raw, usar el nivel del título como respaldo
        if not niveles:
            niveles = [nivel_titulo if nivel_titulo else "SIN ESPECIFICAR"]

        for nivel in niveles:
            key = (nombre.upper(), c["direccion"].upper(), nivel.upper())
            if key in vistos:
                continue
            vistos.add(key)

            registros.append(
                {
                    "aseguradora": "MAPFRE",
                    "id_origen": c["id_origen"],
                    "nombre_hospital": nombre,
                    "titulo_completo": c["titulo"],
                    "es_preferente": es_preferente,
                    "nivel_titulo": nivel_titulo,
                    "nivel_poliza": nivel,
                    "direccion": c["direccion"],
                    "codigo_postal": cp,
                    "telefono": c["telefono"],
                    "latitud": lat,
                    "longitud": lng,
                    "maps_url": c["maps_url"],
                    "fecha_extraccion": fecha_corte,
                }
            )

    print(
        f"[MAPFRE] Tarjetas leídas: {len(raw_cards)} | "
        f"Filas expandidas (hospital x nivel_poliza): {len(registros)}"
    )
    return registros


if __name__ == "__main__":
    data = asyncio.run(extract_mapfre(headless=True))
    df = pd.DataFrame(data)
    if not df.empty:
        print(
            df[
                [
                    "nombre_hospital",
                    "nivel_poliza",
                    "es_preferente",
                    "codigo_postal",
                    "telefono",
                ]
            ].head(15)
        )
        print("\nNiveles de póliza únicos detectados:")
        print(df["nivel_poliza"].value_counts())
    df.to_csv("mapfre_hospitales.csv", index=False, encoding="utf-8-sig")
