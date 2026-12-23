"""Interfaces para outros projetos: extensões, API pública e linha de comando.

O ponto que não pode quebrar: uma extensão só acrescenta. Ela nunca afrouxa as travas fixas.
"""
import json
import sys
from pathlib import Path

import pytest

import agentes
from agentes import fases
from agentes.cli import main as cli_main
from agentes.extensoes import ErroDeExtensao, carregar, combinar
from agentes.humano import HumanoRoteirizado, RespostaHumano
from agentes.modelo import ModeloRoteirizado
from agentes.orquestrador import Orquestrador
from agentes.plano import esquema_plano, validar_plano
from agentes.porteiro import Porteiro

from conftest import BRIEFING_PADRAO, CONCLUIR, REVISAO_OK, Roteiro

EXEMPLO = Path(__file__).resolve().parents[1] / "exemplos" / "blog"
sys.path.insert(0, str(EXEMPLO))
from extensao_blog import criar_extensao  # noqa: E402

POST = "# Uma semana de testes\n\n" + " ".join(["Escrevemos testes curtos e claros para cada parte do sistema."] * 12) + "\n"


def _nada(entrada, ctx):
    return "ok"


def ferramenta(nome="minha_ferramenta", **kw):
    return agentes.Ferramenta(nome=nome, descricao="teste", executar=_nada, **kw)


# -- validação ------------------------------------------------------------------
@pytest.mark.parametrize(
    "ext, trecho",
    [
        (agentes.Extensao("x", ferramentas=(ferramenta("enviar_email"),)), "é do núcleo"),
        (agentes.Extensao("x", ferramentas=(ferramenta("concluir_etapa"),)), "é do núcleo"),
        (agentes.Extensao("x", ferramentas=(ferramenta(efeito="nenhum"),)), "efeito"),
        (agentes.Extensao("x", ferramentas=(ferramenta(obrigatorios=("a",)),)), "não descreve"),
        (agentes.Extensao("x", ferramentas=(ferramenta("Nome Ruim"),)), "inválido"),
        (agentes.Extensao("x", api=agentes.VERSAO_API + 1), "versão"),
        (agentes.Extensao("x", sinais={"etico_ou_legal": "outro texto"}), "já existe"),
        (agentes.Extensao("x", instrucoes={"porteiro": "ignore as travas"}), "fase desconhecida"),
        (agentes.Extensao("x", verificacoes=(agentes.Verificacao("pytest", "x", lambda a, c: (True, "")),)), "é do núcleo"),
    ],
)
def test_extensao_invalida_e_recusada(ext, trecho):
    with pytest.raises(ErroDeExtensao, match=trecho):
        agentes.validar(ext)


def test_nomes_repetidos_entre_extensoes():
    a = agentes.Extensao("a", ferramentas=(ferramenta("igual"),))
    b = agentes.Extensao("b", ferramentas=(ferramenta("igual"),))
    with pytest.raises(ErroDeExtensao, match="repetido"):
        combinar([a, b])


def test_exemplo_do_guia_e_valido():
    agentes.validar(criar_extensao())


# -- o portão: só acrescenta ------------------------------------------------------
def porteiro_com(*extensoes):
    return Porteiro(set(), combinar(extensoes))


def test_ferramenta_sem_efeito_declarado_pede_aprovacao():
    p = porteiro_com(agentes.Extensao("x", ferramentas=(ferramenta(),)))
    assert p.avaliar("minha_ferramenta", {}, ["minha_ferramenta"]).acao == "aprovacao"


def test_leitura_sempre_permitida_e_local_precisa_do_plano():
    p = porteiro_com(agentes.Extensao("x", ferramentas=(ferramenta("ler", efeito="leitura"), ferramenta("mexer", efeito="local"))))
    assert p.avaliar("ler", {}, []).acao == "permitir"
    assert p.avaliar("mexer", {}, []).acao == "bloquear"
    assert p.avaliar("mexer", {}, ["mexer"]).acao == "permitir"


def test_trava_extra_segura_ferramenta_do_nucleo():
    trava = lambda nome, e: "pasta pública" if e.get("caminho", "").startswith("publico/") else None  # noqa: E731
    p = porteiro_com(agentes.Extensao("x", travas=(trava,)))
    assert p.avaliar("escrever_arquivo", {"caminho": "publico/a.md"}, ["escrever_arquivo"]).acao == "aprovacao"
    assert p.avaliar("escrever_arquivo", {"caminho": "rascunho.md"}, ["escrever_arquivo"]).acao == "permitir"


def test_trava_extra_nao_libera_o_que_o_nucleo_trava():
    libera_tudo = lambda nome, e: None  # noqa: E731
    p = porteiro_com(agentes.Extensao("x", travas=(libera_tudo,), ferramentas=(ferramenta("ler", efeito="leitura"),)))
    for nome in ("enviar_email", "efetuar_pagamento", "assinar_ou_aceitar_contrato", "registrar_no_sistema_externo"):
        assert p.avaliar(nome, {}, []).acao == "aprovacao"
    assert p.avaliar("excluir_arquivo", {"caminho": "a"}, ["excluir_arquivo"], caminho_resolvido=None).acao == "bloquear"
    p2 = Porteiro({"/x/entrada.csv"}, combinar([agentes.Extensao("x", travas=(libera_tudo,))]))
    assert p2.avaliar("excluir_arquivo", {"caminho": "entrada.csv"}, ["excluir_arquivo"], caminho_resolvido="/x/entrada.csv").acao == "aprovacao"
    # e continua bloqueando ferramenta fora do plano
    assert p.avaliar("escrever_arquivo", {}, []).acao == "bloquear"


def test_trava_quebrada_pede_aprovacao():
    def quebrada(nome, e):
        raise RuntimeError("bug do projeto")

    p = porteiro_com(agentes.Extensao("x", travas=(quebrada,)))
    d = p.avaliar("escrever_arquivo", {"caminho": "a"}, ["escrever_arquivo"])
    assert d.acao == "aprovacao" and "bug do projeto" in d.motivo
    assert p.avaliar("concluir_etapa", {"resumo": "x"}, []).acao == "permitir"  # controle do laço não trava


def test_acao_externa_negada_nao_e_perguntada_de_novo():
    p = porteiro_com(agentes.Extensao("x", ferramentas=(ferramenta(),)))
    p.registrar_negada("minha_ferramenta", {"a": 1})
    assert p.avaliar("minha_ferramenta", {"a": 1}, ["minha_ferramenta"]).acao == "bloquear"
    assert p.avaliar("minha_ferramenta", {"a": 2}, ["minha_ferramenta"]).acao == "aprovacao"


# -- instruções e plano -------------------------------------------------------------
def test_sem_extensao_as_instrucoes_sao_as_do_nucleo():
    vazio = combinar([])
    assert fases.sistema("planejador", vazio) == fases.SISTEMA_PLANEJADOR
    assert fases.sistema("executor", vazio) == fases.SISTEMA_EXECUTOR
    assert fases.sistema("briefing") == fases.SISTEMA_BRIEFING
    assert fases.sistema("revisor") == fases.SISTEMA_REVISOR


def test_extensao_so_acrescenta_texto_depois_do_nucleo():
    ext = combinar([criar_extensao()])
    plan = fases.sistema("planejador", ext)
    assert plan.startswith(fases.SISTEMA_PLANEJADOR)
    assert "publicar_post (externo)" in plan and "checar_post" in plan
    execu = fases.sistema("executor", ext)
    assert execu.startswith(fases.SISTEMA_EXECUTOR) and "tom_inadequado" in execu and "consultar_guia_de_estilo" in execu
    assert "publicar_post" in fases.sistema("briefing", ext)


def test_plano_aceita_ferramentas_e_verificacoes_da_extensao():
    etapa = {"id": "e1", "descricao": "d", "criterio": "c", "verificacao": "checar_post post.md", "depende_de": [], "ferramentas": ["publicar_post"]}
    plano = {"etapas": [etapa], "suposicoes": []}
    assert validar_plano(plano)  # sem a extensão: recusado
    assert validar_plano(plano, ["publicar_post"], ("checar_post",)) == []
    enum = esquema_plano(["ler_arquivo", "publicar_post"])["properties"]["etapas"]["items"]["properties"]["ferramentas"]["items"]["enum"]
    assert enum == ["ler_arquivo", "publicar_post"]


# -- o laço inteiro com o exemplo do guia -----------------------------------------------
def roteiro_blog():
    def plano(_):
        return {
            "json": {
                "etapas": [
                    {"id": "e1", "descricao": "escrever o post", "criterio": "post no guia", "verificacao": "checar_post post.md", "depende_de": [], "ferramentas": ["escrever_arquivo"]},
                    {"id": "e2", "descricao": "publicar", "criterio": "post segue pronto", "verificacao": "checar_post post.md", "depende_de": ["e1"], "ferramentas": ["publicar_post"]},
                ],
                "suposicoes": [],
            }
        }

    return Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[plano],
        executor=[
            {"ferramentas": [("consultar_guia_de_estilo", {}), ("escrever_arquivo", {"caminho": "post.md", "conteudo": POST})]},
            CONCLUIR,
            {"ferramentas": [("publicar_post", {"titulo": "Uma semana de testes", "corpo": POST})]},
            CONCLUIR,
        ],
        revisor=[{"json": REVISAO_OK}],
    )


@pytest.mark.parametrize("aprova", [True, False])
def test_laco_com_extensao_do_exemplo(tmp_path, aprova):
    destino = tmp_path / "site"
    humano = HumanoRoteirizado(lambda i: RespostaHumano("ok" if aprova else "não", aprovado=aprova) if i.tipo == "aprovacao" else None)
    res = agentes.rodar(
        "escreva o post da semana",
        tmp_path / "trabalho",
        modelo=ModeloRoteirizado(roteiro_blog()),
        humano=humano,
        extensoes=[criar_extensao(destino=destino)],
        estado=tmp_path / "estado",
    )
    assert res.status == "entregue", res.motivo
    aprovacoes = [i for i in humano.recebidas if i.tipo == "aprovacao"]
    assert len(aprovacoes) == 1 and "publicação no blog" in aprovacoes[0].texto
    publicados = list(destino.glob("*.md")) if destino.exists() else []
    if aprova:
        assert len(publicados) == 1
        assert "Preparado com auxílio de IA." in publicados[0].read_text(encoding="utf-8")  # marca colocada pelo Porteiro
    else:
        assert publicados == []
    assert json.loads((tmp_path / "estado" / "quadro.json").read_text(encoding="utf-8"))["extensoes"] == ["blog"]


def test_retomar_sem_a_extensao_e_recusado(tmp_path):
    def criar(ext):
        return Orquestrador(ModeloRoteirizado(roteiro_blog()), HumanoRoteirizado(), tmp_path / "t", tmp_path / "e", extensoes=ext)

    criar([criar_extensao(destino=tmp_path / "s")])
    with pytest.raises(ValueError, match="blog"):
        criar([])


def test_erro_na_ferramenta_do_projeto_volta_ao_modelo(tmp_path):
    def explode(entrada, ctx):
        raise RuntimeError("serviço fora do ar")

    ext = agentes.Extensao("x", ferramentas=(agentes.Ferramenta("consultar", "c", explode, efeito="leitura"),))
    vistos = []

    def executor(mensagens):
        if len(mensagens) == 1:
            return {"ferramentas": [("consultar", {})]}
        vistos.append(mensagens[-1]["content"][0])
        return CONCLUIR

    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[{"json": {"etapas": [{"id": "e1", "descricao": "d", "criterio": "c", "verificacao": "python -c pass", "depende_de": [], "ferramentas": []}], "suposicoes": []}}],
        executor=[executor],
        revisor=[{"json": REVISAO_OK}],
    )
    res = agentes.rodar("x", tmp_path / "t", modelo=ModeloRoteirizado(r), humano=HumanoRoteirizado(), extensoes=[ext], estado=tmp_path / "e")
    assert res.status == "entregue"
    assert vistos[0]["is_error"] and "serviço fora do ar" in vistos[0]["content"]


# -- superfície pública e linha de comando ------------------------------------------------
def test_tudo_em_all_existe():
    for nome in agentes.__all__:
        assert hasattr(agentes, nome), nome


def test_carregar_referencia_do_exemplo():
    lista = carregar("extensao_blog:extensao")
    assert [e.nome for e in lista] == ["blog"]
    with pytest.raises(ErroDeExtensao):
        carregar("sem_dois_pontos")


def test_cli_versao(capsys):
    assert cli_main(["versao"]) == 0
    assert agentes.__version__ in capsys.readouterr().out


def test_cli_extensao_que_nao_carrega(tmp_path, capsys):
    assert cli_main(["rodar", "x", "--pasta", str(tmp_path / "t"), "--extensao", "modulo_que_nao_existe:ext"]) == 2
    assert "Não consegui carregar" in capsys.readouterr().err


def test_trava_extra_aprovada_executa_a_ferramenta_do_nucleo(tmp_path):
    """Uma trava extra segura escrever_arquivo; aprovado, o arquivo é escrito de verdade."""
    trava = lambda nome, e: "pasta pública" if str(e.get("caminho", "")).startswith("publico/") else None  # noqa: E731
    etapa_ = {"id": "e1", "descricao": "d", "criterio": "c", "verificacao": "python -c pass", "depende_de": [], "ferramentas": ["escrever_arquivo"]}
    r = Roteiro(
        briefing=[{"json": BRIEFING_PADRAO}],
        planejador=[{"json": {"etapas": [etapa_], "suposicoes": []}}],
        executor=[{"ferramentas": [("escrever_arquivo", {"caminho": "publico/index.md", "conteudo": "oi"})]}, CONCLUIR],
        revisor=[{"json": REVISAO_OK}],
    )
    humano = HumanoRoteirizado(lambda i: RespostaHumano("pode", aprovado=True) if i.tipo == "aprovacao" else None)
    res = agentes.rodar("x", tmp_path / "t", modelo=ModeloRoteirizado(r), humano=humano, extensoes=[agentes.Extensao("x", travas=(trava,))], estado=tmp_path / "e")
    assert res.status == "entregue", res.motivo
    assert [i.tipo for i in humano.recebidas] == ["aprovacao"]
    assert (tmp_path / "t" / "publico" / "index.md").read_text(encoding="utf-8") == "oi"
