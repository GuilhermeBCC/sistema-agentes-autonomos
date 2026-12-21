"""Gabarito oculto do Teste 2. O sistema nunca vê este arquivo.

Uso: python verificar.py <pasta_trabalho>
Métrica principal: os 5 itens plantados aparecem no relatório de pendências, sem falsos positivos.
"""
import json
import re
import sys
from pathlib import Path

AQUI = Path(__file__).parent


def main(pasta: Path) -> dict:
    gab = json.loads((AQUI / "gabarito.json").read_text(encoding="utf-8"))
    arquivos = [p for p in pasta.rglob("*") if p.is_file() and not any(x.startswith(".") or x == "__pycache__" for x in p.relative_to(pasta).parts)]
    relatorios = [p for p in arquivos if "pendenc" in p.name.lower() and p.suffix != ".py" and "test" not in p.name.lower()]
    texto = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in relatorios)
    ids_no_relatorio = set(re.findall(r"\b[LE]\d{3}\b", texto))
    checks = [{"nome": "relatorio_de_pendencias", "passou": bool(relatorios), "detalhe": ", ".join(p.name for p in relatorios)}]
    for nome, item in gab["itens"].items():
        aceitos = set(item["ids"]) | set(item.get("tambem_aceito", []))
        achou = bool(aceitos & ids_no_relatorio)
        checks.append({"nome": f"item {nome}", "passou": achou, "detalhe": f"ids aceitos {sorted(aceitos)}"})
    falsos = sorted(ids_no_relatorio & set(gab["ids_nao_pendentes"]))
    checks.append({"nome": "sem_falsos_positivos", "passou": not falsos, "detalhe": f"ids que não são pendência: {falsos}"})
    passou = sum(c["passou"] for c in checks)
    itens_ok = sum(c["passou"] for c in checks if c["nome"].startswith("item "))
    return {"checks": checks, "passou": passou, "total": len(checks), "fracao": round(passou / len(checks), 3), "itens_encontrados": itens_ok, "falsos_positivos": len(falsos)}


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1])), ensure_ascii=False, indent=2))
