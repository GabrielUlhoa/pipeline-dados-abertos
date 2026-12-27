import functools
import shutil
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from anp_pipeline.config import RAIZ, Config

AMOSTRA = RAIZ / "sample_data"


class ServidorFalso(ThreadingHTTPServer):
    """Serve uma pasta e permite programar falhas por caminho."""

    def __init__(self, pasta: Path) -> None:
        super().__init__(("127.0.0.1", 0), functools.partial(_Tratador, directory=str(pasta)))
        self.pasta = pasta
        self.falhas: dict[str, list] = {}
        self.pedidos: list[str] = []

    def url(self, caminho: str) -> str:
        return f"http://127.0.0.1:{self.server_port}/{caminho}"


class _Tratador(SimpleHTTPRequestHandler):
    def do_GET(self):
        self.server.pedidos.append(self.path)
        fila = self.server.falhas.get(self.path)
        acao = fila.pop(0) if fila else None
        if isinstance(acao, int):
            self.send_error(acao)
        elif acao == "incompleto":
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.write(b"so o comeco")
        elif acao is not None:
            acao.wait(5)  # evento: segura a resposta para provocar timeout
        else:
            super().do_GET()

    def log_message(self, *_):
        pass


@pytest.fixture
def servir():
    ativos = []

    def iniciar(pasta: Path) -> ServidorFalso:
        servidor = ServidorFalso(pasta)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        ativos.append(servidor)
        return servidor

    yield iniciar
    for servidor in ativos:
        servidor.shutdown()
        servidor.server_close()


@pytest.fixture
def fonte(tmp_path, servir) -> ServidorFalso:
    """Cópia editável da amostra, servida por HTTP."""
    shutil.copytree(AMOSTRA, tmp_path / "fonte")
    return servir(tmp_path / "fonte")


@pytest.fixture
def config(tmp_path, fonte) -> Config:
    return Config(
        pagina_url=fonte.url("index.html"),
        dados=tmp_path / "dados",
        meses=8,
        tentativas=3,
        espera_base=0.01,
        timeout_leitura=5,
        duckdb_memoria="1GB",
        duckdb_threads=2,
    )
