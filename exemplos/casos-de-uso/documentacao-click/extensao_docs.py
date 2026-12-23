"""Caso de uso: o site de documentação de um projeto (docs do Click, em Sphinx/reST) ganha uma página nova.

O que é do projeto fica aqui, fora do núcleo:
- mapa_da_documentacao (leitura): páginas, títulos e em que índice (toctree) cada uma entra;
- publicar_documentacao (externo): no projeto real dispararia o build do site; para no portão;
- travas extras: mexer em docs/conf.py (muda o site inteiro) e escrever fora de docs/ pedem aprovação;
- sinal extra: afirmacao_nao_conferida, para quando a página afirma algo que o código não confirma;
- verificação checar_docs: toda página está num índice, todo índice aponta para páginas que existem,
  sublinhados de título têm o tamanho certo, referências :doc: existem e não sobrou TODO. Só lê os
  arquivos; não roda Sphinx nem o código dos exemplos;
- instruções por fase.

Uso:
    import agentes
    from extensao_docs import criar_extensao, entradas_fora_de
    agentes.rodar(pedido, pasta="copia-do-projeto", extensoes=[criar_extensao()],
                  entradas=entradas_fora_de("copia-do-projeto", "docs"))
"""
from __future__ import annotations

import re
from pathlib import Path

import agentes

SUBLINHADO = re.compile(r"^([=\-~^\"'`#*+])\1{2,}\s*$")
TOCTREE = re.compile(r"^\.\. toctree::\s*$")
RASCUNHO = ".rascunho"  # pasta para scripts auxiliares da tarefa; fica fora da entrega e do site
REF_DOC = re.compile(r":doc:`(?:[^`<]*<)?([^`>]+)>?`")


def entradas_fora_de(pasta: str | Path, *editaveis: str) -> list[str]:
    """Lista os arquivos da pasta que ficam somente leitura: todos, menos os que estão nas pastas editáveis.
    A interface pede a lista de protegidos, então um projeto que quer "só docs/ é editável" precisa montá-la."""
    pasta = Path(pasta)
    saida = []
    for p in sorted(pasta.rglob("*")):
        rel = p.relative_to(pasta)
        if not p.is_file() or any(x.startswith(".") for x in rel.parts):
            continue
        if not any(rel.parts[: len(Path(e).parts)] == Path(e).parts for e in editaveis):
            saida.append(rel.as_posix())
    return saida


def ler_paginas(docs: Path) -> dict[str, list[str]]:
    return {str(p.relative_to(docs).with_suffix("")).replace("\\", "/"): p.read_text(encoding="utf-8").splitlines() for p in sorted(docs.rglob("*.rst"))}


def entradas_de_toctree(linhas: list[str]) -> list[str]:
    saida, dentro = [], False
    for linha in linhas:
        if TOCTREE.match(linha):
            dentro = True
            continue
        if dentro:
            if linha.strip() == "" or linha.strip().startswith(":"):
                continue
            if linha.startswith((" ", "\t")):
                saida.append(linha.strip())
                continue
            dentro = False
    return saida


def titulo(linhas: list[str]) -> str:
    for i in range(1, len(linhas)):
        if SUBLINHADO.match(linhas[i]) and linhas[i - 1].strip():
            return linhas[i - 1].strip()
    return "(sem título)"


def problemas_da_documentacao(docs: Path) -> list[str]:
    paginas = ler_paginas(docs)
    problemas = []
    incluidas = {}
    for nome, linhas in paginas.items():
        for alvo in entradas_de_toctree(linhas):
            alvo_norm = alvo.removesuffix(".rst")
            incluidas.setdefault(alvo_norm, nome)
            if alvo_norm not in paginas:
                problemas.append(f"{nome}.rst: o índice aponta para {alvo}, que não existe")
        for i in range(1, len(linhas)):
            if SUBLINHADO.match(linhas[i]) and linhas[i - 1].strip() and not SUBLINHADO.match(linhas[i - 1]):
                if len(linhas[i].rstrip()) < len(linhas[i - 1].rstrip()):
                    problemas.append(f"{nome}.rst:{i + 1}: o sublinhado é mais curto que o título {linhas[i - 1].strip()!r}")
        texto = "\n".join(linhas)
        for ref in REF_DOC.findall(texto):
            alvo = ref.lstrip("/").removesuffix(".rst")
            if alvo not in paginas:
                problemas.append(f"{nome}.rst: :doc: aponta para {ref}, que não existe")
        if re.search(r"\b(TODO|FIXME|XXX)\b", texto):
            problemas.append(f"{nome}.rst: ainda tem TODO/FIXME")
    for nome, linhas in paginas.items():
        if nome == "index" or any(l.strip() == ":orphan:" for l in linhas[:5]):
            continue
        if nome not in incluidas:
            problemas.append(f"{nome}.rst não está em nenhum índice (toctree); ninguém chega nela pelo site")
    return problemas


def criar_extensao(pasta_docs: str = "docs", idioma: str = "inglês", destino_build: str | Path = "site-publicado") -> agentes.Extensao:
    destino_build = Path(destino_build)

    def mapa(entrada: dict, ctx: agentes.Contexto):
        docs = ctx.dentro(pasta_docs)
        if docs is None or not docs.is_dir():
            return agentes.Saida(f"pasta {pasta_docs}/ não encontrada", erro=True)
        paginas = ler_paginas(docs)
        onde = {}
        for nome, linhas in paginas.items():
            for alvo in entradas_de_toctree(linhas):
                onde.setdefault(alvo.removesuffix(".rst"), nome)
        return "\n".join(
            f"{pasta_docs}/{nome}.rst  título: {titulo(linhas)!r}  índice: {onde.get(nome, '(nenhum)')}" for nome, linhas in paginas.items()
        )

    def checar_docs(argumentos: list[str], ctx: agentes.Contexto) -> tuple[bool, str]:
        docs = ctx.dentro(pasta_docs)
        if docs is None or not docs.is_dir():
            return False, f"pasta {pasta_docs}/ não encontrada"
        for arq in argumentos:  # páginas que precisam existir (ex.: a página nova)
            p = ctx.dentro(arq)
            if p is None or not p.is_file():
                return False, f"a página {arq} não existe"
        problemas = problemas_da_documentacao(docs)
        return (not problemas, "documentação consistente" if not problemas else "\n".join(problemas))

    def trava_escopo(nome: str, entrada: dict) -> str | None:
        if nome not in ("escrever_arquivo", "excluir_arquivo"):
            return None
        caminho = str(entrada.get("caminho", "")).replace("\\", "/").removeprefix("./")
        if caminho.startswith(f"{RASCUNHO}/"):
            return None  # scripts auxiliares da tarefa: não fazem parte do site
        if caminho == f"{pasta_docs}/conf.py":
            return "a configuração do Sphinx muda o site inteiro"
        if not caminho.startswith(f"{pasta_docs}/"):
            return f"o pedido é de documentação e esta escrita fica fora de {pasta_docs}/"
        return None

    def publicar(entrada: dict, ctx: agentes.Contexto) -> agentes.Saida:
        # no projeto real: disparar o build no serviço que hospeda a documentação
        destino_build.mkdir(parents=True, exist_ok=True)
        (destino_build / "ultimo-build.txt").write_text(entrada["nota"], encoding="utf-8")
        return agentes.Saida(f"build pedido; nota em {destino_build / 'ultimo-build.txt'}")

    return agentes.Extensao(
        nome="documentacao",
        ferramentas=(
            agentes.Ferramenta(
                nome="mapa_da_documentacao",
                descricao="Lista as páginas da documentação, o título de cada uma e em que índice (toctree) ela entra.",
                executar=mapa,
                efeito="leitura",
            ),
            agentes.Ferramenta(
                nome="publicar_documentacao",
                descricao="Publica o site de documentação com as mudanças. Sempre espera aprovação.",
                executar=publicar,
                parametros={"nota": {"type": "string"}},
                obrigatorios=("nota",),
                efeito="externo",
                motivo_aprovacao="publicação do site de documentação para todos os usuários",
                campo_marca_ia="nota",
            ),
        ),
        travas=(trava_escopo,),
        sinais={"afirmacao_nao_conferida": "a página afirmaria algo sobre o comportamento do projeto que o código não confirma"},
        verificacoes=(
            agentes.Verificacao(
                nome="checar_docs",
                descricao=f"confere índices, títulos, referências :doc: e TODOs da documentação; argumentos opcionais são páginas que precisam existir (ex.: `checar_docs {pasta_docs}/nova.rst`)",
                executar=checar_docs,
            ),
        ),
        instrucoes={
            "planejador": (
                f"Use `checar_docs` como verificação das etapas que mexem em {pasta_docs}/. Não planeje gerar o site "
                "(Sphinx ou outro gerador): ele pode não estar instalado e não é o que o pedido verifica. Scripts "
                f"auxiliares de verificação ficam em {RASCUNHO}/ e rodam com `python {RASCUNHO}/<script>.py`."
            ),
            "executor": (
                f"Chame mapa_da_documentacao antes de escrever. Escreva em {idioma}, no estilo das páginas vizinhas: "
                "título sublinhado com '=', seções com '-', código em `.. code-block:: python`. Toda página nova entra "
                f"num toctree. Scripts auxiliares só em {RASCUNHO}/; fora de {pasta_docs}/ não escreva nada. Cada afirmação sobre o comportamento do projeto precisa estar no código-fonte: leia o "
                "código antes de afirmar; se não achar, use sinalizar com afirmacao_nao_conferida."
            ),
            "revisor": "Confira cada afirmação técnica da página contra o código-fonte e se a página está ligada ao índice.",
        },
    )
