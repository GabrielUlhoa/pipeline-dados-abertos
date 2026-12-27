"""Executa o dbt em outro processo: o DuckDB aceita um só escritor por vez."""

import logging
import os
import subprocess
import sys
from pathlib import Path

from anp_pipeline.config import RAIZ, Config
from anp_pipeline.erros import ErroPipeline

log = logging.getLogger(__name__)


def transformar(config: Config) -> None:
    projeto = RAIZ / "dbt"
    comando = [
        str(Path(sys.executable).with_name("dbt")),
        "build",
        "--project-dir",
        str(projeto),
        "--profiles-dir",
        str(projeto),
    ]
    ambiente = {
        **os.environ,
        "ANP_BANCO": str(config.banco),
        "ANP_DUCKDB_MEMORIA": config.duckdb_memoria,
        "ANP_DUCKDB_THREADS": str(config.duckdb_threads),
        "DBT_TARGET_PATH": str(config.dados / "dbt" / "target"),
        "DBT_LOG_PATH": str(config.dados / "dbt" / "logs"),
        "PYTHONUTF8": "1",
    }
    log.info("Executando dbt build em %s", config.banco)
    codigo = subprocess.run(comando, env=ambiente, check=False).returncode
    if codigo:
        raise ErroPipeline(
            "O dbt build falhou: veja acima o modelo ou teste com ERROR. "
            "Modelos que dependem dele não foram atualizados."
        )
