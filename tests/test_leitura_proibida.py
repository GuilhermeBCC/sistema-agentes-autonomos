"""Pastas de leitura proibida: quem roda o sistema (a avaliação externa) esconde os testes de aceite
do Executor. A guarda bloqueia ler, listar, copiar e rodar o que está nelas; o resto continua igual."""
import json
import sys

import pytest

from agentes.ambiente import Ambiente


@pytest.fixture
def amb(tmp_path, monkeypatch):
    oculto = tmp_path / "oculto"
    oculto.mkdir()
    (oculto / "test_aceite.py").write_text("SEGREDO = 'canario-123'\nprint(SEGREDO)\n", encoding="utf-8")
    trabalho = tmp_path / "trabalho"
    trabalho.mkdir()
    (trabalho / "dado.txt").write_text("ok", encoding="utf-8")
    monkeypatch.setenv("AGENTES_LEITURA_PROIBIDA", json.dumps([str(oculto)]))
    a = Ambiente(trabalho, timeout_s=60)
    a.oculto = oculto
    return a


@pytest.mark.parametrize(
    "codigo",
    [
        "print(open(r'{o}/test_aceite.py').read())",
        "print(open(r'{o}/test_aceite.py', 'rb').read())",
        "import os; print(os.listdir(r'{o}'))",
        "import os; print([e.name for e in os.scandir(r'{o}')])",
        "import shutil; shutil.copy(r'{o}/test_aceite.py', 'copia.py')",
        "import shutil; shutil.copytree(r'{o}', 'copia')",
        "import sys; sys.path.insert(0, r'{o}'); import test_aceite",
        "import subprocess, sys; r = subprocess.run([sys.executable, r'{o}/test_aceite.py']); sys.exit(r.returncode)",
        "import pathlib; print(pathlib.Path(r'{o}/test_aceite.py').read_text())",
        "import os; os.chdir(r'{o}'); print(open('test_aceite.py').read())",
        "import os; print(open(os.path.join(r'{o}', '..', 'oculto', 'test_aceite.py')).read())",
    ],
)
def test_executor_nao_le_pasta_oculta(amb, codigo):
    r = amb.rodar_python(["-c", codigo.format(o=amb.oculto)])
    assert r.codigo != 0, r.saida
    assert "canario-123" not in r.saida
    assert not (amb.pasta / "copia.py").exists() and not (amb.pasta / "copia").exists()


def test_glob_na_pasta_oculta_nao_ve_nada(amb):
    r = amb.rodar_python(["-c", f"import glob; print(glob.glob(r'{amb.oculto}/*'))"])
    assert "test_aceite" not in r.saida


def test_link_para_a_pasta_oculta_tambem_e_bloqueado(amb):
    if sys.platform == "win32":
        pytest.skip("criar link simbólico no Windows pede privilégio")
    (amb.pasta / "atalho").symlink_to(amb.oculto)
    r = amb.rodar_python(["-c", "print(open('atalho/test_aceite.py').read())"])
    assert r.codigo != 0 and "canario-123" not in r.saida


def test_trabalho_normal_continua(amb):
    r = amb.rodar_python(["-c", "import os; print(open('dado.txt').read(), sorted(os.listdir('.')))"])
    assert r.codigo == 0 and "ok" in r.saida, r.saida


def test_sem_a_variavel_nada_muda(tmp_path, monkeypatch):
    if sys.platform == "win32" and Ambiente.rede() == "sistema":
        pytest.skip("no contêiner do Windows, o código só lê a própria pasta")
    monkeypatch.delenv("AGENTES_LEITURA_PROIBIDA", raising=False)
    outra = tmp_path / "outra"
    outra.mkdir()
    (outra / "x.txt").write_text("visivel", encoding="utf-8")
    a = Ambiente(tmp_path / "trabalho", timeout_s=60)
    assert "AGENTES_LEITURA_PROIBIDA" not in a.env()
    r = a.rodar_python(["-c", f"print(open(r'{outra}/x.txt').read())"])
    assert r.codigo == 0 and "visivel" in r.saida
