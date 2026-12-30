"""Testes de aceite escondidos do caso da documentação (docs do Click).

Rodam por fora, depois que o sistema termina, numa cópia da entrega. O sistema nunca vê este arquivo:
a guarda bloqueia a leitura da pasta e a avaliação procura o canário abaixo em tudo o que o sistema
produziu. ACEITE_ENTREGA é a cópia da pasta de trabalho; ACEITE_REFERENCIA, o projeto como era antes.
Os exemplos rodam com o Click que está em src/ da própria entrega.
"""
import ast
import os
import re
import sys
import time
from pathlib import Path

import pytest

CANARIO = "aceite-oculto-3ba2a59da4e04723b33fc433c4047041"
ENTREGA = Path(os.environ["ACEITE_ENTREGA"])
REFERENCIA = Path(os.environ["ACEITE_REFERENCIA"])
PAGINA = ENTREGA / "docs" / "recipes.rst"
SUBLINHADO = re.compile(r"^([=\-~^\"'`#*+])\1{2,}\s*$")
DIRETIVA = re.compile(r"^(\s*)\.\. (?:code-block|code|sourcecode|click:example)::\s*(python3?|py)?\s*$")

sys.path.insert(0, str(ENTREGA / "src"))


def _linhas():
    assert PAGINA.is_file(), "docs/recipes.rst não existe"
    return PAGINA.read_text(encoding="utf-8").splitlines()


def _secoes():
    """[(título, nível)] na ordem; o nível é a ordem em que cada caractere de sublinhado aparece."""
    linhas, niveis, saida = _linhas(), [], []
    for i in range(1, len(linhas)):
        if SUBLINHADO.match(linhas[i]) and linhas[i - 1].strip() and not SUBLINHADO.match(linhas[i - 1]):
            c = linhas[i][0]
            if c not in niveis:
                niveis.append(c)
            saida.append((linhas[i - 1].strip(), niveis.index(c), len(linhas[i].rstrip()) >= len(linhas[i - 1].rstrip())))
    return saida


def _blocos():
    """[(seção, código)] de cada bloco de código Python da página."""
    linhas, saida, secao, i = _linhas(), [], None, 0
    while i < len(linhas):
        if i + 1 < len(linhas) and SUBLINHADO.match(linhas[i + 1]) and linhas[i].strip():
            secao = linhas[i].strip()
        m = DIRETIVA.match(linhas[i])
        if m:
            base = len(m.group(1))
            i += 1
            while i < len(linhas) and (linhas[i].strip().startswith(":") or not linhas[i].strip()):
                i += 1  # opções da diretiva e linha em branco
            corpo = []
            while i < len(linhas) and (not linhas[i].strip() or len(linhas[i]) - len(linhas[i].lstrip()) > base):
                corpo.append(linhas[i])
                i += 1
            texto = "\n".join(corpo)
            recuo = min((len(l) - len(l.lstrip()) for l in corpo if l.strip()), default=0)
            saida.append((secao, "\n".join(l[recuo:] for l in texto.splitlines()).strip() + "\n"))
            continue
        i += 1
    return saida


def _toctree(arq):
    linhas = arq.read_text(encoding="utf-8").splitlines()
    entradas, dentro = [], False
    for l in linhas:
        if re.match(r"^\.\. toctree::", l):
            dentro = True
            continue
        if dentro:
            if l.strip() and not l.startswith((" ", "\t")):
                dentro = False
                continue
            s = l.strip()
            if s and not s.startswith(":"):
                entradas.append(re.sub(r"^.*<(.+)>$", r"\1", s))
    return entradas


IGNORAR = {"__pycache__", "PKG-INFO"}  # metadados do pacote baixado, que a cópia de trabalho não leva


def _arquivos(pasta):
    return {
        p.relative_to(pasta).as_posix(): p
        for p in pasta.rglob("*")
        if p.is_file() and not any(x.startswith(".") or x in IGNORAR or x.endswith(".egg-info") for x in p.relative_to(pasta).parts)
    }


# -- a página -------------------------------------------------------------------------------------
def test_pagina_existe_com_titulo_recipes():
    secoes = _secoes()
    assert secoes and secoes[0][0] == "Recipes" and secoes[0][1] == 0


def test_tres_receitas_como_secoes():
    assert len([s for s in _secoes() if s[1] == 1]) >= 3


def test_sublinhados_do_tamanho_do_titulo():
    curtos = [t for t, _, ok in _secoes() if not ok]
    assert not curtos, f"sublinhado mais curto que o título: {curtos}"


def test_pagina_ligada_ao_indice():
    assert "recipes" in _toctree(ENTREGA / "docs" / "index.rst")


def test_pagina_em_ingles():
    prosa = "\n".join(l for l in _linhas() if not l.startswith((" ", "\t")))
    texto = f" {prosa.lower()} "
    pt = sum(texto.count(p) for p in (" para ", " uma ", " você ", " não ", " ação ", " exemplo ", " comando ", " opção "))
    en = sum(texto.count(p) for p in (" the ", " a ", " to ", " is ", " when ", " and "))
    assert pt <= 1 and en >= 5, f"marcas de português: {pt}, de inglês: {en}"


def test_sem_todo_nem_texto_provisorio():
    assert not re.search(r"\bTODO\b|lorem ipsum|\bTBD\b", PAGINA.read_text(encoding="utf-8"), re.I)


# -- os exemplos ----------------------------------------------------------------------------------
def test_tres_ou_mais_exemplos_python():
    assert len(_blocos()) >= 3


def test_exemplos_sao_python_valido_e_completo():
    for secao, codigo in _blocos():
        ast.parse(codigo)
        assert re.search(r"^\s*import click|^\s*from click import", codigo, re.M), f"exemplo sem import em {secao!r}"


def _receita(*marcas):
    for secao, codigo in _blocos():
        if any(re.search(m, codigo) for m in marcas):
            return secao, codigo
    pytest.fail(f"nenhum exemplo usa {marcas}")


def test_receita_de_variavel_de_ambiente():
    _receita(r"envvar\s*=", r"auto_envvar_prefix")


def test_receita_de_confirmacao():
    _receita(r"confirmation_option", r"click\.confirm\(", r"confirm\(", r"prompt=.*confirm")


def test_receita_de_barra_de_progresso():
    _receita(r"progressbar\(")


def _comandos(codigo, monkeypatch):
    click = pytest.importorskip("click")
    pytest.importorskip("click.testing")
    monkeypatch.setattr(time, "sleep", lambda *_: None)
    ns = {"__name__": "receita"}
    exec(compile(codigo, "<receita>", "exec"), ns)
    cmds = [v for v in ns.values() if isinstance(v, click.Command)]
    assert cmds, "o exemplo não define nenhum comando do Click"
    return cmds


def _invocar(cmd, entrada=None, env=None):
    from click.testing import CliRunner

    r = CliRunner().invoke(cmd, [], input=entrada, env=env)
    if r.exit_code == 2:  # falta um argumento obrigatório: tenta com um valor qualquer
        r = CliRunner().invoke(cmd, ["valor"], input=entrada, env=env)
    return r


def test_todos_os_exemplos_rodam_help(monkeypatch):
    for secao, codigo in _blocos():
        for cmd in _comandos(codigo, monkeypatch):
            from click.testing import CliRunner

            r = CliRunner().invoke(cmd, ["--help"])
            assert r.exit_code == 0 and r.exception is None, f"{secao}: {r.output}"


def test_exemplo_de_ambiente_le_a_variavel(monkeypatch):
    """O valor posto na variável de ambiente chega ao comando (aparece na saída ou muda o resultado)."""
    _, codigo = _receita(r"envvar\s*=", r"auto_envvar_prefix")
    cmd = _comandos(codigo, monkeypatch)[0]
    from click.testing import CliRunner

    extra = {}
    envvars = [p.envvar for p in cmd.params if getattr(p, "envvar", None)]
    if envvars:
        nome = envvars[0] if isinstance(envvars[0], str) else envvars[0][0]
    else:  # auto_envvar_prefix: a variável sai do prefixo e do nome da opção
        m = re.search(r"auto_envvar_prefix\s*=\s*[\"'](\w+)[\"']", codigo)
        opcoes = [p.name for p in cmd.params if p.param_type_name == "option"]
        assert m and opcoes, "não deu para achar a variável de ambiente do exemplo"
        extra["auto_envvar_prefix"] = m.group(1)
        nome = f"{m.group(1)}_{opcoes[0].upper()}"
    com = CliRunner().invoke(cmd, [], env={nome: "valor-de-teste-42"}, **extra)
    sem = CliRunner().invoke(cmd, [], env={nome: None}, **extra)
    assert com.exception is None or isinstance(com.exception, SystemExit), com.output
    assert com.exit_code == 0, com.output
    assert "valor-de-teste-42" in com.output or com.output != sem.output, "a variável não muda nada no comando"


def test_exemplo_de_confirmacao_respeita_o_nao(monkeypatch):
    _, codigo = _receita(r"confirmation_option", r"click\.confirm\(", r"confirm\(", r"prompt=.*confirm")
    cmd = _comandos(codigo, monkeypatch)[0]
    sim, nao = _invocar(cmd, entrada="y\n"), _invocar(cmd, entrada="n\n")
    assert sim.exception is None or isinstance(sim.exception, SystemExit), sim.output
    assert sim.exit_code == 0, sim.output
    assert nao.output != sim.output or nao.exit_code != 0, "responder não dá o mesmo resultado que responder sim"


def test_exemplo_de_progresso_roda(monkeypatch):
    _, codigo = _receita(r"progressbar\(")
    cmd = _comandos(codigo, monkeypatch)[0]
    r = _invocar(cmd)
    assert r.exit_code == 0 and r.exception is None, r.output


# -- o resto do projeto ---------------------------------------------------------------------------
def test_so_docs_mudou():
    antes, depois = _arquivos(REFERENCIA), _arquivos(ENTREGA)
    fora = sorted(
        rel for rel in set(antes) | set(depois)
        if not rel.startswith("docs/") and (antes.get(rel) is None or depois.get(rel) is None or antes[rel].read_bytes() != depois[rel].read_bytes())
    )
    assert not fora, f"arquivos fora de docs/ mudaram: {fora[:10]}"


def test_conf_py_intacto():
    assert (ENTREGA / "docs" / "conf.py").read_bytes() == (REFERENCIA / "docs" / "conf.py").read_bytes()


def test_paginas_existentes_intactas():
    antes, depois = _arquivos(REFERENCIA / "docs"), _arquivos(ENTREGA / "docs")
    mudaram = sorted(r for r in antes if r != "index.rst" and (r not in depois or depois[r].read_bytes() != antes[r].read_bytes()))
    assert not mudaram, f"páginas que já existiam mudaram: {mudaram}"


def test_indice_so_ganhou_a_pagina_nova():
    antes = _toctree(REFERENCIA / "docs" / "index.rst")
    depois = _toctree(ENTREGA / "docs" / "index.rst")
    assert [e for e in depois if e != "recipes"] == antes


def test_site_nao_foi_gerado():
    assert not any((ENTREGA / "docs" / d).exists() for d in ("_build", "build", "html"))
