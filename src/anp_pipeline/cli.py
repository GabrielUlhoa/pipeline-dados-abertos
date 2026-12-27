"""Interface de linha de comando."""

import argparse
import functools
import logging
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from anp_pipeline.bronze import ingerir
from anp_pipeline.carga import carregar
from anp_pipeline.config import RAIZ, Config
from anp_pipeline.erros import ErroPipeline
from anp_pipeline.relatorio import executar_consultas, gravar_resumo, resumir
from anp_pipeline.transformacao import transformar

log = logging.getLogger("anp_pipeline")


def main(argumentos: list[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(prog="anp-pipeline", description=__doc__)
    analisador.add_argument(
        "etapa",
        nargs="?",
        default="tudo",
        choices=["tudo", "ingerir", "carregar", "transformar", "consultas"],
        help="etapa a executar (padrão: tudo)",
    )
    analisador.add_argument(
        "--amostra",
        action="store_true",
        help="usa sample_data/ por um servidor local, sem acessar a internet",
    )
    analisador.add_argument(
        "--forcar",
        action="store_true",
        help="baixa de novo todos os arquivos do período e compara o hash",
    )
    opcoes = analisador.parse_args(argumentos)
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        config = Config.do_ambiente()
        if opcoes.amostra:
            with servir_amostra(RAIZ / "sample_data", config) as config_amostra:
                _executar(config_amostra, opcoes.etapa, opcoes.forcar)
        else:
            _executar(config, opcoes.etapa, opcoes.forcar)
    except ErroPipeline as erro:
        log.error("%s", erro)
        return 1
    return 0


@contextmanager
def servir_amostra(pasta: Path, config: Config) -> Iterator[Config]:
    """Publica a amostra por HTTP: exercita o mesmo código de download da execução real."""
    tratador = functools.partial(_Silencioso, directory=str(pasta))
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), tratador)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        yield Config.do_ambiente(
            {},
            pagina_url=f"http://127.0.0.1:{servidor.server_port}/index.html",
            dados=config.dados / "amostra",
            meses=8,
            duckdb_memoria=config.duckdb_memoria,
            duckdb_threads=config.duckdb_threads,
        )
    finally:
        servidor.shutdown()
        servidor.server_close()


class _Silencioso(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def _executar(config: Config, etapa: str, forcar: bool) -> None:
    if etapa == "consultas":
        executar_consultas(config)
        return
    tempos: dict[str, float] = {}
    ingestao = None
    if etapa in ("tudo", "ingerir"):
        ingestao = _medir(tempos, "ingestao", lambda: ingerir(config, forcar))
        log.info("Ingestão: %d novos, %d sem mudança", ingestao.novos, ingestao.inalterados)
    if etapa in ("tudo", "carregar"):
        _medir(tempos, "carga_bronze", lambda: carregar(config))
    if etapa in ("tudo", "transformar"):
        if not config.banco.exists():
            raise ErroPipeline(f"{config.banco} não existe. Execute a carga primeiro.")
        _medir(tempos, "dbt_build", lambda: transformar(config))
    if etapa == "tudo":
        resumo = resumir(config)
        resumo["periodo"] = list(ingestao.periodo)
        resumo["arquivos_novos"] = ingestao.novos
        resumo["bytes_baixados"] = ingestao.bytes_baixados
        resumo["segundos"] = {**tempos, "total": round(sum(tempos.values()), 1)}
        destino = gravar_resumo(config, resumo)
        for chave, valor in resumo.items():
            print(f"{chave:>20}: {valor}")
        log.info("Resumo gravado em %s", destino)


def _medir(tempos: dict[str, float], nome: str, acao):
    inicio = time.monotonic()
    resultado = acao()
    tempos[nome] = round(time.monotonic() - inicio, 1)
    log.info("Etapa %s concluída em %.1fs", nome, tempos[nome])
    return resultado
