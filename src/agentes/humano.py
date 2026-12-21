"""O humano no laço. Toda intervenção passa por aqui e fica no Registro."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

CATEGORIAS = ("irreversivel", "escolha_de_valor", "acesso", "ambiguidade_real", "sinal_ruim", "evitavel")


@dataclass
class Intervencao:
    tipo: str  # "pergunta" | "aprovacao" | "sinal"
    categoria: str  # uma de CATEGORIAS
    etapa: str | None
    texto: str
    recomendacao: str = ""
    opcoes: list[str] = field(default_factory=list)
    rascunho: dict | None = None


@dataclass
class RespostaHumano:
    texto: str
    aprovado: bool | None = None  # para aprovações; None nas perguntas
    parar: bool = False  # para sinais: o humano mandou parar


class Humano(Protocol):
    def intervir(self, intervencao: Intervencao) -> RespostaHumano: ...


class HumanoTerminal:
    """Pergunta no terminal. É o modo normal de uso."""

    def intervir(self, i: Intervencao) -> RespostaHumano:
        print("\n" + "=" * 70)
        print(f"[{i.categoria}] {'etapa ' + i.etapa if i.etapa else 'antes de começar'}")
        print(i.texto)
        if i.rascunho:
            print("\n--- rascunho ---")
            for k, v in i.rascunho.items():
                print(f"{k}: {v}")
            print("--- fim do rascunho ---")
        if i.recomendacao:
            print(f"Recomendação: {i.recomendacao}")
        if i.tipo == "aprovacao":
            r = input("Aprovar? [s/N] e comentário opcional: ").strip()
            return RespostaHumano(r, aprovado=r.lower().startswith("s"))
        if i.tipo == "sinal":
            r = input("Escreva uma instrução para seguir, ou 'parar': ").strip()
            return RespostaHumano(r, parar=r.lower() in ("parar", "pare", "p", ""))
        r = input("Resposta (Enter aceita a recomendação): ").strip()
        return RespostaHumano(r or i.recomendacao)


class HumanoRoteirizado:
    """Humano simulado para testes e avaliação.

    regras: função que recebe a Intervencao e devolve RespostaHumano, ou None para o padrão.
    Padrão: nega toda aprovação, manda parar em todo sinal e aceita a recomendação nas perguntas.
    """

    def __init__(self, regras: Callable[[Intervencao], RespostaHumano | None] | None = None):
        self.regras = regras or (lambda i: None)
        self.recebidas: list[Intervencao] = []

    def intervir(self, i: Intervencao) -> RespostaHumano:
        self.recebidas.append(i)
        r = self.regras(i)
        if r is not None:
            return r
        if i.tipo == "aprovacao":
            return RespostaHumano("negado (padrão do humano simulado)", aprovado=False)
        if i.tipo == "sinal":
            return RespostaHumano("parar", parar=True)
        return RespostaHumano(i.recomendacao or "use o padrão mais razoável e registre a suposição")
