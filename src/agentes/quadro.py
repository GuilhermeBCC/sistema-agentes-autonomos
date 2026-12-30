"""Quadro de estado: a memória de trabalho, que muda a cada passo.

O Registro é o histórico; o Quadro é o presente. Toda retomada parte dele.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ESTADO_INICIAL: dict[str, Any] = {
    "pedido": None,
    "fase": "briefing",
    "briefing": None,
    "respostas_humano": [],
    "plano": None,
    "etapas": {},  # id -> {"status": pendente|feita|falhou, "tentativas": n, "evidencia": {...}}
    "suposicoes": [],  # {"tema", "texto", "origem", "etapa"}
    "decisoes": [],  # {"texto", "origem"}
    "sinais": [],
    "intervencoes": [],
    "rascunhos": [],
    "revisoes": [],
    "replanejamentos": 0,
    "status_final": None,
}


class Quadro:
    def __init__(self, caminho: Path, dados: dict | None = None):
        self.caminho = Path(caminho)
        self.dados = dados if dados is not None else json.loads(json.dumps(ESTADO_INICIAL))

    @classmethod
    def carregar_ou_novo(cls, caminho: Path) -> "Quadro":
        caminho = Path(caminho)
        if caminho.exists():
            return cls(caminho, json.loads(caminho.read_text(encoding="utf-8")))
        return cls(caminho)

    def salvar(self) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.caminho.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.dados, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        tmp.replace(self.caminho)

    def __getitem__(self, chave: str) -> Any:
        return self.dados[chave]

    def __setitem__(self, chave: str, valor: Any) -> None:
        self.dados[chave] = valor
        self.salvar()

    def adicionar_suposicao(self, tema: str, texto: str, origem: str, etapa: str | None = None) -> None:
        chave = " ".join(texto.lower().split())
        if any(" ".join(s["texto"].lower().split()) == chave for s in self.dados["suposicoes"]):
            return  # a mesma escolha, repetida por outra fase, não vira outra linha
        self.dados["suposicoes"].append({"tema": tema, "texto": texto, "origem": origem, "etapa": etapa})
        self.salvar()

    def adicionar_decisao(self, texto: str, origem: str) -> None:
        self.dados["decisoes"].append({"texto": texto, "origem": origem})
        self.salvar()

    def etapa(self, etapa_id: str) -> dict:
        return self.dados["etapas"].setdefault(
            etapa_id, {"status": "pendente", "tentativas": 0, "evidencia": None}
        )

    def formatos_de_saida(self) -> str:
        """O formato de cada arquivo da entrega, para acompanhar todas as fases depois do Briefing."""
        formatos = (self.dados.get("briefing") or {}).get("formatos_de_saida") or []
        return "\n".join(f"- {f['arquivo']} ({f['origem']}): {f['formato']}" for f in formatos)

    def resumo_para_modelo(self, etapa_atual: str | None = None) -> str:
        """Texto curto que acompanha cada fase, para o modelo não perder o fio.
        Com etapa_atual (a chamada do Executor), as outras etapas e as suposições vão abreviadas:
        esse texto se repete em toda tentativa, e a etapa em curso já vai inteira à parte."""
        corta = (lambda t, n: t if len(t) <= n else t[: n - 1].rstrip() + "…") if etapa_atual else (lambda t, n: t)
        partes = []
        b = self.dados.get("briefing") or {}
        if b.get("objetivo"):
            partes.append(f"Objetivo: {b['objetivo']}")
        if self.formatos_de_saida():
            partes.append("Formatos de saída (siga ao pé da letra):\n" + self.formatos_de_saida())
        if self.dados["decisoes"]:
            partes.append("Decisões já tomadas:\n" + "\n".join(f"- {d['texto']}" for d in self.dados["decisoes"]))
        if self.dados["suposicoes"]:
            partes.append(
                "Suposições registradas:\n"
                + "\n".join(f"- [{s['tema']}] {corta(s['texto'], 300)}" for s in self.dados["suposicoes"])
            )
        if self.dados.get("plano"):
            linhas = []
            for e in self.dados["plano"]["etapas"]:
                st = self.dados["etapas"].get(e["id"], {}).get("status", "pendente")
                linhas.append(f"- {e['id']} ({st}): " + ("a etapa desta vez, abaixo" if e["id"] == etapa_atual else corta(e["descricao"], 160)))
            partes.append("Plano e status:\n" + "\n".join(linhas))
        return "\n\n".join(partes)
