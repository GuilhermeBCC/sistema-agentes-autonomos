"""Defeitos vistos numa rodada real longa (29/12/2026), num trabalho de leitura e extração:

1. a pasta `.tmp/` parecia vazia a cada etapa, e o Executor refazia o que já existia;
2. o Briefing não via o formato que o projeto pede e inventava outro;
3. o plano saía grande demais e era repetido inteiro em toda chamada;
4. a guarda recusava `python -I` (tests/test_python_isolado.py);
5. o teto de gasto acabava antes das etapas que fecham a entrega.
"""
import json

import pytest

import agentes
from agentes.fases import sistema
from agentes.extensoes import combinar
from agentes.humano import HumanoRoteirizado, RespostaHumano
from agentes.modelo import ModeloRoteirizado
from agentes.orcamento import LimitesOrcamento
from agentes.orquestrador import Orquestrador

from conftest import BRIEFING_PADRAO, CONCLUIR, REVISAO_OK, Roteiro, etapa

CHAMADA = 0.0014  # custo de uma chamada roteirizada (100 tokens de entrada, 50 de saída) no Opus 5.5
BRIEFING = {
    **BRIEFING_PADRAO,
    "objetivo": "extrair os itens das fichas para itens.csv e resumir em resumo.md",
    "definicao_de_pronto": ["itens.csv completo", "resumo.md com um parágrafo"],
    "suposicoes": [],
    "entrega_e_codigo": False,
}


def plano(*etapas, suposicoes=()):
    return {"json": {"etapas": list(etapas), "suposicoes": list(suposicoes)}}


def existe(id_, arquivo, **kw):
    e = etapa(id_, verificacao=f"python -c \"open('{arquivo}').read()\"", descricao=kw.pop("descricao", f"escrever {arquivo}"))
    return {**e, "criterio": f"{arquivo} existe", "final": False, **kw}


def grava(caminho, conteudo="x\n"):
    return {"ferramentas": [("escrever_arquivo", {"caminho": caminho, "conteudo": conteudo})]}


def montar(tmp_path, roteiro, limites=None, extensoes=None, arquivos=None, humano=None):
    trabalho = tmp_path / "trabalho"
    trabalho.mkdir(exist_ok=True)
    for nome, conteudo in (arquivos or {}).items():
        (trabalho / nome).parent.mkdir(parents=True, exist_ok=True)
        (trabalho / nome).write_text(conteudo, encoding="utf-8")
    modelo = ModeloRoteirizado(roteiro, nome="claude-opus-5-5")
    return Orquestrador(modelo, humano or HumanoRoteirizado(), trabalho, tmp_path / "estado", limites, extensoes=extensoes), modelo


def textos(modelo, fase):
    return [c["mensagens"][0]["content"] for c in modelo.chamadas if c["fase"] == fase]


# -- 1. o trabalho de uma etapa chega à seguinte ---------------------------------------------------
def _duas_etapas(segunda):
    return Roteiro(
        briefing=[{"json": BRIEFING}],
        planejador=[plano(existe("e1", ".tmp/auxiliar.py"), existe("e2", "itens.csv", depende_de=["e1"]))],
        executor=[grava(".tmp/auxiliar.py", "TAMANHO = 1\n"), CONCLUIR, *segunda],
        revisor=[{"json": REVISAO_OK}],
    )


def test_etapa_seguinte_ve_o_que_a_anterior_deixou_em_tmp(tmp_path):
    orq, modelo = montar(tmp_path, _duas_etapas([{"ferramentas": [("listar_arquivos", {"caminho": ".tmp"}), ("listar_arquivos", {})]}, grava("itens.csv"), CONCLUIR]))
    assert orq.rodar("extraia").status == "entregue"
    da_segunda = [c for c in modelo.chamadas if c["fase"] == "executor" and "ETAPA e2" in c["mensagens"][0]["content"]]
    assert ".tmp/auxiliar.py" in da_segunda[0]["mensagens"][0]["content"]
    listagens = [b["content"] for b in da_segunda[1]["mensagens"][2]["content"]]  # as duas pedidas na 1ª vez
    assert len(listagens) == 2 and all(".tmp/auxiliar.py" in l for l in listagens), listagens


def test_replanejamento_ve_o_que_ficou_em_tmp(tmp_path):
    r = Roteiro(
        briefing=[{"json": BRIEFING}],
        planejador=[plano(existe("e1", "itens.csv")), plano(existe("r1", "itens.csv"))],
        executor=[grava(".tmp/auxiliar.py"), {"ferramentas": [("pedir_replanejamento", {"motivo": "mudou"})]}, grava("itens.csv"), CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    orq, modelo = montar(tmp_path, r)
    assert orq.rodar("extraia").status == "entregue"
    assert ".tmp/auxiliar.py" in textos(modelo, "planejador")[1]


def test_ocultos_do_projeto_e_temporarios_do_sistema_ficam_fora(tmp_path):
    arquivos = {".git/config": "x", "sub/.cache-local/y": "x", "notas.txt": "oi"}
    segunda = [
        {"ferramentas": [("rodar_python", {"argumentos": ["-c", "import tempfile; open(tempfile.mkdtemp() + '/lixo.bin', 'w').write('x')"]}), ("rodar_testes", {})]},
        {"ferramentas": [("listar_arquivos", {}), ("listar_arquivos", {"caminho": ".git"})]},
        grava(".rascunho/nota.md"), {"ferramentas": [("listar_arquivos", {})]}, grava("itens.csv"), CONCLUIR,
    ]
    orq, modelo = montar(tmp_path, _duas_etapas(segunda), arquivos=arquivos)
    assert orq.rodar("extraia").status == "entregue"
    final = modelo.chamadas[-2]["mensagens"] if modelo.chamadas[-2]["fase"] == "executor" else modelo.chamadas[-3]["mensagens"]
    listas = [b["content"] for m in final if m["role"] == "user" and isinstance(m["content"], list) for b in m["content"]]
    geral, git, depois = listas[2], listas[3], [l for l in listas if ".rascunho/nota.md" in l and "notas.txt" in l][0]
    assert "lixo.bin" not in geral and ".git/config" not in geral and ".cache-local" not in geral
    assert ".tmp/auxiliar.py" in geral and "não mostrados" in geral
    assert ".git/config" in git  # pedida pelo nome, a pasta não se diz vazia
    assert ".rascunho/nota.md" in depois
    entregues = modelo.chamadas[-1]["mensagens"][0]["content"].split("Entrega (arquivos")[1].split("Evidência dos testes")[0]
    assert "auxiliar.py" not in entregues  # material de trabalho segue fora da entrega


def test_motor_avisa_que_a_pasta_anunciada_nao_e_a_de_trabalho(tmp_path, monkeypatch):
    """O Claude Code anuncia ao modelo a pasta vazia em que roda, outra a cada chamada."""
    from agentes import motor_claude_code as motor

    vistos = []

    class Proc:
        returncode, stderr, stdout = 0, "", json.dumps({"structured_output": {"texto": "", "chamadas": []}})

    def falso(cmd, **kw):
        with open(cmd[cmd.index("--system-prompt-file") + 1], encoding="utf-8") as f:
            vistos.append(f.read())
        return Proc()

    monkeypatch.setattr(motor.subprocess, "run", falso)
    m = motor.ClaudeCodeModelo(executavel="claude")
    msgs = [{"role": "user", "content": "oi"}]
    m.responder(fase="planejador", sistema="S", mensagens=msgs, esquema={"type": "object"})
    m.responder(fase="executor", sistema="S", mensagens=msgs, ferramentas=[{"name": "x", "description": "d", "input_schema": {"type": "object"}}])
    assert len(vistos) == 2 and all("Nenhuma delas é a pasta de trabalho" in v for v in vistos)


# -- 2. o formato pedido vale desde o Briefing -----------------------------------------------------
def _projeto(**kw):
    return agentes.Extensao(
        nome="fichas",
        instrucoes={"executor": "Colunas de itens.csv: codigo, nome, origem."},
        verificacoes=(agentes.Verificacao("conferir_itens", "confere as 3 colunas de itens.csv", lambda a, c: (True, "ok")),),
        **kw,
    )


def test_briefing_ve_o_formato_que_o_projeto_pede_as_outras_fases():
    texto = sistema("briefing", combinar([_projeto()]))
    assert "Colunas de itens.csv: codigo, nome, origem." in texto
    assert "conferir_itens" in texto


def test_formato_declarado_vence_o_que_o_briefing_inventou(tmp_path):
    inventado = {**BRIEFING, "formatos_de_saida": [
        {"arquivo": "./itens.csv", "formato": "14 colunas inventadas", "origem": "suposicao"},
        {"arquivo": "resumo.md", "formato": "um parágrafo", "origem": "pedido"},
    ]}
    r = Roteiro(briefing=[{"json": inventado}], planejador=[plano(existe("e1", "itens.csv"))], executor=[grava("itens.csv"), CONCLUIR], revisor=[{"json": REVISAO_OK}])
    ext = _projeto(formatos={"itens.csv": "colunas, na ordem: codigo, nome, origem"})
    orq, modelo = montar(tmp_path, r, extensoes=[ext])
    assert orq.rodar("extraia").status == "entregue"
    for fase in ("planejador", "executor", "revisor"):
        t = textos(modelo, fase)[0]
        assert "colunas, na ordem: codigo, nome, origem" in t and "14 colunas" not in t, fase
        assert "um parágrafo" in t


def test_arquivo_citado_no_pedido_chega_inteiro_ao_briefing(tmp_path):
    longo = "\n".join(f"linha {i}" for i in range(150)) + "\nCOLUNAS: codigo, nome, origem\n"
    r = Roteiro(briefing=[{"json": BRIEFING}], planejador=[plano(existe("e1", "itens.csv"))], executor=[grava("itens.csv"), CONCLUIR], revisor=[{"json": REVISAO_OK}])
    orq, modelo = montar(tmp_path, r, arquivos={"regras.md": longo, "outro.md": longo})
    orq.rodar("extraia os itens no formato de regras.md")
    t = textos(modelo, "briefing")[0]
    assert t.count("COLUNAS: codigo, nome, origem") == 1  # o citado vai inteiro; o outro segue em amostra


@pytest.mark.parametrize("formatos", [{"../fora.csv": "x"}, {"/abs.csv": "x"}, {"C:\\x.csv": "x"}, {"a.csv": " "}])
def test_formato_mal_declarado_e_recusado(formatos):
    with pytest.raises(agentes.ErroDeExtensao):
        agentes.validar(agentes.Extensao(nome="ruim", formatos=formatos))


# -- 3. plano do tamanho da tarefa -----------------------------------------------------------------
GIGANTE = plano(
    existe("e1", "itens.csv", descricao="d" * 2500, verificacao="pytest .tmp/tests"),
    suposicoes=[{"tema": f"t{i}", "texto": f"texto {i}"} for i in range(25)],
)


def _com_planos(*planos):
    return Roteiro(briefing=[{"json": BRIEFING}], planejador=list(planos), executor=[grava("itens.csv"), CONCLUIR], revisor=[{"json": REVISAO_OK}])


def test_plano_maior_que_a_tarefa_volta_uma_vez_para_enxugar(tmp_path):
    orq, modelo = montar(tmp_path, _com_planos(GIGANTE, plano(existe("e1", "itens.csv"))))
    assert orq.rodar("extraia").status == "entregue"
    assert len(textos(modelo, "planejador")) == 2
    retorno = [c for c in modelo.chamadas if c["fase"] == "planejador"][1]["mensagens"][-1]["content"]
    assert "2500 caracteres" in retorno and "25 suposições" in retorno and "suíte de testes" in retorno
    assert len(orq.quadro["plano"]["etapas"][0]["descricao"]) < 100


def test_plano_que_insiste_no_tamanho_vale_sem_nova_volta(tmp_path):
    insiste = plano(existe("e1", "itens.csv", descricao="d" * 2500))
    orq, modelo = montar(tmp_path, _com_planos(insiste, insiste))
    assert orq.rodar("extraia").status == "entregue"
    assert len(textos(modelo, "planejador")) == 2


def test_resposta_quebrada_depois_de_enxugar_nao_perde_o_plano_valido(tmp_path):
    grande = plano(existe("e1", "itens.csv", descricao="d" * 2500))
    orq, modelo = montar(tmp_path, _com_planos(grande, {"texto": "não é json"}))
    assert orq.rodar("extraia").status == "entregue"


def test_codigo_continua_podendo_ter_testes():
    from agentes.plano import excessos_do_plano

    p = {"etapas": [etapa("e1")], "suposicoes": []}
    assert excessos_do_plano(p, True) == [] and len(excessos_do_plano(p, False)) == 1


def test_executor_nao_recebe_o_plano_inteiro_a_cada_chamada(tmp_path):
    longa = "faça isto. " * 60
    p = plano(existe("e1", "a.txt", descricao=longa), existe("e2", "b.txt", descricao=longa), existe("e3", "c.txt", descricao=longa))
    r = Roteiro(briefing=[{"json": BRIEFING}], planejador=[p], executor=[grava("a.txt"), CONCLUIR, grava("b.txt"), CONCLUIR, grava("c.txt"), CONCLUIR], revisor=[{"json": REVISAO_OK}])
    orq, modelo = montar(tmp_path, r)
    assert orq.rodar("extraia").status == "entregue"
    for t in textos(modelo, "executor"):
        assert t.count("faça isto.") < 60 + 2 * 20  # a etapa da vez inteira, as outras só no começo


def test_suposicao_repetida_nao_acumula(tmp_path):
    orq, _ = montar(tmp_path, _com_planos(plano(existe("e1", "itens.csv"))))
    orq.quadro.adicionar_suposicao("a", "Datas em ISO", "briefing")
    orq.quadro.adicionar_suposicao("b", "datas  em iso", "executor")
    assert len(orq.quadro["suposicoes"]) == 1


# -- 5. o teto guarda dinheiro para fechar ---------------------------------------------------------
def _lotes(executor, final=True):
    etapas = [existe(f"e{i}", f"lote{i}.csv", depende_de=[f"e{i-1}"] if i > 1 else []) for i in range(1, 6)]
    etapas.append(existe("resumo", "resumo.md", depende_de=["e5"], final=final))
    return Roteiro(briefing=[{"json": BRIEFING}], planejador=[plano(*etapas)], executor=executor, revisor=[{"json": REVISAO_OK}])


def _executor_por_etapa(mensagens):
    """Cada etapa gasta 2 chamadas: grava o arquivo e conclui."""
    texto = mensagens[0]["content"]
    alvo = texto.split("Critério: ")[1].split(" existe")[0]
    return grava(alvo) if len(mensagens) == 1 else CONCLUIR


def test_teto_guarda_o_bastante_para_o_resumo_e_a_revisao(tmp_path):
    # 2 chamadas antes do trabalho; 12 pagariam até a 5ª etapa e nada do fecho
    orq, modelo = montar(tmp_path, _lotes([_executor_por_etapa]), LimitesOrcamento(custo_max_usd=12 * CHAMADA))
    res = orq.rodar("extraia")
    assert (orq.pasta / "resumo.md").exists() and textos(modelo, "revisor")
    assert res.status == "entregue_com_pendencias" and "o teto cortou as etapas" in res.motivo
    assert res.orcamento["custo_usd"] <= 12 * CHAMADA + 1e-9
    entrega = res.entrega.read_text(encoding="utf-8")
    assert "## Etapas que o teto cortou" in entrega
    do_resumo = [t for t in textos(modelo, "executor") if "ETAPA resumo" in t][0]
    assert "O teto da rodada cortou estas etapas" in do_resumo  # o resumo diz o que ficou de fora
    assert "cortou" in textos(modelo, "revisor")[0]


def test_retomar_com_teto_maior_faz_o_que_foi_cortado_e_refaz_o_resumo(tmp_path):
    orq, _ = montar(tmp_path, _lotes([_executor_por_etapa]), LimitesOrcamento(custo_max_usd=12 * CHAMADA))
    assert orq.rodar("extraia").status == "entregue_com_pendencias"
    orq2, modelo2 = montar(tmp_path, _lotes([_executor_por_etapa]))
    assert orq2.rodar("extraia").status == "entregue"
    assert all((orq2.pasta / f"lote{i}.csv").exists() for i in range(1, 6))
    ordem = [t.split("ETAPA ")[1].split(":")[0] for t in textos(modelo2, "executor")]
    assert ordem[-1] == "resumo" and "e1" not in ordem


def test_etapa_interrompida_que_ja_passa_na_verificacao_nao_se_perde(tmp_path):
    def executor(mensagens):
        if "ETAPA e2" in mensagens[0]["content"] and len(mensagens) > 1:
            return {"ferramentas": [("listar_arquivos", {})]}  # já gravou, mas não conclui
        return _executor_por_etapa(mensagens)

    orq, _ = montar(tmp_path, _lotes([executor]), LimitesOrcamento(custo_max_usd=16 * CHAMADA))
    res = orq.rodar("extraia")
    assert orq.quadro["etapas"]["e2"]["status"] == "feita" and "e2" not in orq.quadro["fechamento"]["cortadas"]
    assert "o teto interrompeu e2 antes de o Executor concluir" in res.motivo


def test_sem_teto_ou_com_reserva_zero_nada_e_cortado(tmp_path):
    orq, _ = montar(tmp_path, _lotes([_executor_por_etapa]))
    assert orq.rodar("extraia").status == "entregue"
    outra = tmp_path / "outra"
    outra.mkdir()
    orq, _ = montar(outra, _lotes([_executor_por_etapa]), LimitesOrcamento(custo_max_usd=12 * CHAMADA, reserva_final=0))
    assert orq.rodar("extraia").status == "orcamento_esgotado"
    with pytest.raises(ValueError):
        LimitesOrcamento(reserva_final=1)


def test_antes_da_primeira_etapa_pronta_a_reserva_nao_corta(tmp_path):
    """Um teto pequeno não pode virar entrega vazia: sem nada pronto, não há o que fechar."""
    def lento(mensagens):
        return _executor_por_etapa(mensagens) if len(mensagens) < 2 or len(mensagens) > 8 else {"ferramentas": [("listar_arquivos", {})]}

    orq, _ = montar(tmp_path, _lotes([lento]), LimitesOrcamento(custo_max_usd=9 * CHAMADA))
    orq.rodar("extraia")
    assert orq.quadro["etapas"]["e1"]["status"] == "feita"


def test_etapa_final_que_falha_na_reserva_nao_gira(tmp_path):
    def executor(mensagens):
        return CONCLUIR if "ETAPA resumo" in mensagens[0]["content"] else _executor_por_etapa(mensagens)

    orq, modelo = montar(tmp_path, _lotes([executor]), LimitesOrcamento(custo_max_usd=18 * CHAMADA))
    res = orq.rodar("extraia")
    assert res.status == "entregue_com_pendencias" and "resumo" in orq.quadro["fechamento"]["cortadas"]
    assert len(textos(modelo, "planejador")) == 1  # não gasta a reserva com plano novo


def test_acao_externa_nao_sai_com_etapas_cortadas(tmp_path):
    etapas = [existe(f"e{i}", f"lote{i}.csv") for i in range(1, 6)]
    envio = existe("enviar", "lote1.csv", depende_de=["e5"], ferramentas=["enviar_email"])
    r = Roteiro(briefing=[{"json": BRIEFING}], planejador=[plano(*etapas, envio)], executor=[_executor_por_etapa], revisor=[{"json": REVISAO_OK}])
    humano = HumanoRoteirizado(lambda i: RespostaHumano("sim", aprovado=True))  # aprovaria, se perguntado
    orq, _ = montar(tmp_path, r, LimitesOrcamento(custo_max_usd=9 * CHAMADA), humano=humano)
    res = orq.rodar("extraia e envie")
    assert orq.quadro["etapas"]["enviar"]["status"] == "adiada" and not humano.recebidas
    assert "Ações externas não executadas (o teto não deixou a entrega inteira)" in res.entrega.read_text(encoding="utf-8")


def test_planejador_sabe_do_teto(tmp_path):
    orq, modelo = montar(tmp_path, _lotes([_executor_por_etapa]), LimitesOrcamento(custo_max_usd=5))
    orq.rodar("extraia")
    assert "Teto desta rodada: US$ 5.00" in textos(modelo, "planejador")[0]


def test_acao_externa_nao_sai_com_etapa_interrompida(tmp_path):
    """A verificação passou, mas o Executor não concluiu: enviar isso não teria volta."""
    def executor(mensagens):
        if "ETAPA e2" in mensagens[0]["content"] and len(mensagens) > 1:
            return {"ferramentas": [("listar_arquivos", {})]}
        return _executor_por_etapa(mensagens)

    envio = existe("enviar", "b.csv", depende_de=["e2"], ferramentas=["enviar_email"])
    r = Roteiro(briefing=[{"json": BRIEFING}], planejador=[plano(existe("e1", "a.csv"), existe("e2", "b.csv"), envio)], executor=[executor], revisor=[{"json": REVISAO_OK}])
    orq, _ = montar(tmp_path, r, LimitesOrcamento(custo_max_usd=12 * CHAMADA))
    assert orq.rodar("extraia e envie").status == "entregue_com_pendencias"
    assert orq.quadro["fechamento"]["cortadas"] == [] and orq.quadro["etapas"]["enviar"]["status"] == "adiada"
