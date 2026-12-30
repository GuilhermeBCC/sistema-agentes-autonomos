"""Ambiente isolado do Executor: roda Python e pytest dentro da pasta de trabalho.

São três camadas, da mais forte para a mais fraca:

1. O sistema operacional (guarda/confinar_linux.py e confinar_windows.py): vale para qualquer código
   e para os filhos dele, e quem está dentro não a desliga.
2. A conferência das entradas: depois de cada execução, o que mudou volta ao original.
3. A guarda (guarda/sitecustomize.py): roda dentro do processo do script e explica o que foi bloqueado.

O processo filho recebe um ambiente mínimo: sem variáveis de proxy, sem chaves de API,
TMPDIR e HOME dentro da pasta de trabalho.
"""
from __future__ import annotations

import filecmp
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import weakref
from dataclasses import dataclass
from pathlib import Path

GUARDA_DIR = Path(__file__).resolve().parent / "guarda"
INICIADOR = GUARDA_DIR / "iniciar_isolado.py"
CONFINADORES = {"linux": GUARDA_DIR / "confinar_linux.py", "win32": GUARDA_DIR / "confinar_windows.py"}
SEM_ISOLAMENTO = 97  # código de saída dos confinadores quando o isolamento não pôde ser montado
# escolha de quem roda o sistema, nunca do modelo: com "1", o código do Executor roda só com a guarda
VAR_SEM_ISOLAMENTO = "AGENTES_SEM_ISOLAMENTO"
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


class SemIsolamento(RuntimeError):
    """O sistema operacional não conseguiu isolar o Executor: nada do que o modelo escreve roda."""


def _e_atalho(p: Path) -> bool:
    """Link simbólico ou, no Windows, junção."""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def _remover(p: Path) -> None:
    """Remove o que estiver no caminho, sem seguir atalhos."""
    if _e_atalho(p):
        try:
            os.unlink(p)
        except PermissionError:
            os.rmdir(p)  # junção do Windows
    elif p.is_dir():
        shutil.rmtree(p)
    elif os.path.lexists(p):
        os.unlink(p)


class _Entradas:
    """Cópia das entradas, fora do alcance do Executor. Depois de cada execução, o que mudou volta."""

    def __init__(self, raiz: Path, caminhos: list[str]):
        self.raiz = raiz
        self.caminhos = [Path(c) for c in caminhos if raiz in Path(c).parents]
        self.copias: dict[Path, tuple[Path, tuple]] = {}
        self.pasta: Path | None = None

    @staticmethod
    def _marca(p: Path) -> tuple | None:
        try:
            st = os.lstat(p)
        except OSError:
            return None
        return (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_mode)

    def guardar(self) -> None:
        """Antes de rodar: atualiza as cópias do que o próprio sistema tenha mudado desde a última vez."""
        for n, p in enumerate(self.caminhos):
            marca = self._marca(p)
            if marca is None or not stat.S_ISREG(marca[4]):
                self.copias.pop(p, None)
            elif p not in self.copias or self.copias[p][1] != marca:
                if self.pasta is None:
                    self.pasta = Path(tempfile.mkdtemp(prefix="agentes-entradas-"))
                    weakref.finalize(self, shutil.rmtree, self.pasta, ignore_errors=True)
                copia = self.pasta / str(n)
                shutil.copy2(p, copia)
                self.copias[p] = (copia, marca)

    def conferir(self) -> list[Path]:
        """Depois de rodar: devolve o que o código mudou, já com o conteúdo original de volta."""
        mudou = []
        for p, (copia, marca) in list(self.copias.items()):
            atual = self._marca(p)
            # no Linux o ctime não pode ser forjado; no Windows ele é a data de criação, então compara tudo
            if atual == marca and os.name != "nt":
                continue
            if atual is not None and stat.S_ISREG(atual[4]) and atual[0] == marca[0] and self._igual(p, copia):
                if atual[4] != marca[4]:
                    os.chmod(p, stat.S_IMODE(marca[4]))
            else:
                self._repor(p, copia)
                mudou.append(p)
            self.copias[p] = (copia, self._marca(p))
        return mudou

    @staticmethod
    def _igual(p: Path, copia: Path) -> bool:
        try:
            filecmp.clear_cache()
            return filecmp.cmp(p, copia, shallow=False)
        except OSError:
            return False

    def _repor(self, p: Path, copia: Path) -> None:
        # um atalho no lugar de uma pasta do caminho faria a reposição escrever fora da pasta de trabalho
        atual = self.raiz
        for parte in p.relative_to(self.raiz).parts[:-1]:
            atual = atual / parte
            if _e_atalho(atual) or not atual.is_dir():
                _remover(atual)
                atual.mkdir()
        if _e_atalho(p) or not p.is_file():
            _remover(p)
        else:
            os.chmod(p, 0o600)  # escreve no mesmo arquivo: se ele tiver outro nome, o outro também volta
        shutil.copyfile(copia, p)
        shutil.copystat(copia, p)


def _python_isolado() -> "Path | None":
    """No Windows, a cópia do Python que permite cortar a rede por fora (agentes/python_isolado.py)."""
    if sys.platform != "win32":
        return None
    from . import python_isolado

    return python_isolado.pronto()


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
        self._entradas = _Entradas(self.pasta, self.protegidos)
        self._rotulados: set[str] = set()  # Windows: o que já tem rótulo de integridade
        self._copia: Path | None = None  # Windows: usa esta cópia do Python mesmo sem prova; é como a prova é feita

    # -- isolamento do sistema operacional --------------------------------------
    @staticmethod
    def isolamento() -> str:
        """Quem segura o Executor nesta máquina: "sistema", "guarda" (escolha de quem roda) ou "nenhum"."""
        if os.environ.get(VAR_SEM_ISOLAMENTO) == "1":
            return "guarda"
        return "sistema" if sys.platform in CONFINADORES else "nenhum"

    @classmethod
    def rede(cls) -> str:
        """Quem corta a rede do Executor: "sistema" ou "guarda". No Windows depende da cópia do Python,
        e quem corta a rede também fecha a leitura do que está fora da pasta de trabalho."""
        return "sistema" if cls.isolamento() == "sistema" and (sys.platform != "win32" or _python_isolado()) else "guarda"

    def conferir_isolamento(self) -> str:
        """Roda um Python vazio e levanta SemIsolamento se ele não puder ser isolado. Chamado antes de
        gastar com o modelo: sem isolamento, nenhuma etapa conseguiria rodar código."""
        r = self.rodar_python(["-c", "pass"])
        if r.codigo != 0:
            raise SemIsolamento(r.saida.strip())
        return self.isolamento()

    def _so_leitura(self) -> list[str]:
        """O repositório git do projeto: um gancho gravado ali rodaria depois, fora do isolamento."""
        git = self.pasta / ".git"
        return [str(git)] if os.path.lexists(git) and not _e_atalho(git) else []

    def _confinar(self, comando: list[str], env: dict[str, str]) -> list[str]:
        """O comando já dentro do confinador do sistema. No Windows, ajusta o `env` para o contêiner."""
        ocultos = json.loads(os.environ.get("AGENTES_LEITURA_PROIBIDA") or "[]")
        conf = {"raiz": str(self.pasta), "so_leitura": self._so_leitura(), "ocultos": [str(Path(o).resolve()) for o in ocultos]}
        if sys.platform == "win32":
            from .guarda import confinar_windows

            py = self._copia or _python_isolado()
            if py:
                from . import python_isolado

                conf["conteiner"] = confinar_windows.nome_do_conteiner(str(self.pasta))
                guarda = python_isolado.guarda_legivel(py, INICIADOR.parent)
                troca = {sys.executable: str(py / "python.exe"), str(INICIADOR): str(guarda / INICIADOR.name)}
                comando = [troca.get(c, c) for c in comando]
                env["PYTHONPATH"] = os.pathsep.join(str(guarda) if c == str(GUARDA_DIR) else c for c in env["PYTHONPATH"].split(os.pathsep))
                env["AGENTES_CONTEINER"] = "1"
                # o Windows não cria o contêiner sem ela (erro 203) e a troca pela pasta do contêiner
                env["LOCALAPPDATA"] = os.environ.get("LOCALAPPDATA", str(self.pasta))
            confinar_windows.rotular(str(self.pasta), self.protegidos, conf["so_leitura"], self._rotulados, conf.get("conteiner"), conf["ocultos"])
        return [sys.executable, "-I", "-S", "-B", str(CONFINADORES[sys.platform]), json.dumps(conf), "--", *comando]

    def env(self) -> dict[str, str]:
        tmp = self.pasta
        for parte in (PASTA_TMP, ".temporarios"):  # descartável; o trabalho da tarefa fica em .tmp/
            tmp = tmp / parte
            if _e_atalho(tmp):  # um atalho aqui levaria os temporários para fora da pasta
                _remover(tmp)
        tmp.mkdir(parents=True, exist_ok=True)
        return {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.pasta),
            "TMPDIR": str(tmp),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            # só a guarda: a pasta de trabalho entra no sys.path pela própria guarda, logo depois dela
            "PYTHONPATH": str(GUARDA_DIR),
            "PYTHONNOUSERSITE": "1",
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
        return self.executar(comando, entrada=entrada, mostrado=mostrado)

    def executar(
        self, comando: list[str], *, entrada: str | None = None, env_extra: dict[str, str] | None = None, mostrado: list[str] | None = None
    ) -> ResultadoExecucao:
        """Roda um comando na pasta de trabalho, isolado pelo sistema operacional. É o único caminho
        para código escrito pelo modelo: quem chama não deve usar subprocess direto."""
        inicio = time.time()
        mostrado = mostrado or ["python" if c == sys.executable else c for c in comando]
        nivel = self.isolamento()
        if nivel == "nenhum":
            motivo = (
                f"[TRAVA] nada rodou: não há isolamento do Executor para este sistema ({sys.platform}). Para rodar só com a "
                f"guarda, uma proteção mais fraca, defina {VAR_SEM_ISOLAMENTO}=1."
            )
            return ResultadoExecucao(mostrado, SEM_ISOLAMENTO, motivo, 0.0, True)
        env = {**self.env(), **(env_extra or {})}
        self._entradas.guardar()
        git = {p: os.lstat(p).st_ino for p in self._so_leitura()}
        try:
            final = self._confinar(comando, env) if nivel == "sistema" else comando
        except (OSError, subprocess.SubprocessError) as e:
            return ResultadoExecucao(mostrado, SEM_ISOLAMENTO, f"[TRAVA] nada rodou: a pasta de trabalho não pôde ser isolada ({e})", 0.0, True)
        try:
            proc = subprocess.run(
                final,
                cwd=self.pasta,
                env=env,
                # sem entrada, o código recebe um arquivo vazio: o terminal é de quem aprova as ações
                **({"input": entrada} if entrada is not None else {"stdin": subprocess.DEVNULL}),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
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
            if sys.platform == "win32" and "AGENTES_CONTEINER" in env:
                from .guarda import confinar_windows

                confinar_windows.apagar_conteiner(confinar_windows.nome_do_conteiner(str(self.pasta)))
        avisos = []
        mudou = self._entradas.conferir()
        if mudou:
            self._rotulados -= {os.path.normcase(str(p)) for p in mudou}
            nomes = ", ".join(p.relative_to(self.pasta).as_posix() for p in mudou[:10])
            avisos.append(f"[TRAVA] o código mudou arquivos de entrada, que são somente leitura; o original foi reposto: {nomes}")
        if any(not os.path.lexists(p) or os.lstat(p).st_ino != ino for p, ino in git.items()):
            avisos.append("[TRAVA] o código trocou a pasta .git do projeto; confira antes de usar o git nela")
        if len(saida) > LIMITE_SAIDA:
            saida = saida[: LIMITE_SAIDA // 2] + "\n[... saída cortada ...]\n" + saida[-LIMITE_SAIDA // 2 :]
        if avisos:
            saida += "\n" + "\n".join(avisos)
            codigo = codigo or 1
        return ResultadoExecucao(mostrado, codigo, saida, time.time() - inicio, "[TRAVA]" in saida)
