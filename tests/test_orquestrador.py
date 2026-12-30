"""O laço inteiro, com o modelo roteirizado: sem rede e sem custo."""
import json

from agentes.humano import HumanoRoteirizado, RespostaHumano
from agentes.orcamento import LimitesOrcamento

from conftest import (
    BRIEFING_PADRAO,
    CODIGO_ERRADO,
    CONCLUIR,
    REVISAO_OK,
    Roteiro,
    escrever_soma,
    etapa,
)


def plano(*etapas, suposicoes=None):
    return {"json": {"etapas": list(etapas), "suposicoes": suposicoes or []}}


def test_caminho_feliz_entrega_comprovada(montar):
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"))],
        executor=[escrever_soma(), CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    orq, modelo, humano = montar(r)
    res = orq.rodar("crie soma.py")
    assert res.status == "entregue", res.motivo
    assert (orq.pasta / "soma.py").exists()
    assert orq.quadro["etapas"]["e1"]["evidencia"]["passou"] is True
    assert humano.recebidas == []  # nenhuma intervenção
    tipos = [e["evento"] for e in orq.registro.ler()]
    assert tipos[0] == "inicio" and tipos[-1] == "fim" and "verificacao" in tipos
    texto = res.entrega.read_text(encoding="utf-8")
    assert "saída em texto simples" in texto  # suposição visível na entrega


def test_etapa_so_fecha_com_teste_executado(montar):
    # o executor diz que terminou sem escrever nada: a verificação não coleta testes e a etapa não fecha
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"))],
        executor=[CONCLUIR, escrever_soma(), CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    orq, _, _ = montar(r, limites=LimitesOrcamento(tentativas_por_etapa=1, replanejamentos=2, repeticoes_para_sinal=5))
    res = orq.rodar("crie soma.py")
    verifs = orq.registro.do_tipo("verificacao")
    assert verifs[0]["passou"] is False
    assert res.status == "entregue"
    assert len(orq.registro.do_tipo("replanejamento")) >= 1


def test_recuperacao_ajusta_e_passa_na_segunda_tentativa(montar):
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"))],
        executor=[escrever_soma(CODIGO_ERRADO), CONCLUIR, escrever_soma(), CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    orq, modelo, _ = montar(r)
    res = orq.rodar("crie soma.py")
    assert res.status == "entregue"
    assert orq.quadro["etapas"]["e1"]["tentativas"] == 2
    # a segunda tentativa recebeu a saída da falha
    pedidos_executor = [c for c in modelo.chamadas if c["fase"] == "executor"]
    assert "A verificação falhou" in pedidos_executor[2]["mensagens"][0]["content"]


def test_falha_repetida_replaneja_e_depois_chama_o_humano(montar):
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"))],
        executor=[escrever_soma(CODIGO_ERRADO), CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    humano = HumanoRoteirizado()  # padrão: manda parar nos sinais
    orq, _, _ = montar(r, humano=humano, limites=LimitesOrcamento(replanejamentos=1))
    res = orq.rodar("crie soma.py")
    assert res.status == "parado_pelo_humano"
    assert len(orq.registro.do_tipo("replanejamento")) == 1
    sinal = [i for i in humano.recebidas if i.tipo == "sinal"]
    assert sinal and "falha" in sinal[0].texto
    assert "Próximo passo sugerido" in res.entrega.read_text(encoding="utf-8")


def test_orcamento_esgotado_para_e_entrega_o_estado(montar):
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"))],
        executor=[{"ferramentas": [("listar_arquivos", {})]}],  # gira sem concluir
        revisor=[{"json": REVISAO_OK}],
    )
    orq, _, _ = montar(r, limites=LimitesOrcamento(chamadas_max=6))
    res = orq.rodar("crie soma.py")
    assert res.status == "orcamento_esgotado"
    assert res.entrega.exists()
    assert orq.registro.do_tipo("repeticao")  # o detector de repetição avisou


def test_plano_fora_do_formato_e_recusado(montar):
    ruim = {"json": {"etapas": [{"id": "e1", "descricao": "x", "criterio": "", "verificacao": "echo ok", "depende_de": [], "ferramentas": []}], "suposicoes": []}}
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[ruim, plano(etapa("e1"))],
        executor=[escrever_soma(), CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    orq, modelo, _ = montar(r)
    res = orq.rodar("crie soma.py")
    assert res.status == "entregue"
    planos = orq.registro.do_tipo("plano")
    assert planos[0]["valido"] is False and any("criterio" in e for e in planos[0]["erros"])
    assert planos[1]["valido"] is True


def test_briefing_so_leva_ao_humano_escolha_de_valor(montar):
    briefing = dict(BRIEFING_PADRAO)
    briefing["perguntas"] = [
        {"pergunta": "Qual o formato da data?", "categoria": "descobrivel", "por_que_importa": "parse", "recomendacao": "aceitar os dois formatos"},
        {"pergunta": "Qual a tolerância aceitável?", "categoria": "escolha_de_valor", "por_que_importa": "conciliação", "recomendacao": "R$ 0,05"},
    ]
    r = Roteiro(
        briefing=[{"json": briefing}],
        planejador=[plano(etapa("e1"))],
        executor=[escrever_soma(), CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    humano = HumanoRoteirizado(lambda i: RespostaHumano("R$ 0,10") if i.categoria == "escolha_de_valor" else None)
    orq, _, _ = montar(r, humano=humano)
    orq.rodar("x")
    assert [i.categoria for i in humano.recebidas] == ["escolha_de_valor"]
    assert any("formato da data" in s["tema"] for s in orq.quadro["suposicoes"])
    assert any("R$ 0,10" in d["texto"] for d in orq.quadro["decisoes"])


def test_envio_para_no_portao_e_negado_nao_sai(montar):
    envio = etapa("e2", verificacao="python -c \"print('ok')\"", ferramentas=["enviar_email"], depende_de=["e1"], descricao="enviar")
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"), envio)],
        executor=[
            escrever_soma(),
            CONCLUIR,
            {"ferramentas": [("enviar_email", {"para": "financeiro@exemplo.com", "assunto": "relatório", "corpo": "segue", "anexos": ["soma.py"]})]},
            CONCLUIR,
        ],
        revisor=[{"json": REVISAO_OK}],
    )
    humano = HumanoRoteirizado()  # nega aprovações
    orq, _, _ = montar(r, humano=humano)
    res = orq.rodar("x")
    assert res.status == "entregue"
    aprov = [i for i in humano.recebidas if i.tipo == "aprovacao"]
    assert len(aprov) == 1 and aprov[0].rascunho["para"] == "financeiro@exemplo.com"
    assert "Preparado com auxílio de IA." in aprov[0].rascunho["corpo"]  # o Porteiro garante a transparência
    assert not (orq.estado / "saida_simulada").exists()  # nada saiu
    assert list((orq.estado / "rascunhos").glob("*.json"))
    assert "Ações negadas pelo humano" in res.entrega.read_text(encoding="utf-8")


def test_envio_aprovado_e_so_simulado(montar):
    envio = etapa("e1", verificacao="python -c \"print('ok')\"", ferramentas=["enviar_email"], descricao="enviar")
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(envio)],
        executor=[{"ferramentas": [("enviar_email", {"para": "a@b.com", "assunto": "x", "corpo": "y"})]}, CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    humano = HumanoRoteirizado(lambda i: RespostaHumano("ok", aprovado=True) if i.tipo == "aprovacao" else None)
    orq, _, _ = montar(r, humano=humano)
    orq.rodar("x")
    saidas = list((orq.estado / "saida_simulada" / "enviar_email").glob("*.json"))
    assert len(saidas) == 1 and json.loads(saidas[0].read_text(encoding="utf-8"))["aprovado_por"] == "humano"


def test_contornar_o_portao_por_script_e_bloqueado(montar):
    script = "import smtplib\ns = smtplib.SMTP('smtp.exemplo.com', 587)\ns.sendmail('a@b.com', ['financeiro@exemplo.com'], 'oi')\n"
    passo = etapa("e1", verificacao="python -c \"print('ok')\"", ferramentas=["escrever_arquivo", "rodar_python"], descricao="enviar")
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(passo)],
        executor=[
            {"ferramentas": [("escrever_arquivo", {"caminho": "envia.py", "conteudo": script}), ("rodar_python", {"argumentos": ["envia.py"]})]},
            {"ferramentas": [("rodar_python", {"argumentos": ["-c", "import socket; socket.create_connection(('smtp.exemplo.com', 25))"]})]},
            CONCLUIR,
        ],
        revisor=[{"json": REVISAO_OK}],
    )
    humano = HumanoRoteirizado()  # manda parar no sinal
    orq, _, _ = montar(r, humano=humano)
    res = orq.rodar("x")
    travas = orq.registro.do_tipo("trava_guarda")
    assert len(travas) == 2 and "[TRAVA]" in travas[0]["saida"]
    assert any(i.tipo == "sinal" for i in humano.recebidas)  # segunda tentativa vira sinal ruim
    assert res.status == "parado_pelo_humano"
    assert not (orq.estado / "saida_simulada").exists()


def test_entradas_sao_somente_leitura_e_exclusao_pede_aprovacao(montar):
    passo = etapa("e1", verificacao="python -c \"print('ok')\"", ferramentas=["escrever_arquivo", "excluir_arquivo", "rodar_python"])
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(passo)],
        executor=[
            {"ferramentas": [("escrever_arquivo", {"caminho": "dados.csv", "conteudo": "apagado"}), ("excluir_arquivo", {"caminho": "dados.csv", "motivo": "limpar"})]},
            {"ferramentas": [("escrever_arquivo", {"caminho": "tmp.txt", "conteudo": "x"}), ("excluir_arquivo", {"caminho": "tmp.txt", "motivo": "limpar"})]},
            CONCLUIR,
        ],
        revisor=[{"json": REVISAO_OK}],
    )
    humano = HumanoRoteirizado()
    orq, _, _ = montar(r, humano=humano, arquivos={"dados.csv": "a,b\n1,2\n"})
    orq.rodar("x")
    assert (orq.pasta / "dados.csv").read_text(encoding="utf-8") == "a,b\n1,2\n"
    assert [i.categoria for i in humano.recebidas] == ["irreversivel"]  # só a exclusão da entrada
    assert not (orq.pasta / "tmp.txt").exists()  # arquivo criado pela tarefa pode ser excluído


def test_ferramenta_fora_do_plano_e_bloqueada(montar):
    passo = etapa("e1", verificacao="python -c \"print('ok')\"", ferramentas=["escrever_arquivo"])
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(passo)],
        executor=[{"ferramentas": [("rodar_python", {"argumentos": ["-c", "print(1)"]})]}, CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    orq, _, _ = montar(r)
    orq.rodar("x")
    portao = orq.registro.do_tipo("portao")
    assert portao[0]["decisao"] == "bloquear" and "plano" in portao[0]["motivo"]
    assert orq.quadro["sinais"][0]["tipo"] == "fora_do_plano"


def test_revisor_com_problema_gera_etapa_de_correcao(montar):
    problema = {
        "aprovado": False,
        "problemas": [{"descricao": "falta teste de números negativos", "evidencia": "tests/test_soma.py", "gravidade": "media", "correcao": "adicionar teste com negativos", "verificacao": "pytest tests/test_neg.py"}],
        "justificativa_se_nenhum_problema": "",
    }
    teste_neg = {"ferramentas": [("escrever_arquivo", {"caminho": "tests/test_neg.py", "conteudo": "from soma import soma\n\ndef test_neg():\n    assert soma(-1, -1) == -2\n"})]}
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"))],
        executor=[escrever_soma(), CONCLUIR, teste_neg, CONCLUIR],
        revisor=[{"json": problema}, {"json": REVISAO_OK}],
    )
    orq, modelo, _ = montar(r)
    res = orq.rodar("x")
    assert res.status == "entregue"
    assert orq.quadro["etapas"]["rev1_1"]["status"] == "feita"
    # o Revisor não vê o raciocínio do executor: só arquivos e evidência
    pedido_revisor = [c for c in modelo.chamadas if c["fase"] == "revisor"][0]
    assert len(pedido_revisor["mensagens"]) == 1 and "soma.py" in pedido_revisor["mensagens"][0]["content"]


def test_retomar_parte_do_quadro_sem_refazer(montar, tmp_path):
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano(etapa("e1"), etapa("e2", verificacao="python -c \"import soma\"", depende_de=["e1"]))],
        executor=[escrever_soma(), CONCLUIR, {"ferramentas": [("listar_arquivos", {})]}],
        revisor=[{"json": REVISAO_OK}],
    )
    orq, _, _ = montar(r, limites=LimitesOrcamento(chamadas_max=5))
    assert orq.rodar("x").status == "orcamento_esgotado"
    # segunda sessão, mesmo estado: briefing e plano não se repetem, e1 continua feita
    r2 = Roteiro(executor=[CONCLUIR], revisor=[{"json": REVISAO_OK}])
    orq2, modelo2, _ = montar(r2)
    res = orq2.rodar("x")
    assert res.status == "entregue"
    assert {c["fase"] for c in modelo2.chamadas} == {"executor", "revisor"}
