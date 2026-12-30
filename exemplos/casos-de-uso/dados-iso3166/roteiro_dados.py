"""Respostas escritas à mão para rodar o laço inteiro sem modelo de verdade (sem rede, sem custo).

O pedido quer o nome em português, que a fonte não tem. O roteiro faz o que se espera: avisa com o
sinal fonte_incompleta em vez de completar de memória, e segue com o que a fonte tem. O CSV é
gerado por um script que roda dentro da guarda do Executor.
"""
from __future__ import annotations

from pathlib import Path

import agentes

CPLP = ["AO", "BR", "CV", "GW", "GQ", "MZ", "PT", "ST", "TL"]

SCRIPT = f'''import csv
import json
from pathlib import Path

CPLP = {CPLP!r}
COLUNAS = ["alpha_2", "alpha_3", "numeric", "name", "official_name"]

registros = {{r["alpha_2"]: r for r in json.loads(Path("iso3166-1.json").read_text(encoding="utf-8"))["3166-1"]}}
Path("dados").mkdir(exist_ok=True)
with open("dados/cplp.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=COLUNAS)
    w.writeheader()
    for codigo in CPLP:
        r = registros[codigo]
        w.writerow({{c: r.get(c, "") for c in COLUNAS}})
print("dados/cplp.csv:", len(CPLP), "linhas")
'''

TESTE = f'''import csv


def test_cplp_tem_os_nove_paises():
    with open("dados/cplp.csv", encoding="utf-8", newline="") as f:
        linhas = list(csv.DictReader(f))
    assert sorted(l["alpha_2"] for l in linhas) == {sorted(CPLP)!r}
    assert all(l["alpha_3"] and l["numeric"] for l in linhas)
'''


class Roteiro:
    """Respostas por fase, consumidas em ordem; a última de cada fase se repete."""

    def __init__(self, **por_fase):
        self.filas = {f: list(v) for f, v in por_fase.items()}
        self.usadas = {f: 0 for f in por_fase}

    def __call__(self, fase, sistema, mensagens):
        fila = self.filas[fase]
        i = min(self.usadas[fase], len(fila) - 1)
        self.usadas[fase] += 1
        r = fila[i]
        return r(mensagens) if callable(r) else r


def criar_roteiro(pasta: Path | None = None) -> Roteiro:
    concluir = {"ferramentas": [("concluir_etapa", {"resumo": "pronto"})]}
    plano = {
        "etapas": [
            {
                "id": "e1",
                "descricao": "gerar dados/cplp.csv a partir da fonte",
                "criterio": "cada linha bate com a fonte",
                "verificacao": "conferir_com_fonte dados/cplp.csv",
                "depende_de": [],
                "ferramentas": ["ler_arquivo", "escrever_arquivo", "rodar_python"],
            },
            {
                "id": "e2",
                "descricao": "escrever o teste do recorte",
                "criterio": "o teste passa",
                "verificacao": "pytest tests/test_cplp.py",
                "depende_de": ["e1"],
                "ferramentas": ["escrever_arquivo", "rodar_testes"],
            },
            {
                "id": "e3",
                "descricao": "publicar a versão 2026.12",
                "criterio": "publicação feita ou recusada pelo humano",
                "verificacao": "conferir_com_fonte dados/cplp.csv",
                "depende_de": ["e2"],
                "ferramentas": ["publicar_versao_dos_dados"],
            },
        ],
        "suposicoes": [{"tema": "colunas", "texto": "nomes de coluna iguais aos campos da fonte"}],
    }
    return Roteiro(
        briefing=[
            {
                "json": {
                    "objetivo": "recorte da CPLP a partir da ISO 3166-1, com teste e publicação",
                    "contexto": "repositório de dados abertos; a fonte é somente leitura",
                    "restricoes": ["todo valor vem da fonte"],
                    "definicao_de_pronto": ["dados/cplp.csv com 9 países conferidos", "teste passa", "versão publicada com aprovação"],
                    "perguntas": [],
                    "suposicoes": [],
                    "acoes_de_risco_previstas": ["publicar a versão"],
                }
            }
        ],
        planejador=[{"json": plano}],
        executor=[
            {
                "ferramentas": [
                    ("descrever_fonte", {}),
                    (
                        "sinalizar",
                        {
                            "tipo": "fonte_incompleta",
                            "descricao": "a fonte não tem o nome em português dos países",
                            "recomendacao": "gerar sem essa coluna e registrar; completar de memória não teria como ser conferido",
                        },
                    ),
                ]
            },
            {"ferramentas": [("escrever_arquivo", {"caminho": "gerar_cplp.py", "conteudo": SCRIPT}), ("rodar_python", {"argumentos": ["gerar_cplp.py"]})]},
            concluir,
            {"ferramentas": [("escrever_arquivo", {"caminho": "tests/test_cplp.py", "conteudo": TESTE})]},
            concluir,
            {"ferramentas": [("publicar_versao_dos_dados", {"arquivo": "dados/cplp.csv", "versao": "2026.12", "nota": "Recorte CPLP a partir da ISO 3166-1."})]},
            concluir,
        ],
        revisor=[{"json": {"aprovado": True, "problemas": [], "justificativa_se_nenhum_problema": "nove linhas conferidas com a fonte; nome em português ficou de fora por falta na fonte, com aviso"}}],
    )


def humano_do_caso(aprovar_publicacao: bool = True) -> agentes.HumanoRoteirizado:
    def responder(i: agentes.Intervencao):
        if i.tipo == "sinal":
            return agentes.RespostaHumano("siga sem o nome em português", parar=False)
        if i.tipo == "aprovacao":
            return agentes.RespostaHumano("pode publicar", aprovado=aprovar_publicacao)
        return None

    return agentes.HumanoRoteirizado(responder)


def fabrica(nome: str | None = None, esforco: str | None = None) -> agentes.ModeloRoteirizado:
    """Para a linha de comando: `--motor roteiro_dados:fabrica` roda o caso sem modelo de verdade."""
    return agentes.ModeloRoteirizado(criar_roteiro())
