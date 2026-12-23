"""Correções que vieram da rodada de confirmação dos casos de uso (2026-12-22, noite).

1. O Revisor recebe a prova dos testes rodada agora, no estado atual: na biblioteca, uma etapa
   posterior mudou os testes e o Revisor só via a evidência antiga, de antes da mudança.
2. A entrega traz a prova da verificação final, com a impressão digital dos arquivos.
3. O Executor sabe que temporários vão em .tmp/ da pasta de trabalho (tentou gravar fora).
4. No Windows, o "/dev/null" (NUL) é aceito como destino de escrita; aqui, o /dev/null.
"""
import json

from agentes.ambiente import Ambiente
from agentes.fases import sistema
from agentes.orquestrador import impressao_digital, resumo_da_saida

from conftest import BRIEFING_PADRAO, CONCLUIR, REVISAO_OK, TESTE, Roteiro, escrever_soma, etapa

TESTE_TRADUZIDO = TESTE.replace("def test_", "def test_traduzido_")


def plano(*etapas):
    return {"json": {"etapas": list(etapas), "suposicoes": []}}


def traduzir_testes():
    return {"ferramentas": [("escrever_arquivo", {"caminho": "tests/test_soma.py", "conteudo": TESTE_TRADUZIDO})]}


def montar_com_traducao(montar, revisor=None):
    e2 = etapa("e2", verificacao="python -c \"print('ok')\"", depende_de=["e1"], descricao="traduzir os testes")
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"), e2)],
        executor=[escrever_soma(), CONCLUIR, traduzir_testes(), CONCLUIR],
        revisor=[revisor or {"json": REVISAO_OK}],
    )
    return montar(r)


# 1 ------------------------------------------------------------------------------
def test_revisor_ve_os_testes_rodados_depois_da_ultima_mudanca(montar):
    orq, modelo, _ = montar_com_traducao(montar)
    assert orq.rodar("x").status == "entregue"
    msg = [c for c in modelo.chamadas if c["fase"] == "revisor"][0]["mensagens"][0]["content"]
    evid = json.loads(msg.split("Evidência dos testes, executada agora no estado atual:\n", 1)[1].split("\n\n", 1)[0])
    assert evid["impressao_digital_dos_arquivos"] == impressao_digital(orq.pasta)  # nada mudou depois da revisão
    e1 = [v for v in evid["verificacoes"] if v["etapa"] == "e1"][0]
    assert e1["passou"] and "passed" in e1["saida"]
    # a prova para o Revisor veio depois da etapa que mudou os testes
    eventos = [(e["evento"], e.get("etapa")) for e in orq.registro.ler()]
    assert eventos.index(("prova_para_revisao:1", "e1")) > eventos.index(("verificacao", "e2"))


def test_a_prova_mostra_falha_que_a_evidencia_antiga_escondia(montar):
    # a etapa 2 quebra o teste da etapa 1; a evidência antiga de e1 dizia "passou"
    e2 = etapa("e2", verificacao="python -c \"print('ok')\"", depende_de=["e1"], descricao="mexer nos testes")
    quebrar = {"ferramentas": [("escrever_arquivo", {"caminho": "tests/test_soma.py", "conteudo": "def test_quebrado():\n    assert False\n"})]}
    r = Roteiro(briefing=[{"json": BRIEFING_PADRAO}], planejador=[plano(etapa("e1"), e2)], executor=[escrever_soma(), CONCLUIR, quebrar, CONCLUIR], revisor=[{"json": REVISAO_OK}])
    orq, modelo, _ = montar(r)
    res = orq.rodar("x")
    msg = [c for c in modelo.chamadas if c["fase"] == "revisor"][0]["mensagens"][0]["content"]
    assert '"etapa": "e1", "comando": "pytest tests/test_soma.py", "passou": false' in msg
    assert res.status == "entregue_com_pendencias" and "e1" in res.motivo


def test_revisor_sabe_que_a_evidencia_e_do_estado_atual():
    assert "não peça outra prova de que os testes rodaram" in sistema("revisor")


# 2 ------------------------------------------------------------------------------
def test_entrega_traz_a_prova_da_verificacao_final(montar):
    orq, _, _ = montar_com_traducao(montar)
    res = orq.rodar("x")
    texto = res.entrega.read_text(encoding="utf-8")
    assert "## Prova da verificação final" in texto
    assert impressao_digital(orq.pasta) in texto
    assert "`pytest tests/test_soma.py` (e1): passou" in texto and "passed" in texto
    prova = orq.quadro.dados["prova_final"]
    assert prova["impressao_digital"] == impressao_digital(orq.pasta) and all(i["passou"] for i in prova["verificacoes"])


def test_impressao_digital_muda_com_o_conteudo(tmp_path):
    (tmp_path / "a.txt").write_text("1", encoding="utf-8")
    antes = impressao_digital(tmp_path)
    (tmp_path / "a.txt").write_text("2", encoding="utf-8")
    assert impressao_digital(tmp_path) != antes


def test_resumo_da_saida_pega_a_linha_final_do_pytest():
    assert resumo_da_saida("..\n2 passed in 0.01s\n\n[stderr]\n") == "2 passed in 0.01s"


# 3 ------------------------------------------------------------------------------
def test_executor_sabe_onde_gravar_temporarios():
    assert "`.tmp/`" in sistema("executor")


# 4 ------------------------------------------------------------------------------
def test_escrever_no_dev_null_continua_permitido(tmp_path):
    r = Ambiente(tmp_path).rodar_python(["-c", "import os; open(os.devnull, 'w').write('x'); print('ok')"])
    assert r.codigo == 0 and "ok" in r.saida, r.saida
