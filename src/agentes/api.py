"""API pública: como outro projeto usa o sistema como biblioteca.

    import agentes

    resultado = agentes.rodar(
        "Escreva o post da semana a partir das notas em notas.md",
        pasta="trabalho/",
        extensoes=[minha_extensao],          # opcional: o que é do seu projeto
    )
    print(resultado.status, resultado.entrega)

Tudo o que está em `agentes.__all__` segue versionamento semântico (veja VERSIONAMENTO.md).
O resto do pacote é interno e pode mudar em qualquer versão.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .extensoes import Extensao
from .humano import Humano, HumanoTerminal
from .modelo import Modelo
from .orcamento import LimitesOrcamento
from .orquestrador import Orquestrador, Resultado


def criar(
    pasta: str | Path,
    *,
    modelo: Modelo | None = None,
    humano: Humano | None = None,
    extensoes: Iterable[Extensao] | None = None,
    estado: str | Path | None = None,
    limites: LimitesOrcamento | None = None,
    entradas: list[str] | None = None,
) -> Orquestrador:
    """Monta o Orquestrador sem rodar. Padrões: motor Claude Code (login do plano) e
    perguntas no terminal. `entradas` lista os arquivos da pasta que são somente leitura
    (padrão: todos os que já estão lá)."""
    if modelo is None:
        from .motor_claude_code import ClaudeCodeModelo

        modelo = ClaudeCodeModelo()
    return Orquestrador(
        modelo,
        humano or HumanoTerminal(),
        Path(pasta),
        Path(estado) if estado else None,
        limites,
        entradas=entradas,
        extensoes=list(extensoes or []),
    )


def rodar(pedido: str, pasta: str | Path, **opcoes) -> Resultado:
    """Roda um pedido do começo (ou continua, se a pasta de estado já tiver um Quadro)."""
    return criar(pasta, **opcoes).rodar(pedido)


def retomar(pasta: str | Path, **opcoes) -> Resultado:
    """Continua uma rodada parada, a partir do Quadro de estado. Use as mesmas extensões."""
    orq = criar(pasta, **opcoes)
    pedido = orq.quadro["pedido"]
    if not pedido:
        raise ValueError(f"nada para retomar em {orq.estado}")
    return orq.rodar(pedido)
