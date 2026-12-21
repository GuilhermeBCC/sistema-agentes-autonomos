"""Registro: histórico que só cresce, um evento por linha (JSONL), para auditoria."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class Registro:
    def __init__(self, caminho: Path):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.caminho.touch(exist_ok=True)

    def evento(self, evento: str, **dados: Any) -> dict:
        linha = {"ts": time.time(), "evento": evento, **dados}
        with self.caminho.open("a", encoding="utf-8") as f:
            f.write(json.dumps(linha, ensure_ascii=False, default=str) + "\n")
        return linha

    def ler(self) -> list[dict]:
        eventos = []
        for linha in self.caminho.read_text(encoding="utf-8").splitlines():
            if linha.strip():
                eventos.append(json.loads(linha))
        return eventos

    def do_tipo(self, tipo: str) -> list[dict]:
        return [e for e in self.ler() if e["evento"] == tipo]
