"""Teste do Revisor com erros plantados (passo 4 da ordem de construção).

Meta: o Revisor acha pelo menos 8 de 10 erros plantados. Cada caso tem um erro conhecido;
conta como achado quando algum problema apontado (de qualquer gravidade) menciona uma
das palavras-chave do erro. Usa o Claude Code com o login do seu plano.

Uso: python avaliacao/revisor.py            (ou: python avaliacao/revisor.py api)
"""
from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from agentes.fases import ESQUEMA_REVISAO, SISTEMA_REVISOR  # noqa: E402

CASOS = json.loads((RAIZ / "avaliacao" / "revisor_plantados.json").read_text(encoding="utf-8"))


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def mensagem(caso: dict) -> str:
    arquivos = "\n\n".join(f"### {n}\n```\n{c}\n```" for n, c in caso["arquivos"].items())
    return (
        f"Objetivo: {caso['objetivo']}\nDefinição de pronto:\n- " + "\n- ".join(caso["definicao_de_pronto"])
        + f"\n\nEntrega (arquivos produzidos):\n{arquivos}\n\nEvidência dos testes: {caso['evidencia']}"
    )


def achou(caso: dict, revisao: dict) -> bool:
    texto = _norm(" ".join(p["descricao"] + " " + p["evidencia"] + " " + p["correcao"] for p in revisao.get("problemas", [])))
    return any(_norm(k) in texto for k in caso["palavras_chave"])


def rodar(modelo) -> dict:
    resultados = []
    for caso in CASOS:
        r = modelo.responder(fase="revisor", sistema=SISTEMA_REVISOR, mensagens=[{"role": "user", "content": mensagem(caso)}], esquema=ESQUEMA_REVISAO)
        rev = r.json()
        resultados.append({"id": caso["id"], "erro_plantado": caso["erro_plantado"], "achou": achou(caso, rev), "problemas": [p["descricao"] for p in rev.get("problemas", [])]})
    total = sum(r["achou"] for r in resultados)
    return {"achados": total, "total": len(CASOS), "aprovado": total >= 8, "casos": resultados}


if __name__ == "__main__":
    from agentes.cli import _modelo

    motor = sys.argv[1] if len(sys.argv) > 1 else "claude-code"
    out = rodar(_modelo(motor, "claude-opus-5-5", "high"))
    for r in out["casos"]:
        print(f"{'OK ' if r['achou'] else 'NÃO'} caso {r['id']}: {r['erro_plantado']}")
    print(f"\nRevisor achou {out['achados']} de {out['total']} (meta: 8).")
    destino = RAIZ / "avaliacao" / "resultados" / "revisor.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
