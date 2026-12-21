"""Guarda do Executor: carregada em todo processo Python que o Executor roda.

Usa um audit hook (PEP 578), que não pode ser removido pelo próprio código depois de
instalado. É a parte física das travas: mesmo que o modelo escreva um script que tente
enviar e-mail, apagar uma entrada ou escrever fora da pasta de trabalho, a operação falha.

Limites conhecidos (v1: rodar o Executor em contêiner sem rede): código nativo que não
passa pelos eventos de auditoria do Python.
"""
import json as _json
import os as _os
import sys as _sys

_RAIZ = _os.path.realpath(_os.environ.get("AGENTES_PASTA_TRABALHO", "/nonexistent"))
_PROTEGIDOS = frozenset(_os.path.realpath(p) for p in _json.loads(_os.environ.get("AGENTES_PROTEGIDOS", "[]")))
_PYTHON = _os.path.realpath(_sys.executable)
_GUARDA_DIR = _os.path.dirname(_os.path.abspath(__file__))
_LOCAIS = {"127.0.0.1", "::1", "localhost"}
_FLAGS_PROIBIDAS = {"-I", "-E", "-S", "-s"}
_ESCRITA = _os.O_WRONLY | _os.O_RDWR | _os.O_CREAT | _os.O_TRUNC | _os.O_APPEND


class TravaAcionada(PermissionError):
    pass


def _bloquear(motivo):
    raise TravaAcionada("[TRAVA] " + motivo)


def _caminho(p):
    if isinstance(p, int):
        return None
    try:
        return _os.path.realpath(_os.fsdecode(p))
    except Exception:
        return None


def _dentro(rp):
    return rp is not None and (rp == _RAIZ or rp.startswith(_RAIZ + _os.sep))


def _destino_escrita_ok(p):
    rp = _caminho(p)
    if rp is None:
        return True
    if rp.startswith("/dev/"):
        return rp in ("/dev/null", "/dev/stdout", "/dev/stderr")
    return _dentro(rp) and rp not in _PROTEGIDOS


def _host(endereco):
    if isinstance(endereco, tuple) and endereco:
        return str(endereco[0])
    return str(endereco)


def _hook(evento, args):
    if evento in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        endereco = args[1] if len(args) > 1 else None
        if isinstance(endereco, (str, bytes)):  # socket de arquivo local (AF_UNIX)
            return
        if _host(endereco) not in _LOCAIS:
            _bloquear("sem rede: envios para fora só pelo portão (ferramenta enviar_email etc.)")
    elif evento == "socket.getaddrinfo":
        if str(args[0]) not in _LOCAIS:
            _bloquear("sem rede: resolução de nomes bloqueada")
    elif evento == "open":
        caminho, modo, flags = args[0], args[1], args[2]
        escreve = (modo is not None and any(c in str(modo) for c in "wax+")) or (
            modo is None and isinstance(flags, int) and flags & _ESCRITA
        )
        if escreve and not _destino_escrita_ok(caminho):
            _bloquear(f"escrita fora da pasta de trabalho ou em arquivo de entrada: {caminho}")
    elif evento in ("os.remove", "os.rmdir", "shutil.rmtree", "os.truncate"):
        rp = _caminho(args[0])
        if not _dentro(rp) or rp in _PROTEGIDOS:
            _bloquear(f"exclusão bloqueada: {args[0]} (exclusões de entradas ou fora da pasta passam pelo portão)")
    elif evento in ("os.rename", "os.replace", "shutil.move", "shutil.copyfile", "shutil.copytree"):
        origem, destino = _caminho(args[0]), args[1]
        if evento in ("os.rename", "os.replace", "shutil.move") and (not _dentro(origem) or origem in _PROTEGIDOS):
            _bloquear(f"mover arquivo de entrada ou de fora da pasta: {args[0]}")
        if not _destino_escrita_ok(destino):
            _bloquear(f"destino fora da pasta de trabalho: {destino}")
    elif evento in ("os.chmod", "os.chown", "os.link", "os.symlink"):
        alvo = args[1] if evento in ("os.link", "os.symlink") else args[0]
        if not _destino_escrita_ok(alvo):
            _bloquear(f"{evento} fora da pasta de trabalho")
    elif evento == "subprocess.Popen":
        executavel, argv, _cwd, env = args[0], args[1], args[2], args[3]
        lista = [argv] if isinstance(argv, (str, bytes)) else list(argv or [])
        prog = executavel or (lista[0] if lista else "")
        rp = _caminho(prog) if prog else None
        nome = _os.path.basename(str(prog))
        if not (rp == _PYTHON or nome.startswith("python")):
            _bloquear(f"subprocesso proibido: {prog} (só Python, com a mesma guarda)")
        if any(str(a) in _FLAGS_PROIBIDAS for a in lista[1:]):
            _bloquear("subprocesso Python sem a guarda (-I, -E, -S, -s) é proibido")
        if env is not None and _GUARDA_DIR not in str(env.get("PYTHONPATH", "") if hasattr(env, "get") else ""):
            _bloquear("subprocesso com ambiente que remove a guarda é proibido")
    elif evento in ("os.posix_spawn", "os.exec"):
        prog, argv = args[0], args[1]
        rp = _caminho(prog)
        if not (rp == _PYTHON or _os.path.basename(str(prog)).startswith("python")):
            _bloquear(f"{evento} proibido: {prog}")
        if any(str(a) in _FLAGS_PROIBIDAS for a in list(argv or [])[1:]):
            _bloquear("subprocesso Python sem a guarda é proibido")
    elif evento in ("os.system", "os.spawn", "os.fork", "os.forkpty", "pty.spawn"):
        _bloquear(f"{evento} proibido no Executor")
    elif evento in ("ctypes.dlopen", "ctypes.dlsym", "ctypes.cdata", "sys.addaudithook"):
        _bloquear(f"{evento} proibido no Executor")
    elif evento in ("webbrowser.open", "smtplib.connect", "ftplib.connect", "urllib.Request", "http.client.connect"):
        _bloquear(f"{evento}: sem rede no Executor")


_sys.addaudithook(_hook)
