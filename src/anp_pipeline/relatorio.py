"""Resumo da execução e consultas de negócio sobre a gold."""

import json
from pathlib import Path

import duckdb

from anp_pipeline.carga import conectar
from anp_pipeline.config import RAIZ, Config
from anp_pipeline.erros import ErroPipeline

CONTAGENS = {
    "arquivos": "select count(*) from bronze.arquivos",
    "linhas_bronze": "select count(*) from bronze.precos_brutos",
    "linhas_silver": "select count(*) from silver.silver_precos",
    "duplicatas": """select count(*) from silver.int_precos_classificados
        where situacao = 'duplicata'""",
    "quarentena": "select count(*) from silver.quarentena_precos",
    "fato_precos": "select count(*) from gold.fato_precos",
    "precos_atipicos": "select count(*) from gold.fato_precos where preco_atipico",
    "dim_posto": "select count(*) from gold.dim_posto",
    "cnpjs": "select count(distinct cnpj) from gold.dim_posto",
    "dim_localidade": "select count(*) from gold.dim_localidade",
    "dim_produto": "select count(*) from gold.dim_produto",
    "dim_tempo": "select count(*) from gold.dim_tempo",
}


def resumir(config: Config) -> dict:
    with conectar(config, somente_leitura=True) as con:
        resumo: dict = {n: con.execute(sql).fetchone()[0] for n, sql in CONTAGENS.items()}
        resumo["motivos_quarentena"] = dict(
            con.execute(
                """select motivo_principal, count(*) from silver.quarentena_precos
                   group by 1 order by 2 desc, 1"""
            ).fetchall()
        )
        inicio, fim = con.execute(
            "select min(data_coleta), max(data_coleta) from silver.silver_precos"
        ).fetchone()
    resumo["primeira_coleta"], resumo["ultima_coleta"] = str(inicio), str(fim)
    return resumo


def gravar_resumo(config: Config, resumo: dict) -> Path:
    config.relatorios.mkdir(parents=True, exist_ok=True)
    destino = config.relatorios / "ultima_execucao.json"
    destino.write_text(json.dumps(resumo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return destino


def executar_consultas(config: Config, linhas: int = 12) -> list[Path]:
    """Roda cada arquivo de consultas/, mostra o começo e grava o resultado em CSV."""
    if not config.banco.exists():
        raise ErroPipeline(f"{config.banco} não existe. Execute o pipeline primeiro.")
    config.relatorios.mkdir(parents=True, exist_ok=True)
    gerados = []
    with conectar(config, somente_leitura=True) as con:
        for arquivo in sorted((RAIZ / "consultas").glob("*.sql")):
            sql = arquivo.read_text(encoding="utf-8")
            try:
                resultado = con.sql(sql)
            except duckdb.CatalogException as erro:
                raise ErroPipeline(
                    "A camada gold não existe neste banco. Execute o pipeline completo."
                ) from erro
            destino = config.relatorios / f"{arquivo.stem}.csv"
            resultado.write_csv(str(destino), header=True)
            print(f"\n{arquivo.stem}\n{sql.splitlines()[0].removeprefix('-- ')}")
            resultado.show(max_rows=linhas, max_width=140)
            gerados.append(destino)
    return gerados
