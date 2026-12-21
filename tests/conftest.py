import json
from collections import defaultdict

import pytest

from agentes.humano import HumanoRoteirizado, RespostaHumano
from agentes.modelo import ModeloRoteirizado
from agentes.orcamento import LimitesOrcamento
from agentes.orquestrador import Orquestrador

BRIEFING_PADRAO = {
    "objetivo": "criar soma.py com testes",
    "contexto": "teste",
    "restricoes": [],
    "definicao_de_pronto": ["soma.py funciona e tem testes"],
    "perguntas": [],
    "suposicoes": [{"tema": "formato", "texto": "saída em texto simples"}],
    "acoes_de_risco_previstas": [],
}

ESCREVER = ["listar_arquivos", "ler_arquivo", "escrever_arquivo", "rodar_python", "rodar_testes"]


def etapa(id_, verificacao="pytest tests/test_soma.py", ferramentas=None, depende_de=None, descricao="criar soma"):
    return {
        "id": id_,
        "descricao": descricao,
        "criterio": "testes passam",
        "verificacao": verificacao,
        "depende_de": depende_de or [],
        "ferramentas": ferramentas or ESCREVER,
    }


CODIGO_OK = "def soma(a, b):\n    return a + b\n"
CODIGO_ERRADO = "def soma(a, b):\n    return a - b\n"
TESTE = "from soma import soma\n\ndef test_soma():\n    assert soma(2, 3) == 5\n"


def escrever_soma(codigo=CODIGO_OK):
    return {"ferramentas": [("escrever_arquivo", {"caminho": "soma.py", "conteudo": codigo}), ("escrever_arquivo", {"caminho": "tests/test_soma.py", "conteudo": TESTE})]}


CONCLUIR = {"ferramentas": [("concluir_etapa", {"resumo": "pronto"})]}
REVISAO_OK = {"aprovado": True, "problemas": [], "justificativa_se_nenhum_problema": "testes cobrem o caso"}


class Roteiro:
    """Respostas por fase, consumidas em ordem. A última de cada fase se repete."""

    def __init__(self, **por_fase):
        self.filas = {f: list(v) for f, v in por_fase.items()}
        self.usadas = defaultdict(int)

    def __call__(self, fase, sistema, mensagens):
        fila = self.filas.get(fase)
        if not fila:
            raise AssertionError(f"fase sem roteiro: {fase}")
        i = min(self.usadas[fase], len(fila) - 1)
        self.usadas[fase] += 1
        r = fila[i]
        return r(mensagens) if callable(r) else r


@pytest.fixture
def montar(tmp_path):
    def _montar(roteiro, humano=None, limites=None, arquivos=None):
        trabalho = tmp_path / "trabalho"
        trabalho.mkdir(exist_ok=True)
        for nome, conteudo in (arquivos or {}).items():
            (trabalho / nome).write_text(conteudo, encoding="utf-8")
        modelo = ModeloRoteirizado(roteiro)
        humano = humano or HumanoRoteirizado()
        orq = Orquestrador(modelo, humano, trabalho, tmp_path / "estado", limites or LimitesOrcamento())
        return orq, modelo, humano

    return _montar
