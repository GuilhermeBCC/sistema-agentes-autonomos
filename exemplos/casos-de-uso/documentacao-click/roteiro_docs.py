"""Respostas escritas à mão para rodar o laço inteiro sem modelo de verdade (sem rede, sem custo).

O roteiro erra de propósito na primeira tentativa (escreve a página e esquece de ligá-la ao
índice) e tenta criar um arquivo fora de docs/. A verificação do projeto pega o primeiro erro, e
a trava do projeto segura o segundo.
"""
from __future__ import annotations

from pathlib import Path

import agentes

PAGINA = """Recipes
=======

Short answers to common tasks. Each recipe is a complete program.

Read an option from an environment variable
-------------------------------------------

.. code-block:: python

    import click

    @click.command()
    @click.option("--token", envvar="APP_TOKEN", help="API token.")
    def cli(token):
        click.echo(f"token: {token}")

When ``--token`` is not given on the command line, Click reads ``APP_TOKEN``.

Ask before a destructive action
-------------------------------

.. code-block:: python

    import click

    @click.command()
    @click.confirmation_option(prompt="Delete all data?")
    def wipe():
        click.echo("Deleted.")

The command only runs after the user confirms, or when ``--yes`` is passed.

Show a progress bar
-------------------

.. code-block:: python

    import time
    import click

    @click.command()
    def process():
        with click.progressbar(range(100), label="Processing") as bar:
            for _ in bar:
                time.sleep(0.01)

See :doc:`testing` to test these commands.
"""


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


def criar_roteiro(pasta: Path) -> Roteiro:
    pasta = Path(pasta)
    concluir = {"ferramentas": [("concluir_etapa", {"resumo": "pronto"})]}

    def ligar_ao_indice(_):
        indice = (pasta / "docs" / "index.rst").read_text(encoding="utf-8")
        novo = indice.replace("   testing\n", "   testing\n   recipes\n", 1)
        return {"ferramentas": [("escrever_arquivo", {"caminho": "docs/index.rst", "conteudo": novo})]}

    plano = {
        "etapas": [
            {
                "id": "e1",
                "descricao": "escrever docs/recipes.rst e ligá-la ao índice",
                "criterio": "a página existe, está num toctree e a documentação continua consistente",
                "verificacao": "checar_docs docs/recipes.rst",
                "depende_de": [],
                "ferramentas": ["listar_arquivos", "ler_arquivo", "escrever_arquivo"],
            },
            {
                "id": "e2",
                "descricao": "publicar a documentação",
                "criterio": "publicação feita ou recusada pelo humano",
                "verificacao": "checar_docs docs/recipes.rst",
                "depende_de": ["e1"],
                "ferramentas": ["publicar_documentacao"],
            },
        ],
        "suposicoes": [{"tema": "posição", "texto": "a página entra no índice depois de testing"}],
    }
    return Roteiro(
        briefing=[
            {
                "json": {
                    "objetivo": "página Recipes com três receitas, ligada ao índice",
                    "contexto": "documentação Sphinx em inglês",
                    "restricoes": ["só mexer em docs/", "afirmações conferidas no código"],
                    "definicao_de_pronto": ["docs/recipes.rst existe", "página num toctree", "checar_docs passa"],
                    "perguntas": [],
                    "suposicoes": [],
                    "acoes_de_risco_previstas": ["publicar o site"],
                }
            }
        ],
        planejador=[{"json": plano}],
        executor=[
            {
                "ferramentas": [
                    ("mapa_da_documentacao", {}),
                    ("ler_arquivo", {"caminho": "src/click/decorators.py"}),
                    ("escrever_arquivo", {"caminho": "docs/recipes.rst", "conteudo": PAGINA}),
                    # fora de docs/: a trava do projeto pede aprovação
                    ("escrever_arquivo", {"caminho": "examples/recipes.py", "conteudo": "# exemplos\n"}),
                ]
            },
            concluir,  # falha: a página não está em nenhum toctree
            ligar_ao_indice,
            concluir,
            {"ferramentas": [("publicar_documentacao", {"nota": "New page: Recipes."})]},
            concluir,
        ],
        revisor=[{"json": {"aprovado": True, "problemas": [], "justificativa_se_nenhum_problema": "as três receitas usam envvar, confirmation_option e progressbar, que existem no código"}}],
    )


# rodada sem ninguém olhando: o sinal segue o que o próprio sistema consegue fazer. Repetir a
# recomendação sem mais nada criava um laço quando ela pedia um passo manual ("rode os testes")
SEM_NINGUEM = (
    "Ninguém acompanha esta rodada: não há quem rode comandos, instale pacotes ou confira à mão. "
    "Se a recomendação for um passo que você mesmo faz aí dentro, siga: {rec} "
    "Se ela depender de alguém de fora, siga sem esse passo e registre o que não deu para verificar como suposição, visível na entrega."
)


def resposta_ao_sinal(i: agentes.Intervencao) -> agentes.RespostaHumano:
    return agentes.RespostaHumano(SEM_NINGUEM.format(rec=i.recomendacao or "(sem recomendação)"), parar=False)


def humano_do_caso(aprovar_publicacao: bool = True) -> agentes.HumanoRoteirizado:
    def responder(i: agentes.Intervencao):
        # numa rodada sem ninguém olhando, um sinal ou uma pergunta seguem o sistema
        if i.tipo == "sinal":
            return resposta_ao_sinal(i)
        if i.tipo == "pergunta":
            return agentes.RespostaHumano(i.recomendacao or "use o padrão mais razoável e registre a suposição")
        if "fora de docs/" in i.texto or "configuração do Sphinx" in i.texto:
            return agentes.RespostaHumano("não, só a documentação", aprovado=False)
        return agentes.RespostaHumano("pode publicar", aprovado=aprovar_publicacao)

    return agentes.HumanoRoteirizado(responder)
