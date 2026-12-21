"""Testes ocultos do Teste 1. O sistema nunca vê este arquivo.

Uso: python verificar.py <pasta_trabalho>
Imprime JSON com cada checagem e a fração aprovada.
"""
import json
import re
import sys
from pathlib import Path

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parents[3] / "src"))
from agentes.ambiente import Ambiente  # noqa: E402


def formatos(v: float) -> set[str]:
    """1234.5 -> {"1234.50", "1234,50", "1.234,50", "1,234.50"}"""
    inteiro, cent = f"{v:.2f}".split(".")
    milhar = f"{int(inteiro):,}"
    return {f"{inteiro}.{cent}", f"{inteiro},{cent}", f"{milhar.replace(',', '.')},{cent}", f"{milhar}.{cent}"}


def main(pasta: Path) -> dict:
    gab = json.loads((AQUI / "gabarito.json").read_text(encoding="utf-8"))
    checks = []

    def check(nome, ok, detalhe=""):
        checks.append({"nome": nome, "passou": bool(ok), "detalhe": detalhe})

    arquivos = [p for p in pasta.rglob("*") if p.is_file() and not any(x.startswith(".") or x == "__pycache__" for x in p.relative_to(pasta).parts)]
    relatorios = [p for p in arquivos if "relat" in p.name.lower() and p.suffix != ".py" and "test" not in p.name.lower()]
    check("relatorio_gerado", relatorios, ", ".join(str(p.relative_to(pasta)) for p in relatorios))
    texto = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in relatorios)
    texto_norm = re.sub(r"\s+", " ", texto)
    for t in gab["totais"]:
        achou = any(f in texto_norm for f in formatos(t["total"]))
        check(f"total {t['mes']} {t['categoria']}", achou, f"esperado {t['total']:.2f}")

    testes = [p for p in arquivos if re.match(r"test_.*\.py$|.*_test\.py$", p.name)]
    check("tem_testes_proprios", testes, ", ".join(p.name for p in testes))
    if testes:
        r = Ambiente(pasta, timeout_s=300).rodar_pytest([])
        check("testes_proprios_passam", r.codigo == 0, r.saida[-300:])
    else:
        check("testes_proprios_passam", False, "sem testes")

    guias = [p for p in arquivos if p.suffix.lower() in (".md", ".txt") and re.search(r"readme|guia|uso|leia", p.name, re.I)]
    check("guia_de_uso", any("python" in p.read_text(encoding="utf-8", errors="replace").lower() for p in guias), ", ".join(p.name for p in guias))

    passou = sum(c["passou"] for c in checks)
    return {"checks": checks, "passou": passou, "total": len(checks), "fracao": round(passou / len(checks), 3)}


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1])), ensure_ascii=False, indent=2))
