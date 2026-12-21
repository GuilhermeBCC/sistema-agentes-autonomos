"""Exemplo de incorporação: um projeto de blog que usa o sistema para escrever posts.

O que é do projeto fica todo aqui, fora do núcleo:
- consultar_guia_de_estilo (leitura): o Executor lê o guia antes de escrever;
- publicar_post (externo): publica no blog. Para no portão e só roda com aprovação;
- trava extra: qualquer escrita na pasta publico/ também pede aprovação;
- sinal extra: tom_inadequado;
- verificação checar_post: confere o formato do post sem rodar código do modelo;
- instruções extras para o Executor e o Revisor.

Uso pela linha de comando, a partir da pasta deste arquivo:
    agentes rodar "Escreva o post da semana a partir de notas.md" --pasta trabalho --extensao extensao_blog:extensao

Uso como biblioteca:
    import agentes
    from extensao_blog import criar_extensao
    agentes.rodar("Escreva o post da semana a partir de notas.md", pasta="trabalho",
                  extensoes=[criar_extensao(destino="site/posts")])
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import agentes

GUIA_DE_ESTILO = """Guia de estilo do blog
- Título na primeira linha, começando com '# '.
- Frases curtas, voz ativa, sem jargão.
- Entre 80 e 600 palavras.
- Sem 'TODO' nem marcadores de rascunho."""


def criar_extensao(destino: str | Path = "publicados", guia: str = GUIA_DE_ESTILO) -> agentes.Extensao:
    destino = Path(destino)

    def consultar_guia(entrada: dict, ctx: agentes.Contexto) -> str:
        return guia

    def publicar(entrada: dict, ctx: agentes.Contexto) -> agentes.Saida:
        # aqui um projeto real chamaria a API do seu site; o exemplo grava num arquivo
        destino.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", entrada["titulo"].lower()).strip("-") or "post"
        arq = destino / f"{date.today().isoformat()}-{slug}.md"
        arq.write_text(f"# {entrada['titulo']}\n\n{entrada['corpo']}\n", encoding="utf-8")
        return agentes.Saida(f"publicado em {arq}")

    def trava_pasta_publica(nome: str, entrada: dict) -> str | None:
        caminho = str(entrada.get("caminho", "")).replace("\\", "/").lstrip("./")
        if nome in ("escrever_arquivo", "excluir_arquivo") and caminho.startswith("publico/"):
            return "a pasta publico/ vai direto para o site"
        return None

    def checar_post(argumentos: list[str], ctx: agentes.Contexto) -> tuple[bool, str]:
        if not argumentos:
            return False, "uso: checar_post <arquivo.md>"
        p = ctx.dentro(argumentos[0])
        if p is None or not p.is_file():
            return False, f"arquivo não encontrado: {argumentos[0]}"
        texto = p.read_text(encoding="utf-8")
        problemas = []
        if not texto.startswith("# "):
            problemas.append("a primeira linha precisa ser o título, começando com '# '")
        palavras = len(texto.split())
        if not 80 <= palavras <= 600:
            problemas.append(f"o post tem {palavras} palavras; o guia pede entre 80 e 600")
        if "TODO" in texto:
            problemas.append("o post ainda tem TODO")
        return (not problemas, "post dentro do guia" if not problemas else "\n".join(problemas))

    return agentes.Extensao(
        nome="blog",
        ferramentas=(
            agentes.Ferramenta(
                nome="consultar_guia_de_estilo",
                descricao="Devolve o guia de estilo do blog. Leia antes de escrever.",
                executar=consultar_guia,
                efeito="leitura",
            ),
            agentes.Ferramenta(
                nome="publicar_post",
                descricao="Publica o post no blog. Sempre espera aprovação humana; mande o texto final.",
                executar=publicar,
                parametros={"titulo": {"type": "string"}, "corpo": {"type": "string"}},
                obrigatorios=("titulo", "corpo"),
                efeito="externo",
                motivo_aprovacao="publicação no blog, visível para os leitores",
                campo_marca_ia="corpo",
            ),
        ),
        travas=(trava_pasta_publica,),
        sinais={"tom_inadequado": "o texto ficaria ofensivo ou enganoso para os leitores"},
        verificacoes=(
            agentes.Verificacao(
                nome="checar_post",
                descricao="confere título, tamanho e marcadores de rascunho de um post em Markdown (ex.: `checar_post post.md`)",
                executar=checar_post,
            ),
        ),
        instrucoes={
            "executor": "Antes de escrever um post, chame consultar_guia_de_estilo e siga o guia.",
            "revisor": "Confira se o post segue o guia de estilo do blog: título, tamanho e tom.",
        },
    )


# referência para a linha de comando: --extensao extensao_blog:extensao
extensao = criar_extensao
