"""Relatório mensal de despesas por categoria (solução de referência usada nos testes da avaliação)."""
import argparse
import csv
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal


def chave(cat):
    return "".join(c for c in unicodedata.normalize("NFD", cat.strip().lower()) if unicodedata.category(c) != "Mn")


def data(txt):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(txt.strip(), fmt)
        except ValueError:
            pass
    raise ValueError(f"data inválida: {txt}")


def valor(txt):
    return Decimal(txt.strip().replace(".", "").replace(",", "."))


def agregar(linhas):
    grafias = defaultdict(Counter)
    totais = defaultdict(Decimal)
    for l in linhas:
        if not any((v or "").strip() for v in l.values()):
            continue
        k = chave(l["categoria"])
        grafias[k][l["categoria"].strip()] += 1
        totais[(data(l["data"]).strftime("%Y-%m"), k)] += valor(l["valor"])
    nome = {k: max(c, key=lambda g: (c[g], g != g.lower())) for k, c in grafias.items()}
    return {(m, nome[k]): v for (m, k), v in totais.items()}


def br(v):
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("arquivo")
    ap.add_argument("--saida", default="relatorio_mensal.md")
    a = ap.parse_args(argv)
    try:
        with open(a.arquivo, encoding="utf-8") as f:
            totais = agregar(csv.DictReader(f))
    except FileNotFoundError:
        print(f"arquivo não encontrado: {a.arquivo}", file=sys.stderr)
        return 1
    linhas = ["# Relatório mensal por categoria", ""]
    for mes in sorted({m for m, _ in totais}):
        linhas += [f"## {mes}", "", "| Categoria | Total (R$) |", "|---|---|"]
        linhas += [f"| {c} | {br(v)} |" for (m, c), v in sorted(totais.items()) if m == mes]
        linhas.append("")
    open(a.saida, "w", encoding="utf-8").write("\n".join(linhas))
    print(f"relatório gerado em {a.saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
