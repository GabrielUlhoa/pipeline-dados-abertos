import hashlib
import json
import threading

import pytest

from anp_pipeline.bronze import ingerir, versoes_vigentes
from anp_pipeline.config import Config
from anp_pipeline.erros import ErroDownload, ErroPipeline
from anp_pipeline.http import Cliente

GLP_AGOSTO = "shpc/dsan/2026/08-dados-abertos-precos-2026-08-glp.csv"

ID_GLP_AGOSTO = "mensal/glp/2026-08"


def originais(config):
    return {p for p in config.bronze.rglob("*") if p.is_file() and p.suffix != ".json"}


def test_bronze_guarda_original_url_data_e_hash(config, fonte):
    resultado = ingerir(config)
    assert (resultado.novos, resultado.inalterados) == (8, 0)
    versao = versoes_vigentes(config.bronze)[ID_GLP_AGOSTO]
    conteudo = (config.bronze / versao.caminho).read_bytes()
    assert conteudo == (fonte.pasta / GLP_AGOSTO).read_bytes()
    assert versao.sha256 == hashlib.sha256(conteudo).hexdigest()
    assert versao.coletado_em.endswith("+00:00")


@pytest.mark.parametrize("forcar", [False, True])
def test_segunda_ingestao_nao_grava_nada_novo(config, forcar):
    ingerir(config)
    antes = originais(config)
    resultado = ingerir(config, forcar=forcar)
    assert (resultado.novos, resultado.inalterados, resultado.bytes_baixados) == (0, 8, 0)
    assert originais(config) == antes


def test_revisao_da_fonte_vira_nova_versao_e_preserva_a_antiga(config, fonte):
    ingerir(config)
    antiga = versoes_vigentes(config.bronze)[ID_GLP_AGOSTO]
    original = (fonte.pasta / GLP_AGOSTO).read_bytes()
    (fonte.pasta / GLP_AGOSTO).write_bytes(original + original.splitlines(True)[-1])
    assert ingerir(config).novos == 1
    nova = versoes_vigentes(config.bronze)[ID_GLP_AGOSTO]
    assert nova.sha256 != antiga.sha256
    assert (config.bronze / antiga.caminho).exists()

    # A fonte desfaz a revisão: a versão antiga volta a valer, com a data original.
    (fonte.pasta / GLP_AGOSTO).write_bytes(original)
    ingerir(config)
    atual = versoes_vigentes(config.bronze)[ID_GLP_AGOSTO]
    assert (atual.sha256, atual.coletado_em) == (antiga.sha256, antiga.coletado_em)


def test_link_renomeado_continua_sendo_o_mesmo_arquivo(config, fonte):
    ingerir(config)
    novo = GLP_AGOSTO.replace("-glp.csv", "-glp-corrigido.csv")
    (fonte.pasta / GLP_AGOSTO).rename(fonte.pasta / novo)
    pagina = fonte.pasta / "index.html"
    pagina.write_text(pagina.read_text(encoding="utf-8").replace(GLP_AGOSTO, novo), "utf-8")
    assert ingerir(config).novos == 0
    vigentes = versoes_vigentes(config.bronze)
    assert len(vigentes) == 8
    assert vigentes[ID_GLP_AGOSTO].url == fonte.url(novo)


def test_mudanca_de_mesmo_tamanho_exige_forcar(config, fonte):
    ingerir(config)
    alvo = fonte.pasta / GLP_AGOSTO
    alvo.write_bytes(alvo.read_bytes().replace(b"GLP", b"GLX", 1))
    assert ingerir(config).novos == 0
    assert ingerir(config, forcar=True).novos == 1


def test_falhas_temporarias_sao_repetidas(config, fonte):
    fonte.falhas[f"/{GLP_AGOSTO}"] = [503, "incompleto"]
    assert ingerir(config).novos == 8
    assert fonte.pedidos.count(f"/{GLP_AGOSTO}") == 3


def test_timeout_e_repetido(config, fonte, tmp_path):
    liberar = threading.Event()
    fonte.falhas[f"/{GLP_AGOSTO}"] = [liberar]
    rapido = Config(timeout_leitura=0.3, tentativas=2, espera_base=0.01)
    baixado = Cliente(rapido).baixar(fonte.url(GLP_AGOSTO), tmp_path / "x", None)
    liberar.set()
    assert baixado is not None
    assert fonte.pedidos.count(f"/{GLP_AGOSTO}") == 2


def test_erro_definitivo_nao_e_repetido(config, fonte, tmp_path):
    with pytest.raises(ErroDownload, match="HTTP 404"):
        Cliente(config).baixar(fonte.url("nao-existe.csv"), tmp_path / "x", None)
    assert fonte.pedidos == ["/nao-existe.csv"]


def test_falha_persistente_preserva_o_que_ja_baixou(config, fonte):
    fonte.falhas[f"/{GLP_AGOSTO}"] = [500] * 3
    with pytest.raises(ErroDownload, match="1 de 8 arquivos falharam"):
        ingerir(config)
    assert len(originais(config)) == 7
    assert not list(config.bronze.rglob("*.parcial"))
    resultado = ingerir(config)
    assert (resultado.novos, resultado.inalterados) == (1, 7)


def test_metadados_sao_json_legivel(config):
    ingerir(config)
    meta = json.loads(next(config.bronze.rglob("*.json")).read_text(encoding="utf-8"))
    assert {"url", "sha256", "coletado_em", "bytes"} <= meta.keys()


def test_configuracao_por_ambiente():
    config = Config.do_ambiente({"ANP_MESES": "6", "ANP_PERIODO_FIM": "2025-12"})
    assert (config.meses, config.periodo_fim) == (6, "2025-12")
    with pytest.raises(ErroPipeline, match="ANP_PERIODO_FIM"):
        Config.do_ambiente({"ANP_PERIODO_FIM": "12/2025"})
    with pytest.raises(ErroPipeline, match="ANP_MESES"):
        Config.do_ambiente({"ANP_MESES": "0"})
