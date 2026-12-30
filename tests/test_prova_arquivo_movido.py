"""A prova final roda o teste de uma etapa mesmo que uma etapa posterior o tenha tirado do lugar.

Na rodada da biblioteca (2026-12-24) uma correção moveu os testes para .tmp/ e a prova acusou
"file or directory not found". O teste original volta só para rodar: mover não esconde falha.
"""
from conftest import BRIEFING_PADRAO, CODIGO_ERRADO, CONCLUIR, REVISAO_OK, Roteiro, escrever_soma, etapa

TIRAR = "import os; os.makedirs('.tmp', exist_ok=True); os.replace('tests/test_soma.py', '.tmp/test_soma.py'); os.rmdir('tests')"


def rodar(montar, *antes_de_tirar):
    e2 = etapa("e2", verificacao="python -c \"print('ok')\"", depende_de=["e1"], descricao="tirar os testes")
    mover = {"ferramentas": [*antes_de_tirar, ("rodar_python", {"argumentos": ["-c", TIRAR]})]}
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[{"json": {"etapas": [etapa("e1"), e2], "suposicoes": []}}],
        executor=[escrever_soma(), CONCLUIR, mover, CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    orq, _, _ = montar(r)
    res = orq.rodar("x")
    assert not (orq.pasta / "tests").exists()  # o que foi reposto saiu de novo
    e1 = [v for v in orq.quadro.dados["prova_final"]["verificacoes"] if v["etapa"] == "e1"][0]
    return res, e1


def test_teste_movido_roda_e_a_entrega_diz_que_foi_reposto(montar):
    res, e1 = rodar(montar)
    assert res.status == "entregue", res.motivo
    assert e1["passou"] and e1["repostos"] == ["tests/test_soma.py"]
    assert "repostos só para rodar: tests/test_soma.py" in res.entrega.read_text(encoding="utf-8")


def test_mover_o_teste_nao_esconde_codigo_quebrado(montar):
    res, e1 = rodar(montar, ("escrever_arquivo", {"caminho": "soma.py", "conteudo": CODIGO_ERRADO}))
    assert res.status == "entregue_com_pendencias" and not e1["passou"]
