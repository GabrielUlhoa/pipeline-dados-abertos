"""Pipeline completo sobre a amostra, com o dbt de verdade."""

from dataclasses import replace

import pytest

from anp_pipeline import cli
from anp_pipeline.bronze import ingerir
from anp_pipeline.carga import carregar, conectar
from anp_pipeline.erros import ErroPipeline
from anp_pipeline.relatorio import resumir
from anp_pipeline.transformacao import transformar

GLP_AGOSTO = "shpc/dsan/2026/08-dados-abertos-precos-2026-08-glp.csv"
TABELAS = [
    "bronze.precos_brutos",
    "silver.silver_precos",
    "silver.quarentena_precos",
    "gold.dim_tempo",
    "gold.dim_localidade",
    "gold.dim_produto",
    "gold.dim_posto",
    "gold.fato_precos",
]


def consultar(config, sql):
    with conectar(config, somente_leitura=True) as con:
        return con.execute(sql).fetchall()


def fotografia(config):
    """Quantidade e soma dos hashes das linhas: muda se qualquer valor mudar."""
    return {
        t: consultar(config, f"select count(*), sum(hash(x)) from (select t as x from {t} t)")
        for t in TABELAS
    }


def executar(config):
    ingerir(config)
    carregar(config)
    transformar(config)


def test_pipeline_completo(config, fonte):
    executar(config)

    # Qualidade: cada defeito plantado na amostra cai no motivo certo.
    resumo = resumir(config)
    assert resumo["motivos_quarentena"] == {
        "linha_vazia": 4,
        "bandeira_ausente": 1,
        "cnpj_invalido": 1,
        "data_fora_do_periodo_do_arquivo": 1,
        "data_invalida": 1,
        "preco_conflitante": 1,
        "preco_fora_da_faixa": 1,
        "preco_invalido": 1,
        "produto_desconhecido": 1,
        "regiao_uf_invalida": 1,
        "unidade_incompativel": 1,
    }
    assert resumo["duplicatas"] == 3
    assert resumo["linhas_bronze"] == (
        resumo["linhas_silver"] + resumo["quarentena"] + resumo["duplicatas"]
    )
    assert resumo["fato_precos"] == resumo["linhas_silver"]

    # O conflito é entre a linha original e a plantada; a primeira do arquivo vence.
    assert consultar(
        config,
        """select count(*) from silver.silver_precos s join silver.quarentena_precos q
           on s.cnpj = q.cnpj and s.produto = q.produto
              and strftime(s.data_coleta, '%d/%m/%Y') = q.data_coleta_texto
           where q.motivo_principal = 'preco_conflitante' and s.linha < q.linha""",
    ) == [(1,)]

    # Padronização: "m3" e "m³" viram uma unidade só e o CPF some.
    assert consultar(
        config, "select distinct unidade from silver.silver_precos where produto = 'GNV'"
    ) == [("R$ / m³",)]
    assert consultar(
        config, "select distinct revenda from silver.silver_precos where revenda like 'FULANO%'"
    ) == [("FULANO DE TAL [CPF REMOVIDO]",)]

    # SCD2: o posto que trocou de bandeira tem duas versões e o fato aponta para a certa.
    versoes = consultar(
        config,
        """select d.bandeira, d.versao_atual, min(t.ano_mes), max(t.ano_mes)
           from gold.dim_posto d join gold.fato_precos f using (posto_id)
           join gold.dim_tempo t using (tempo_id)
           where d.segmento = 'automotivo' and d.cnpj in (
               select cnpj from gold.dim_posto
               where versao_atual and bandeira = 'BRANCA' and valido_de >= '2026-08-01'
           )
           group by all order by 3""",
    )
    assert [v[:2] for v in versoes] == [("IPIRANGA", False), ("BRANCA", True)]
    assert versoes[0][3] < "2026-08"
    assert versoes[1][2:] == ("2026-08", "2026-08")

    # A semana da ANP começa no domingo.
    assert consultar(config, "select distinct dayofweek(semana_inicio) from gold.dim_tempo") == [
        (0,)
    ]

    # Idempotência: rodar tudo de novo, inclusive baixando de novo, não muda nenhuma linha.
    antes = fotografia(config)
    assert ingerir(config).novos == 0
    assert ingerir(config, forcar=True).novos == 0
    assert carregar(config) == 0
    transformar(config)
    assert fotografia(config) == antes


def test_mesmo_mes_em_dois_arquivos_nao_duplica(config, fonte):
    """Quando o semestral sai, os meses já coletados por arquivo mensal aparecem de novo."""
    executar(config)
    linhas = resumir(config)["linhas_silver"]
    semestral = "shpc/dsas/glp/glp-2026-02.csv"
    julho = fonte.pasta / GLP_AGOSTO.replace(
        "08-dados-abertos-precos-2026-08", "07-dados-abertos-precos"
    )
    agosto = (fonte.pasta / GLP_AGOSTO).read_bytes().split(b"\r\n", 1)[1]
    (fonte.pasta / semestral).write_bytes(julho.read_bytes() + agosto)
    pagina = fonte.pasta / "index.html"
    link = f'<li><a href="{semestral}">2º semestre de 2026</a></li></ul>'
    pagina.write_text(pagina.read_text(encoding="utf-8").replace("</ul>", link), encoding="utf-8")
    ampliado = replace(config, periodo_inicio="2026-01", periodo_fim="2026-12")
    executar(ampliado)
    resumo = resumir(config)
    assert resumo["arquivos"] == 9
    assert resumo["linhas_silver"] == linhas
    assert consultar(
        config,
        """select distinct a.tipo from silver.silver_precos s
           join bronze.arquivos a on a.url = s.arquivo_url
           where s.produto = 'GLP' and s.data_coleta >= '2026-07-01'""",
    ) == [("semestral",)]


def test_mudanca_no_formato_dos_valores_interrompe_antes_da_gold(config, fonte):
    """O cabeçalho continua igual, mas a data muda: a taxa de rejeição derruba o build."""
    executar(config)
    antes = consultar(config, "select count(*) from gold.fato_precos")
    alvo = fonte.pasta / GLP_AGOSTO
    alvo.write_bytes(alvo.read_bytes().replace(b"/08/2026", b"-08-2026 "))
    ingerir(config)
    carregar(config)
    with pytest.raises(ErroPipeline, match="dbt build falhou"):
        transformar(config)
    assert consultar(config, "select count(*) from gold.fato_precos") == antes


def test_cli_com_amostra_e_consultas(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANP_DADOS", str(tmp_path))
    assert cli.main(["--amostra"]) == 0
    assert "fato_precos" in capsys.readouterr().out
    assert cli.main(["consultas", "--amostra"]) == 0
    relatorios = tmp_path / "amostra" / "relatorios"
    assert (relatorios / "ultima_execucao.json").exists()
    # A 03 exige 30 postos por bandeira, mais do que a amostra tem: só o cabeçalho é esperado.
    minimos = {"01_evolucao_semanal": 2, "02_etanol_ou_gasolina": 2, "03_premio_de_bandeira": 1}
    for nome, minimo in minimos.items():
        assert (relatorios / f"{nome}.csv").read_text(encoding="utf-8").count("\n") >= minimo


def test_cli_devolve_codigo_de_erro(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("ANP_DADOS", str(tmp_path))
    assert cli.main(["transformar"]) == 1
    assert "Execute a carga primeiro" in caplog.text
