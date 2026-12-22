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
        # sem terminal (entrada fechada, rodada sem ninguém olhando): o lado seguro é não aprovar e parar
        if i.tipo == "aprovacao":
            r = _ler("Aprovar? [s/N] e comentário opcional: ")
            if r is None:
                return RespostaHumano(SEM_RESPOSTA, aprovado=False)
            return RespostaHumano(r, aprovado=r.lower().startswith("s"))
        if i.tipo == "sinal":
            r = _ler("Escreva uma instrução para seguir, ou 'parar': ")
            if r is None:
                return RespostaHumano(SEM_RESPOSTA, parar=True)
            return RespostaHumano(r, parar=r.lower() in ("parar", "pare", "p", ""))
        r = _ler("Resposta (Enter aceita a recomendação): ")
        if r is None:
            return RespostaHumano(f"{SEM_RESPOSTA}; segui a recomendação: {i.recomendacao}" if i.recomendacao else SEM_RESPOSTA)
        return RespostaHumano(r or i.recomendacao)


SEM_RESPOSTA = "sem resposta: a entrada do terminal acabou"


def _ler(prompt: str) -> str | None:
    try:
        return input(prompt).strip()
    except EOFError:
        print("(sem entrada no terminal)")
        return None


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
