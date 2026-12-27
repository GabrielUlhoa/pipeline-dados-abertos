"""Gera sample_data/ a partir da bronze real.

Preço, data, produto, bandeira e município são reais. Os dados que identificam o posto (razão
social, CNPJ e endereço) são fictícios, porque a razão social pode conter nome e CPF de pessoa
física. Alguns defeitos são incluídos de propósito, para exercitar as regras de qualidade.

Uso: python scripts/gerar_amostra.py   (depois de uma execução completa do pipeline)
"""

import csv
import io
import shutil
import zipfile

from anp_pipeline.carga import COLUNAS, conectar
from anp_pipeline.config import RAIZ, Config

SAIDA = RAIZ / "sample_data"
MUNICIPIOS = [
    ("RJ", "NITEROI"),
    ("SC", "JOINVILLE"),
    ("PB", "CAMPINA GRANDE"),
    ("AC", "RIO BRANCO"),
]
POSTOS_POR_MUNICIPIO = 6
ARQUIVOS = {
    ("semestral", "ca", "2026-S1"): ("shpc/dsas/ca/ca-2026-01.zip", "1º semestre de 2026"),
    ("semestral", "glp", "2026-S1"): ("shpc/dsas/glp/glp-2026-01.csv", "1º semestre de 2026"),
    ("mensal", "gasolina-etanol", "2026-07"): (
        "shpc/dsan/2026/07-dados-abertos-precos-gasolina-etanol.csv",
        "Julho de 2026",
    ),
    ("mensal", "diesel-gnv", "2026-07"): (
        "shpc/dsan/2026/07-dados-abertos-precos-diesel-gnv.csv",
        "Julho de 2026",
    ),
    ("mensal", "glp", "2026-07"): (
        "shpc/dsan/2026/07-dados-abertos-precos-glp.csv",
        "Julho de 2026",
    ),
    ("mensal", "gasolina-etanol", "2026-08"): (
        "shpc/dsan/2026/08-dados-abertos-precos-2026-08-gasolina-etanol.csv",
        "Agosto de 2026",
    ),
    ("mensal", "diesel-gnv", "2026-08"): (
        "shpc/dsan/2026/08-dados-abertos-precos-2026-08-diesel-gnv.csv",
        "Agosto de 2026",
    ),
    ("mensal", "glp", "2026-08"): (
        "shpc/dsan/2026/08-dados-abertos-precos-2026-08-glp.csv",
        "Agosto de 2026",
    ),
}
COL = {nome: i for i, nome in enumerate(COLUNAS.values())}


def cnpj_ficticio(numero: int) -> str:
    base = f"{numero:08d}0001"
    for pesos in ([5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]):
        resto = sum(int(d) * p for d, p in zip(base, pesos, strict=True)) % 11
        base += "0" if resto < 2 else str(11 - resto)
    return base


def formatar(cnpj: str) -> str:
    return f" {cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"


def extrair() -> dict[tuple, list[list[str]]]:
    locais = " or ".join(f"(uf = '{uf}' and municipio = '{m}')" for uf, m in MUNICIPIOS)
    with conectar(Config.do_ambiente(), somente_leitura=True) as con:
        linhas = con.execute(
            f"""
            with base as (
                select a.tipo, a.grupo, a.referencia, p.*,
                       regexp_replace(p.cnpj, '\\D', '', 'g') as documento
                from bronze.precos_brutos p join bronze.arquivos a on a.arquivo_id = p.arquivo_id
                where ({locais}) and a.referencia in ('2026-S1', '2026-07', '2026-08')
            ),
            escolhidos as (
                select documento from (
                    select documento, uf, produto = 'GLP' as glp, count(*) as n
                    from base group by all
                )
                qualify row_number() over (partition by uf, glp order by n desc, documento)
                    <= {POSTOS_POR_MUNICIPIO}
            )
            select tipo, grupo, referencia, documento, {", ".join(COLUNAS.values())}
            from base where documento in (select documento from escolhidos)
            order by tipo, grupo, referencia, linha
            """
        ).fetchall()
    ficticios: dict[str, int] = {}
    arquivos: dict[tuple, list[list[str]]] = {chave: [] for chave in ARQUIVOS}
    for tipo, grupo, referencia, documento, *valores in linhas:
        numero = ficticios.setdefault(documento, len(ficticios) + 1)
        linha = [v or "" for v in valores]
        linha[COL["revenda"]] = f"POSTO FICTÍCIO {numero:03d} LTDA"
        linha[COL["cnpj"]] = formatar(cnpj_ficticio(numero))
        linha[COL["rua"]] = "RUA DA AMOSTRA"
        linha[COL["numero"]] = str(numero)
        linha[COL["complemento"]] = ""
        linha[COL["bairro"]] = "CENTRO"
        linha[COL["cep"]] = "00000-000"
        arquivos[(tipo, grupo, referencia)].append(linha)
    return arquivos


def incluir_defeitos(arquivos: dict[tuple, list[list[str]]]) -> None:
    agosto = arquivos[("mensal", "gasolina-etanol", "2026-08")]
    modelo = agosto[0]

    def com(**trocas: str) -> list[str]:
        linha = list(modelo)
        for coluna, valor in trocas.items():
            linha[COL[coluna]] = valor
        return linha

    agosto += [list(linha) for linha in agosto[:3]]  # 3 duplicatas idênticas
    agosto += [
        com(valor_venda="6,01"),  # mesma chave, outro preço
        com(valor_venda="679"),  # vírgula perdida
        com(valor_venda="6.79"),  # separador decimal trocado
        com(cnpj=" 11.111.111/0001-00"),  # dígito verificador errado
        com(produto="QUEROSENE"),
        com(unidade="R$ / 13 kg"),
        com(data_coleta="31/02/2026"),
        com(data_coleta="15/03/2026"),  # fora do mês do arquivo
        com(uf="XX"),
        com(bandeira=""),
    ]
    agosto += [[""] * len(COLUNAS) for _ in range(4)]  # como no 1º semestre de 2025
    # Um posto que troca de bandeira em agosto e razões sociais com CPF de teste, uma delas
    # sem o zero à esquerda. Um posto usa o CNPJ alfanumérico do exemplo da Receita Federal.
    trocado = next(linha[COL["cnpj"]] for linha in agosto if linha[COL["bandeira"]] == "IPIRANGA")
    for (_, grupo, referencia), linhas in arquivos.items():
        for linha in linhas:
            if linha[COL["cnpj"]] == trocado and referencia == "2026-08" and grupo != "glp":
                linha[COL["bandeira"]] = "BRANCA"
            if linha[COL["cnpj"]] == formatar(cnpj_ficticio(2)):
                linha[COL["revenda"]] = "FULANO DE TAL 11122233396"
            if linha[COL["cnpj"]] == formatar(cnpj_ficticio(3)):
                linha[COL["revenda"]] = "BELTRANO DE TAL 1234567890"
            if linha[COL["cnpj"]] == formatar(cnpj_ficticio(4)):
                linha[COL["cnpj"]] = " 12.ABC.345/01DE-35"
    # Variações reais de formato: CNPJ só com dígitos e unidade "m3".
    for linha in arquivos[("semestral", "ca", "2026-S1")]:
        linha[COL["cnpj"]] = "".join(c for c in linha[COL["cnpj"]] if c.isalnum())
        linha[COL["unidade"]] = linha[COL["unidade"]].replace("m³", "m3")


def gravar(arquivos: dict[tuple, list[list[str]]]) -> None:
    shutil.rmtree(SAIDA / "shpc", ignore_errors=True)
    itens = []
    for chave, (caminho, texto) in ARQUIVOS.items():
        memoria = io.StringIO(newline="")
        escritor = csv.writer(memoria, delimiter=";", lineterminator="\r\n")
        escritor.writerow(COLUNAS)
        escritor.writerows(arquivos[chave])
        # Um arquivo em Windows-1252 sem BOM, como o ca-2021-02 da ANP.
        latin = chave == ("mensal", "gasolina-etanol", "2026-07")
        conteudo = memoria.getvalue().encode("cp1252" if latin else "utf-8-sig")
        destino = SAIDA / caminho
        destino.parent.mkdir(parents=True, exist_ok=True)
        if destino.suffix == ".zip":
            info = zipfile.ZipInfo(
                "Preços semestrais - AUTOMOTIVOS_2026_01.csv", (2026, 7, 1, 0, 0, 0)
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            with zipfile.ZipFile(destino, "w") as pacote:
                pacote.writestr(info, conteudo)
        else:
            destino.write_bytes(conteudo)
        itens.append(f'<li><a href="{caminho}">{texto}</a></li>')
        print(f"{len(arquivos[chave]):5d} linhas  {destino.stat().st_size:7d} bytes  {caminho}")
    pagina = "\n".join(
        [
            '<!doctype html><html lang="pt-BR"><meta charset="utf-8">',
            "<title>Amostra local da página da ANP</title><ul>",
            *itens,
            "</ul></html>\n",
        ]
    )
    (SAIDA / "index.html").write_text(pagina, encoding="utf-8")


if __name__ == "__main__":
    dados = extrair()
    incluir_defeitos(dados)
    gravar(dados)
