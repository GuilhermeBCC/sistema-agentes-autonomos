"""A cópia do Python para o contêiner do Windows: o que entra, quando atualiza e como se desfaz.
A permissão é trocada por um registro, então isto roda em qualquer sistema."""
import os

import pytest

from agentes import python_isolado as pi


@pytest.fixture
def origem(tmp_path, monkeypatch):
    base, venv = tmp_path / "Python", tmp_path / "venv" / "Lib" / "site-packages"
    for rel in ("python.exe", "python311.dll", "DLLs/_socket.pyd", "Lib/os.py", "Lib/json/__init__.py", "Lib/test/test_os.py", "Lib/site-packages/global.py", "Doc/x.html", "tcl/t.tcl"):
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rel, encoding="utf-8")
    (venv / "pytest-9.0.dist-info").mkdir(parents=True)
    (venv / "pytest.py").write_text("pytest", encoding="utf-8")
    monkeypatch.setattr(pi, "_origem", lambda: (base, venv))
    monkeypatch.setattr(pi.sys, "platform", "win32")
    monkeypatch.setenv("AGENTES_PYTHON_ISOLADO", str(tmp_path / "copias"))
    monkeypatch.setattr(pi, "conferir", lambda: [(n, True, "") for n in pi._PROVAS])
    return base, venv


def _arquivos(p):
    return {f.relative_to(p).as_posix(): f.stat().st_mtime_ns for f in p.rglob("*") if f.is_file()}


def test_copia_o_necessario_e_nao_toca_na_origem(origem):
    base, venv = origem
    antes = _arquivos(base), _arquivos(venv)
    liberadas = []
    assert pi.pronto() is None
    p = pi.preparar(liberar=lambda x: liberadas.append((x, list(x.iterdir()))))
    tem = _arquivos(p)
    assert {"python.exe", "python311.dll", "DLLs/_socket.pyd", "Lib/os.py", "Lib/json/__init__.py", "Lib/site-packages/pytest.py"} <= set(tem)
    assert not {"Lib/test/test_os.py", "Lib/site-packages/global.py", "Doc/x.html", "tcl/t.tcl"} & set(tem)
    assert liberadas == [(p.with_name(p.name + ".parcial"), [])]  # só a cópia, e antes de ter arquivos
    assert (_arquivos(base), _arquivos(venv)) == antes
    assert pi.pronto() is None  # existir não basta: só vale depois da prova
    assert pi.provar()[0] and pi.pronto() == p


def test_pacote_novo_atualiza_e_remover_desfaz(origem, monkeypatch):
    _, venv = origem
    p = pi.preparar(liberar=lambda x: None)
    pi.provar()
    (venv / "novo-1.0.dist-info").mkdir()
    (venv / "novo.py").write_text("novo", encoding="utf-8")
    monkeypatch.setattr(pi.preparar, "__defaults__", (lambda x: None,))
    assert pi.pronto() == p and (p / "Lib" / "site-packages" / "novo.py").exists()
    (venv / "outro-1.0.dist-info").mkdir()
    monkeypatch.setattr(pi, "conferir", lambda: [("roda", False, "")])  # a cópia refeita também é provada
    assert pi.pronto() is None and not p.exists()
    pi.remover()
    assert pi.pronto() is None


def test_copia_pela_metade_nao_conta(origem):
    def quebra(x):
        raise OSError("sem permissão")

    with pytest.raises(OSError):
        pi.preparar(liberar=quebra)
    assert pi.pronto() is None


def test_guarda_na_copia_segue_o_conteudo(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d, texto in ((a, "1"), (b, "2")):
        d.mkdir()
        for n in ("sitecustomize.py", "iniciar_isolado.py"):
            (d / n).write_text(texto, encoding="utf-8")
    g1, g2 = pi.guarda_legivel(tmp_path / "py", a), pi.guarda_legivel(tmp_path / "py", b)
    assert g1 != g2 and g1 == pi.guarda_legivel(tmp_path / "py", a)
    assert (g2 / "sitecustomize.py").read_text(encoding="utf-8") == "2" and len(os.listdir(tmp_path / "py" / "guardas")) == 2


def test_mostrar_nao_muda_nada(origem, tmp_path, capsys):
    assert pi.main(["mostrar"]) == 0
    assert "não existe" in capsys.readouterr().out and not (tmp_path / "copias").exists()
    assert pi.main(["outra"]) == 2


@pytest.mark.parametrize("falha,codigo", [(None, 0), ("abre outro Python", 0), ("sem rede", 1), ("roda", 1)])
def test_preparar_so_deixa_a_copia_se_a_prova_passar(origem, monkeypatch, capsys, falha, codigo):
    monkeypatch.setattr(pi.preparar, "__defaults__", (lambda x: None,))
    monkeypatch.setattr(pi, "conferir", lambda: [(n, n != falha, "") for n in pi._PROVAS])
    assert pi.main(["preparar"]) == codigo and pi.pasta().exists() == (codigo == 0)
    saida = capsys.readouterr().out
    assert ("cortada pelo sistema: sim" in saida) == (codigo == 0) and (falha is None or f"FALHOU: {falha}" in saida)


@pytest.mark.skipif(os.name == "nt", reason="no Windows, as provas rodam de verdade pelo comando conferir")
def test_as_provas_valem_tambem_no_isolamento_do_linux():
    provas = {nome: passou for nome, passou, _ in pi.conferir()}
    assert provas.pop("não lê a pasta do usuário") is False  # no Linux a leitura é livre
    assert all(provas.values()), provas
