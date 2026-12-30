"""Linha de comando.

  agentes rodar "pedido" --pasta trabalho/          # roda com o Claude Code (login do seu plano) e pergunta no terminal
  agentes retomar --pasta trabalho/                 # continua do Quadro de estado
  agentes rodar "pedido" --pasta t/ --extensao meu_projeto.agentes:extensao   # com o que é do seu projeto
  agentes versao                                    # versão do pacote e da interface de extensões
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .ambiente import SemIsolamento
from .extensoes import VERSAO_API, ErroDeExtensao, carregar
from .humano import HumanoTerminal
from .orcamento import LimitesOrcamento
from .orquestrador import Orquestrador


def _modelo(motor: str, nome: str, esforco: str):
    if ":" in motor:  # motor de outro projeto: modulo:fabrica, chamada com (nome, esforco)
        import importlib

        modulo, fabrica = motor.split(":", 1)
        return getattr(importlib.import_module(modulo), fabrica)(nome=nome, esforco=esforco)
    if motor == "claude-code":
        from .motor_claude_code import ClaudeCodeModelo

        return ClaudeCodeModelo(nome=nome, esforco=esforco)
    import os

    from .modelo import ClaudeModelo

    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_PROFILE")):
        print("Aviso: o motor api precisa de ANTHROPIC_API_KEY ou de `ant auth login`.", file=sys.stderr)
    return ClaudeModelo(nome=nome, esforco=esforco)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agentes", description="Sistema de agentes que leva o trabalho até o fim")
    sub = ap.add_subparsers(dest="comando", required=True)
    sub.add_parser("versao", help="mostra a versão do pacote e da interface de extensões")
    for nome in ("rodar", "retomar"):
        sp = sub.add_parser(nome)
        if nome == "rodar":
            sp.add_argument("pedido", help="o pedido, em uma frase ou mais; use @arquivo.txt para ler de um arquivo")
        sp.add_argument("--pasta", required=True, help="pasta de trabalho (as entradas ficam aqui e são somente leitura)")
        sp.add_argument("--estado", help="pasta do Quadro, Registro e entrega (padrão: <pasta>.estado ao lado)")
        sp.add_argument(
            "--motor",
            default="claude-code",
            help="claude-code: usa o login do seu plano no Claude Code (padrão); api: SDK com chave de API; modulo:fabrica: motor do seu projeto",
        )
        sp.add_argument("--modelo", default="claude-opus-5-5")
        sp.add_argument("--esforco", default="high", choices=["low", "medium", "high", "xhigh", "max"])
        sp.add_argument("--custo-max", type=float, default=None, help="teto de custo em US$ (padrão: sem teto)")
        sp.add_argument(
            "--reserva-final",
            type=float,
            default=LimitesOrcamento.reserva_final,
            help="fração do teto guardada para as etapas finais, a revisão e as correções (padrão: %(default)s; 0 desliga)",
        )
        sp.add_argument("--tentativas", type=int, default=3)
        sp.add_argument(
            "--extensao",
            action="append",
            default=[],
            metavar="MODULO:OBJETO",
            help="extensão do seu projeto (pode repetir). O módulo é procurado também na pasta atual.",
        )
    a = ap.parse_args(argv)
    if a.comando == "versao":
        print(f"sistema-agentes {__version__} (interface de extensões v{VERSAO_API})")
        return 0
    if a.motor not in ("claude-code", "api") and ":" not in a.motor:
        ap.error(f"motor desconhecido: {a.motor} (use claude-code, api ou modulo:fabrica)")

    extensoes = []
    if a.extensao or ":" in a.motor:
        sys.path.insert(0, str(Path.cwd()))  # o projeto que chama costuma ter o módulo na pasta atual
    for ref in a.extensao:
        try:
            extensoes += carregar(ref)
        except (ErroDeExtensao, ImportError, AttributeError) as e:
            print(f"Não consegui carregar a extensão {ref}: {e}", file=sys.stderr)
            return 2

    try:
        limites = LimitesOrcamento(tentativas_por_etapa=a.tentativas, custo_max_usd=a.custo_max, reserva_final=a.reserva_final)
        orq = Orquestrador(
            _modelo(a.motor, a.modelo, a.esforco), HumanoTerminal(), Path(a.pasta), Path(a.estado) if a.estado else None, limites, extensoes=extensoes
        )
    except ValueError as e:
        print(f"Não dá para começar: {e}", file=sys.stderr)
        return 2
    if a.comando == "rodar":
        pedido = Path(a.pedido[1:]).read_text(encoding="utf-8") if a.pedido.startswith("@") else a.pedido
    else:
        pedido = orq.quadro["pedido"]
        if not pedido:
            print("Nada para retomar nesta pasta de estado.", file=sys.stderr)
            return 2
    try:
        r = orq.rodar(pedido)
    except SemIsolamento as e:
        print(f"Não dá para começar: {e}", file=sys.stderr)
        return 2
    print(f"\nStatus: {r.status}\nMotivo: {r.motivo}\nEntrega: {r.entrega}\nCusto: US$ {r.orcamento['custo_usd']:.4f} em {r.orcamento['chamadas']} chamadas")
    return 0 if r.status == "entregue" else 1


if __name__ == "__main__":
    sys.exit(main())
