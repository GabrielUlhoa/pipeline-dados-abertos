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

from anp_pipeline.config import RAIZ, Config

SAIDA = RAIZ / "docs" / "img"
AZUL, LARANJA, VERDE = "#257de0", "#f47230", "#00b894"
TEXTO, TEXTO_2, GRADE, CINZA = "#191919", "#666666", "#e6e6e6", "#b8b8b8"
FONTE = "Fonte: ANP, Série Histórica de Preços de Combustíveis. Elaboração própria."

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "text.color": TEXTO,
        "xtick.color": TEXTO_2,
        "ytick.color": TEXTO_2,
        "axes.edgecolor": GRADE,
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


def titulo(figura, texto: str, subtitulo: str) -> None:
    figura.text(0.02, 0.96, texto, fontsize=13, fontweight="bold", va="top")
    figura.text(0.02, 0.89, subtitulo, fontsize=9.5, color=TEXTO_2, va="top")
    figura.text(0.02, 0.015, FONTE, fontsize=8, color=TEXTO_2)


def salvar(figura, nome: str) -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    figura.savefig(SAIDA / nome, dpi=130, facecolor="white")
    plt.close(figura)
    print(SAIDA / nome)


def evolucao() -> None:
    series: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for linha in ler("01_evolucao_semanal"):
        dia = date.fromisoformat(linha["semana_inicio"])
        series[linha["produto"]].append((dia, float(linha["preco_mediano"])))
    figura, eixo = plt.subplots(figsize=(9, 4.8))
    figura.subplots_adjust(left=0.08, right=0.8, top=0.79, bottom=0.13)
    cores = {"GASOLINA": AZUL, "DIESEL S10": LARANJA, "ETANOL": VERDE}
    for produto, cor in cores.items():
        dias, precos = zip(*sorted(series[produto]), strict=True)
        eixo.plot(dias, precos, color=cor, linewidth=2)
        eixo.plot(dias[-1], precos[-1], "o", color=cor, markersize=7, markeredgecolor="white")
        rotulo = f"{produto.capitalize().replace('s10', 'S10')}  {reais(precos[-1])}"
        eixo.annotate(
            rotulo, (dias[-1], precos[-1]), (9, 0), textcoords="offset points", va="center"
        )
    eixo.set_ylim(0, 8)
    eixo.yaxis.set_major_formatter(lambda v, _: reais(v, 0))
    eixo.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
    eixo.xaxis.set_major_formatter(mdates.DateFormatter("%m/%Y"))
    eixo.grid(axis="y", color=GRADE)
    eixo.set_axisbelow(True)
    eixo.tick_params(length=0)
    titulo(
        figura, "Preço por litro, semana a semana", "Mediana entre os postos pesquisados no Brasil"
    )
    salvar(figura, "evolucao_semanal.png")


def etanol() -> None:
    por_uf: dict[str, list[bool]] = defaultdict(list)
    for linha in ler("02_etanol_ou_gasolina"):
        por_uf[linha["uf"]].append(linha["etanol_compensa"] == "true")
    itens = sorted((100 * sum(v) / len(v), len(v), uf) for uf, v in por_uf.items() if any(v))
    figura, eixo = plt.subplots(figsize=(9, 1.9 + 0.36 * len(itens)))
    altura = figura.get_figheight()
    figura.subplots_adjust(left=0.07, right=0.8, top=1 - 0.95 / altura, bottom=0.45 / altura)
    eixo.barh([uf for *_, uf in itens], [p for p, *_ in itens], color=AZUL, height=0.62)
    for posicao, (pct, total, _) in enumerate(itens):
        eixo.text(
            pct + 1,
            posicao,
            f"{pct:.0f}% de {total} município{'s' if total > 1 else ''}",
            va="center",
            fontsize=9,
        )
    eixo.set_xlim(0, 100)
    eixo.xaxis.set_visible(False)
    eixo.spines["bottom"].set_visible(False)
    eixo.tick_params(length=0)
    fora = sum(1 for v in por_uf.values() if not any(v))
    figura.text(
        0.02, 1 - 0.18 / altura, "Onde o etanol compensa", fontsize=13, fontweight="bold", va="top"
    )
    figura.text(
        0.02,
        1 - 0.5 / altura,
        "Municípios com 3 postos ou mais e etanol a até 70% da gasolina, últimas 4 semanas. "
        f"Em outras {fora} UFs, nenhum.",
        fontsize=9.5,
        color=TEXTO_2,
        va="top",
    )
    figura.text(0.02, 0.1 / altura, FONTE, fontsize=8, color=TEXTO_2)
    salvar(figura, "etanol_compensa.png")


def bandeiras() -> None:
    linhas = [li for li in ler("03_premio_de_bandeira") if li["produto"] == "GASOLINA"]
    itens = sorted((float(li["premio_medio_rs"]), li["bandeira"], li["postos"]) for li in linhas)
    figura, eixo = plt.subplots(figsize=(9, 4.2))
    figura.subplots_adjust(left=0.19, right=0.94, top=0.78, bottom=0.1)
    nomes = [f"{b.capitalize()} ({n} postos)" for _, b, n in itens]
    valores = [v for v, *_ in itens]
    eixo.barh(nomes, valores, color=[AZUL if v >= 0 else CINZA for v in valores], height=0.6)
    eixo.axvline(0, color=TEXTO_2, linewidth=0.8)
    for posicao, valor in enumerate(valores):
        lado = 4 if valor >= 0 else -4
        eixo.annotate(
            reais(valor, 3),
            (valor, posicao),
            (lado, 0),
            textcoords="offset points",
            va="center",
            ha="left" if valor >= 0 else "right",
            fontsize=9,
        )
    folga = 0.18 * (max(valores) - min(0, *valores))
    eixo.set_xlim(min(0, *valores) - folga, max(valores) + folga)
    eixo.xaxis.set_visible(False)
    eixo.spines["bottom"].set_visible(False)
    eixo.tick_params(length=0)
    titulo(
        figura,
        "Quanto a bandeira custa a mais no litro da gasolina",
        "Diferença média para o posto sem bandeira do mesmo município e semana, últimas 26 semanas",
    )
    salvar(figura, "premio_bandeira.png")


if __name__ == "__main__":
    evolucao()
    etanol()
    bandeiras()
