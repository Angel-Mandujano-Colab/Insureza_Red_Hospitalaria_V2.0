import asyncio
from typing import Dict, List, Optional
from playwright.async_api import async_playwright

from src.extractors.base import BaseExtractor
from src.schema import RegistroHospitalHomologado

URL_AXA_DEFAULT = "https://axa.mx/servicios/buscador-de-servicios"
PREFIX_ROOT = "_axamxbuscadorserviciosweb_WAR_axamxbuscadorserviciosweb_:"
PREFIX_MAIN = PREFIX_ROOT + "searchForm:"
PREFIX_HEALTH = PREFIX_ROOT + "searchFormByHealth:"

GAMAS_AXA = [
    ("1", "DIAMANTE"),
    ("2", "ESMERALDA"),
    ("3", "ZAFIRO"),
    ("4", "DIAMANTE ELITE"),
]


async def _sel_ajax(page, selector: str, value: str, timeout: int = 10000):
    """Selecciona una opción en un select JSF/Mojarra y espera su respuesta XML."""
    try:
        async with page.expect_response(
            lambda r: "buscador-de-servicios" in r.url
            and "xml" in r.headers.get("content-type", ""),
            timeout=timeout,
        ):
            await page.select_option(selector, value, force=True)
        await page.wait_for_timeout(600)
    except Exception:
        await page.wait_for_timeout(600)


async def _parse_cards(
    page,
    estado_nombre: str,
    ciudad_nombre: str,
    gama_label: str,
) -> List[Dict]:
    """
    Extrae cada hospital dentro de #collapseServicesCategory > ul > li
    capturando las secciones (dirección, red, plan, gama, teléfono).
    """
    return await page.evaluate(
        """({estado_nombre, ciudad_nombre, gama_label}) => {
            const cont = document.getElementById('collapseServicesCategory');
            if (!cont) return [];
            const items = cont.querySelectorAll(':scope > ul > li');
            const out = [];

            for (const li of items) {
                const btn = li.querySelector('button.collapse-service-category');
                const nombre = btn ? btn.innerText.trim() : '';
                if (!nombre) continue;

                const content = li.querySelector('.service-category-content');
                const secciones = {};
                let currentKey = null;

                if (content) {
                    const ps = content.querySelectorAll('p');
                    for (const p of ps) {
                        const txt = p.innerText.trim();
                        if (!txt) continue;
                        if (p.classList.contains('text-md-semibold')) {
                            currentKey = txt.toLowerCase().replace(/:$/, '').trim();
                            if (!secciones[currentKey]) secciones[currentKey] = [];
                        } else if (currentKey && p.classList.contains('text-md-regular')) {
                            secciones[currentKey].push(txt);
                        }
                    }
                }

                const pick = (aliases) => {
                    const vals = [];
                    for (const [k, v] of Object.entries(secciones)) {
                        if (aliases.some(a => k.includes(a))) {
                            vals.push(...v);
                        }
                    }
                    return [...new Set(vals)].join(' | ');
                };

                out.push({
                    nombre_hospital: nombre,
                    direccion: pick(['dirección', 'direccion', 'domicilio']),
                    estado: estado_nombre,
                    municipio_alcaldia: ciudad_nombre,
                    nivel_poliza: gama_label,
                    telefono: pick(['teléfono', 'telefono', 'tel', 'contacto']),
                });
            }
            return out;
        }""",
        {
            "estado_nombre": estado_nombre,
            "ciudad_nombre": ciudad_nombre,
            "gama_label": gama_label,
        },
    )


async def _extract_axa_async(
    url_fuente: str,
    estados_filtro: Optional[List[str]] = None,
    red_val: str = "1",
    gamas: Optional[List[tuple]] = None,
    headless: bool = True,
) -> List[Dict]:
    gamas_a_recorrer = gamas if gamas is not None else GAMAS_AXA
    registro_por_clave: Dict[tuple, Dict] = {}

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
        await page.wait_for_selector(
            f"form[id='{PREFIX_ROOT}searchForm']", state="visible", timeout=30000
        )
        await page.wait_for_timeout(1200)

        # 1. Inicializar sesión JSF: SALUD (yourVehicle:1) -> HOSPITALES (29) -> Red
        async with page.expect_response(
            lambda r: "buscador-de-servicios" in r.url
            and "xml" in r.headers.get("content-type", ""),
            timeout=15000,
        ):
            await page.evaluate(
                f"document.getElementById('{PREFIX_MAIN}yourVehicle:1').click();"
            )
        await page.wait_for_timeout(800)

        await _sel_ajax(page, f"select[id='{PREFIX_MAIN}buscadorServiciosServicesSelect']", "29")
        await _sel_ajax(
            page, f"select[id='{PREFIX_HEALTH}buscadorServiciosRedSelect']", red_val, timeout=6000
        )

        # 2. Catálogo de estados
        estados = await page.evaluate(
            f"""() => {{
                const s = document.getElementById('{PREFIX_HEALTH}buscadorServiciosStateHealthSelect');
                return s ? Array.from(s.options)
                    .filter(o => o.value !== 'all')
                    .map(o => [o.value, o.text.trim()]) : [];
            }}"""
        )
        print(f"[AXA DEBUG] Estados encontrados ({len(estados)}): {estados[:5]}")

        if estados_filtro:
            estados = [e for e in estados if e[0] in estados_filtro]
        print(f"[AXA DEBUG] Estados tras filtro {estados_filtro}: {estados}")

        for st_val, st_nombre in estados:
            await _sel_ajax(
                page,
                f"select[id='{PREFIX_HEALTH}buscadorServiciosStateHealthSelect']",
                st_val,
                timeout=15000,
            )
            try:
                await page.wait_for_function(
                    f"""() => {{
                        const s = document.getElementById('{PREFIX_HEALTH}buscadorServiciosCityHealthSelect');
                        return s && s.options.length > 1;
                    }}""",
                    timeout=20000,
                )
            except Exception:
                print(f"[AXA DEBUG] Timeout esperando ciudades para {st_nombre} ({st_val})")
                continue

            await page.wait_for_timeout(500)
            ciudades = await page.evaluate(
                f"""() => {{
                    const s = document.getElementById('{PREFIX_HEALTH}buscadorServiciosCityHealthSelect');
                    return s ? Array.from(s.options)
                        .filter(o => o.value !== 'all')
                        .map(o => [o.value, o.text.trim()]) : [];
                }}"""
            )
            print(f"[AXA DEBUG] Ciudades para {st_nombre}: {len(ciudades)}")

            for ct_val, ct_nombre in ciudades:
                await _sel_ajax(
                    page,
                    f"select[id='{PREFIX_HEALTH}buscadorServiciosCityHealthSelect']",
                    ct_val,
                    timeout=6000,
                )

                for gama_val, gama_label in gamas_a_recorrer:
                    await _sel_ajax(
                        page,
                        f"select[id='{PREFIX_HEALTH}buscadorServiciosGammaSelect']",
                        gama_val,
                        timeout=6000,
                    )
                    await page.evaluate(
                        f"""() => {{
                            const b = document.getElementById('{PREFIX_HEALTH}buttonSearchForHealth');
                            if (b) {{
                                b.classList.remove('disabled', 'disabled-evt');
                                b.removeAttribute('disabled');
                                b.click();
                            }}
                        }}"""
                    )
                    await page.wait_for_timeout(2000)

                    cards = await _parse_cards(page, st_nombre, ct_nombre, gama_label)
                    nuevos = 0
                    for c in cards:
                        key = (
                            c["nombre_hospital"].upper(),
                            c["direccion"].upper(),
                            c["nivel_poliza"].upper(),
                        )
                        if key not in registro_por_clave:
                            registro_por_clave[key] = c
                            nuevos += 1

                    if cards:
                        print(
                            f"[AXA DEBUG] {ct_nombre} | {gama_label}: {len(cards)} tarjetas ({nuevos} nuevas)"
                        )

        await browser.close()

    print(f"[AXA DEBUG] Total registros únicos extraídos: {len(registro_por_clave)}")
    return list(registro_por_clave.values())


class AxaExtractor(BaseExtractor):
    """Extractor de Red Hospitalaria AXA México compatible con src.pipeline."""

    def extraer(self) -> List[RegistroHospitalHomologado]:
        url = self.url_fuente or URL_AXA_DEFAULT
        # Cambia estados_filtro=["9"] a None para extraer los 32 estados
        raw_cards = asyncio.run(
            _extract_axa_async(
                url_fuente=url,
                estados_filtro=["9"],
                headless=True,
            )
        )

        registros: List[RegistroHospitalHomologado] = []
        for c in raw_cards:
            if not c["nombre_hospital"]:
                continue
            registros.append(
                RegistroHospitalHomologado(
                    aseguradora=self.aseguradora,
                    url_fuente=url,
                    hospital_nombre_raw=c["nombre_hospital"],
                    nivel_poliza_original=c["nivel_poliza"],
                    estado_raw=c["estado"],
                    ciudad_municipio_raw=c["municipio_alcaldia"],
                    direccion_completa=c["direccion"],
                    telefono_raw=c["telefono"],
                )
            )

        return registros
