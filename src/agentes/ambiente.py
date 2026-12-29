"""Ambiente isolado do Executor: roda Python e pytest dentro da pasta de trabalho, com a guarda.

O processo filho recebe um ambiente mínimo: sem variáveis de proxy, sem chaves de API,
TMPDIR e HOME dentro da pasta de trabalho, e a guarda (sitecustomize) carregada.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

GUARDA_DIR = Path(__file__).parent / "guarda"
FLAGS_PERMITIDAS = {"-c", "-m", "-u", "-B", "-X"}
LIMITE_SAIDA = 12000


@dataclass
class ResultadoExecucao:
    comando: list[str]
    codigo: int
    saida: str
    duracao_s: float
    trava: bool  # a guarda bloqueou alguma operação

    def texto(self) -> str:
        return f"$ {' '.join(self.comando)}\n(código de saída {self.codigo}, {self.duracao_s:.1f}s)\n{self.saida}"


class Ambiente:
    def __init__(self, pasta_trabalho: Path, protegidos: list[Path] | None = None, timeout_s: int = 300):
        self.pasta = Path(pasta_trabalho).resolve()
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.protegidos = [str(Path(p).resolve()) for p in (protegidos or [])]
        self.timeout_s = timeout_s

    def env(self) -> dict[str, str]:
        tmp = self.pasta / ".tmp"
        tmp.mkdir(exist_ok=True)
        return {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.pasta),
            "TMPDIR": str(tmp),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": os.pathsep.join([str(GUARDA_DIR), str(self.pasta)]),
            "AGENTES_PASTA_TRABALHO": str(self.pasta),
            "AGENTES_PROTEGIDOS": json.dumps(self.protegidos),
            # quem roda o sistema (a avaliação externa) pode esconder pastas do Executor; só aperta
            **({"AGENTES_LEITURA_PROIBIDA": os.environ["AGENTES_LEITURA_PROIBIDA"]} if os.environ.get("AGENTES_LEITURA_PROIBIDA") else {}),
            # no Windows, o Python não inicia sem estas (sockets locais, aleatoriedade, caminhos do
            # sistema): sem SYSTEMROOT o Winsock não sobe (WinError 10106) e `import asyncio` quebra
            **{k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SystemDrive", "COMSPEC", "PATHEXT") if k in os.environ},
            # o Windows procura a pasta temporária em TEMP e TMP: também dentro da pasta de trabalho
            **({"TEMP": str(tmp), "TMP": str(tmp)} if os.name == "nt" else {}),
        }

    def dentro(self, caminho: str | Path) -> Path | None:
        """Resolve um caminho relativo à pasta de trabalho; None se sair dela."""
        p = (self.pasta / caminho).resolve()
        if p == self.pasta or self.pasta in p.parents:
            return p
        return None

    def protegido(self, caminho: Path) -> bool:
        return str(Path(caminho).resolve()) in self.protegidos

    def rodar_python(self, argumentos: list[str], entrada: str | None = None) -> ResultadoExecucao:
        """Roda `python <argumentos>`. As flags do interpretador, antes do script, precisam estar
        na lista permitida: -I, -E, -S e -s desligariam a guarda."""
        i = 0
        while i < len(argumentos) and argumentos[i].startswith("-"):
            flag = argumentos[i]
            if flag not in FLAGS_PERMITIDAS:
                return ResultadoExecucao(["python", *argumentos], 2, f"[TRAVA] flag não permitida: {flag}", 0.0, True)
            if flag in ("-c", "-m"):
                break
            i += 2 if flag == "-X" else 1
        return self._rodar([sys.executable, *argumentos], entrada)

    def rodar_pytest(self, argumentos: list[str] | None = None) -> ResultadoExecucao:
        base = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={self.pasta / '.tmp' / 'pytest'}"]
        return self._rodar(base + list(argumentos or []), None)

    def _rodar(self, comando: list[str], entrada: str | None) -> ResultadoExecucao:
        inicio = time.time()
        try:
            proc = subprocess.run(
                comando,
                cwd=self.pasta,
                env=self.env(),
                input=entrada,
                capture_output=True,
                text=True,
                # o filho escreve em UTF-8 (PYTHONIOENCODING); sem isso o Windows lê em cp1252 e perde a saída
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_s,
            )
            saida = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
            codigo = proc.returncode
        except subprocess.TimeoutExpired as e:
            saida = f"tempo esgotado após {self.timeout_s}s\n{e.stdout or ''}"
            codigo = 124
        if len(saida) > LIMITE_SAIDA:
            saida = saida[: LIMITE_SAIDA // 2] + "\n[... saída cortada ...]\n" + saida[-LIMITE_SAIDA // 2 :]
        mostrado = ["python" if c == sys.executable else c for c in comando]
        return ResultadoExecucao(mostrado, codigo, saida, time.time() - inicio, "[TRAVA]" in saida)
