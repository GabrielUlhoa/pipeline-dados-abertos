import logging

import pytest

from anp_pipeline.catalogo import (
    Arquivo,
    definir_periodo,
    ler_catalogo,
    selecionar,
    somar_meses,
)
from anp_pipeline.erros import ErroCatalogo

BASE = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc"


def pagina(*links: tuple[str, str]) -> str:
    return "".join(f'<li><a class="x" href="{url}">{texto}</a></li>' for url, texto in links)


def mensal(grupo: str, mes: str) -> Arquivo:
    return Arquivo(mes, mes, "mensal", grupo, f"{BASE}/dsan/{mes}-{grupo}.csv")


def semestral(grupo: str, ano: int, semestre: int) -> Arquivo:
    inicio, fim = ("01", "06") if semestre == 1 else ("07", "12")
    url = f"{BASE}/dsas/{grupo}/{grupo}-{ano}-0{semestre}.zip"
    return Arquivo(f"{ano}-{inicio}", f"{ano}-{fim}", "semestral", grupo, url)


@pytest.mark.parametrize(
    ("caminho", "texto", "esperado"),
    [
        # Nomes reais, com as irregularidades da página da ANP.
        (
            "dsan/2026/02-cados-abertos-preco-gasolina-etanol.csv",
            "Fevereiro de 2026",
            ("2026-02", "2026-02", "mensal", "gasolina-etanol"),
        ),
        (
            "dsan/2026/04-dados-abertos-precos-glp",
            "Abril de 2026",
            ("2026-04", "2026-04", "mensal", "glp"),
        ),
        (
            "dsan/2026/03-dados-abertos-precos-diesel-gnv.csv",
            "Março\xa0de 2026 ",
            ("2026-03", "2026-03", "mensal", "diesel-gnv"),
        ),
        (
            "dsas/ca/precos-semestrais-ca.zip",
            "1º semestre de 2022",
            ("2022-01", "2022-06", "semestral", "ca"),
        ),
        (
            "dsas/glp/glp-2025-02.csv",
            "2º semestre de 2025 ",
            ("2025-07", "2025-12", "semestral", "glp"),
        ),
    ],
)
def test_le_links_irregulares(caminho, texto, esperado):
    url = f"{BASE}/{caminho}"
    assert ler_catalogo(pagina((url, texto)), BASE) == [Arquivo(*esperado, url)]


def test_ignora_outros_links_e_avisa_os_nao_reconhecidos(caplog):
    html = pagina(
        (f"{BASE}/metadados.pdf", "Metadados"),
        (f"{BASE}/qus/ultimas-4-semanas-glp.csv", "GLP"),
        (f"{BASE}/dsan/2026/novo-combustivel.csv", "Maio de 2026"),
        (f"{BASE}/dsan/2026/05-glp.csv", "Maio de 2026"),
    )
    with caplog.at_level(logging.WARNING):
        catalogo = ler_catalogo(html, BASE)
    assert [a.nome for a in catalogo] == ["05-glp.csv"]
    assert "novo-combustivel.csv" in caplog.text


def test_pagina_sem_arquivos_falha_com_mensagem_clara():
    with pytest.raises(ErroCatalogo, match="mudou de estrutura"):
        ler_catalogo("<html>em manutenção</html>", BASE)


@pytest.fixture
def catalogo():
    meses = [f"2025-{m:02d}" for m in range(1, 13)] + [f"2026-{m:02d}" for m in range(1, 9)]
    itens = [mensal(g, m) for m in meses for g in ("gasolina-etanol", "diesel-gnv", "glp")]
    itens += [semestral(g, a, s) for g in ("ca", "glp") for a, s in ((2025, 1), (2025, 2))]
    itens += [semestral(g, 2026, 1) for g in ("ca", "glp")]
    itens += [semestral(g, 2020, 1) for g in ("ca", "glp")]
    return itens


def test_dois_links_para_o_mesmo_periodo_falham():
    html = pagina(
        (f"{BASE}/dsan/2026/05-glp.csv", "Maio de 2026"),
        (f"{BASE}/dsan/2026/06-glp.csv", "Maio de 2026"),
    )
    with pytest.raises(ErroCatalogo, match="mensal/glp/2026-05"):
        ler_catalogo(html, BASE)


def test_periodo_padrao_termina_no_ultimo_mes_completo(catalogo):
    # Gasolina de setembro já saiu, mas os outros grupos ainda não.
    parcial = [*catalogo, mensal("gasolina-etanol", "2026-09")]
    assert definir_periodo(parcial, 12) == ("2025-09", "2026-08")


def test_periodo_configurado_tem_prioridade(catalogo):
    assert definir_periodo(catalogo, 24, "2025-02", "2025-04") == ("2025-02", "2025-04")
    with pytest.raises(ErroCatalogo, match="Período inválido"):
        definir_periodo(catalogo, 24, "2026-05", "2026-01")


def test_usa_semestral_no_meio_e_mensal_nas_pontas(catalogo):
    escolhidos = selecionar(catalogo, "2025-06", "2026-08")
    semestrais = {(a.grupo, a.referencia) for a in escolhidos if a.tipo == "semestral"}
    mensais = {(a.grupo, a.referencia) for a in escolhidos if a.tipo == "mensal"}
    assert semestrais == {(g, s) for g in ("ca", "glp") for s in ("2025-S2", "2026-S1")}
    assert {m for _, m in mensais} == {"2025-06", "2026-07", "2026-08"}
    assert len(mensais) == 9


def test_sem_mensal_recorre_ao_semestral_que_contem_o_mes(catalogo):
    escolhidos = selecionar(catalogo, "2020-03", "2020-04")
    assert [(a.tipo, a.referencia) for a in escolhidos] == [("semestral", "2020-S1")] * 2


def test_mes_sem_arquivo_falha_a_menos_que_lacunas_sejam_aceitas(catalogo, caplog):
    with pytest.raises(ErroCatalogo, match=r"glp 2020-07.*ANP_ACEITAR_LACUNAS"):
        selecionar(catalogo, "2020-06", "2020-07")
    with caplog.at_level(logging.WARNING):
        assert selecionar(catalogo, "2020-06", "2020-07", aceitar_lacunas=True)
    assert "glp 2020-07" in caplog.text
    with pytest.raises(ErroCatalogo, match="não publica arquivos"):
        selecionar(catalogo, "1999-01", "1999-02")


def test_somar_meses_atravessa_o_ano():
    assert somar_meses("2026-11", -23) == "2024-12"
    assert somar_meses("2026-12", 1) == "2027-01"
