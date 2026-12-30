"""Orçamento e critério de parada: tentativas por etapa, custo, tempo e detector de repetição.

Na v0 o orçamento de custo é "o necessário para concluir a tarefa" (sem teto por padrão).
Os limites de tentativas e o detector de repetição continuam: eles protegem contra girar
em falso, não contra gastar.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field

# US$ por milhão de tokens: entrada, saída, leitura de cache, escrita de cache (5 min).
PRECOS = {
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-opus-4-8": (5.00, 25.00, 0.50, 6.25),
}


@dataclass
class LimitesOrcamento:
    tentativas_por_etapa: int = 3
    replanejamentos: int = 2
    rodadas_revisao: int = 2
    turnos_por_tentativa: int = 40
    chamadas_max: int = 400  # rede de segurança contra laço infinito, não teto de gasto
    custo_max_usd: float | None = None
    tempo_max_s: float | None = None
    repeticoes_para_sinal: int = 2
    # parte do teto (de custo e de tempo) guardada para fechar a entrega: as etapas marcadas como
    # finais no plano, a revisão e as correções. Sem teto, não muda nada; 0 desliga.
    reserva_final: float = 0.25

    def __post_init__(self) -> None:
        if not 0 <= self.reserva_final < 1:
            raise ValueError("reserva_final é uma fração do teto: de 0 até menos de 1")


@dataclass
class Orcamento:
    limites: LimitesOrcamento = field(default_factory=LimitesOrcamento)
    inicio: float = field(default_factory=time.time)
    chamadas: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    tokens_cache_leitura: int = 0
    tokens_cache_escrita: int = 0
    custo_usd: float = 0.0
    custo_desconhecido: bool = False
    _falhas: dict = field(default_factory=dict)

    def registrar_uso(self, modelo: str, uso: dict) -> None:
        self.chamadas += 1
        ent = int(uso.get("input_tokens") or 0)
        sai = int(uso.get("output_tokens") or 0)
        cl = int(uso.get("cache_read_input_tokens") or 0)
        ce = int(uso.get("cache_creation_input_tokens") or 0)
        self.tokens_entrada += ent
        self.tokens_saida += sai
        self.tokens_cache_leitura += cl
        self.tokens_cache_escrita += ce
        precos = PRECOS.get(modelo)
        if precos is None:
            self.custo_desconhecido = True
            return
        pe, ps, pcl, pce = precos
        self.custo_usd += (ent * pe + sai * ps + cl * pcl + ce * pce) / 1_000_000

    @property
    def tempo_decorrido(self) -> float:
        return time.time() - self.inicio

    def esgotado(self) -> str | None:
        lim = self.limites
        if self.chamadas >= lim.chamadas_max:
            return f"limite de {lim.chamadas_max} chamadas ao modelo"
        if lim.custo_max_usd is not None and self.custo_usd >= lim.custo_max_usd:
            return f"limite de custo de US$ {lim.custo_max_usd:.2f}"
        if lim.tempo_max_s is not None and self.tempo_decorrido >= lim.tempo_max_s:
            return f"limite de tempo de {lim.tempo_max_s:.0f} s"
        return None

    def na_reserva(self) -> str | None:
        """O trabalho comum já gastou a parte dele do teto? O resto é de quem fecha a entrega."""
        lim = self.limites
        if not lim.reserva_final:
            return None
        livre = 1 - lim.reserva_final
        if lim.custo_max_usd is not None and self.custo_usd >= lim.custo_max_usd * livre:
            return f"US$ {self.custo_usd:.2f} gastos de um teto de US$ {lim.custo_max_usd:.2f}; o resto está reservado para fechar a entrega"
        if lim.tempo_max_s is not None and self.tempo_decorrido >= lim.tempo_max_s * livre:
            return f"{self.tempo_decorrido:.0f} s usados de um teto de {lim.tempo_max_s:.0f} s; o resto está reservado para fechar a entrega"
        return None

    @staticmethod
    def assinatura(texto: str) -> str:
        """Assinatura de uma falha: ignora números de linha e tempos, que mudam entre tentativas."""
        import re

        normal = re.sub(r"\d+(\.\d+)?s\b", "", texto)
        normal = re.sub(r"line \d+", "line N", normal)
        normal = re.sub(r"0x[0-9a-f]+", "", normal)
        linhas = [l.strip() for l in normal.strip().splitlines() if l.strip()][-15:]
        return hashlib.sha256("\n".join(linhas).encode()).hexdigest()[:16]

    def registrar_falha(self, etapa_id: str, saida: str) -> int:
        """Conta quantas vezes a mesma falha apareceu na etapa. Devolve a contagem."""
        chave = (etapa_id, self.assinatura(saida))
        self._falhas[chave] = self._falhas.get(chave, 0) + 1
        return self._falhas[chave]

    def resumo(self) -> dict:
        return {
            "chamadas": self.chamadas,
            "tokens_entrada": self.tokens_entrada,
            "tokens_saida": self.tokens_saida,
            "tokens_cache_leitura": self.tokens_cache_leitura,
            "custo_usd": round(self.custo_usd, 4),
            "custo_desconhecido": self.custo_desconhecido,
            "tempo_s": round(self.tempo_decorrido, 1),
        }
