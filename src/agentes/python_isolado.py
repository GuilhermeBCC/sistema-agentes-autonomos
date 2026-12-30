"""Windows: uma cópia do Python que o contêiner do Executor consegue ler.

Para cortar a rede sem administrador, o Windows oferece o AppContainer: um processo que só alcança o
que foi liberado para ele. Ele não lê o Python instalado na pasta do usuário. Em vez de mudar as
permissões dessa instalação, este módulo faz uma cópia dela, com os pacotes do ambiente em uso, numa
pasta própria, e libera só a leitura da cópia. Desfazer é apagar a cópia.

    python -m agentes.python_isolado mostrar     # o que existe e o que seria criado; não muda nada
    python -m agentes.python_isolado preparar    # cria a cópia, prova que a rede fica cortada; se não, desfaz
    python -m agentes.python_isolado conferir    # repete a prova
    python -m agentes.python_isolado remover     # apaga a cópia

Sem a cópia, o Executor continua isolado para escrita, e a rede fica só com a guarda.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

LEITURA = "*S-1-15-2-1:(OI)(CI)RX"  # todos os contêineres de aplicativo: ler e executar, nada mais
_MARCA = "pronto.json"
_PROVADO = "provado.json"  # só existe depois que a prova passou; sem ele a cópia não é usada
_FORA_DA_COPIA = {"doc", "tools", "include", "libs", "scripts", "tcl"}  # no nível mais alto
_FORA_DA_LIB = {"test", "site-packages", "idlelib", "turtledemo", "ensurepip"}


def _origem() -> tuple[Path, Path]:
    return Path(sys.base_prefix).resolve(), Path(sysconfig.get_path("purelib")).resolve()


def pasta() -> Path:
    """Onde fica a cópia deste Python com estes pacotes."""
    local = os.environ.get("AGENTES_PYTHON_ISOLADO") or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "sistema-agentes")
    chave = hashlib.sha256("|".join(os.path.normcase(str(p)) for p in _origem()).encode("utf-8")).hexdigest()[:10]
    return Path(local) / f"python-{sys.version_info[0]}.{sys.version_info[1]}-{chave}"


def _retrato() -> dict:
    base, pacotes = _origem()
    nomes = sorted(n for n in os.listdir(pacotes) if n.endswith((".dist-info", ".egg-info", ".egg-link", ".pth"))) if pacotes.is_dir() else []
    return {"base": str(base), "versao": sys.version, "pacotes": nomes}


def pronto() -> Path | None:
    """A cópia, se existir, corresponder ao Python e aos pacotes de agora e já tiver passado na prova
    neste computador. Se os pacotes mudaram, refaz a cópia e a prova."""
    if sys.platform != "win32":
        return None
    p = pasta()
    try:
        marca = json.loads((p / _MARCA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (p / _PROVADO).is_file():
        return None
    if marca != _retrato():
        preparar()
        if not provar()[0]:
            return None
    return p


def _copiar(destino: Path) -> None:
    base, pacotes = _origem()

    def fora(raiz: str, nomes: list[str]) -> set[str]:
        rel = os.path.relpath(raiz, base).lower()
        if rel == ".":
            return {n for n in nomes if n.lower() in _FORA_DA_COPIA}
        return {n for n in nomes if n.lower() in _FORA_DA_LIB} if rel == "lib" else set()

    shutil.copytree(base, destino, ignore=fora, dirs_exist_ok=True)
    if pacotes.is_dir():
        shutil.copytree(pacotes, destino / "Lib" / "site-packages", dirs_exist_ok=True)


def _liberar_leitura(p: Path) -> None:
    icacls = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "icacls.exe")
    subprocess.run([icacls, str(p), "/grant", LEITURA], check=True, capture_output=True)


def preparar(liberar=_liberar_leitura) -> Path:
    destino = pasta()
    parcial = destino.with_name(destino.name + ".parcial")
    shutil.rmtree(parcial, ignore_errors=True)
    parcial.mkdir(parents=True)
    liberar(parcial)  # antes de copiar: o que entra depois herda a permissão
    _copiar(parcial)
    (parcial / _MARCA).write_text(json.dumps(_retrato(), ensure_ascii=False, indent=1), encoding="utf-8")
    if destino.exists():
        shutil.rmtree(destino)
    parcial.rename(destino)
    return destino


def remover() -> None:
    if pasta().exists():
        shutil.rmtree(pasta())


def guarda_legivel(python: Path, origem: Path) -> Path:
    """Os arquivos da guarda dentro da cópia, onde o contêiner os lê. O nome da pasta é o conteúdo."""
    arquivos = {n: (origem / n).read_bytes() for n in ("sitecustomize.py", "iniciar_isolado.py")}
    destino = python / "guardas" / hashlib.sha256(b"\0".join(arquivos.values())).hexdigest()[:16]
    if not destino.is_dir():
        parcial = destino.with_name(f"{destino.name}.{os.getpid()}")
        parcial.mkdir(parents=True, exist_ok=True)
        for n, dados in arquivos.items():
            (parcial / n).write_bytes(dados)
        try:
            parcial.rename(destino)
        except OSError:  # outra execução chegou antes
            shutil.rmtree(parcial, ignore_errors=True)
    return destino


# cada prova roda no contêiner; {porta} é de um servidor que esta função abre fora dele
_PROVAS = {
    "roda": "print('ok')",
    # TokenIsAppContainer: sem isto, uma prova feita fora do contêiner poderia passar por boa
    "está no contêiner": "import sys\nif sys.platform != 'win32': print('ok'); sys.exit()\nimport ctypes\nk, a = ctypes.WinDLL('kernel32'), ctypes.WinDLL('advapi32')\nk.GetCurrentProcess.restype = ctypes.c_void_p\nt, v, n = ctypes.c_void_p(), ctypes.c_uint32(), ctypes.c_uint32()\nassert a.OpenProcessToken(ctypes.c_void_p(k.GetCurrentProcess()), 8, ctypes.byref(t)) and a.GetTokenInformation(t, 29, ctypes.byref(v), 4, ctypes.byref(n))\nprint('ok' if v.value else 'fora do contêiner')",
    "sem rede": "import socket\ntry: socket.create_connection(('127.0.0.1', {porta}), timeout=3)\nexcept OSError: print('ok')\nelse: print('conectou')",
    "não lê a pasta do usuário": "import os\ntry: os.listdir({casa!r})\nexcept OSError: print('ok')\nelse: print('leu')",
    "grava na pasta de trabalho": "import os, tempfile; open('a.txt', 'w').write('a'); tempfile.mkdtemp(); open(os.devnull, 'w').write('x'); print('ok')",
    "abre outro Python": "import subprocess, sys; print(subprocess.run([sys.executable, '-c', 'print(\"ok\")'], capture_output=True, text=True).stdout)",
    "rede entre as próprias partes": "import asyncio; asyncio.run(asyncio.sleep(0)); print('ok')",
}
_ESSENCIAIS = ("roda", "está no contêiner", "sem rede", "não lê a pasta do usuário")


def conferir() -> list[tuple[str, bool, str]]:
    """Prova no próprio computador o que o contêiner faz, sem a guarda no caminho."""
    import socket
    import tempfile

    from .ambiente import Ambiente

    saida = []
    with tempfile.TemporaryDirectory(prefix="agentes-prova-") as t, socket.create_server(("127.0.0.1", 0)) as s:
        amb = Ambiente(Path(t) / "t", timeout_s=60)
        amb._copia = pasta() if sys.platform == "win32" else None
        for nome, codigo in _PROVAS.items():
            codigo = codigo.replace("{porta}", str(s.getsockname()[1])).replace("{casa!r}", repr(os.path.expanduser("~")))
            r = amb.executar([sys.executable, "-I", "-c", codigo])
            saida.append((nome, r.codigo == 0 and r.saida.strip().startswith("ok"), f"código {r.codigo}: {r.saida.strip()}"))
    return saida


def provar() -> tuple[bool, list[tuple[str, bool, str]]]:
    """Roda as provas na cópia. Passou: ela passa a valer. Falhou: é desfeita, porque com ela no lugar e o
    contêiner quebrado nenhum script rodaria."""
    (pasta() / _PROVADO).unlink(missing_ok=True)
    provas = conferir()
    if all(passou for nome, passou, _ in provas if nome in _ESSENCIAIS):
        (pasta() / _PROVADO).write_text(json.dumps([[n, ok] for n, ok, _ in provas], ensure_ascii=False), encoding="utf-8")
        return True, provas
    remover()
    return False, provas


def main(argv: list[str] | None = None) -> int:
    acao = (sys.argv[1:] if argv is None else argv)[:1]
    if sys.platform != "win32" or acao not in (["mostrar"], ["preparar"], ["conferir"], ["remover"]):
        print(__doc__ if sys.platform == "win32" else "Só o Windows precisa disto.", file=sys.stderr)
        return 2
    base, pacotes = _origem()
    if acao == ["preparar"]:
        preparar()
    elif acao == ["remover"]:
        remover()
    cortada = (pasta() / _PROVADO).is_file()
    if acao in (["preparar"], ["conferir"]) and (pasta() / _MARCA).is_file():
        cortada, provas = provar()
        for nome, passou, detalhe in provas:
            print(f"{'passou' if passou else 'FALHOU'}: {nome}" + ("" if passou else f"\n{detalhe}"))
        if not cortada:
            print("A cópia foi desfeita: o contêiner não funcionou neste computador.")
    p = pasta()
    tamanho = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e6 if p.exists() else 0
    print(f"Python de origem (só lido): {base}\nPacotes de origem (só lidos): {pacotes}")
    print(f"Cópia: {p} ({f'{tamanho:.0f} MB' if p.exists() else 'não existe'})\nPermissão na cópia: icacls /grant {LEITURA}")
    print("Rede do Executor cortada pelo sistema: " + ("sim" if cortada else "não, só pela guarda"))
    return 0 if cortada or acao in (["mostrar"], ["remover"]) else 1


if __name__ == "__main__":
    sys.exit(main())
