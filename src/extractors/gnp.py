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

                    estado = (h.get("estado") or "").strip()
                    municipio = (h.get("municipio") or "").strip()
                    colonia = (h.get("colonia") or "").strip()
                    direccion = (h.get("direccionCompleta") or h.get("calleNumero") or "").strip()
                    cp = (h.get("cp") or "").strip()
                    telefono = (h.get("telefonoCompleto") or h.get("telefono") or "").strip()

                    nivel_abrev = (h.get("nivelHospitalarioAbreviado") or "").strip()
                    nuevo_esquema = (h.get("nivelHosptilarioNuevoEsquema") or "").strip()
                    viejo_esquema = (h.get("nivelHosptilarioViejoEsquema") or "").strip()
                    nueva_gama = (h.get("nivelHosptilarioNuevaGama") or "").strip()

                    nivel_hospitalario = nivel_abrev or nuevo_esquema or viejo_esquema or "Sin especificar"
                    plan_o_red = " | ".join(
                        p for p in [viejo_esquema, nuevo_esquema, nueva_gama] if p
                    )

                    sitio_web = (h.get("sitioWeb") or "").strip()
                    if sitio_web.upper() == "NR":
                        sitio_web = ""

                    registros.append(
                        RegistroHospitalHomologado(
                            aseguradora=self.aseguradora,
                            id_hospital_fuente=str(h.get("idHospital") or ""),
                            nombre_hospital=nombre,
                            razon_social=(h.get("razonSocial") or "").strip(),
                            estado=estado,
                            municipio=municipio,
                            colonia=colonia,
                            direccion=direccion,
                            cp=cp,
                            telefono=telefono,
                            sitio_web=sitio_web,
                            latitud=str(h.get("latitud") or ""),
                            longitud=str(h.get("longitud") or ""),
                            nivel_hospitalario=nivel_hospitalario,
                            plan_o_red=plan_o_red,
                            estatus_red="ACTIVO",
                            url_fuente=self.url_fuente,
                        )
                    )

            pagina += 1

        return registros
