import asyncio
from datetime import datetime
from typing import Dict, List, Optional
import pandas as pd
from playwright.async_api import async_playwright

URL_AXA = "https://axa.mx/servicios/buscador-de-servicios"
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
    capturando TODAS las llaves (p.text-md-semibold) y valores (p.text-md-regular)
    de .service-category-content.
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
                    aseguradora: 'AXA',
                    nombre_hospital: nombre,
                    direccion: pick(['dirección', 'direccion', 'domicilio']),
                    estado: estado_nombre,
                    municipio_alcaldia: ciudad_nombre,
                    red: pick(['red']),
                    plan: pick(['plan']),
                    nivel_poliza: gama_label,
                    gama_detalle: pick(['gama', 'nivel']),
                    telefono: pick(['teléfono', 'telefono', 'tel', 'contacto']),
                    secciones_raw: secciones,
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


async def extract_axa(
    estados_filtro: Optional[List[str]] = None,
    red_val: str = "1",  # 1 = Gastos Médicos Mayores
    gamas: Optional[List[tuple]] = None,
    headless: bool = True,
) -> List[Dict]:
    """
    Extrae el directorio de hospitales de AXA (México) iterando por:
    Estado -> Alcaldía/Municipio -> Gama (Diamante, Esmeralda, Zafiro, Diamante Elite).
    Mantiene 1 fila independiente por (nombre_hospital, direccion, nivel_poliza)
    para filtrado nativo en Power BI.
    """
    gamas_a_recorrer = gamas if gamas is not None else GAMAS_AXA
    registro_por_clave: Dict[tuple, Dict] = {}
    llaves_detectadas = set()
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
        await page.goto(URL_AXA, wait_until="domcontentloaded", timeout=60000)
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

        await _sel_ajax(f"select[id='{PREFIX_MAIN}buscadorServiciosServicesSelect']", "29")
        await _sel_ajax(
            f"select[id='{PREFIX_HEALTH}buscadorServiciosRedSelect']", red_val, timeout=6000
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

        if estados_filtro:
            estados = [e for e in estados if e[0] in estados_filtro]

        for st_val, st_nombre in estados:
            print(f"\n[AXA] Estado: {st_nombre} ({st_val})")
            await page.select_option(
                f"select[id='{PREFIX_HEALTH}buscadorServiciosStateHealthSelect']",
                st_val,
                force=True,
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
                print(f"  -> Sin municipios cargados para {st_nombre}, saltando.")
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

            for ct_val, ct_nombre in ciudades:
                await _sel_ajax(
                    f"select[id='{PREFIX_HEALTH}buscadorServiciosCityHealthSelect']",
                    ct_val,
                    timeout=6000,
                )

                for gama_val, gama_label in gamas_a_recorrer:
                    await _sel_ajax(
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
                    await page.wait_for_timeout(2500)

                    cards = await _parse_cards(page, st_nombre, ct_nombre, gama_label)
                    nuevos = 0

                    for c in cards:
                        raw = c.pop("secciones_raw", {})
                        llaves_detectadas.update(raw.keys())

                        # Clave compuesta con nivel_poliza: evita duplicados dentro
                        # de la misma gama pero CONSERVA una fila por cada nivel de póliza.
                        key = (
                            c["nombre_hospital"].upper(),
                            c["direccion"].upper(),
                            c["nivel_poliza"].upper(),
                        )
                        if key not in registro_por_clave:
                            c["fecha_extraccion"] = fecha_corte
                            c["campos_extra"] = {
                                k: " | ".join(v)
                                for k, v in raw.items()
                                if not any(
                                    a in k
                                    for a in (
                                        "dirección",
                                        "direccion",
                                        "domicilio",
                                        "red",
                                        "plan",
                                        "gama",
                                        "nivel",
                                        "teléfono",
                                        "telefono",
                                        "tel",
                                        "contacto",
                                    )
                                )
                            }
                            registro_por_clave[key] = c
                            nuevos += 1

                    if cards:
                        print(
                            f"  - {ct_nombre} | {gama_label}: {len(cards)} encontrados "
                            f"({nuevos} nuevos)"
                        )

        await browser.close()

    print(f"\n[AXA] Llaves detectadas en tarjetas: {sorted(llaves_detectadas)}")
    return list(registro_por_clave.values())


if __name__ == "__main__":
    # Cambia estados_filtro=["9"] a None para extraer los 32 estados
    data = asyncio.run(extract_axa(estados_filtro=["9"], headless=True))
    df = pd.DataFrame(data)
    print(f"\nTotal registros (hospital x nivel_poliza): {len(df)}")
    if not df.empty:
        print(
            df[
                [
                    "nombre_hospital",
                    "municipio_alcaldia",
                    "nivel_poliza",
                    "red",
                    "telefono",
                ]
            ].head(15)
        )
    df.to_csv("axa_hospitales_cdmx.csv", index=False, encoding="utf-8-sig")
