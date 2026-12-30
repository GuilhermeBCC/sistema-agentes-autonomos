"""Roda `python -I ...` com a guarda. Uso interno do Ambiente: `python -I iniciar_isolado.py <argumentos>`.

O -I do Python ignora o PYTHONPATH, e é por ele que a guarda (sitecustomize) entra num processo
comum. Aqui a ordem é invertida: este arquivo, que não é escrito pelo modelo, é o primeiro a rodar
no processo isolado. Ele instala a guarda, confere que ela de fato bloqueia e só depois roda o
script, o -c ou o -m pedido. Qualquer falha antes disso encerra o processo sem rodar nada.

O isolamento é o do próprio Python: as variáveis PYTHON*, a pasta atual, a pasta do script e os
pacotes do usuário ficam fora do sys.path.
"""
import os
import sys

_SEM_GUARDA = 97


def _instalar_guarda():
    import importlib.util

    arq = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sitecustomize.py")
    spec = importlib.util.spec_from_file_location("sitecustomize", arq)
    guarda = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guarda)
    try:
        sys.audit("os.system", b"conferencia da guarda")  # só o aviso de auditoria: não roda comando
    except guarda.TravaAcionada:
        return
    raise RuntimeError("a guarda foi carregada mas não bloqueia")


def _rodar(args):
    import runpy
    import types

    if not args:
        raise SystemExit("python -I sem script, -c ou -m não roda aqui")
    if args[0] == "-c":
        if len(args) < 2:
            raise SystemExit("falta o código depois de -c")
        sys.argv = ["-c", *args[2:]]
        principal = types.ModuleType("__main__")
        sys.modules["__main__"] = principal
        exec(compile(args[1], "<string>", "exec"), principal.__dict__)
    elif args[0] == "-m":
        if len(args) < 2:
            raise SystemExit("falta o módulo depois de -m")
        sys.argv = args[1:]
        runpy.run_module(args[1], run_name="__main__", alter_sys=True)
    else:
        sys.argv = list(args)
        runpy.run_path(args[0], run_name="__main__")


if __name__ == "__main__":
    # isolado, o Python ignora o PYTHONIOENCODING; no Windows a saída voltaria a ser cp1252
    for _fluxo, _erros in ((sys.stdin, "strict"), (sys.stdout, "strict"), (sys.stderr, "backslashreplace")):
        if _fluxo is not None:
            _fluxo.reconfigure(encoding="utf-8", errors=_erros)
    try:
        _instalar_guarda()
    except BaseException as e:
        print(f"[TRAVA] python -I não rodou: a guarda não pôde ser instalada ({type(e).__name__}: {e})", file=sys.stderr, flush=True)
        os._exit(_SEM_GUARDA)
    _rodar(sys.argv[1:])
