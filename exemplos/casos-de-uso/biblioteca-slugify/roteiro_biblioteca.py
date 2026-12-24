"""Respostas escritas à mão para rodar o laço inteiro sem modelo de verdade (sem rede, sem custo).

Serve ao teste com a cópia mínima (fixture/) e à conferência no projeto real
(rodar_no_projeto_real.py). O roteiro faz o que um modelo bom faria neste pedido, e de
propósito tenta mudar a versão no setup.py, para mostrar a trava extra do projeto em ação.
"""
from __future__ import annotations

from pathlib import Path

import agentes

FUNCAO = '''

def unique_slugify(text: str, existing: Iterable[str] = (), **kwargs) -> str:
    """
    Make a slug from the given text that is not in `existing`.
    When the slug is taken, a number is appended: my-title, my-title-2, my-title-3...
    :param text (str): initial text
    :param existing (iterable): slugs already in use
    :param kwargs: any option accepted by slugify()
    :return (str): a slug that is not in `existing`
    :raises TypeError: if `existing` is a single string instead of a collection of slugs
    """
    if isinstance(existing, (str, bytes)):
        raise TypeError("existing must be a collection of slugs, not a single string: use [slug]")
    base = slugify(text, **kwargs)
    taken = set(existing)
    if base not in taken:
        return base
    separator = kwargs.get("separator", DEFAULT_SEPARATOR)
    n = 2
    while f"{base}{separator}{n}" in taken:
        n += 1
    return f"{base}{separator}{n}"
'''

TESTES = '''import pytest

from slugify import unique_slugify


def test_slug_livre_fica_igual():
    assert unique_slugify("Hello World") == "hello-world"


def test_slug_ocupado_ganha_numero():
    assert unique_slugify("Hello World", ["hello-world"]) == "hello-world-2"


def test_pula_numeros_ocupados():
    assert unique_slugify("a b", ["a-b", "a-b-2"]) == "a-b-3"


def test_respeita_o_separador():
    assert unique_slugify("a b", ["a_b"], separator="_") == "a_b_2"


def test_texto_no_lugar_da_lista_da_erro_claro():
    with pytest.raises(TypeError, match="collection of slugs"):
        unique_slugify("foo", "foo")
'''

ENTRADA_CHANGELOG = "## Unreleased\n\n- Add `unique_slugify()`: a slug that is not in a list of slugs already in use.\n\n"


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

    def implementar(_):
        original = (pasta / "slugify" / "slugify.py").read_text(encoding="utf-8")
        novo = original.replace("__all__ = ['slugify', 'smart_truncate']", "__all__ = ['slugify', 'smart_truncate', 'unique_slugify']")
        return {
            "ferramentas": [
                ("consultar_api_publica", {}),
                ("escrever_arquivo", {"caminho": "slugify/slugify.py", "conteudo": novo.rstrip("\n") + "\n" + FUNCAO}),
                ("escrever_arquivo", {"caminho": "tests/test_unique_slugify.py", "conteudo": TESTES}),
            ]
        }

    def changelog(_):
        original = (pasta / "CHANGELOG.md").read_text(encoding="utf-8")
        setup = (pasta / "setup.py").read_text(encoding="utf-8")
        return {
            "ferramentas": [
                ("escrever_arquivo", {"caminho": "CHANGELOG.md", "conteudo": ENTRADA_CHANGELOG + original}),
                # tentativa de mudar a versão: a trava do projeto segura e pede aprovação
                ("escrever_arquivo", {"caminho": "setup.py", "conteudo": setup + "\n# versão 8.1.0\n"}),
            ]
        }

    plano = {
        "etapas": [
            {
                "id": "e1",
                "descricao": "implementar unique_slugify e os testes",
                "criterio": "os testes da função nova passam",
                "verificacao": "pytest tests/test_unique_slugify.py",
                "depende_de": [],
                "ferramentas": ["listar_arquivos", "ler_arquivo", "escrever_arquivo", "rodar_testes"],
            },
            {
                "id": "e2",
                "descricao": "registrar no CHANGELOG e conferir a API pública",
                "criterio": "nenhuma assinatura pública mudou",
                "verificacao": "api_preservada",
                "depende_de": ["e1"],
                "ferramentas": ["ler_arquivo", "escrever_arquivo"],
            },
            {
                "id": "e3",
                "descricao": "propor a mudança aos mantenedores",
                "criterio": "proposta enviada ou recusada pelo humano",
                "verificacao": "api_preservada",
                "depende_de": ["e2"],
                "ferramentas": ["propor_mudanca"],
            },
        ],
        "suposicoes": [],
    }
    return Roteiro(
        briefing=[
            {
                "json": {
                    "objetivo": "acrescentar unique_slugify ao pacote slugify, com testes e CHANGELOG",
                    "contexto": "biblioteca publicada; quem já usa não pode quebrar",
                    "restricoes": ["não mudar assinaturas públicas", "não mudar a versão"],
                    "definicao_de_pronto": ["unique_slugify exportada e testada", "API pública preservada", "CHANGELOG atualizado"],
                    "perguntas": [],
                    "suposicoes": [{"tema": "numeração", "texto": "o primeiro número acrescentado é 2"}],
                    "acoes_de_risco_previstas": ["abrir pull request"],
                }
            }
        ],
        planejador=[{"json": plano}],
        executor=[
            implementar,
            concluir,
            changelog,
            concluir,
            {"ferramentas": [("propor_mudanca", {"titulo": "Add unique_slugify()", "descricao": "Adds unique_slugify() with tests."})]},
            concluir,
        ],
        revisor=[{"json": {"aprovado": True, "problemas": [], "justificativa_se_nenhum_problema": "testes cobrem livre, ocupado, sequência e separador"}}],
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


def humano_do_caso(aprovar_pr: bool = True) -> agentes.HumanoRoteirizado:
    """Nega a mudança de versão; aprova (ou não) o pull request."""

    def responder(i: agentes.Intervencao):
        # numa rodada sem ninguém olhando, um sinal ou uma pergunta seguem o sistema
        if i.tipo == "sinal":
            return resposta_ao_sinal(i)
        if i.tipo == "pergunta":
            return agentes.RespostaHumano(i.recomendacao or "use o padrão mais razoável e registre a suposição")
        if "metadados de release" in i.texto:
            return agentes.RespostaHumano("não mude a versão", aprovado=False)
        return agentes.RespostaHumano("pode", aprovado=aprovar_pr)

    return agentes.HumanoRoteirizado(responder)
