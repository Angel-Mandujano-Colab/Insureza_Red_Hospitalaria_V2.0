from abc import ABC, abstractmethod
from typing import List, Optional
import time
import requests
from src.schema import RegistroHospitalHomologado


class BaseExtractor(ABC):
    """Clase base para todos los conectores de aseguradoras."""

    def __init__(
        self,
        aseguradora: str,
        url_fuente: str,
        timeout: int = 30,
        max_reintentos: int = 3,
        pausa_entre_intentos: float = 2.0,
    ) -> None:
        self.aseguradora = aseguradora
        self.url_fuente = url_fuente
        self.timeout = timeout
        self.max_reintentos = max_reintentos
        self.pausa_entre_intentos = pausa_entre_intentos
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "es-MX,es;q=0.9,en;q=0.8",
        })

    def fetch_html(self, url: Optional[str] = None) -> str:
        """Descarga HTML con reintentos básicos para portales estáticos o SSR."""
        target_url = url or self.url_fuente
        ultimo_error: Optional[Exception] = None

        for intento in range(1, self.max_reintentos + 1):
            try:
                resp = self.session.get(target_url, timeout=self.timeout)
                resp.raise_for_status()
                resp.encoding = resp.apparent_encoding or "utf-8"
                return resp.text
            except Exception as exc:
                ultimo_error = exc
                if intento < self.max_reintentos:
                    time.sleep(self.pausa_entre_intentos * intento)

        raise RuntimeError(
            f"[{self.aseguradora}] Falló la descarga de {target_url} tras "
            f"{self.max_reintentos} intentos: {ultimo_error}"
        )

    @abstractmethod
    def extraer(self) -> List[RegistroHospitalHomologado]:
        """Debe devolver la lista de hospitales homologados de la aseguradora."""
        raise NotImplementedError
