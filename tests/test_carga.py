import pytest

from anp_pipeline.bronze import ingerir, versoes_vigentes
from anp_pipeline.carga import carregar, conectar
from anp_pipeline.erros import ErroEsquema, ErroPipeline

GLP_AGOSTO = "shpc/dsan/2026/08-dados-abertos-precos-2026-08-glp.csv"
GASOLINA_JULHO = "shpc/dsan/2026/07-dados-abertos-precos-gasolina-etanol.csv"


def consultar(config, sql):
    with conectar(config, somente_leitura=True) as con:
        return con.execute(sql).fetchall()


def editar(fonte, transformar, caminho=GLP_AGOSTO):
    arquivo = fonte.pasta / caminho
    texto = arquivo.read_bytes().decode("utf-8-sig")
    arquivo.write_bytes(transformar(texto).encode("utf-8-sig"))


def test_carga_e_incremental_e_idempotente(config, fonte):
    ingerir(config)
    assert carregar(config) == 8
    total = "select count(*), count(distinct (arquivo_url, linha)) from bronze.precos_brutos"
    antes = consultar(config, total)
    assert antes[0][0] == antes[0][1] > 0
    assert carregar(config) == 0
    assert consultar(config, total) == antes

    # Arquivo revisado: só ele é recarregado, e a versão antiga sai da tabela.
    editar(fonte, lambda t: t + t.splitlines(keepends=True)[-1])
    ingerir(config)
    assert carregar(config) == 1
    assert consultar(config, total)[0][0] == antes[0][0] + 1


def test_encoding_e_detectado_por_arquivo(config, fonte):
    ingerir(config)
    carregar(config)
    encodings = dict(consultar(config, "select url, encoding from bronze.arquivos"))
    assert encodings[fonte.url(GASOLINA_JULHO)] == "cp1252"
    assert encodings[fonte.url(GLP_AGOSTO)] == "utf-8-sig"
    nomes = consultar(
        config,
        f"""select distinct revenda like '%FICTÍCIO%' or revenda like 'FULANO%'
            from bronze.precos_brutos where arquivo_url = '{fonte.url(GASOLINA_JULHO)}'""",
    )
    assert nomes == [(True,)]


def test_numero_da_linha_corresponde_ao_original(config, fonte):
    ingerir(config)
    carregar(config)
    original = (fonte.pasta / GLP_AGOSTO).read_text(encoding="utf-8-sig").splitlines()
    for linha, preco, cnpj in consultar(
        config,
        f"""select linha, valor_venda, cnpj from bronze.precos_brutos
            where arquivo_url = '{fonte.url(GLP_AGOSTO)}'""",
    ):
        campos = original[linha - 1].split(";")
        assert (campos[12], campos[4]) == (preco, cnpj)


@pytest.mark.parametrize(
    ("transformar", "mensagem"),
    [
        (lambda t: t.replace("Valor de Venda", "Preco", 1), r"faltando: \['Valor de Venda'\]"),
        (lambda t: t.replace("Bandeira", "Bandeira;Extra", 1), r"inesperadas: \['Extra'\]"),
        (lambda t: "<html><body>Em manutenção</body></html>", "esquema da fonte mudou"),
        (lambda t: t + "SP;linha;truncada\r\n", "fora do layout de 16 colunas"),
        (lambda t: t.splitlines(keepends=True)[0], "só tem cabeçalho"),
    ],
)
def test_mudanca_de_esquema_falha_com_mensagem_clara(config, fonte, transformar, mensagem):
    editar(fonte, transformar)
    ingerir(config)
    with pytest.raises(ErroEsquema, match=mensagem):
        carregar(config)
    carregados = consultar(config, "select url from bronze.arquivos")
    assert (fonte.url(GLP_AGOSTO),) not in carregados
    orfas = consultar(
        config,
        """select count(*) from bronze.precos_brutos
           where arquivo_url not in (select url from bronze.arquivos)""",
    )
    assert orfas == [(0,)]


def test_ordem_e_separador_diferentes_sao_aceitos(config, fonte):
    def reordenar(texto):
        linhas = [linha.split(";") for linha in texto.splitlines()]
        return "\r\n".join("\t".join(reversed(linha)) for linha in linhas) + "\r\n"

    ingerir(config)
    carregar(config)
    sql = f"""select * from bronze.precos_brutos
              where arquivo_url = '{fonte.url(GLP_AGOSTO)}' order by linha"""
    antes = consultar(config, sql)
    editar(fonte, reordenar)
    ingerir(config, forcar=True)
    assert carregar(config) == 1
    assert consultar(config, sql) == antes


def test_original_adulterado_e_recusado(config, fonte):
    ingerir(config)
    versao = versoes_vigentes(config.bronze)[fonte.url(GLP_AGOSTO)]
    with (config.bronze / versao.caminho).open("ab") as arquivo:
        arquivo.write(b"x")
    with pytest.raises(ErroPipeline, match="não confere com o hash"):
        carregar(config)


def test_bronze_vazia_falha(config):
    with pytest.raises(ErroPipeline, match="bronze está vazia"):
        carregar(config)
