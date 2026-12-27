"""Cliente HTTP com timeout, novas tentativas e espera exponencial."""

import hashlib
import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

import requests

from anp_pipeline.config import Config
from anp_pipeline.erros import ErroDownload

log = logging.getLogger(__name__)
T = TypeVar("T")

STATUS_TEMPORARIOS = {408, 425, 429, 500, 502, 503, 504}
BLOCO = 1024 * 256


@dataclass(frozen=True)
class Baixado:
    sha256: str
    bytes: int


class _Temporario(Exception):
    pass


class Cliente:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._timeout = (config.timeout_conexao, config.timeout_leitura)

    def texto(self, url: str) -> str:
        def ler(resposta: requests.Response) -> str:
            resposta.encoding = "utf-8"
            return resposta.text

        return self._tentar(url, ler)

    def baixar(self, url: str, destino: Path, tamanho_conhecido: int | None) -> Baixado | None:
        """Grava `url` em `destino`. Devolve None se o tamanho não mudou.

        A ANP não envia ETag nem Last-Modified e recusa HEAD. O jeito mais barato de saber
        se o arquivo mudou é abrir a resposta e comparar o Content-Length antes do corpo.
        """

        def gravar(resposta: requests.Response) -> Baixado | None:
            anunciado = resposta.headers.get("Content-Length")
            # Com Content-Encoding o tamanho anunciado não é o do arquivo final.
            if resposta.headers.get("Content-Encoding"):
                anunciado = None
            if anunciado and tamanho_conhecido == int(anunciado):
                return None
            resumo, total = hashlib.sha256(), 0
            with destino.open("wb") as saida:
                for bloco in resposta.iter_content(BLOCO):
                    saida.write(bloco)
                    resumo.update(bloco)
                    total += len(bloco)
            if anunciado and total != int(anunciado):
                raise _Temporario(f"download incompleto ({total} de {anunciado} bytes)")
            if total == 0:
                raise _Temporario("resposta vazia")
            return Baixado(resumo.hexdigest(), total)

        return self._tentar(url, gravar)

    def _tentar(self, url: str, consumir: Callable[[requests.Response], T]) -> T:
        limite = self._config.tentativas
        for tentativa in range(1, limite + 1):
            try:
                with requests.get(
                    url,
                    stream=True,
                    timeout=self._timeout,
                    headers={"User-Agent": "pipeline-dados-abertos/1.0"},
                ) as resposta:
                    if resposta.status_code in STATUS_TEMPORARIOS:
                        raise _Temporario(f"HTTP {resposta.status_code}")
                    if resposta.status_code != 200:
                        raise ErroDownload(f"HTTP {resposta.status_code} em {url}")
                    return consumir(resposta)
            except (_Temporario, requests.RequestException) as erro:
                if tentativa == limite:
                    raise ErroDownload(
                        f"Falha ao baixar {url} após {limite} tentativas: {erro}"
                    ) from erro
                espera = self._config.espera_base * 2 ** (tentativa - 1)
                espera *= random.uniform(0.75, 1.25)
                log.warning(
                    "Tentativa %d/%d falhou (%s); nova tentativa em %.1fs: %s",
                    tentativa,
                    limite,
                    erro,
                    espera,
                    url,
                )
                time.sleep(espera)
        raise AssertionError("inalcançável")
