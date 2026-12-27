"""Pipeline completo sobre a amostra, com o dbt de verdade."""

import json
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
           on s.cnpj = regexp_replace(q.cnpj, '[^A-Z0-9]', '', 'g') and s.produto = q.produto
              and strftime(s.data_coleta, '%d/%m/%Y') = q.data_coleta
           where q.motivo_principal = 'preco_conflitante' and s.linha < q.linha""",
    ) == [(1,)]

    # Padronização: "m3" e "m³" viram uma unidade só e o CPF some.
    assert consultar(
        config, "select distinct unidade from silver.silver_precos where produto = 'GNV'"
    ) == [("R$ / m³",)]
    assert consultar(
        config,
        """select distinct revenda from silver.silver_precos
           where revenda like '%DE TAL%' order by 1""",
    ) == [("BELTRANO DE TAL [CPF REMOVIDO]",), ("FULANO DE TAL [CPF REMOVIDO]",)]
    assert consultar(
        config, "select count(*) > 0 from silver.silver_precos where cnpj = '12ABC34501DE35'"
    ) == [(True,)]
    # A quarentena mostra o que a ANP publicou, com pontuação e tudo.
    assert consultar(
        config,
        """select cnpj, valor_venda from silver.quarentena_precos
           where motivo_principal in ('cnpj_invalido', 'preco_invalido') order by 1""",
    )[-1] == (
        " 11.111.111/0001-00",
        consultar(
            config,
            """select valor_venda from bronze.precos_brutos where cnpj = ' 11.111.111/0001-00'""",
        )[0][0],
    )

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

    # Agosto acaba numa segunda-feira: a última semana só tem um dia e fica fora das análises.
    assert consultar(
        config,
        """select min(semana_inicio)::varchar, max(semana_inicio)::varchar
           from gold.dim_tempo where semana_completa""",
    ) == [("2026-01-04", "2026-08-23")]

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
    linhas_julho = julho.read_bytes().splitlines(keepends=True)
    # O semestral revisa 20% dos preços de julho: é normal e não pode derrubar o build.
    revisadas = len(linhas_julho) // 5
    for i in range(1, revisadas + 1):
        campos = linhas_julho[i].split(b";")
        campos[12] = b"111,11"
        linhas_julho[i] = b";".join(campos)
    (fonte.pasta / semestral).write_bytes(b"".join(linhas_julho) + agosto)
    pagina = fonte.pasta / "index.html"
    link = f'<li><a href="{semestral}">2º semestre de 2026</a></li></ul>'
    pagina.write_text(pagina.read_text(encoding="utf-8").replace("</ul>", link), encoding="utf-8")
    ampliado = replace(
        config, periodo_inicio="2026-01", periodo_fim="2026-12", aceitar_lacunas=True
    )
    executar(ampliado)
    resumo = resumir(config)
    assert resumo["arquivos"] == 9
    assert resumo["linhas_silver"] == linhas
    assert resumo["motivos_quarentena"]["preco_conflitante"] == 1 + revisadas
    assert consultar(
        config,
        """select distinct a.tipo from silver.silver_precos s
           join bronze.arquivos a on a.arquivo_id = s.arquivo_id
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
    relatorios = tmp_path / "amostra" / "relatorios"
    primeira = json.loads((relatorios / "ultima_execucao.json").read_text(encoding="utf-8"))
    # Cada execução sobe a amostra em outra porta; mesmo assim nada pode ser recarregado.
    assert cli.main(["--amostra"]) == 0
    segunda = json.loads((relatorios / "ultima_execucao.json").read_text(encoding="utf-8"))
    assert (primeira["arquivos_novos"], segunda["arquivos_novos"]) == (8, 0)
    volateis = ("arquivos_novos", "bytes_baixados", "segundos")
    assert {k: v for k, v in primeira.items() if k not in volateis} == {
        k: v for k, v in segunda.items() if k not in volateis
    }
    assert cli.main(["consultas", "--amostra"]) == 0
    assert (relatorios / "ultima_execucao.json").exists()
    # A 03 exige 30 postos por bandeira, mais do que a amostra tem: só o cabeçalho é esperado.
    minimos = {"01_evolucao_semanal": 2, "02_etanol_ou_gasolina": 2, "03_premio_de_bandeira": 1}
    for nome, minimo in minimos.items():
        assert (relatorios / f"{nome}.csv").read_text(encoding="utf-8").count("\n") >= minimo


def test_cli_devolve_codigo_de_erro(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("ANP_DADOS", str(tmp_path))
    assert cli.main(["transformar"]) == 1
    assert "Execute a carga primeiro" in caplog.text
