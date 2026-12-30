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
INICIADOR = GUARDA_DIR / "iniciar_isolado.py"
FLAGS_PERMITIDAS = {"-c", "-m", "-u", "-B", "-X", "-I"}
LIMITE_SAIDA = 12000

# A pasta de trabalho interna da tarefa: dura da primeira à última etapa. O que é do sistema (pasta
# temporária dos processos, base do pytest) fica em subpastas ocultas dela, para não se misturar.
PASTA_TMP = ".tmp"
_CACHES = frozenset({"__pycache__", ".pytest_cache", ".cache", ".config", ".local", ".hypothesis", ".mypy_cache", ".ruff_cache"})


def ocultos_da_pasta(pasta: Path) -> list[str]:
    """Pastas e arquivos ocultos que o projeto já tinha (.git, .venv...), só o nível mais alto de cada um."""
    saida: set[str] = set()
    for raiz, dirs, arqs in os.walk(pasta):
        rel = Path(raiz).relative_to(pasta)
        saida |= {(rel / n).as_posix() for n in [*dirs, *arqs] if n.startswith(".") and (rel / n).as_posix() != PASTA_TMP}
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in _CACHES]
    return sorted(saida)


def fora_da_listagem(rel: Path, ocultos_iniciais: "list[str] | set[str] | None") -> bool:
    """O arquivo fica fora do que o modelo vê listado? Ficam fora os caches e os ocultos do projeto.
    O que a própria tarefa guardou em `.tmp/` ou em outra pasta oculta aparece: escondê-lo fazia a
    etapa seguinte achar que o trabalho tinha sumido e refazer tudo."""
    partes = rel.parts
    if any(p in _CACHES for p in partes):
        return True
    i = next((k for k, p in enumerate(partes) if p.startswith(".")), None)
    if i is None:
        return False
    if any(p.startswith(".") for p in partes[i + 1 :]):
        return True
    topo = "/".join(partes[: i + 1])
    if topo == PASTA_TMP:
        return False
    # estados antigos não têm a lista: só `.tmp/` aparece
    return ocultos_iniciais is None or topo in ocultos_iniciais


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
        tmp = self.pasta / PASTA_TMP / ".temporarios"  # descartável; o trabalho da tarefa fica em .tmp/
        tmp.mkdir(parents=True, exist_ok=True)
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
        na lista permitida: -E, -S e -s desligariam a guarda.

        O -I também a desligaria (ignora o PYTHONPATH, por onde ela entra). Por isso quem roda isolado
        é o iniciador da própria guarda: ele a instala antes de qualquer linha do script, confere que
        ela bloqueia e só então roda o que foi pedido. Se não conseguir, nada roda."""
        i, isolado, flags = 0, False, []
        while i < len(argumentos) and argumentos[i].startswith("-"):
            flag = argumentos[i]
            if flag not in FLAGS_PERMITIDAS:
                return ResultadoExecucao(["python", *argumentos], 2, f"[TRAVA] flag não permitida: {flag}", 0.0, True)
            if flag in ("-c", "-m"):
                break
            n = 2 if flag == "-X" else 1
            if flag == "-I":
                isolado = True
            else:
                flags += argumentos[i : i + n]
            i += n
        if not isolado:
            return self._rodar([sys.executable, *argumentos], entrada)
        # -B porque, isolado, o Python ignora o PYTHONDONTWRITEBYTECODE do ambiente
        comando = [sys.executable, "-I", "-B", *flags, str(INICIADOR), *argumentos[i:]]
        return self._rodar(comando, entrada, mostrado=["python", *argumentos])

    def rodar_pytest(self, argumentos: list[str] | None = None) -> ResultadoExecucao:
        base = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={self.pasta / PASTA_TMP / '.pytest'}"]
        return self._rodar(base + list(argumentos or []), None)

    def _rodar(self, comando: list[str], entrada: str | None, mostrado: list[str] | None = None) -> ResultadoExecucao:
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
        mostrado = mostrado or ["python" if c == sys.executable else c for c in comando]
        return ResultadoExecucao(mostrado, codigo, saida, time.time() - inicio, "[TRAVA]" in saida)
