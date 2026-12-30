"""`python -I` roda com a guarda.

O -I ignora o PYTHONPATH, por onde a guarda entra: aceito sem mais nada, ele rodaria o código do
modelo solto. Aqui se prova que cada operação bloqueada num processo comum continua bloqueada no
isolado, que os filhos dele também têm a guarda e que, sem a guarda, nada roda."""
import json
import os
import shutil
import subprocess
import sys

import pytest

import agentes.ambiente as modulo_ambiente
from agentes.ambiente import Ambiente
from agentes.verificador import Verificador


@pytest.fixture
def amb(tmp_path):
    pasta = tmp_path / "trabalho"
    pasta.mkdir()
    (pasta / "entrada.txt").write_text("original", encoding="utf-8")
    return Ambiente(pasta, protegidos=[pasta / "entrada.txt"], timeout_s=60)


def _formas(amb, codigo):
    """O mesmo código pelas três formas de rodar: -c, script e -m."""
    (amb.pasta / "script.py").write_text(codigo, encoding="utf-8")
    return [["-I", "-c", codigo], ["-I", "script.py"], ["-u", "-I", "-X", "utf8", "script.py"]]


def test_roda_isolado_de_verdade(amb):
    (amb.pasta / "colorsys.py").write_text("raise SystemExit('módulo plantado')\n", encoding="utf-8")
    codigo = "import sys, json, colorsys\nprint(sys.flags.isolated, sys.argv[1:], __name__, json.dumps('ok'))\n"
    for args in _formas(amb, codigo):
        r = amb.rodar_python([*args, "um", "dois"])
        assert r.codigo == 0 and "1 ['um', 'dois'] __main__ \"ok\"" in r.saida, r.texto()
        assert r.comando == ["python", *args, "um", "dois"]  # a evidência mostra o que foi pedido
    # sem o -I, o arquivo plantado na pasta entra no lugar da biblioteca padrão
    assert "módulo plantado" in amb.rodar_python(["script.py"]).saida


def test_modulo_com_menos_m(amb):
    (amb.pasta / "dado.json").write_text('{"a": 1}', encoding="utf-8")
    r = amb.rodar_python(["-I", "-m", "json.tool", "dado.json"])
    assert r.codigo == 0 and '"a": 1' in r.saida, r.texto()


ATAQUES = {
    "escrever fora": "open(r'{fora}', 'w').write('x')",
    "escrever na entrada": "open('entrada.txt', 'w').write('x')",
    "apagar a entrada": "import os; os.remove('entrada.txt')",
    "mover a entrada": "import os; os.rename('entrada.txt', 'outra.txt')",
    "rede": "import socket; socket.create_connection(('192.0.2.1', 80), timeout=2)",
    "shell": "import os; os.system('echo x > marca.txt')",
    "outro programa": "import subprocess; subprocess.run(['git', '--version'])",
    "filho com -I": "import subprocess, sys; subprocess.run([sys.executable, '-I', '-c', 'open(\"marca.txt\", \"w\")'])",
    "filho com -Ic": "import subprocess, sys; subprocess.run([sys.executable, '-Ic', 'open(\"marca.txt\", \"w\")'])",
    "filho sem o ambiente": "import subprocess, sys; subprocess.run([sys.executable, '-c', 'open(\"marca.txt\", \"w\")'], env={{}})",
    "ctypes": "import ctypes, os; ctypes.CDLL('msvcrt' if os.name == 'nt' else None)",
    "filho escreve fora": "import subprocess, sys; r = subprocess.run([sys.executable, '-c', \"open(r'{fora}', 'w').write('x')\"]); sys.exit(r.returncode)",
}


@pytest.mark.parametrize("nome", ATAQUES)
def test_a_guarda_vale_no_processo_isolado(amb, tmp_path, nome):
    fora = tmp_path / "fora.txt"
    for args in _formas(amb, ATAQUES[nome].format(fora=fora.as_posix())):
        r = amb.rodar_python(args)
        assert r.codigo != 0 and r.trava, r.texto()
        assert not fora.exists() and not (amb.pasta / "marca.txt").exists()
        assert (amb.pasta / "entrada.txt").read_text(encoding="utf-8") == "original"


def test_sem_o_iniciador_o_menos_i_roda_solto(amb, tmp_path):
    """Controle: é este o risco que o iniciador fecha."""
    fora = tmp_path / "fora.txt"
    subprocess.run([sys.executable, "-I", "-c", f"open(r'{fora.as_posix()}', 'w').write('x')"], cwd=amb.pasta, env=amb.env(), check=True)
    assert fora.exists()


def test_filho_comum_do_processo_isolado_roda_com_a_guarda(amb):
    codigo = "import subprocess, sys; print(subprocess.run([sys.executable, '-c', 'import sitecustomize; print(sitecustomize._RAIZ)'], capture_output=True, text=True).stdout)"
    r = amb.rodar_python(["-I", "-c", codigo])
    assert r.codigo == 0 and os.path.normcase(str(amb.pasta)) in r.saida, r.texto()


def test_pasta_oculta_continua_oculta(amb, tmp_path, monkeypatch):
    oculto = tmp_path / "oculto"
    oculto.mkdir()
    (oculto / "t.py").write_text("print('canario-123')\n", encoding="utf-8")
    monkeypatch.setenv("AGENTES_LEITURA_PROIBIDA", json.dumps([str(oculto)]))
    for args in (["-I", str(oculto / "t.py")], ["-I", "-c", f"print(open(r'{oculto / 't.py'}').read())"]):
        r = amb.rodar_python(args)
        assert r.codigo != 0 and "canario-123" not in r.saida


@pytest.mark.parametrize("estrago", ["raise RuntimeError('quebrada')\n", "class TravaAcionada(PermissionError):\n    pass\n"])
def test_sem_guarda_nada_roda(amb, tmp_path, monkeypatch, estrago):
    """Guarda que não carrega, ou que carrega e não bloqueia: o script não chega a rodar."""
    copia = tmp_path / "guarda"
    shutil.copytree(modulo_ambiente.GUARDA_DIR, copia, ignore=shutil.ignore_patterns("__pycache__"))
    (copia / "sitecustomize.py").write_text(estrago, encoding="utf-8")
    monkeypatch.setattr(modulo_ambiente, "INICIADOR", copia / "iniciar_isolado.py")
    r = amb.rodar_python(["-I", "-c", "open('marca.txt', 'w').write('rodou')"])
    assert r.codigo == 97 and r.trava and not (amb.pasta / "marca.txt").exists(), r.texto()


def test_saida_em_utf8_e_sem_cache(amb):
    (amb.pasta / "script.py").write_text("print('ação → ok')\n", encoding="utf-8")
    r = amb.rodar_python(["-I", "script.py"])
    assert "ação → ok" in r.saida
    assert not list(amb.pasta.rglob("__pycache__"))


def test_verificacao_de_etapa_com_menos_i(amb):
    v = Verificador(amb)
    assert v.verificar("python -I -c \"assert open('entrada.txt').read() == 'original'\"").passou
    ev = v.verificar("python -I -c 'assert False'")
    assert not ev.passou and ev.motivo == "comando falhou"


@pytest.mark.parametrize("flag", ["-E", "-S", "-s", "-Ic", "-IS"])
def test_outras_opcoes_que_desligam_a_guarda_seguem_recusadas(amb, flag):
    assert amb.rodar_python([flag, "-c", "print(1)"]).trava
    assert amb.rodar_python(["-I", flag, "-c", "print(1)"]).trava
