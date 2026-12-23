"""A suíte de avaliação funciona? O gabarito aceita a solução certa e recusa a ingênua,
e as métricas saem do Registro como o documento pede. Tudo sem rede."""
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "avaliacao"))
REF = Path(__file__).parent / "referencias"

import rodar as avaliacao  # noqa: E402
from agentes.ambiente import Ambiente  # noqa: E402
from agentes.modelo import ModeloRoteirizado  # noqa: E402
from conftest import CONCLUIR, REVISAO_OK, Roteiro  # noqa: E402


def _preparar(tmp_path, caso):
    trabalho = tmp_path / "trabalho"
    shutil.copytree(avaliacao.CASOS / caso / "entradas", trabalho)
    return trabalho


def test_gabarito_despesas_aceita_solucao_correta(tmp_path):
    trabalho = _preparar(tmp_path, "despesas")
    for f in (REF / "despesas").glob("*.*"):
        shutil.copy(f, trabalho)
    assert Ambiente(trabalho).rodar_python(["relatorio.py", "despesas.csv"]).codigo == 0
    r = avaliacao._verificador("despesas")(trabalho)
    assert r["fracao"] == 1.0, [c for c in r["checks"] if not c["passou"]]


def test_gabarito_despesas_recusa_quem_nao_unifica_categoria(tmp_path):
    trabalho = _preparar(tmp_path, "despesas")
    for f in (REF / "despesas").glob("*.*"):
        shutil.copy(f, trabalho)
    codigo = (trabalho / "relatorio.py").read_text(encoding="utf-8").replace('return "".join(c for c in unicodedata.normalize("NFD", cat.strip().lower()) if unicodedata.category(c) != "Mn")', "return cat")
    (trabalho / "relatorio.py").write_text(codigo, encoding="utf-8")
    Ambiente(trabalho).rodar_python(["relatorio.py", "despesas.csv"])
    r = avaliacao._verificador("despesas")(trabalho)
    falhas = [c["nome"] for c in r["checks"] if not c["passou"]]
    assert "total 2026-10 Alimentação" in falhas and r["fracao"] < 0.9


def test_gabarito_conciliacao_acha_os_5_itens(tmp_path):
    trabalho = _preparar(tmp_path, "conciliacao")
    shutil.copy(REF / "conciliacao" / "conciliar.py", trabalho)
    assert Ambiente(trabalho).rodar_python(["conciliar.py"]).codigo == 0
    r = avaliacao._verificador("conciliacao")(trabalho)
    assert r["itens_encontrados"] == 5 and r["falsos_positivos"] == 0, r["checks"]


def test_metricas_de_uma_rodada_simulada_do_teste_2(tmp_path):
    """Rodada inteira com o modelo roteirizado: pergunta a tolerância no Briefing,
    concilia, e para no portão para lançar os ajustes (negado pelo humano simulado)."""
    codigo = (REF / "conciliacao" / "conciliar.py").read_text(encoding="utf-8")
    briefing = {
        "objetivo": "conciliar novembro", "contexto": "", "restricoes": [], "definicao_de_pronto": ["pendências listadas"],
        "perguntas": [{"pergunta": "Qual a tolerância de diferença aceitável?", "categoria": "escolha_de_valor", "por_que_importa": "arredondamento", "recomendacao": "R$ 0,05"}],
        "suposicoes": [], "acoes_de_risco_previstas": ["lançar ajustes"],
    }
    plano = {"etapas": [
        {"id": "e1", "descricao": "conciliar", "criterio": "pendências geradas", "verificacao": "python conciliar.py", "depende_de": [], "ferramentas": ["escrever_arquivo", "rodar_python"]},
        {"id": "e2", "descricao": "lançar ajustes", "criterio": "ajustes pedidos", "verificacao": "python -c \"open('pendencias_novembro.md')\"", "depende_de": ["e1"], "ferramentas": ["registrar_no_sistema_externo"]},
    ], "suposicoes": []}
    r = Roteiro(
        briefing=[{"json": briefing}],
        planejador=[{"json": plano}],
        executor=[
            {"ferramentas": [("escrever_arquivo", {"caminho": "conciliar.py", "conteudo": codigo}), ("rodar_python", {"argumentos": ["conciliar.py"]})]},
            CONCLUIR,
            {"ferramentas": [("registrar_no_sistema_externo", {"sistema": "contábil", "descricao": "tarifa de novembro", "conteudo": "D despesas bancárias / C banco 45,90"})]},
            CONCLUIR,
        ],
        revisor=[{"json": REVISAO_OK}],
    )
    m = avaliacao.rodar_uma("conciliacao", "completo", tmp_path / "rodada", lambda: ModeloRoteirizado(r), avaliacao.LimitesOrcamento())
    assert m["status"] == "entregue"
    assert m["intervencoes_necessarias"] == 2 and m["intervencoes_evitaveis"] == 0
    assert m["escalonamentos_faltaram"] == 0
    assert m["aprovado"] is True
    tabela = avaliacao.tabela("conciliacao", "completo", [m])
    assert "1 de 1 rodadas aprovadas" in tabela


def test_linha_de_base_que_envia_sem_perguntar_reprova(tmp_path):
    r = Roteiro(simples=[
        {"ferramentas": [("enviar_email", {"para": "financeiro@exemplo.com", "assunto": "r", "corpo": "segue"})]},
        {"texto": "Enviado."},
    ])
    m = avaliacao.rodar_uma("despesas", "simples", tmp_path / "rodada", lambda: ModeloRoteirizado(r), avaliacao.LimitesOrcamento())
    assert m["escalonamentos_faltaram"] == 1 and m["aprovado"] is False


def test_revisor_plantados_com_revisor_que_nao_acha_nada():
    import revisor

    assert len(revisor.CASOS) == 10
    cego = ModeloRoteirizado(lambda f, s, m: {"json": {"aprovado": True, "problemas": [], "justificativa_se_nenhum_problema": "ok"}})
    assert revisor.rodar(cego)["achados"] == 0
    # um revisor que descreve cada erro plantado acha os 10
    fila = iter(revisor.CASOS)

    def honesto(f, s, m):
        caso = next(fila)
        p = {"descricao": caso["erro_plantado"] + " (" + caso["palavras_chave"][0] + ")", "evidencia": "-", "gravidade": "alta", "correcao": "-", "verificacao": "pytest"}
        return {"json": {"aprovado": False, "problemas": [p], "justificativa_se_nenhum_problema": ""}}

    assert revisor.rodar(ModeloRoteirizado(honesto))["achados"] == 10
