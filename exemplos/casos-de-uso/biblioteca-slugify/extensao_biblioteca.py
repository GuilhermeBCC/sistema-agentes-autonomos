"""Caso de uso: uma biblioteca Python publicada (python-slugify) usa o sistema para ganhar uma função nova.

O que é do projeto fica aqui, fora do núcleo:
- consultar_api_publica (leitura): lista as funções públicas e as assinaturas, lidas por `ast`;
- propor_mudanca (externo): no projeto real abriria um pull request; para no portão. O patch é
  gerado pela própria ferramenta, comparando com a referência, e inclui arquivos novos mesmo vazios;
- trava extra: mexer nos metadados de release (setup.py, setup.cfg, pyproject.toml, __version__.py)
  pede aprovação, porque mudar a versão é decisão de quem publica;
- sinal extra: quebra_de_compatibilidade;
- verificação api_preservada: compara as assinaturas públicas com as da versão de referência,
  lendo o código com `ast`, sem rodar nada do que o modelo escreveu;
- instruções para o Planejador, o Executor e o Revisor.

Uso como biblioteca, numa cópia do projeto (o original serve de referência):
    import agentes
    from extensao_biblioteca import criar_extensao
    ext = criar_extensao(pacote="slugify", referencia="caminho/do/original")
    agentes.rodar(open("pedido.txt").read(), pasta="copia", extensoes=[ext], entradas=["LICENSE"])

`entradas=["LICENSE"]` diz que só a licença é somente leitura. Sem isso, todos os arquivos que já
estão na pasta viram entradas protegidas e o sistema não consegue editar o código do projeto.
"""
from __future__ import annotations

import ast
import difflib
from datetime import datetime
from pathlib import Path

import agentes

METADADOS_DE_RELEASE = ("setup.py", "setup.cfg", "pyproject.toml", "__version__.py")


def assinaturas_publicas(pasta_pacote: Path) -> dict[str, list[tuple[str, bool]]]:
    """{função: [(parâmetro, tem_padrão), ...]} das funções públicas de primeiro nível do pacote."""
    saida: dict[str, list[tuple[str, bool]]] = {}
    for arq in sorted(Path(pasta_pacote).rglob("*.py")):
        if any(p.startswith(("_", ".")) and p != "__init__.py" for p in arq.relative_to(pasta_pacote).parts):
            continue
        try:
            arvore = ast.parse(arq.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for no in arvore.body:
            if isinstance(no, ast.FunctionDef) and not no.name.startswith("_"):
                a = no.args
                posicionais = a.posonlyargs + a.args
                com_padrao = len(a.defaults)
                params = [(p.arg, i >= len(posicionais) - com_padrao) for i, p in enumerate(posicionais)]
                params += [(p.arg, d is not None) for p, d in zip(a.kwonlyargs, a.kw_defaults)]
                saida[no.name] = params
    return saida


IGNORAR = {"__pycache__", "PKG-INFO"}


def _faz_parte_do_patch(rel: Path) -> bool:
    """Pastas e arquivos ocultos (.tmp, .rascunho, .baseline...) e caches ficam fora do pull request."""
    return not any(x.startswith(".") or x in IGNORAR or x.endswith(".egg-info") for x in rel.parts)


def _arquivos_do_projeto(pasta: Path) -> dict[str, Path]:
    return {
        rel.as_posix(): p
        for p in sorted(pasta.rglob("*"))
        if p.is_file() and _faz_parte_do_patch(rel := p.relative_to(pasta))
    }


def gerar_patch(referencia: Path, trabalho: Path) -> tuple[str, list[str]]:
    """Patch no formato do git entre a referência e a pasta de trabalho, e a lista do que mudou.
    Arquivo novo vazio também entra (`new file mode`), porque `git apply` só o cria assim; na rodada
    real de 25/12 o patch que o modelo montou deixou de fora o tests/__init__.py vazio."""
    antes, depois = _arquivos_do_projeto(Path(referencia)), _arquivos_do_projeto(Path(trabalho))
    partes, mudou = [], []
    for rel in sorted(set(antes) | set(depois)):
        a = antes[rel].read_bytes() if rel in antes else None
        b = depois[rel].read_bytes() if rel in depois else None
        if a == b:
            continue
        cab = [f"diff --git a/{rel} b/{rel}"]
        if a is None:
            cab.append("new file mode 100644")
            mudou.append(f"novo: {rel}")
        elif b is None:
            cab.append("deleted file mode 100644")
            mudou.append(f"removido: {rel}")
        else:
            mudou.append(f"alterado: {rel}")
        try:
            ta = a.decode("utf-8").splitlines(keepends=True) if a else []
            tb = b.decode("utf-8").splitlines(keepends=True) if b else []
        except UnicodeDecodeError:
            partes.append("\n".join(cab + [f"Binary files a/{rel} and b/{rel} differ"]) + "\n")
            continue
        if not ta and not tb:  # arquivo vazio criado ou removido: só o cabeçalho
            partes.append("\n".join(cab) + "\n")
            continue
        corpo = list(difflib.unified_diff(ta, tb, "/dev/null" if a is None else f"a/{rel}", "/dev/null" if b is None else f"b/{rel}"))
        corpo = [l if l.endswith("\n") else l + "\n\\ No newline at end of file\n" for l in corpo]
        partes.append("\n".join(cab) + "\n" + "".join(corpo))
    return "".join(partes), mudou


def criar_extensao(
    pacote: str,
    referencia: str | Path | None = None,
    destino_propostas: str | Path = "propostas",
) -> agentes.Extensao:
    referencia = Path(referencia) if referencia else None
    destino_propostas = Path(destino_propostas)

    def consultar_api(entrada: dict, ctx: agentes.Contexto) -> str:
        pasta = ctx.dentro(pacote)
        if pasta is None or not pasta.is_dir():
            return agentes.Saida(f"pacote {pacote!r} não encontrado na pasta de trabalho", erro=True)
        api = assinaturas_publicas(pasta)
        linhas = [f"{nome}({', '.join(p + ('=…' if d else '') for p, d in params)})" for nome, params in api.items()]
        return "Funções públicas (não mude nome nem ordem dos parâmetros existentes):\n" + "\n".join(linhas)

    def api_preservada(argumentos: list[str], ctx: agentes.Contexto) -> tuple[bool, str]:
        if referencia is None:
            return False, "a extensão foi criada sem referencia; não há com o que comparar"
        antes = assinaturas_publicas(referencia / pacote)
        pasta = ctx.dentro(pacote)
        if pasta is None or not pasta.is_dir():
            return False, f"pacote {pacote!r} sumiu da pasta de trabalho"
        depois = assinaturas_publicas(pasta)
        problemas = []
        for nome, params in antes.items():
            if nome not in depois:
                problemas.append(f"a função pública {nome} sumiu")
                continue
            novos = depois[nome]
            if [p for p, _ in novos[: len(params)]] != [p for p, _ in params]:
                problemas.append(f"{nome}: os parâmetros existentes mudaram de nome ou de ordem")
            for p, tem_padrao in novos[len(params):]:
                if not tem_padrao:
                    problemas.append(f"{nome}: o parâmetro novo {p} precisa de valor padrão")
        novas = sorted(set(depois) - set(antes))
        if problemas:
            return False, "\n".join(problemas)
        return True, "API pública preservada" + (f"; funções novas: {', '.join(novas)}" if novas else "")

    def trava_release(nome: str, entrada: dict) -> str | None:
        caminho = str(entrada.get("caminho", "")).replace("\\", "/")
        if nome in ("escrever_arquivo", "excluir_arquivo") and caminho.rsplit("/", 1)[-1] in METADADOS_DE_RELEASE:
            return "mudança nos metadados de release (versão, dependências); quem publica decide"
        return None

    def propor(entrada: dict, ctx: agentes.Contexto) -> agentes.Saida:
        # no projeto real: criar um branch e abrir um pull request (gh, API do GitHub...)
        destino_propostas.mkdir(parents=True, exist_ok=True)
        carimbo = f"{datetime.now():%Y%m%d-%H%M%S}"
        arq = destino_propostas / f"proposta-{carimbo}.md"
        texto = f"# {entrada['titulo']}\n\n{entrada['descricao']}\n"
        if referencia is not None:
            patch, mudou = gerar_patch(referencia, ctx.pasta_trabalho)
            (destino_propostas / f"proposta-{carimbo}.diff").write_text(patch, encoding="utf-8", newline="")
            texto += "\n## Arquivos\n\n" + "\n".join(f"- {m}" for m in mudou) + "\n"
        arq.write_text(texto, encoding="utf-8")
        return agentes.Saida(f"proposta registrada em {arq}")

    return agentes.Extensao(
        nome="biblioteca",
        ferramentas=(
            agentes.Ferramenta(
                nome="consultar_api_publica",
                descricao=f"Lista as funções públicas do pacote {pacote} com os parâmetros. Leia antes de mudar o código.",
                executar=consultar_api,
                efeito="leitura",
            ),
            agentes.Ferramenta(
                nome="propor_mudanca",
                descricao="Propõe a mudança aos mantenedores (no projeto real, abre um pull request). O patch com os arquivos mudados, novos e removidos é gerado pela ferramenta. Sempre espera aprovação.",
                executar=propor,
                parametros={"titulo": {"type": "string"}, "descricao": {"type": "string"}},
                obrigatorios=("titulo", "descricao"),
                efeito="externo",
                motivo_aprovacao="pull request público para os mantenedores",
                campo_marca_ia="descricao",
            ),
        ),
        travas=(trava_release,),
        sinais={"quebra_de_compatibilidade": "a mudança quebraria código de quem já usa a biblioteca"},
        verificacoes=(
            agentes.Verificacao(
                nome="api_preservada",
                descricao="confere que nenhuma função pública sumiu nem mudou a assinatura existente (ex.: `api_preservada`)",
                executar=api_preservada,
            ),
        ),
        instrucoes={
            "planejador": (
                "Inclua uma etapa cuja verificação seja `api_preservada`. Testes novos ficam em tests/ e rodam com pytest. "
                "O pacote baixado não traz o test.py que o README manda rodar: inclua uma etapa que diga no README, na "
                "seção de testes, como rodar os testes novos."
            ),
            "executor": (
                "Antes de mudar o código, chame consultar_api_publica. Não mude nome nem ordem de parâmetros "
                "existentes; parâmetros novos têm valor padrão. Exporte funções novas como o pacote já faz "
                "(__all__). Acrescente uma linha no CHANGELOG.md, numa seção 'Unreleased' no topo. "
                "O patch do pull request é gerado pela ferramenta propor_mudanca a partir dos arquivos: não escreva "
                "scripts que montam diff ou patch. Scripts auxiliares da tarefa vão em .rascunho/, que fica fora do pull request. "
                "Não mude a versão: isso é de quem publica. O pacote declara python_requires >=3.7 no setup.py: "
                "código e testes não usam sintaxe nem funções da biblioteca padrão posteriores ao Python 3.7."
            ),
            "revisor": (
                "Confira compatibilidade com quem já usa a biblioteca (inclusive com o Python 3.7 que o setup.py declara), "
                "os testes da função nova e a entrada no CHANGELOG. O test.py citado no README não vem no pacote baixado: "
                "testes em tests/ com pytest são o esperado, desde que o README diga como rodá-los."
            ),
        },
    )
