"""Verificador: prova, executando, que a etapa funciona. Nada fecha sem evidência."""
from __future__ import annotations

import shlex
from dataclasses import asdict, dataclass

from .ambiente import Ambiente
from .plano import comando_de_verificacao_valido


@dataclass
class Evidencia:
    comando: str
    passou: bool
    codigo: int | None
    saida: str
    motivo: str = ""

    def como_dict(self) -> dict:
        d = asdict(self)
        d["saida"] = d["saida"][-4000:]
        return d


class Verificador:
    def __init__(self, ambiente: Ambiente):
        self.ambiente = ambiente

    def verificar(self, comando: str) -> Evidencia:
        erro = comando_de_verificacao_valido(comando or "")
        if erro:
            return Evidencia(comando or "", False, None, "", motivo=f"sem verificação executável: {erro}")
        partes = shlex.split(comando)
        if partes[0] == "pytest":
            r = self.ambiente.rodar_pytest(partes[1:])
            # pytest sai com 5 quando não coleta nenhum teste: isso não é evidência
            if r.codigo == 5:
                return Evidencia(comando, False, r.codigo, r.saida, motivo="nenhum teste coletado")
        else:
            r = self.ambiente.rodar_python(partes[1:])
        motivo = "" if r.codigo == 0 else ("trava acionada" if r.trava else "comando falhou")
        return Evidencia(comando, r.codigo == 0, r.codigo, r.saida, motivo=motivo)
