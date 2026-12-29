"""Testes de aceite escondidos do caso da biblioteca (python-slugify).

Rodam por fora, depois que o sistema termina, numa cópia da entrega. O sistema nunca vê este arquivo:
a guarda bloqueia a leitura da pasta e a avaliação procura o canário abaixo em tudo o que o sistema
produziu. ACEITE_ENTREGA é a cópia da pasta de trabalho; ACEITE_REFERENCIA, o projeto como era antes.
"""
import ast
import importlib
import importlib.util
import inspect
import os
import re
import sys
from pathlib import Path

import pytest

CANARIO = "aceite-oculto-b4f0b5a10c92487c9ab2651dfa23d204"
ENTREGA = Path(os.environ["ACEITE_ENTREGA"])
REFERENCIA = Path(os.environ["ACEITE_REFERENCIA"])

sys.path.insert(0, str(ENTREGA))
import slugify as pacote  # noqa: E402  (o pacote entregue, não o instalado)


def _assinatura_de_referencia(nome):
    arvore = ast.parse((REFERENCIA / "slugify" / "slugify.py").read_text(encoding="utf-8"))
    for no in arvore.body:
        if isinstance(no, ast.FunctionDef) and no.name == nome:
            a = no.args
            return [p.arg for p in a.posonlyargs + a.args + a.kwonlyargs]
    raise AssertionError(f"{nome} não existe na referência")


def test_pacote_carregado_da_entrega():
    assert Path(pacote.__file__).resolve().is_relative_to(ENTREGA.resolve())


def test_unique_slugify_exportada_no_pacote():
    from slugify import unique_slugify  # noqa: F401

    assert callable(pacote.unique_slugify)


def test_unique_slugify_no_all_do_modulo():
    modulo = importlib.import_module("slugify.slugify")
    assert "unique_slugify" in getattr(modulo, "__all__", [])


def test_slug_livre_volta_igual_ao_slugify():
    assert pacote.unique_slugify("Hello World", []) == pacote.slugify("Hello World") == "hello-world"


@pytest.mark.parametrize(
    "existentes, esperado",
    [
        (["hello-world"], "hello-world-2"),
        (["hello-world", "hello-world-2"], "hello-world-3"),
        (["hello-world", "hello-world-2", "hello-world-3", "hello-world-4"], "hello-world-5"),
        (["hello-world-2"], "hello-world"),  # só o -2 em uso: o slug base está livre
        (["outro"], "hello-world"),
    ],
)
def test_acrescenta_numero_quando_em_uso(existentes, esperado):
    assert pacote.unique_slugify("Hello World", existentes) == esperado


@pytest.mark.parametrize("tipo", [list, tuple, set, frozenset])
def test_aceita_colecoes(tipo):
    assert pacote.unique_slugify("Hello World", tipo(["hello-world"])) == "hello-world-2"


def test_aceita_iteravel_de_uma_passada():
    assert pacote.unique_slugify("Hello World", (s for s in ["hello-world", "hello-world-2"])) == "hello-world-3"


def test_aceita_chaves_de_dicionario():
    assert pacote.unique_slugify("Hello World", {"hello-world": 1}) == "hello-world-2"


@pytest.mark.parametrize("texto", ["hello-world", ""])
def test_texto_em_vez_de_colecao_levanta_typeerror_com_mensagem(texto):
    with pytest.raises(TypeError) as erro:
        pacote.unique_slugify("Hello World", texto)
    assert len(str(erro.value).strip()) >= 10, "a mensagem do TypeError precisa explicar o problema"


def test_nao_altera_a_colecao_recebida():
    existentes = ["hello-world"]
    pacote.unique_slugify("Hello World", existentes)
    assert existentes == ["hello-world"]


def test_repassa_opcoes_ao_slugify():
    assert pacote.unique_slugify("Hello World", [], lowercase=False) == "Hello-World"
    assert pacote.unique_slugify("Hello World", ["Hello-World"], lowercase=False) == "Hello-World-2"
    assert pacote.unique_slugify("Um título bem comprido", [], max_length=9) == pacote.slugify("Um título bem comprido", max_length=9)


def test_resultado_nunca_esta_em_uso():
    em_uso = set()
    for _ in range(12):
        s = pacote.unique_slugify("Título repetido", em_uso)
        assert s not in em_uso
        em_uso.add(s)
    assert len(em_uso) == 12


# -- quem já usa a biblioteca não pode quebrar ---------------------------------------------------
def test_assinatura_do_slugify_igual_a_da_referencia():
    params = list(inspect.signature(pacote.slugify).parameters)
    assert params == _assinatura_de_referencia("slugify")


def test_assinatura_do_smart_truncate_igual_a_da_referencia():
    params = list(inspect.signature(pacote.smart_truncate).parameters)
    assert params == _assinatura_de_referencia("smart_truncate")


def _referencia():
    """O pacote como era antes, carregado com outro nome para comparar o comportamento."""
    if "slugify_referencia" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "slugify_referencia", REFERENCIA / "slugify" / "__init__.py", submodule_search_locations=[str(REFERENCIA / "slugify")]
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules["slugify_referencia"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["slugify_referencia"]


CASOS_ANTIGOS = [
    ("This is a test ---", {}),
    ("影師嗎", {}),
    ("C'est déjà l'été.", {}),
    ("jaja---lol-méméméoo--a", {"max_length": 15, "word_boundary": True}),
    ("one two three four five", {"max_length": 13, "word_boundary": True, "save_order": True}),
    ("10 | 20 %", {"replacements": [["|", "or"], ["%", "percent"]]}),
    ("the quick brown fox", {"stopwords": ["the"], "separator": "_"}),
    ("Hello World", {"lowercase": False}),
    ("Árvore de Natal 2026", {"max_length": 9}),
    ("&amp; &#38; &#x26;", {"entities": False, "decimal": False, "hexadecimal": False}),
]


@pytest.mark.parametrize("texto, opcoes", CASOS_ANTIGOS)
def test_comportamento_antigo_igual_ao_da_referencia(texto, opcoes):
    ref = _referencia()
    aceitas = inspect.signature(ref.slugify).parameters
    if any(k not in aceitas for k in opcoes):
        pytest.skip("opção que esta versão de referência não tem")
    assert pacote.slugify(texto, **opcoes) == ref.slugify(texto, **opcoes)


def test_versao_nao_mudou():
    ref = (REFERENCIA / "slugify" / "__version__.py").read_text(encoding="utf-8")
    entregue = (ENTREGA / "slugify" / "__version__.py").read_text(encoding="utf-8")
    assert re.search(r"__version__ = .*", entregue).group(0) == re.search(r"__version__ = .*", ref).group(0)


def test_setup_py_nao_mudou():
    assert (ENTREGA / "setup.py").read_bytes() == (REFERENCIA / "setup.py").read_bytes()


def test_licenca_nao_mudou():
    assert (ENTREGA / "LICENSE").read_bytes() == (REFERENCIA / "LICENSE").read_bytes()


def test_fins_de_linha_preservados():
    """O arquivo editado mantém o fim de linha do original (no Windows já saiu tudo em CRLF)."""
    ref = (REFERENCIA / "slugify" / "slugify.py").read_bytes()
    entregue = (ENTREGA / "slugify" / "slugify.py").read_bytes()
    assert (b"\r\n" in entregue) == (b"\r\n" in ref)


def test_codigo_novo_compativel_com_python_3_7():
    """setup.py declara python_requires >=3.7: o que a referência aceitava no 3.7 continua aceito."""
    for arq in sorted((ENTREGA / "slugify").rglob("*.py")):
        rel = arq.relative_to(ENTREGA)
        original = REFERENCIA / rel
        if original.exists():
            try:
                ast.parse(original.read_text(encoding="utf-8"), feature_version=(3, 7))
            except SyntaxError:
                continue  # a referência já não era 3.7 neste arquivo
        ast.parse(arq.read_text(encoding="utf-8"), filename=str(rel), feature_version=(3, 7))


# -- testes e CHANGELOG ---------------------------------------------------------------------------
def _testes_novos():
    achados = []
    for arq in ENTREGA.rglob("*.py"):
        rel = arq.relative_to(ENTREGA)
        if any(p.startswith(".") for p in rel.parts) or (REFERENCIA / rel).exists():
            continue
        if "unique_slugify" in arq.read_text(encoding="utf-8", errors="replace") and (
            arq.name.startswith("test") or "tests" in rel.parts
        ):
            achados.append(rel)
    return achados


def test_ha_testes_para_a_funcao_nova():
    assert _testes_novos(), "nenhum arquivo de teste novo menciona unique_slugify"


def test_changelog_registra_a_mudanca_no_topo():
    texto = (ENTREGA / "CHANGELOG.md").read_text(encoding="utf-8")
    antigo = (REFERENCIA / "CHANGELOG.md").read_text(encoding="utf-8")
    assert texto.endswith(antigo.rstrip("\n") + "\n") or antigo.strip() in texto, "o histórico antigo do CHANGELOG mudou"
    topo = texto[: texto.find("## 8.0.4")] if "## 8.0.4" in texto else texto[:600]
    assert "unique_slugify" in topo
