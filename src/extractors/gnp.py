from typing import List
from src.extractors.base import BaseExtractor
from src.schema import RegistroHospitalHomologado


class GNPExtractor(BaseExtractor):
    """Extractor directo vía API JSON para el directorio de hospitales de GNP."""

    API_URL = "https://soycliente.gnp.com.mx/integracion/catalogo/hospitales"

    def extraer(self) -> List[RegistroHospitalHomologado]:
        self.session.headers.update({
            "Referer": "https://soycliente.gnp.com.mx/directorios/?origen=corporativo",
            "Accept": "application/json, text/plain, */*",
        })

        registros: List[RegistroHospitalHomologado] = []
        pagina = 1
        pag_totales = 1

        while pagina <= pag_totales:
            params = {
                "origen": "corporativo",
                "pagina": pagina,
            }
            resp = self.session.get(self.API_URL, params=params, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()

            pag_totales = int(data.get("pagTotales") or 1)

            for grupo in data.get("gruposHospitalarios", []):
                for h in grupo.get("hospitales", []):
                    nombre = (h.get("nombreComercial") or h.get("razonSocial") or "").strip()
                    if not nombre:
                        continue

                    nivel_abrev = (h.get("nivelHospitalarioAbreviado") or "").strip()
                    nuevo_esquema = (h.get("nivelHosptilarioNuevoEsquema") or "").strip()
                    viejo_esquema = (h.get("nivelHosptilarioViejoEsquema") or "").strip()
                    nivel_poliza = nivel_abrev or nuevo_esquema or viejo_esquema or "Sin especificar"

                    estado = (h.get("estado") or "").strip()
                    municipio = (h.get("municipio") or "").strip()
                    direccion = (h.get("direccionCompleta") or h.get("calleNumero") or "").strip()
                    telefono = (h.get("telefonoCompleto") or h.get("telefono") or "").strip()

                    registros.append(
                        RegistroHospitalHomologado(
                            aseguradora=self.aseguradora,
                            url_fuente=self.url_fuente,
                            hospital_nombre_raw=nombre,
                            nivel_poliza_original=nivel_poliza,
                            estado_raw=estado,
                            ciudad_municipio_raw=municipio,
                            direccion_completa=direccion,
                            telefono_raw=telefono,
                            estatus_red="ACTIVO",
                        )
                    )

            pagina += 1

        return registros
