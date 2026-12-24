import asyncio
import re
from typing import Dict, List
from playwright.async_api import async_playwright

from src.extractors.base import BaseExtractor
from src.schema import RegistroHospitalHomologado

URL_MAPFRE_DEFAULT = "https://www.mapfre.com.mx/servicios-cliente/red-medica/hospitales/"
FILTROS_NO_POLIZA = {"si", "sí", "no", "true", "false", ""}


def _split_nombre_y_nivel_titulo(titulo: str) -> tuple[str, str]:
    """Separa el título en (nombre_limpio, nivel_titulo)."""
    partes = re.split(r"\s*[–—-]\s*Nivel\s+Hospit\w*\s*", titulo, maxsplit=1, flags=re.I)
    nombre = partes[0].strip()
    nivel_titulo = partes[1].strip() if len(partes) > 1 else ""
    return nombre, nivel_titulo


def _extraer_ciudad_estado(direccion: str) -> tuple[str, str]:
    """
    Intenta extraer municipio/alcaldía desde el formato de Mapfre:
    'Circuito Centro Comercial 20 Ciudad Satelite, Naucalpan De Juárez, 53100'
    """
    partes = [p.strip() for p in (direccion or "").split(",") if p.strip()]
    ciudad = ""
    if len(partes) >= 2:
        # Si el último segmento es el CP (4-5 dígitos), tomamos el penúltimo
        if re.fullmatch(r"\d{4,5}", partes[-1]):
            ciudad = partes[-2]
        else:
            ciudad = partes[-1]
    return ciudad, ""


async def _extract_mapfre_async(url_fuente: str, headless: bool = True) -> List[Dict]:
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
        await page.goto(url_fuente, wait_until="domcontentloaded", timeout=60000)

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
                    const telEl = item.querySelector('a[href^="tel:"]');

                    return {
                        titulo: titleEl ? titleEl.innerText.trim() : '',
                        direccion: addrEl ? addrEl.innerText.trim() : '',
                        filtros_raw: filtEl ? filtEl.textContent.trim() : '',
                        telefono: telEl ? telEl.getAttribute('href').replace(/^tel:/i, '').trim() : '',
                    };
                });
            }"""
        )
        await browser.close()

    return raw_cards


class MapfreExtractor(BaseExtractor):
    """Extractor de Red Hospitalaria MAPFRE México compatible con src.pipeline."""

    def extraer(self) -> List[RegistroHospitalHomologado]:
        url = self.url_fuente or URL_MAPFRE_DEFAULT
        raw_cards = asyncio.run(_extract_mapfre_async(url_fuente=url, headless=True))

        registros: List[RegistroHospitalHomologado] = []
        vistos = set()

        for c in raw_cards:
            nombre, nivel_titulo = _split_nombre_y_nivel_titulo(c["titulo"])
            if not nombre:
                continue

            ciudad, estado = _extraer_ciudad_estado(c["direccion"])
            niveles = [
                f.strip()
                for f in c["filtros_raw"].split(",")
                if f.strip().lower() not in FILTROS_NO_POLIZA
            ]
            if not niveles:
                niveles = [nivel_titulo if nivel_titulo else "NO_ESPECIFICADO"]

            for nivel in niveles:
                key = (nombre.upper(), c["direccion"].upper(), nivel.upper())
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
                        direccion_completa=c["direccion"],
                        telefono_raw=c["telefono"],
                    )
                )

        return registros
