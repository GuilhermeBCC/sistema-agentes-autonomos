"""Regras da guarda que só valem no Windows, testadas em qualquer sistema.

O arquivo da guarda é importado com outro nome: assim o gancho de auditoria não é instalado
no processo dos testes, e as funções de decisão são chamadas com windows=True.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

import agentes
from agentes.ambiente import Ambiente

ARQ = Path(agentes.__file__).parent / "guarda" / "sitecustomize.py"


@pytest.fixture(scope="module")
def g():
    spec = importlib.util.spec_from_file_location("guarda_em_teste", ARQ)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Dll:
    def __init__(self, nome):
        self._name = nome


@pytest.mark.parametrize("nome", ["kernel32", "KERNEL32.DLL", "shell32"])
def test_windows_carrega_dll_de_console(g, nome):
    assert g._ctypes_permitido("ctypes.dlopen", (nome, 0), windows=True)


@pytest.mark.parametrize(
    "nome",
    [
        "msvcrt", "ws2_32", "advapi32", "ntdll", None,
        # com caminho, poderia ser uma DLL escrita pelo modelo na pasta de trabalho
        "C:\\trabalho\\kernel32.dll", "./kernel32.dll", "kernel32/../x",
    ],
)
def test_windows_recusa_outras_dlls(g, nome):
    assert not g._ctypes_permitido("ctypes.dlopen", (nome, 0), windows=True)


@pytest.mark.parametrize(
    "dll,funcao",
    [("kernel32", "GetStdHandle"), ("kernel32", "WriteConsoleW"), ("kernel32", "SetConsoleTextAttribute"),
     ("shell32", "CommandLineToArgvW"), ("python dll", "PyObject_GetBuffer")],
)
def test_windows_libera_funcoes_de_console(g, dll, funcao):
    assert g._ctypes_permitido("ctypes.dlsym", (Dll(dll), funcao), windows=True)


@pytest.mark.parametrize(
    "dll,funcao",
    [("kernel32", "CreateFileW"), ("kernel32", "CreateProcessW"), ("kernel32", "WriteFile"), ("kernel32", "DeleteFileW"),
     ("kernel32", "LoadLibraryW"), ("kernel32", "GetProcAddress"), ("kernel32", "VirtualProtect"), ("shell32", "ShellExecuteW"),
     ("python dll", "PySys_ResetWarnOptions"), ("C:\\x\\kernel32.dll", "GetStdHandle"), ("kernel32", 1)],
)
def test_windows_recusa_outras_funcoes(g, dll, funcao):
    assert not g._ctypes_permitido("ctypes.dlsym", (Dll(dll), funcao), windows=True)


def test_windows_continua_sem_memoria_crua(g):
    for evento in ("ctypes.cdata", "ctypes.dlsym/handle", "sys.addaudithook"):
        assert not g._ctypes_permitido(evento, (0,), windows=True)


def test_fora_do_windows_nada_de_ctypes_passa(g):
    assert not g._ctypes_permitido("ctypes.dlopen", ("kernel32",), windows=False)
    assert not g._ctypes_permitido("ctypes.dlsym", (Dll("kernel32"), "GetStdHandle"), windows=False)


@pytest.mark.parametrize(
    "linha,esperado",
    [
        ('python -c "print(1)"', ["python", "-c", "print(1)"]),
        ('"C:\\Program Files\\Python\\python.exe" -I x.py', ["C:\\Program Files\\Python\\python.exe", "-I", "x.py"]),
        ('a\\\\"b c" d', ['a\\b c', "d"]),
        ('a\\"b', ['a"b']),
        ('""', [""]),
        ("C:\\dir\\x.py", ["C:\\dir\\x.py"]),
    ],
)
def test_divide_linha_de_comando_como_o_windows(g, linha, esperado):
    assert g._dividir_linha_windows(linha) == esperado


@pytest.mark.parametrize(
    "linha",
    [
        "python.exe -I -c print(1)",  # o furo: a linha chegava inteira e o -I passava
        '"C:\\Python311\\python.exe" -E x.py',
        "cmd.exe /c echo oi",
        "powershell -c whoami",
        "sh -c 'echo oi'",
    ],
)
def test_windows_subprocesso_em_texto_passa_pela_mesma_regra(g, linha):
    assert g._checar_programa(None, linha, windows=True)


def test_windows_subprocesso_python_normal_passa(g):
    assert g._checar_programa(None, '"C:\\Python311\\python.exe" -c "print(1)"', windows=True) is None
    assert g._checar_programa("C:\\Python311\\python.exe", "python -m pytest -q", windows=True) is None


@pytest.mark.parametrize("args", [["-I", "x.py"], ["-Ic", "print(1)"], ["-u", "-sE", "x.py"], ["-X", "utf8", "-S", "x.py"], ["-Wignore", "-I"]])
def test_flags_juntas_que_desligam_a_guarda(g, args):
    assert g._desliga_a_guarda(args)


@pytest.mark.parametrize("args", [["-c", "print('-I')"], ["x.py", "-I"], ["-m", "pytest", "-s"], ["-u", "-X", "utf8", "-c", "pass"], ["-B", "-m", "pytest"]])
def test_flags_normais_passam(g, args):
    assert not g._desliga_a_guarda(args)


# daqui em diante, a guarda de verdade num processo do Executor (só no Windows)
_DIRETO = """_winapi.CreateProcess(None, f'"{sys.executable}" -I -c pass', None, None, 0, 0, None, None, None)"""


@pytest.mark.skipif(sys.platform != "win32", reason="CreateProcess só existe no Windows")
@pytest.mark.parametrize(
    "codigo",
    [
        f"import _winapi, sys; {_DIRETO}",
        # forjar o evento do subprocess não libera a chamada direta
        f"import _winapi, sys; sys.audit('subprocess.Popen', sys.executable, 'python -c pass', None, None); {_DIRETO}",
        # calar o aviso do subprocess também não
        "import subprocess, sys, types; subprocess.sys = types.SimpleNamespace(audit=lambda *a: None); "
        "subprocess.run(['cmd', '/c', 'echo', 'oi'])",
        "import subprocess; subprocess.run(['cmd', '/c', 'echo', 'oi'])",
        "import subprocess, sys; subprocess.run([sys.executable, '-I', '-c', 'pass'])",
    ],
)
def test_guarda_real_bloqueia_processo_no_windows(tmp_path, codigo):
    r = Ambiente(tmp_path).rodar_python(["-c", codigo])
    assert r.trava and r.codigo != 0, r.saida


@pytest.mark.skipif(sys.platform != "win32", reason="CreateProcess só existe no Windows")
def test_guarda_real_libera_subprocessos_python_seguidos(tmp_path):
    codigo = (
        "import subprocess, sys\n"
        "for n in (1, 2):\n"
        "    print(subprocess.run([sys.executable, '-c', f'print({n})'], capture_output=True, text=True).stdout.strip())\n"
    )
    r = Ambiente(tmp_path).rodar_python(["-c", codigo])
    assert r.codigo == 0 and r.saida.split()[:3].count("2") == 1, r.saida
