"""Gera os gráficos do README a partir dos CSVs das consultas de negócio.

Uso: anp-pipeline consultas && python scripts/gerar_imagens.py
"""

import csv
from collections import defaultdict
from datetime import date

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle

from anp_pipeline.config import RAIZ, Config

SAIDA = RAIZ / "docs" / "img"
FONTES = RAIZ / "scripts" / "fontes"

# Estilo "Ouro e lápis": painel de marfim com filete duplo de ouro sobre pergaminho.
MARFIM, PERGAMINHO = "#F3EAD6", "#E6D9BC"
TINTA, SEPIA = "#2B2118", "#5A4A3A"
LAPIS, CARMIM, SIENA = "#2F4C8A", "#8E1E17", "#9E794E"
OURO, OURO_VELHO = "#C09553", "#A37426"
FONTE = "Fonte: ANP, Série Histórica de Preços de Combustíveis. Elaboração própria."

LARGURA = 9.0  # polegadas, como as demais medidas do quadro
MARGEM, FAIXA = 0.16, 0.16
CABECALHO, RODAPE = 1.45, 0.62

for arquivo_fonte in sorted(FONTES.glob("*.ttf")):
    font_manager.fontManager.addfont(arquivo_fonte)

plt.rcParams.update(
    {
        "font.family": "EB Garamond",
        "font.size": 13,
        "font.weight": 500,
        "xtick.labelsize": 12,
        "ytick.alignment": "center",
        "text.color": TINTA,
        "xtick.color": SEPIA,
        "ytick.color": TINTA,
        "axes.edgecolor": OURO_VELHO,
        "axes.facecolor": "none",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
    }
)


def ler(nome: str) -> list[dict[str, str]]:
    with (Config.do_ambiente().relatorios / f"{nome}.csv").open(encoding="utf-8") as arquivo:
        return list(csv.DictReader(arquivo))


def reais(valor: float, casas: int = 2) -> str:
    sinal = "-" if valor < 0 else ""
    return f"{sinal}R$ {abs(valor):.{casas}f}".replace(".", ",")


def faixa_puncionada(figura, altura: float) -> None:
    """Pontos batidos no ouro, no topo do painel."""
    faixa = figura.add_axes(
        (MARGEM / LARGURA, 1 - (MARGEM + FAIXA) / altura, 1 - 2 * MARGEM / LARGURA, FAIXA / altura)
    )
    comprimento = LARGURA - 2 * MARGEM
    faixa.set(xlim=(0, comprimento), ylim=(0, FAIXA), xticks=[], yticks=[], facecolor=OURO)
    for lado in faixa.spines.values():
        lado.set(visible=True, color=TINTA, linewidth=0.8)
    quantidade = round(comprimento / FAIXA)
    passo = comprimento / quantidade
    centros = [(i + 0.5) * passo for i in range(quantidade)]
    meio = [FAIXA / 2] * quantidade
    faixa.scatter(centros, meio, s=16, facecolors="none", edgecolors=OURO_VELHO, linewidths=0.9)
    faixa.scatter(centros, meio, s=1.5, color=OURO_VELHO, linewidths=0)
    cantos = [i * passo for i in range(1, quantidade)]
    for y in (0.02, FAIXA - 0.02):
        faixa.scatter(cantos, [y] * len(cantos), s=2.5, color=MARFIM, linewidths=0)


def quadro(altura_grafico: float, esquerda: float, direita: float, texto: str, subtitulo: str):
    """Cria o painel emoldurado e devolve a figura e o eixo do gráfico."""
    altura = CABECALHO + altura_grafico + RODAPE
    figura = plt.figure(figsize=(LARGURA, altura), facecolor=PERGAMINHO)
    for recuo, cor, fundo in ((MARGEM, OURO_VELHO, MARFIM), (MARGEM + 0.05, OURO, "none")):
        figura.add_artist(
            Rectangle(
                (recuo / LARGURA, recuo / altura),
                1 - 2 * recuo / LARGURA,
                1 - 2 * recuo / altura,
                transform=figura.transFigure,
                facecolor=fundo,
                edgecolor=cor,
                linewidth=0.9,
                zorder=-1,
            )
        )
    faixa_puncionada(figura, altura)
    figura.text(
        0.5,
        1 - 0.68 / altura,
        texto,
        family="Cinzel",
        weight=600,
        fontsize=17,
        ha="center",
        va="center",
    )
    figura.text(
        0.5, 1 - 1.02 / altura, subtitulo, fontsize=12.5, color=SEPIA, ha="center", va="center"
    )
    figura.text(0.5, 0.38 / altura, FONTE, fontsize=10.5, color=SEPIA, ha="center", va="center")
    eixo = figura.add_axes(
        (
            esquerda / LARGURA,
            RODAPE / altura,
            1 - (esquerda + direita) / LARGURA,
            altura_grafico / altura,
        )
    )
    eixo.set_axisbelow(True)
    eixo.tick_params(length=0)
    return figura, eixo


def salvar(figura, nome: str) -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    figura.savefig(SAIDA / nome, dpi=130)
    plt.close(figura)
    print(SAIDA / nome)


def evolucao() -> None:
    series: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for linha in ler("01_evolucao_semanal"):
        dia = date.fromisoformat(linha["semana_inicio"])
        series[linha["produto"]].append((dia, float(linha["preco_mediano"])))
    figura, eixo = quadro(
        3.5,
        0.95,
        2.0,
        "Preço por litro, semana a semana",
        "Mediana entre os postos pesquisados no Brasil",
    )
    # Reserva a altura dos rótulos de data acima do rodapé.
    caixa = eixo.get_position()
    eixo.set_position((caixa.x0, caixa.y0 + 0.05, caixa.width, caixa.height - 0.05))
    cores = {"GASOLINA": LAPIS, "DIESEL S10": CARMIM, "ETANOL": OURO_VELHO}
    for produto, cor in cores.items():
        dias, precos = zip(*sorted(series[produto]), strict=True)
        eixo.plot(dias, precos, color=cor, linewidth=2)
        eixo.plot(dias[-1], precos[-1], "o", color=cor, markersize=7, markeredgecolor=MARFIM)
        rotulo = f"{produto.capitalize().replace('s10', 'S10')}  {reais(precos[-1])}"
        eixo.annotate(
            rotulo, (dias[-1], precos[-1]), (9, 0), textcoords="offset points", va="center"
        )
    eixo.set_ylim(0, 8)
    eixo.yaxis.set_major_formatter(lambda v, _: reais(v, 0))
    eixo.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
    eixo.xaxis.set_major_formatter(mdates.DateFormatter("%m/%Y"))
    eixo.grid(axis="y", color=PERGAMINHO)
    salvar(figura, "evolucao_semanal.png")


def etanol() -> None:
    por_uf: dict[str, list[bool]] = defaultdict(list)
    for linha in ler("02_etanol_ou_gasolina"):
        por_uf[linha["uf"]].append(linha["etanol_compensa"] == "true")
    itens = sorted((100 * sum(v) / len(v), len(v), uf) for uf, v in por_uf.items() if any(v))
    fora = sum(1 for v in por_uf.values() if not any(v))
    figura, eixo = quadro(
        0.36 * len(itens),
        0.95,
        2.3,
        "Onde o etanol compensa",
        "Municípios com 3 postos ou mais e etanol a até 70% da gasolina, últimas 4 semanas. "
        f"Em outras {fora} UFs, nenhum.",
    )
    eixo.barh([uf for *_, uf in itens], [p for p, *_ in itens], color=LAPIS, height=0.62)
    for posicao, (pct, total, _) in enumerate(itens):
        eixo.text(
            pct + 1,
            posicao,
            f"{pct:.0f}% de {total} município{'s' if total > 1 else ''}",
            va="center",
            fontsize=12,
        )
    eixo.set_xlim(0, 100)
    eixo.margins(y=0.01)
    eixo.xaxis.set_visible(False)
    eixo.spines["bottom"].set_visible(False)
    salvar(figura, "etanol_compensa.png")


def bandeiras() -> None:
    linhas = [li for li in ler("03_premio_de_bandeira") if li["produto"] == "GASOLINA"]
    itens = sorted((float(li["premio_medio_rs"]), li["bandeira"], li["postos"]) for li in linhas)
    figura, eixo = quadro(
        0.36 * len(itens),
        2.1,
        0.7,
        "Quanto a bandeira custa a mais na gasolina",
        "Diferença média por litro para o posto sem bandeira do mesmo município e semana, "
        "últimas 26 semanas",
    )
    nomes = [f"{b.capitalize()} ({n} postos)" for _, b, n in itens]
    valores = [v for v, *_ in itens]
    eixo.barh(nomes, valores, color=[LAPIS if v >= 0 else SIENA for v in valores], height=0.6)
    eixo.axvline(0, color=TINTA, linewidth=0.8)
    for posicao, valor in enumerate(valores):
        lado = 4 if valor >= 0 else -4
        eixo.annotate(
            reais(valor, 3),
            (valor, posicao),
            (lado, 0),
            textcoords="offset points",
            va="center",
            ha="left" if valor >= 0 else "right",
            fontsize=12,
        )
    folga = 0.18 * (max(valores) - min(0, *valores))
    eixo.set_xlim(min(0, *valores) - folga, max(valores) + folga)
    eixo.xaxis.set_visible(False)
    eixo.spines["bottom"].set_visible(False)
    salvar(figura, "premio_bandeira.png")


if __name__ == "__main__":
    evolucao()
    etanol()
    bandeiras()
