"""Roda o caso da documentação com o modelo simulado, numa cópia mínima com a estrutura do Click."""
import json
import shutil
import sys
from pathlib import Path

import pytest

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import agentes  # noqa: E402
from extensao_docs import criar_extensao, entradas_fora_de, problemas_da_documentacao  # noqa: E402
from roteiro_docs import criar_roteiro, humano_do_caso  # noqa: E402

PEDIDO = (AQUI / "pedido.txt").read_text(encoding="utf-8")


def test_extensao_e_valida():
    agentes.validar(criar_extensao())


def test_fixture_comeca_consistente():
    assert problemas_da_documentacao(AQUI / "fixture" / "docs") == []


@pytest.mark.parametrize("aprovar", [True, False])
def test_laco_inteiro(tmp_path, aprovar):
    trabalho = tmp_path / "trabalho"
    shutil.copytree(AQUI / "fixture", trabalho)
    humano = humano_do_caso(aprovar)
    res = agentes.rodar(
        PEDIDO,
        trabalho,
        modelo=agentes.ModeloRoteirizado(criar_roteiro(trabalho)),
        humano=humano,
        extensoes=[criar_extensao(destino_build=tmp_path / "site")],
        estado=tmp_path / "estado",
        entradas=entradas_fora_de(trabalho, "docs"),  # código e licença ficam somente leitura
    )
    assert res.status == "entregue", res.motivo
    assert "recipes" in (trabalho / "docs" / "index.rst").read_text(encoding="utf-8")
    assert not (trabalho / "examples" / "recipes.py").exists()  # a trava segurou, o humano negou
    quadro = json.loads((tmp_path / "estado" / "quadro.json").read_text(encoding="utf-8"))
    assert quadro["etapas"]["e1"]["tentativas"] == 2  # a primeira falhou: página fora do índice
    assert (tmp_path / "site" / "ultimo-build.txt").exists() == aprovar


def test_checar_docs_pega_pagina_fora_do_indice(tmp_path):
    docs = tmp_path / "docs"
    shutil.copytree(AQUI / "fixture" / "docs", docs)
    (docs / "solta.rst").write_text("Solta\n===\n", encoding="utf-8")
    problemas = problemas_da_documentacao(docs)
    assert any("solta.rst não está em nenhum índice" in p for p in problemas)
    assert any("sublinhado é mais curto" in p for p in problemas)


def test_entradas_fora_de_deixa_docs_editavel():
    protegidos = entradas_fora_de(AQUI / "fixture", "docs")
    assert "src/click/decorators.py" in protegidos and not any(p.startswith("docs/") for p in protegidos)


def test_trava_deixa_scripts_auxiliares_e_segura_o_resto():
    trava = criar_extensao().travas[0]
    assert trava("escrever_arquivo", {"caminho": ".rascunho/conferir.py"}) is None
    assert trava("escrever_arquivo", {"caminho": "docs/nova.rst"}) is None
    assert "fora de docs/" in trava("escrever_arquivo", {"caminho": "examples/x.py"})
    assert "Sphinx" in trava("escrever_arquivo", {"caminho": "docs/conf.py"})


def test_humano_automatico_segue_sinal_e_nega_escopo():
    h = humano_do_caso()
    assert h.intervir(agentes.Intervencao("sinal", "sinal_ruim", "e1", "falhou", recomendacao="usar checar_docs")).parar is False
    assert h.intervir(agentes.Intervencao("aprovacao", "irreversivel", "e1", "escrita fora de docs/")).aprovado is False
    assert h.intervir(agentes.Intervencao("aprovacao", "irreversivel", "e1", "a configuração do Sphinx muda o site inteiro")).aprovado is False


def test_humano_automatico_nao_devolve_passo_manual_ao_laco():
    # na rodada de 22/12 a recomendação era "o humano roda os testes" e a resposta só a repetia
    r = humano_do_caso().intervir(agentes.Intervencao("sinal", "sinal_ruim", "e1", "import click falhou", recomendacao="o humano roda os testes"))
    assert r.parar is False and "Ninguém acompanha esta rodada" in r.texto and "registre o que não deu para verificar" in r.texto
