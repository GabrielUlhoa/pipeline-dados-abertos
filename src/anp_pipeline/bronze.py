"""Bronze em disco: arquivos originais, imutáveis, com URL, data de coleta e hash.

Cada versão de um arquivo fica em bronze/<tipo>/<grupo>/<referência>/<sha>__<nome>, ao lado
de um .json de metadados. Uma revisão publicada pela ANP vira um arquivo novo; nada é
sobrescrito. A versão vigente de um período é a verificada por último, mesmo que a URL mude.
"""

import json
import logging
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from anp_pipeline.catalogo import Arquivo, definir_periodo, ler_catalogo, selecionar
from anp_pipeline.config import Config
from anp_pipeline.erros import ErroDownload
from anp_pipeline.http import Cliente

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Versao:
    url: str
    tipo: str
    grupo: str
    referencia: str
    inicio: str
    fim: str
    sha256: str
    bytes: int
    coletado_em: str
    verificado_em: str
    caminho: str  # relativo à pasta bronze

    @property
    def arquivo_id(self) -> str:
        return f"{self.tipo}/{self.grupo}/{self.referencia}"


@dataclass(frozen=True)
class ResultadoIngestao:
    periodo: tuple[str, str]
    novos: int
    inalterados: int
    bytes_baixados: int


def versoes_vigentes(pasta: Path) -> dict[str, Versao]:
    vigentes: dict[str, Versao] = {}
    for meta in sorted(pasta.glob("*/*/*/*.json")):
        versao = Versao(**json.loads(meta.read_text(encoding="utf-8")))
        atual = vigentes.get(versao.arquivo_id)
        if atual is None or versao.verificado_em > atual.verificado_em:
            vigentes[versao.arquivo_id] = versao
    return vigentes


def ingerir(config: Config, forcar: bool = False) -> ResultadoIngestao:
    """Baixa o que é novo ou mudou no período. Rodar de novo não duplica nada."""
    cliente = Cliente(config)
    catalogo = ler_catalogo(cliente.texto(config.pagina_url), config.pagina_url)
    periodo = definir_periodo(catalogo, config.meses, config.periodo_inicio, config.periodo_fim)
    arquivos = selecionar(catalogo, *periodo, config.aceitar_lacunas)
    log.info(
        "Catálogo com %d arquivos; período %s a %s usa %d", len(catalogo), *periodo, len(arquivos)
    )
    conhecidas = versoes_vigentes(config.bronze)

    def tarefa(arquivo: Arquivo) -> int | ErroDownload:
        try:
            return _coletar(
                cliente, config.bronze, arquivo, conhecidas.get(arquivo.arquivo_id), forcar
            )
        except ErroDownload as erro:
            log.error("%s", erro)
            return erro

    with ThreadPoolExecutor(config.downloads_paralelos) as executor:
        resultados = list(executor.map(tarefa, arquivos))
    falhas = [r for r in resultados if isinstance(r, ErroDownload)]
    if falhas:
        # Os downloads concluídos ficam na bronze; a próxima execução continua daí.
        raise ErroDownload(
            f"{len(falhas)} de {len(arquivos)} arquivos falharam. Primeiro erro: {falhas[0]}"
        )
    tamanhos = [r for r in resultados if isinstance(r, int)]
    novos = sum(1 for t in tamanhos if t)
    return ResultadoIngestao(periodo, novos, len(arquivos) - novos, sum(tamanhos))


def _coletar(
    cliente: Cliente, pasta: Path, arquivo: Arquivo, conhecida: Versao | None, forcar: bool
) -> int:
    """Devolve os bytes de conteúdo novo gravados (0 se nada mudou)."""
    agora = datetime.now(UTC).isoformat(timespec="microseconds")
    if conhecida and not (pasta / conhecida.caminho).exists():
        conhecida = None
    diretorio = pasta / arquivo.tipo / arquivo.grupo / arquivo.referencia
    diretorio.mkdir(parents=True, exist_ok=True)
    temporario = diretorio / f".{uuid.uuid4().hex}.parcial"
    try:
        mesma_url = conhecida is not None and conhecida.url == arquivo.url
        tamanho = conhecida.bytes if conhecida and mesma_url and not forcar else None
        baixado = cliente.baixar(arquivo.url, temporario, tamanho)
        if conhecida and (baixado is None or baixado.sha256 == conhecida.sha256):
            _gravar_meta(pasta, replace(conhecida, url=arquivo.url, verificado_em=agora))
            log.info("Sem mudança: %s %s", arquivo.referencia, arquivo.nome)
            return 0
        assert baixado is not None
        destino = diretorio / f"{baixado.sha256[:12]}__{arquivo.nome}"
        # Se a fonte voltar a uma versão antiga, a data da primeira coleta é preservada.
        meta = destino.with_name(destino.name + ".json")
        coletado_em = agora
        if meta.exists():
            coletado_em = json.loads(meta.read_text(encoding="utf-8"))["coletado_em"]
        os.replace(temporario, destino)
        _gravar_meta(
            pasta,
            Versao(
                url=arquivo.url,
                tipo=arquivo.tipo,
                grupo=arquivo.grupo,
                referencia=arquivo.referencia,
                inicio=arquivo.inicio,
                fim=arquivo.fim,
                sha256=baixado.sha256,
                bytes=baixado.bytes,
                coletado_em=coletado_em,
                verificado_em=agora,
                caminho=destino.relative_to(pasta).as_posix(),
            ),
        )
        log.info("Baixado: %s %s (%d bytes)", arquivo.referencia, arquivo.nome, baixado.bytes)
        return baixado.bytes
    finally:
        temporario.unlink(missing_ok=True)


def _gravar_meta(pasta: Path, versao: Versao) -> None:
    destino = pasta / f"{versao.caminho}.json"
    temporario = destino.with_name(f".{destino.name}.tmp")
    temporario.write_text(
        json.dumps(asdict(versao), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(temporario, destino)
