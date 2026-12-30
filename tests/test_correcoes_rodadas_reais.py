"""Correções que vieram das rodadas reais dos casos de uso (2026-12-22).

1. Saída dos comandos lida em UTF-8 (no Windows caía em cp1252 e o comando "falhava").
2. Ações que alcançam terceiros rodam só depois da revisão: nada muda nos arquivos depois.
3. O Revisor vê o que a tarefa criou ou mudou, não o projeto inteiro.
4. O Planejador sabe o que está instalado (sem rede, não dá para instalar o que falta).
5. O canal do terminal sem entrada não quebra: nega e para.
"""
import builtins

from agentes.ambiente import Ambiente
from agentes.humano import HumanoRoteirizado, HumanoTerminal, Intervencao, RespostaHumano

from conftest import BRIEFING_PADRAO, CONCLUIR, REVISAO_OK, Roteiro, escrever_soma, etapa


def plano(*etapas):
    return {"json": {"etapas": list(etapas), "suposicoes": []}}


# 1 ------------------------------------------------------------------------------
def test_saida_com_acentos_volta_inteira(tmp_path):
    r = Ambiente(tmp_path).rodar_python(["-c", "print('ação concluída ✓')"])
    assert r.codigo == 0 and "ação concluída ✓" in r.saida


def test_variaveis_do_windows_passam_para_o_executor(tmp_path, monkeypatch):
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    env = Ambiente(tmp_path).env()
    assert env["SYSTEMROOT"] == r"C:\Windows"
    assert "ANTHROPIC_API_KEY" not in env


# 2 ------------------------------------------------------------------------------
def test_envio_roda_depois_da_revisao_e_das_correcoes(montar):
    ordem = []

    def no_executor(resposta):
        def f(mensagens):
            texto = mensagens[0]["content"]
            ordem.append(texto.split("ETAPA ", 1)[1].split(":", 1)[0])
            return resposta
        return f

    def no_revisor(resposta):
        def f(mensagens):
            ordem.append("revisor")
            assert "rodam DEPOIS desta revisão" in mensagens[0]["content"] and "e2" in mensagens[0]["content"]
            return resposta
        return f

    problema = {
        "aprovado": False,
        "problemas": [{"descricao": "falta teste", "evidencia": "tests", "gravidade": "media", "correcao": "teste extra", "verificacao": "pytest tests/test_extra.py"}],
        "justificativa_se_nenhum_problema": "",
    }
    teste_extra = {"ferramentas": [("escrever_arquivo", {"caminho": "tests/test_extra.py", "conteudo": "def test_x():\n    assert True\n"})]}
    envio = etapa("e2", verificacao="python -c \"print('ok')\"", ferramentas=["enviar_email"], depende_de=["e1"], descricao="enviar")
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"), envio)],
        executor=[
            no_executor(escrever_soma()),
            CONCLUIR,
            no_executor(teste_extra),
            CONCLUIR,
            no_executor({"ferramentas": [("enviar_email", {"para": "a@b.com", "assunto": "x", "corpo": "y"})]}),
            CONCLUIR,
        ],
        revisor=[no_revisor({"json": problema}), no_revisor({"json": REVISAO_OK})],
    )
    humano = HumanoRoteirizado(lambda i: RespostaHumano("ok", aprovado=True) if i.tipo == "aprovacao" else None)
    orq, _, _ = montar(r, humano=humano)
    res = orq.rodar("x")
    assert res.status == "entregue", res.motivo
    assert ordem == ["e1", "revisor", "rev1_1", "revisor", "e2"]


def test_sem_acao_externa_a_ordem_nao_muda(montar):
    r = Roteiro(briefing=[{"json": BRIEFING_PADRAO}], planejador=[plano(etapa("e1"))], executor=[escrever_soma(), CONCLUIR], revisor=[{"json": REVISAO_OK}])
    orq, _, _ = montar(r)
    assert orq.rodar("x").status == "entregue"


# 3 ------------------------------------------------------------------------------
def test_revisor_ve_so_o_que_mudou(montar):
    arquivos = {"leia.md": "texto que não muda\n", "soma.py": "def soma(a, b):\n    return 0\n"}
    r = Roteiro(briefing=[{"json": BRIEFING_PADRAO}], planejador=[plano(etapa("e1"))], executor=[escrever_soma(), CONCLUIR], revisor=[{"json": REVISAO_OK}])
    orq, modelo, _ = montar(r, arquivos=arquivos)
    # nada de entradas protegidas: o projeto inteiro pode ser editado, como num repositório de código
    orq.quadro["entradas"] = []
    orq.amb.protegidos = []
    assert orq.rodar("x").status == "entregue"
    msg = [c for c in modelo.chamadas if c["fase"] == "revisor"][0]["mensagens"][0]["content"]
    assert "### soma.py (alterado)" in msg
    assert "### tests/test_soma.py (novo)" in msg
    assert "texto que não muda" not in msg and "1 arquivos do projeto continuam iguais" in msg


# 4 ------------------------------------------------------------------------------
def test_planejador_recebe_os_pacotes_instalados(montar):
    r = Roteiro(briefing=[{"json": BRIEFING_PADRAO}], planejador=[plano(etapa("e1"))], executor=[escrever_soma(), CONCLUIR], revisor=[{"json": REVISAO_OK}])
    orq, modelo, _ = montar(r)
    orq.rodar("x")
    msg = [c for c in modelo.chamadas if c["fase"] == "planejador"][0]["mensagens"][0]["content"]
    assert "Pacotes instalados" in msg and "pytest" in msg


# 5 ------------------------------------------------------------------------------
def test_terminal_sem_entrada_nega_e_para(monkeypatch):
    def sem_entrada(_prompt=""):
        raise EOFError

    monkeypatch.setattr(builtins, "input", sem_entrada)
    h = HumanoTerminal()
    assert h.intervir(Intervencao("aprovacao", "irreversivel", "e1", "enviar?")).aprovado is False
    assert h.intervir(Intervencao("sinal", "sinal_ruim", "e1", "algo ruim")).parar is True
    r = h.intervir(Intervencao("pergunta", "escolha_de_valor", None, "qual?", recomendacao="a"))
    assert r.texto.endswith("a")
