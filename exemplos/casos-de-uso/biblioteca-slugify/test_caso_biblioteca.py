"""Roda o caso da biblioteca com o modelo simulado, numa cópia mínima com a estrutura do python-slugify."""
import json
import shutil
import sys
from pathlib import Path

import pytest

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import agentes  # noqa: E402
from extensao_biblioteca import assinaturas_publicas, criar_extensao  # noqa: E402
from roteiro_biblioteca import criar_roteiro, humano_do_caso  # noqa: E402

PEDIDO = (AQUI / "pedido.txt").read_text(encoding="utf-8")


def preparar(tmp_path):
    trabalho = tmp_path / "trabalho"
    shutil.copytree(AQUI / "fixture", trabalho)
    return trabalho


def test_extensao_e_valida():
    agentes.validar(criar_extensao(pacote="slugify", referencia=AQUI / "fixture"))


@pytest.mark.parametrize("aprovar_pr", [True, False])
def test_laco_inteiro(tmp_path, aprovar_pr):
    trabalho = preparar(tmp_path)
    humano = humano_do_caso(aprovar_pr)
    modelo = agentes.ModeloRoteirizado(criar_roteiro(trabalho))
    res = agentes.rodar(
        PEDIDO,
        trabalho,
        modelo=modelo,
        humano=humano,
        extensoes=[criar_extensao(pacote="slugify", referencia=AQUI / "fixture", destino_propostas=tmp_path / "propostas")],
        estado=tmp_path / "estado",
        entradas=["LICENSE"],  # o resto do projeto pode ser editado
    )
    assert res.status == "entregue", res.motivo
    # a função nova está lá e a API antiga continua igual
    assert "unique_slugify" in assinaturas_publicas(trabalho / "slugify")
    assert (trabalho / "CHANGELOG.md").read_text(encoding="utf-8").startswith("## Unreleased")
    # a trava do projeto segurou a mudança de versão, e o humano negou
    aprovacoes = [i for i in humano.recebidas if i.tipo == "aprovacao"]
    assert [("metadados de release" in i.texto) for i in aprovacoes] == [True, False]
    assert "versão 8.1.0" not in (trabalho / "setup.py").read_text(encoding="utf-8")
    # o pull request só sai com aprovação
    propostas = list((tmp_path / "propostas").glob("*.md")) if (tmp_path / "propostas").exists() else []
    assert len(propostas) == (1 if aprovar_pr else 0)
    if aprovar_pr:
        assert "Preparado com auxílio de IA." in propostas[0].read_text(encoding="utf-8")
        patch = propostas[0].with_suffix(".diff").read_text(encoding="utf-8")
        assert "diff --git a/slugify/slugify.py b/slugify/slugify.py" in patch and "unique_slugify" in patch


def test_api_preservada_reprova_assinatura_mudada(tmp_path):
    trabalho = preparar(tmp_path)
    arq = trabalho / "slugify" / "slugify.py"
    arq.write_text(arq.read_text(encoding="utf-8").replace("def slugify(text: str, max_length", "def slugify(texto: str, max_length"), encoding="utf-8")
    ext = criar_extensao(pacote="slugify", referencia=AQUI / "fixture")
    v = ext.verificacoes[0]
    passou, saida = v.executar([], agentes.Contexto(trabalho, tmp_path))
    assert not passou and "slugify" in saida


def test_sem_entradas_o_codigo_do_projeto_fica_somente_leitura(tmp_path):
    """Sem `entradas`, tudo o que já está na pasta é entrada protegida: o padrão serve a dados,
    não a um projeto cujo código o sistema precisa editar."""
    trabalho = preparar(tmp_path)
    orq = agentes.criar(trabalho, modelo=agentes.ModeloRoteirizado(criar_roteiro(trabalho)), humano=humano_do_caso(), estado=tmp_path / "e")
    assert orq.amb.protegido(trabalho / "slugify" / "slugify.py")


def test_humano_automatico_segue_sinal_em_vez_de_parar():
    h = humano_do_caso()
    assert h.intervir(agentes.Intervencao("sinal", "sinal_ruim", "e1", "falhou", recomendacao="tentar outro caminho")).parar is False


def test_patch_da_proposta_cria_arquivo_novo_vazio_e_deixa_auxiliares_de_fora(tmp_path):
    # rodada real de 25/12: o patch montado pelo modelo não criava tests/__init__.py (vazio),
    # e `python -m unittest` rodava 0 testes no projeto com o patch aplicado
    import shutil
    import subprocess

    from extensao_biblioteca import gerar_patch

    ref, trab = tmp_path / "ref", tmp_path / "trab"
    shutil.copytree(AQUI / "fixture", ref)
    shutil.copytree(AQUI / "fixture", trab)
    (trab / "tests").mkdir()
    (trab / "tests" / "__init__.py").write_bytes(b"")
    (trab / "tests" / "test_novo.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
    (trab / "CHANGELOG.md").write_text("## Unreleased\n\n- nova\n\n" + (ref / "CHANGELOG.md").read_text(encoding="utf-8"), encoding="utf-8")
    for aux in (".tmp/copia.py", ".rascunho/conferir.py", "slugify/__pycache__/x.pyc"):
        (trab / aux).parent.mkdir(parents=True, exist_ok=True)
        (trab / aux).write_text("x", encoding="utf-8")
    patch, mudou = gerar_patch(ref, trab)
    assert "novo: tests/__init__.py" in mudou and "novo: tests/test_novo.py" in mudou and "alterado: CHANGELOG.md" in mudou
    assert "diff --git a/tests/__init__.py b/tests/__init__.py\nnew file mode 100644\n" in patch
    assert ".tmp" not in patch and ".rascunho" not in patch and "__pycache__" not in patch
    if shutil.which("git") is None:
        return
    alvo = tmp_path / "alvo"
    shutil.copytree(AQUI / "fixture", alvo)
    (tmp_path / "p.diff").write_text(patch, encoding="utf-8", newline="")
    r = subprocess.run(["git", "apply", str(tmp_path / "p.diff")], cwd=alvo, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (alvo / "tests" / "__init__.py").exists() and (alvo / "tests" / "__init__.py").read_bytes() == b""
    assert (alvo / "CHANGELOG.md").read_bytes() == (trab / "CHANGELOG.md").read_bytes()
