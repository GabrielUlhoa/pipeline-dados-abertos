"""Erros esperados do pipeline: a CLI mostra só a mensagem, sem traceback."""


class ErroPipeline(Exception):
    """Falha conhecida, com mensagem pronta para quem opera o pipeline."""


class ErroDownload(ErroPipeline):
    """A fonte não respondeu corretamente depois de todas as tentativas."""


class ErroCatalogo(ErroPipeline):
    """A página da ANP mudou ou não tem arquivos para o período pedido."""


class ErroEsquema(ErroPipeline):
    """O arquivo não segue o layout esperado."""
