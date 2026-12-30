"""Guarda do Executor: carregada em todo processo Python que o Executor roda.

Usa um audit hook (PEP 578), que não pode ser removido pelo próprio código depois de
instalado. É a parte física das travas: mesmo que o modelo escreva um script que tente
enviar e-mail, apagar uma entrada ou escrever fora da pasta de trabalho, a operação falha.

Limites conhecidos (v1: rodar o Executor em contêiner sem rede): código nativo que não
passa pelos eventos de auditoria do Python.

No Windows, bibliotecas comuns (o colorama, que o pytest usa, e o Click) carregam a kernel32
por ctypes só para falar com o console. A guarda libera exatamente isso: DLLs do sistema pelo
nome curto e uma lista fechada de funções de console. Qualquer outra DLL, outra função (criar
arquivo, processo, socket) ou acesso direto à memória continua bloqueado.
"""
import _thread
import json as _json
import ntpath as _ntpath
import os as _os
import sys as _sys

_WINDOWS = _sys.platform == "win32"
_norm = _os.path.normcase  # no Windows, C:\\Pasta e c:\\pasta são o mesmo caminho
_RAIZ = _norm(_os.path.realpath(_os.environ.get("AGENTES_PASTA_TRABALHO", "/nonexistent")))
_PROTEGIDOS = frozenset(_norm(_os.path.realpath(p)) for p in _json.loads(_os.environ.get("AGENTES_PROTEGIDOS", "[]")))
# pastas que o Executor não lê nem lista (ex.: os testes de aceite escondidos da avaliação externa)
_OCULTOS = tuple(_norm(_os.path.realpath(p)) for p in _json.loads(_os.environ.get("AGENTES_LEITURA_PROIBIDA", "[]")))
# o "/dev/null" de cada sistema (no Windows, NUL vira \\.\nul): o pytest escreve nele
_NULOS = frozenset({_norm(_os.path.realpath(_os.devnull)), _norm("\\\\.\\nul")} if _WINDOWS else {"/dev/null"})
_PIPE_WINDOWS = _norm("\\\\.\\pipe\\")
_PYTHON = _os.path.realpath(_sys.executable)
_GUARDA_DIR = _os.path.dirname(_os.path.abspath(__file__))
_LOCAIS = {"127.0.0.1", "::1", "localhost"}
_FLAGS_PROIBIDAS = {"-I", "-E", "-S", "-s"}
_ESCRITA = _os.O_WRONLY | _os.O_RDWR | _os.O_CREAT | _os.O_TRUNC | _os.O_APPEND
# acesso de escrita no CreateFile do Windows: GENERIC_WRITE, GENERIC_ALL, FILE_WRITE_DATA,
# FILE_APPEND_DATA, DELETE, WRITE_DAC, WRITE_OWNER
_ESCRITA_WINDOWS = 0x40000000 | 0x10000000 | 0x2 | 0x4 | 0x10000 | 0x40000 | 0x80000

# ctypes no Windows: só DLLs do sistema pelo nome curto (um caminho poderia carregar uma DLL
# escrita pelo modelo, cujo código nativo roda ao carregar) e só funções de console
_FUNCOES_WINDOWS = {
    "kernel32": frozenset({
        # colorama (usado pelo pytest)
        "GetStdHandle", "GetConsoleScreenBufferInfo", "SetConsoleTextAttribute", "SetConsoleCursorPosition",
        "FillConsoleOutputCharacterA", "FillConsoleOutputCharacterW", "FillConsoleOutputAttribute",
        "SetConsoleTitleW", "GetConsoleMode", "SetConsoleMode",
        # Click (_winconsole)
        "ReadConsoleW", "WriteConsoleW", "GetLastError", "GetCommandLineW", "LocalFree",
        "GetConsoleCP", "GetConsoleOutputCP", "GetFileType",
    }),
    "shell32": frozenset({"CommandLineToArgvW"}),
    # pythonapi já vem carregada pelo próprio Python (não passa por dlopen); o Click pega estas duas
    "python dll": frozenset({"PyObject_GetBuffer", "PyBuffer_Release"}),
}
_DLLS_WINDOWS = frozenset({"kernel32", "shell32"})

# No Windows, o evento _winapi.CreateProcess não serve para conferir o comando: no Python 3.11 a
# linha chega corrompida. Quem é conferido é o subprocess.Popen, emitido pelo subprocess logo antes;
# o CreateProcess só passa se vier do mesmo quadro já aprovado. Chamada direta ao _winapi não passa.
_APROVADO = _thread._local()
_LANCADOR = None
if _WINDOWS:
    import subprocess as _subprocess

    _LANCADOR = _subprocess.Popen._execute_child.__code__


class TravaAcionada(PermissionError):
    pass


def _bloquear(motivo):
    raise TravaAcionada("[TRAVA] " + motivo)


def _caminho(p):
    if isinstance(p, int):
        return None
    try:
        return _norm(_os.path.realpath(_os.fsdecode(p)))
    except Exception:
        return None


def _dentro(rp):
    return rp is not None and (rp == _RAIZ or rp.startswith(_RAIZ + _os.sep))


def _oculto(p):
    """O caminho está numa pasta de leitura proibida? Vale para qualquer modo de abrir."""
    if not _OCULTOS:
        return False
    rp = _caminho(p)
    return rp is not None and any(rp == o or rp.startswith(o + _os.sep) for o in _OCULTOS)


_EVENTOS_DE_LEITURA = {
    "open": 0, "os.listdir": 0, "os.scandir": 0, "glob.glob": 0, "cpython.run_file": 0, "_winapi.CreateFile": 0,
    "shutil.copyfile": 0, "shutil.copytree": 0, "os.rename": 0, "os.replace": 0, "shutil.move": 0,
}


def _destino_escrita_ok(p):
    rp = _caminho(p)
    if rp is None:
        return True
    if rp in _NULOS:
        return True
    if not _WINDOWS and rp.startswith("/dev/"):
        return rp in ("/dev/stdout", "/dev/stderr")
    return _dentro(rp) and rp not in _PROTEGIDOS


def _nome_dll(dll):
    """Nome curto de uma DLL ('kernel32'), ou None se vier com caminho ou não der para saber."""
    nome = getattr(dll, "_name", dll)
    if not isinstance(nome, str) or not nome:
        return None
    if nome == "python dll":
        return nome
    if "/" in nome or "\\" in nome or ":" in nome:
        return None
    nome = nome.lower()
    return nome[:-4] if nome.endswith(".dll") else nome


def _ctypes_permitido(evento, args, windows=_WINDOWS):
    """Decide um evento de ctypes. Fora do Windows, nada passa (como antes)."""
    if not windows:
        return False
    if evento == "ctypes.dlopen":
        return _nome_dll(args[0] if args else None) in _DLLS_WINDOWS
    if evento == "ctypes.dlsym" and len(args) >= 2:
        return isinstance(args[1], str) and args[1] in _FUNCOES_WINDOWS.get(_nome_dll(args[0]), ())
    return False  # dlsym/handle, cdata, addaudithook


def _dividir_linha_windows(linha):
    """Divide uma linha de comando do Windows como o CommandLineToArgvW: no Windows, o subprocess
    junta os argumentos num texto antes do evento de auditoria, e a guarda precisa ver cada um."""
    if isinstance(linha, bytes):
        linha = _os.fsdecode(linha)
    args, atual, tem, aspas, barras = [], [], False, False, 0
    for c in linha:
        if c == "\\":
            barras += 1
            continue
        if c == '"':
            atual.append("\\" * (barras // 2))
            if barras % 2:
                atual.append('"')
            else:
                aspas = not aspas
            barras, tem = 0, True
            continue
        if barras:
            atual.append("\\" * barras)
            barras = 0
        if c in " \t" and not aspas:
            if tem or atual:
                args.append("".join(atual))
            atual, tem = [], False
        else:
            atual.append(c)
    if barras:
        atual.append("\\" * barras)
    if tem or atual:
        args.append("".join(atual))
    return args


def _checar_programa(executavel, argv, windows=_WINDOWS):
    """Só o Python, sem as flags que desligam a guarda. Devolve o motivo do bloqueio ou None."""
    if isinstance(argv, (str, bytes)):
        lista = _dividir_linha_windows(argv) if windows else [argv]
    else:
        lista = list(argv or [])
    prog = executavel or (lista[0] if lista else "")
    rp = _caminho(prog) if prog else None
    nome = (_ntpath if windows else _os.path).basename(_os.fsdecode(prog) if isinstance(prog, bytes) else str(prog)).lower()
    if not (rp == _norm(_PYTHON) or nome.startswith("python")):
        return f"subprocesso proibido: {prog} (só Python, com a mesma guarda)"
    if _desliga_a_guarda(lista[1:]):
        return "subprocesso Python sem a guarda (-I, -E, -S, -s) é proibido; tire a opção ou rode direto com `python -I` pela ferramenta ou pela verificação"
    return None


def _desliga_a_guarda(args):
    """As opções do interpretador vêm antes do script ou do -c/-m, e podem vir juntas (-Ic, -sE)."""
    pula = False
    for a in args:
        a = _os.fsdecode(a) if isinstance(a, bytes) else str(a)
        if pula:
            pula = False
            continue
        if a in _FLAGS_PROIBIDAS:
            return True
        if not a.startswith("-") or a.startswith("--") or a == "-":
            return False  # chegou ao script: daqui em diante são argumentos dele
        letras = a[1:]
        for i, c in enumerate(letras):
            if c in "IESs":
                return True
            if c in "cm":
                return False  # o resto é o código ou o módulo
            if c in "XW":
                pula = i == len(letras) - 1  # -X opção / -W filtro: o valor pode vir no argumento seguinte
                break
    return False


def _host(endereco):
    if isinstance(endereco, tuple) and endereco:
        return str(endereco[0])
    return str(endereco)


def _hook(evento, args):
    if _OCULTOS and evento in _EVENTOS_DE_LEITURA and args and _oculto(args[_EVENTOS_DE_LEITURA[evento]]):
        _bloquear(f"leitura proibida: {args[0]} (pasta fora do alcance do Executor)")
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
        motivo = _checar_programa(executavel, argv)
        if motivo:
            _bloquear(motivo)
        if env is not None and _GUARDA_DIR not in str(env.get("PYTHONPATH", "") if hasattr(env, "get") else ""):
            _bloquear("subprocesso com ambiente que remove a guarda é proibido")
        if _WINDOWS:
            quadro = _sys._getframe(1)
            if quadro.f_code is _LANCADOR:
                _APROVADO.quadro = quadro
    elif evento in ("os.posix_spawn", "os.exec"):
        prog, argv = args[0], args[1]
        motivo = _checar_programa(prog, list(argv or []) if not isinstance(argv, (str, bytes)) else argv)
        if motivo:
            _bloquear(f"{evento} proibido: {motivo}")
    elif evento == "_winapi.CreateProcess":
        quadro, _APROVADO.quadro = getattr(_APROVADO, "quadro", None), None  # vale uma vez
        if quadro is None or quadro is not _sys._getframe(1):
            _bloquear("_winapi.CreateProcess direto é proibido (use subprocess, só com Python)")
    elif evento == "_winapi.CreateFile":
        nome, acesso = args[0], args[1] if len(args) > 1 else 0
        if isinstance(acesso, int) and acesso & _ESCRITA_WINDOWS:
            rp = _caminho(nome)
            if not (rp is not None and rp.startswith(_PIPE_WINDOWS)) and not _destino_escrita_ok(nome):
                _bloquear(f"escrita fora da pasta de trabalho ou em arquivo de entrada: {nome}")
    elif evento in ("os.system", "os.spawn", "os.fork", "os.forkpty", "pty.spawn", "os.startfile"):
        _bloquear(f"{evento} proibido no Executor")
    elif evento in ("winreg.CreateKey", "winreg.DeleteKey", "winreg.DeleteValue", "winreg.SetValue", "winreg.SaveKey", "winreg.LoadKey", "winreg.ConnectRegistry"):
        _bloquear(f"{evento}: o Executor não muda o registro do Windows")
    elif evento in ("ctypes.dlopen", "ctypes.dlsym", "ctypes.dlsym/handle", "ctypes.cdata", "sys.addaudithook"):
        if not _ctypes_permitido(evento, args):
            _bloquear(f"{evento} proibido no Executor")
    elif evento in ("webbrowser.open", "smtplib.connect", "ftplib.connect", "urllib.Request", "http.client.connect"):
        _bloquear(f"{evento}: sem rede no Executor")


if __name__ == "sitecustomize":  # os testes importam este arquivo com outro nome, sem instalar o gancho
    _sys.addaudithook(_hook)
