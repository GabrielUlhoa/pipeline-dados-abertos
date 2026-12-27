"""Descobre os arquivos publicados na página da ANP e escolhe os do período.

Os nomes dos arquivos não seguem um padrão ("02-cados-abertos-preco-...", arquivos sem
extensão), por isso o período vem do texto do link ("Novembro de 2026") e não da URL.
"""

import logging
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin

from anp_pipeline.erros import ErroCatalogo

log = logging.getLogger(__name__)

MESES = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]
GRUPOS_MENSAIS = ("gasolina-etanol", "diesel-gnv", "glp")
# Um arquivo semestral de automotivos equivale a dois grupos mensais.
GRUPOS_SEMESTRAIS = {"ca": ("gasolina-etanol", "diesel-gnv"), "glp": ("glp",)}


@dataclass(frozen=True, order=True)
class Arquivo:
    inicio: str  # AAAA-MM
    fim: str  # AAAA-MM
    tipo: str  # "semestral" ou "mensal"
    grupo: str
    url: str

    @property
    def referencia(self) -> str:
        if self.tipo == "mensal":
            return self.inicio
        return f"{self.inicio[:4]}-S{1 if self.inicio.endswith('01') else 2}"

    @property
    def arquivo_id(self) -> str:
        """Identidade estável: a ANP já renomeou links, então a URL não serve de chave."""
        return f"{self.tipo}/{self.grupo}/{self.referencia}"

    @property
    def nome(self) -> str:
        return self.url.rsplit("/", 1)[-1]


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._texto: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._texto = []

    def handle_data(self, data):
        if self._href:
            self._texto.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            self.links.append((self._href, " ".join("".join(self._texto).split())))
            self._href = None


def ler_catalogo(html: str, pagina_url: str) -> list[Arquivo]:
    """Extrai da página todos os arquivos semestrais e mensais."""
    leitor = _Links()
    leitor.feed(html)
    arquivos: dict[str, Arquivo] = {}
    for href, texto in leitor.links:
        url = urljoin(pagina_url, href)
        if "/shpc/dsas/" not in url and "/shpc/dsan/" not in url:
            continue
        arquivo = _interpretar(url, texto)
        if arquivo is None:
            log.warning("Link de dados não reconhecido, ignorado: %r -> %s", texto, url)
            continue
        if (anterior := arquivos.get(arquivo.arquivo_id)) and anterior.url != url:
            raise ErroCatalogo(
                f"Dois links para o mesmo período ({arquivo.arquivo_id}): {anterior.url} e {url}."
            )
        arquivos[arquivo.arquivo_id] = arquivo
    if not arquivos:
        raise ErroCatalogo(
            f"Nenhum arquivo de preços encontrado em {pagina_url}. "
            "A página da ANP provavelmente mudou de estrutura; revise catalogo.py."
        )
    return sorted(arquivos.values())


def _interpretar(url: str, texto: str) -> Arquivo | None:
    texto = texto.lower()
    if semestre := re.search(r"([12])\s*[º°o]?\s*semestre\s+de\s+(\d{4})", texto):
        grupo = re.search(r"/dsas/(ca|glp)/", url)
        if not grupo:
            return None
        ano = semestre[2]
        inicio, fim = ("01", "06") if semestre[1] == "1" else ("07", "12")
        return Arquivo(f"{ano}-{inicio}", f"{ano}-{fim}", "semestral", grupo[1], url)
    if mensal := re.search(rf"({'|'.join(MESES)})\s+de\s+(\d{{4}})", texto):
        nome = url.rsplit("/", 1)[-1].lower()
        grupo = next((g for g in GRUPOS_MENSAIS if g in nome), None)
        if grupo is None:
            return None
        mes = f"{mensal[2]}-{MESES.index(mensal[1]) + 1:02d}"
        return Arquivo(mes, mes, "mensal", grupo, url)
    return None


def somar_meses(mes: str, quantidade: int) -> str:
    total = int(mes[:4]) * 12 + int(mes[5:]) - 1 + quantidade
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def definir_periodo(
    catalogo: list[Arquivo], meses: int, inicio: str | None = None, fim: str | None = None
) -> tuple[str, str]:
    """Período pedido ou, por padrão, os últimos `meses` completos em todos os grupos."""
    if fim is None:
        ultimos = []
        for grupo in GRUPOS_MENSAIS:
            publicados = [a.fim for a in catalogo if grupo in _grupos_mensais(a)]
            if not publicados:
                raise ErroCatalogo(f"Nenhum arquivo do grupo {grupo!r} no catálogo da ANP.")
            ultimos.append(max(publicados))
        fim = min(ultimos)
    inicio = inicio or somar_meses(fim, -(meses - 1))
    if inicio > fim:
        raise ErroCatalogo(f"Período inválido: início {inicio} é posterior ao fim {fim}.")
    return inicio, fim


def selecionar(
    catalogo: list[Arquivo], inicio: str, fim: str, aceitar_lacunas: bool = False
) -> list[Arquivo]:
    """Menor conjunto de arquivos que cobre o período, sem baixar o mesmo dado duas vezes.

    Usa o semestral quando o semestre inteiro está no período; nas pontas usa os mensais.
    Se um mensal não existe (antes de 2023), recorre ao semestral que contém o mês.
    """
    semestrais = {(a.grupo, a.inicio): a for a in catalogo if a.tipo == "semestral"}
    mensais = {(a.grupo, a.inicio): a for a in catalogo if a.tipo == "mensal"}
    escolhidos: set[Arquivo] = set()
    faltantes: list[str] = []
    mes = inicio
    while mes <= fim:
        comeco = f"{mes[:4]}-{'01' if mes[5:] <= '06' else '07'}"
        for grupo_semestral, grupos in GRUPOS_SEMESTRAIS.items():
            semestral = semestrais.get((grupo_semestral, comeco))
            if semestral and inicio <= semestral.inicio and semestral.fim <= fim:
                escolhidos.add(semestral)
                continue
            for grupo in grupos:
                arquivo = mensais.get((grupo, mes)) or semestral
                if arquivo:
                    escolhidos.add(arquivo)
                else:
                    faltantes.append(f"{grupo} {mes}")
        mes = somar_meses(mes, 1)
    if not escolhidos:
        raise ErroCatalogo(f"A ANP não publica arquivos para o período {inicio} a {fim}.")
    if faltantes:
        lista = ", ".join(faltantes)
        if not aceitar_lacunas:
            raise ErroCatalogo(
                f"Sem arquivo publicado para: {lista}. Verifique a página da ANP; para seguir "
                "mesmo assim, defina ANP_ACEITAR_LACUNAS=sim."
            )
        log.warning("Seguindo sem arquivo publicado para: %s", lista)
    return sorted(escolhidos)


def _grupos_mensais(arquivo: Arquivo) -> tuple[str, ...]:
    if arquivo.tipo == "semestral":
        return GRUPOS_SEMESTRAIS[arquivo.grupo]
    return (arquivo.grupo,)
