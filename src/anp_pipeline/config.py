"""Configuração por variáveis de ambiente (prefixo ANP_)."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from anp_pipeline.erros import ErroPipeline

RAIZ = Path(os.environ.get("ANP_RAIZ", Path(__file__).resolve().parents[2]))
PAGINA_ANP = (
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/"
    "serie-historica-de-precos-de-combustiveis"
)


@dataclass(frozen=True)
class Config:
    pagina_url: str = PAGINA_ANP
    dados: Path = RAIZ / "data"
    meses: int = 24
    periodo_inicio: str | None = None
    periodo_fim: str | None = None
    aceitar_lacunas: bool = False
    timeout_conexao: float = 10.0
    timeout_leitura: float = 60.0
    tentativas: int = 4
    espera_base: float = 2.0
    downloads_paralelos: int = 4
    duckdb_memoria: str = "2GB"
    duckdb_threads: int = 4

    @property
    def bronze(self) -> Path:
        return self.dados / "bronze"

    @property
    def banco(self) -> Path:
        return self.dados / "anp.duckdb"

    @property
    def relatorios(self) -> Path:
        return self.dados / "relatorios"

    @classmethod
    def do_ambiente(cls, env: Mapping[str, str] | None = None, **ajustes) -> "Config":
        env = os.environ if env is None else env
        conversores = {
            "pagina_url": str,
            "dados": lambda v: Path(v).resolve(),
            "meses": int,
            "periodo_inicio": _mes,
            "periodo_fim": _mes,
            "aceitar_lacunas": _sim_ou_nao,
            "timeout_conexao": float,
            "timeout_leitura": float,
            "tentativas": int,
            "espera_base": float,
            "downloads_paralelos": int,
            "duckdb_memoria": str,
            "duckdb_threads": int,
        }
        valores = {}
        for campo, converter in conversores.items():
            nome = f"ANP_{campo.upper()}"
            bruto = env.get(nome, "").strip()
            if not bruto:
                continue
            try:
                valores[campo] = converter(bruto)
            except ValueError as erro:
                raise ErroPipeline(f"Valor inválido em {nome}: {bruto!r} ({erro})") from erro
        valores.update(ajustes)
        config = cls(**valores)
        for campo in ("meses", "tentativas", "downloads_paralelos", "duckdb_threads"):
            if getattr(config, campo) < 1:
                raise ErroPipeline(f"ANP_{campo.upper()} deve ser maior que zero")
        return config


def _sim_ou_nao(valor: str) -> bool:
    opcoes = {"sim": True, "true": True, "1": True, "nao": False, "não": False, "false": False}
    opcoes["0"] = False
    if valor.lower() not in opcoes:
        raise ValueError("use sim ou não")
    return opcoes[valor.lower()]


def _mes(valor: str) -> str:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", valor):
        raise ValueError("use o formato AAAA-MM")
    return valor
