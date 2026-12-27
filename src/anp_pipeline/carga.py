"""Carrega a versão vigente de cada arquivo em bronze.precos_brutos, tudo como texto."""

import codecs
import hashlib
import logging
import tempfile
import unicodedata
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

import duckdb

from anp_pipeline.bronze import Versao, versoes_vigentes
from anp_pipeline.config import Config
from anp_pipeline.erros import ErroEsquema, ErroPipeline

log = logging.getLogger(__name__)

# Contrato com a fonte: cabeçalho publicado pela ANP -> coluna na bronze.
COLUNAS = {
    "Regiao - Sigla": "regiao",
    "Estado - Sigla": "uf",
    "Municipio": "municipio",
    "Revenda": "revenda",
    "CNPJ da Revenda": "cnpj",
    "Nome da Rua": "rua",
    "Numero Rua": "numero",
    "Complemento": "complemento",
    "Bairro": "bairro",
    "Cep": "cep",
    "Produto": "produto",
    "Data da Coleta": "data_coleta",
    "Valor de Venda": "valor_venda",
    "Valor de Compra": "valor_compra",
    "Unidade de Medida": "unidade",
    "Bandeira": "bandeira",
}
BLOCO = 1024 * 1024

DDL = f"""
create schema if not exists bronze;
create table if not exists bronze.arquivos (
    arquivo_id varchar primary key, url varchar not null,
    tipo varchar not null, grupo varchar not null,
    referencia varchar not null, inicio date not null, fim date not null,
    sha256 varchar not null, bytes bigint not null, coletado_em timestamptz not null,
    encoding varchar not null, separador varchar not null, linhas bigint not null,
    carregado_em timestamptz not null default now()
);
create table if not exists bronze.precos_brutos (
    arquivo_id varchar not null, linha bigint not null,
    {", ".join(f"{coluna} varchar" for coluna in COLUNAS.values())}
);
"""


def conectar(config: Config, somente_leitura: bool = False) -> duckdb.DuckDBPyConnection:
    config.dados.mkdir(parents=True, exist_ok=True)
    try:
        return duckdb.connect(
            str(config.banco),
            read_only=somente_leitura,
            config={"memory_limit": config.duckdb_memoria, "threads": config.duckdb_threads},
        )
    except duckdb.IOException as erro:
        raise ErroPipeline(f"Não foi possível abrir {config.banco}: {erro}") from erro


def carregar(config: Config) -> int:
    """Carrega só arquivos novos ou alterados. Devolve quantos foram carregados."""
    vigentes = versoes_vigentes(config.bronze)
    if not vigentes:
        raise ErroPipeline("A bronze está vazia. Execute a ingestão primeiro.")
    with conectar(config) as con:
        con.execute(DDL)
        carregados = dict(con.execute("select arquivo_id, sha256 from bronze.arquivos").fetchall())
        pendentes = [v for v in vigentes.values() if carregados.get(v.arquivo_id) != v.sha256]
        for versao in sorted(pendentes, key=lambda v: (v.inicio, v.arquivo_id)):
            _carregar_arquivo(con, config.bronze, versao)
        # O conteúdo pode ser o mesmo com o link renomeado: mantém a URL atual registrada.
        con.executemany(
            "update bronze.arquivos set url = ? where arquivo_id = ? and url <> ?",
            [[v.url, v.arquivo_id, v.url] for v in vigentes.values()],
        )
    log.info(
        "%d arquivos carregados; %d já estavam em dia",
        len(pendentes),
        len(vigentes) - len(pendentes),
    )
    return len(pendentes)


def _carregar_arquivo(con: duckdb.DuckDBPyConnection, pasta: Path, versao: Versao) -> None:
    caminho = pasta / versao.caminho
    _conferir_hash(caminho, versao)
    with tempfile.TemporaryDirectory(prefix="anp_") as temporaria:
        utf8 = Path(temporaria) / "dados.csv"
        encoding = _converter_para_utf8(caminho, utf8)
        cabecalho, separador = _validar_cabecalho(utf8, caminho.name)
        colunas = ", ".join(cabecalho)
        chave = [versao.arquivo_id]
        con.execute("begin")
        try:
            # Substituir o arquivo inteiro na mesma transação torna a carga idempotente.
            con.execute("delete from bronze.precos_brutos where arquivo_id = ?", chave)
            con.execute("delete from bronze.arquivos where arquivo_id = ?", chave)
            con.execute(
                f"""
                insert into bronze.precos_brutos by name
                select ? as arquivo_id, row_number() over () + 1 as linha, {colunas}
                from read_csv(?, delim = ?, quote = '"', escape = '"', header = false, skip = 1,
                              auto_detect = false, null_padding = false, strict_mode = true,
                              columns = {{{", ".join(f"'{c}': 'VARCHAR'" for c in cabecalho)}}})
                """,
                [versao.arquivo_id, str(utf8), separador],
            )
            (linhas,) = con.execute(
                "select count(*) from bronze.precos_brutos where arquivo_id = ?",
                [versao.arquivo_id],
            ).fetchone()
            if linhas == 0:
                raise ErroEsquema(f"{caminho.name}: o arquivo só tem cabeçalho, sem dados.")
            con.execute(
                """
                insert into bronze.arquivos
                    (arquivo_id, url, tipo, grupo, referencia, inicio, fim, sha256, bytes,
                     coletado_em, encoding, separador, linhas)
                values (?, ?, ?, ?, ?, ?::date, last_day(?::date), ?, ?, ?, ?, ?, ?)
                """,
                [
                    versao.arquivo_id,
                    versao.url,
                    versao.tipo,
                    versao.grupo,
                    versao.referencia,
                    f"{versao.inicio}-01",
                    f"{versao.fim}-01",
                    versao.sha256,
                    versao.bytes,
                    versao.coletado_em,
                    encoding,
                    separador,
                    linhas,
                ],
            )
            con.execute("commit")
        except duckdb.InvalidInputException as erro:
            con.execute("rollback")
            raise ErroEsquema(
                f"{caminho.name}: linha fora do layout de {len(COLUNAS)} colunas. Detalhe: {erro}"
            ) from erro
        except BaseException:
            con.execute("rollback")
            raise
    log.info("Carregado: %s (%d linhas, %s, %r)", caminho.name, linhas, encoding, separador)


def _conferir_hash(caminho: Path, versao: Versao) -> None:
    resumo = hashlib.sha256()
    with caminho.open("rb") as entrada:
        while bloco := entrada.read(BLOCO):
            resumo.update(bloco)
    if resumo.hexdigest() != versao.sha256:
        raise ErroPipeline(
            f"{caminho} não confere com o hash da coleta: o original foi alterado. "
            "Apague o arquivo e o .json dele e rode a ingestão de novo."
        )


@contextmanager
def _abrir_original(caminho: Path) -> Iterator[IO[bytes]]:
    with caminho.open("rb") as entrada:
        eh_zip = entrada.read(4) == b"PK\x03\x04"
    if not eh_zip:
        with caminho.open("rb") as entrada:
            yield entrada
        return
    try:
        with zipfile.ZipFile(caminho) as pacote:
            csvs = [i for i in pacote.infolist() if i.filename.lower().endswith(".csv")]
            if len(csvs) != 1:
                nomes = [i.filename for i in pacote.infolist()]
                raise ErroEsquema(f"{caminho.name}: esperado 1 CSV no ZIP, encontrado {nomes}")
            with pacote.open(csvs[0]) as entrada:
                yield entrada
    except zipfile.BadZipFile as erro:
        raise ErroEsquema(f"{caminho.name}: ZIP corrompido ({erro})") from erro


def _converter_para_utf8(caminho: Path, destino: Path) -> str:
    """UTF-8 (com ou sem BOM) ou, quando não decodifica, Windows-1252 (ex.: ca-2021-02)."""
    for encoding in ("utf-8-sig", "cp1252"):
        decodificador = codecs.getincrementaldecoder(encoding)()
        try:
            with _abrir_original(caminho) as entrada, destino.open("wb") as saida:
                while bloco := entrada.read(BLOCO):
                    saida.write(decodificador.decode(bloco).encode("utf-8"))
                saida.write(decodificador.decode(b"", final=True).encode("utf-8"))
            return encoding
        except UnicodeDecodeError:
            continue
    raise ErroEsquema(f"{caminho.name}: encoding desconhecido (não é UTF-8 nem Windows-1252).")


def _normalizar(nome: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.casefold().split())


def _validar_cabecalho(utf8: Path, nome: str) -> tuple[list[str], str]:
    """Aceita as colunas em qualquer ordem; falha se faltar ou sobrar alguma."""
    with open(utf8, encoding="utf-8", newline="") as entrada:
        primeira = entrada.readline(10_000).rstrip("\r\n")
    separador = max(";,\t|", key=primeira.count)
    recebidas = [c.strip().strip('"') for c in primeira.split(separador)]
    esperadas = {_normalizar(original): destino for original, destino in COLUNAS.items()}
    normalizadas = [_normalizar(c) for c in recebidas]
    faltando = [o for o in COLUNAS if _normalizar(o) not in normalizadas]
    sobrando = [c for c in recebidas if _normalizar(c) not in esperadas]
    if faltando or sobrando or len(normalizadas) != len(esperadas):
        raise ErroEsquema(
            f"O esquema da fonte mudou em {nome}. "
            f"Colunas faltando: {faltando or 'nenhuma'}. "
            f"Colunas inesperadas: {[c[:60] for c in sobrando[:20]] or 'nenhuma'}. "
            "Nada deste arquivo foi carregado; revise COLUNAS em carga.py e os modelos dbt."
        )
    return [esperadas[c] for c in normalizadas], separador
