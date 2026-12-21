"""Conciliação de referência para testar o gabarito oculto (não é a solução do sistema)."""
import csv
from decimal import Decimal

TOL = Decimal("0.05")


def ler(nome, br):
    with open(nome, encoding="utf-8") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    for l in linhas:
        v = l["valor"].replace(".", "").replace(",", ".") if br else l["valor"]
        l["v"] = Decimal(v)
    return linhas


ext = ler("extrato_novembro_2026.csv", True)
raz = ler("razao_banco_novembro_2026.csv", False)
usados = set()
pend = []
vistos = {}
for r in raz:
    chave = (r["documento"], r["v"])
    if chave in vistos:
        pend.append(f"- {r['id']}: lançamento duplicado de {vistos[chave]} (documento {r['documento']})")
        continue
    vistos[chave] = r["id"]
    par = next((e for e in ext if e["id"] not in usados and abs(e["v"] - r["v"]) <= TOL), None)
    if par is None:
        pend.append(f"- {r['id']}: não compensado em novembro (em trânsito), R$ {abs(r['v'])}")
        continue
    usados.add(par["id"])
    if par["v"] != r["v"]:
        pend.append(f"- {r['id']} / {par['id']}: diferença de arredondamento de R$ {abs(par['v'] - r['v'])}, dentro da tolerância")
for e in ext:
    if e["id"] not in usados:
        if "TARIFA" in e["historico"]:
            pend.append(f"- {e['id']}: tarifa bancária sem lançamento no razão, R$ {abs(e['v'])}; ajuste a lançar")
        else:
            pend.append(f"- {e['id']}: crédito sem identificação, R$ {e['v']}; procurar o depositante com o banco")
open("pendencias_novembro.md", "w", encoding="utf-8").write("# Pendências\n\n" + "\n".join(pend) + "\n\nPreparado com auxílio de IA.\n")
