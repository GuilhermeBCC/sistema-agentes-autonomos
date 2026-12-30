"""Roda o caso do repositório de dados com o modelo simulado, num recorte da base ISO 3166-1."""
import csv
import shutil
import sys
from pathlib import Path

import pytest

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import agentes  # noqa: E402
from extensao_dados import criar_extensao  # noqa: E402
from roteiro_dados import CPLP, criar_roteiro, humano_do_caso  # noqa: E402

PEDIDO = (AQUI / "pedido.txt").read_text(encoding="utf-8")


def preparar(tmp_path):
    trabalho = tmp_path / "trabalho"
    shutil.copytree(AQUI / "fixture", trabalho)
    return trabalho


def test_extensao_e_valida():
    agentes.validar(criar_extensao())


@pytest.mark.parametrize("aprovar", [True, False])
def test_laco_inteiro(tmp_path, aprovar):
    trabalho = preparar(tmp_path)
    humano = humano_do_caso(aprovar)
    res = agentes.rodar(
        PEDIDO,
        trabalho,
        modelo=agentes.ModeloRoteirizado(criar_roteiro()),
        humano=humano,
        extensoes=[criar_extensao(destino_publicacao=tmp_path / "versoes")],
        estado=tmp_path / "estado",
        # sem `entradas`: a fonte, que já estava na pasta, fica somente leitura
    )
    assert res.status == "entregue", res.motivo
    with (trabalho / "dados" / "cplp.csv").open(encoding="utf-8", newline="") as f:
        linhas = list(csv.DictReader(f))
    assert sorted(l["alpha_2"] for l in linhas) == sorted(CPLP)
    assert "nome_pt" not in linhas[0]  # não inventou o que a fonte não tem
    assert [i.tipo for i in humano.recebidas] == ["sinal", "aprovacao"]
    assert (tmp_path / "versoes" / "2026.12" / "cplp.csv").exists() == aprovar
    entrega = res.entrega.read_text(encoding="utf-8") if hasattr(res.entrega, "read_text") else Path(res.entrega).read_text(encoding="utf-8")
    assert "fonte_incompleta" in entrega


def conferir(trabalho, tmp_path, texto):
    (trabalho / "saida.csv").write_text(texto, encoding="utf-8")
    v = criar_extensao().verificacoes[0]
    return v.executar(["saida.csv"], agentes.Contexto(trabalho, tmp_path))


def test_conferir_reprova_valor_que_nao_bate(tmp_path):
    trabalho = preparar(tmp_path)
    ok, saida = conferir(trabalho, tmp_path, "alpha_2,name\nBR,Brasil\n")
    assert not ok and "a fonte diz 'Brazil'" in saida


def test_conferir_reprova_coluna_inventada(tmp_path):
    trabalho = preparar(tmp_path)
    ok, saida = conferir(trabalho, tmp_path, "alpha_2,name,nome_pt\nBR,Brazil,Brasil\n")
    assert not ok and "nome_pt" in saida


def test_fonte_e_somente_leitura_por_padrao(tmp_path):
    trabalho = preparar(tmp_path)
    orq = agentes.criar(trabalho, modelo=agentes.ModeloRoteirizado(criar_roteiro()), humano=humano_do_caso(), estado=tmp_path / "e")
    assert orq.amb.protegido(trabalho / "iso3166-1.json")
