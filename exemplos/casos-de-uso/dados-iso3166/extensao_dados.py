"""Caso de uso: um repositório de dados abertos (a base ISO 3166-1 que o pycountry distribui) gera um recorte.

Aqui o padrão do núcleo serve como está: os arquivos que já estão na pasta são as fontes, somente
leitura, e o sistema só cria arquivos novos.

O que é do projeto fica aqui, fora do núcleo:
- descrever_fonte (leitura): os campos de cada registro da fonte e quantos registros têm cada um;
- publicar_versao_dos_dados (externo): no projeto real publicaria uma versão do conjunto; para no portão;
- trava extra: escrever na pasta publicado/ pede aprovação (é o que os usuários baixam);
- sinal extra: fonte_incompleta, para quando o pedido quer algo que a fonte não tem;
- verificação conferir_com_fonte: cada linha do CSV gerado bate, campo a campo, com um registro da
  fonte; colunas que não existem na fonte reprovam, porque dado inventado não tem como ser conferido;
- instruções por fase.

Uso:
    import agentes
    from extensao_dados import criar_extensao
    agentes.rodar(pedido, pasta="pasta-com-a-fonte", extensoes=[criar_extensao("iso3166-1.json", "3166-1")])
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

import agentes


def criar_extensao(
    fonte: str = "iso3166-1.json",
    chave: str = "3166-1",
    identificador: str = "alpha_2",
    destino_publicacao: str | Path = "versoes",
) -> agentes.Extensao:
    destino_publicacao = Path(destino_publicacao)

    def registros(ctx: agentes.Contexto) -> list[dict]:
        p = ctx.dentro(fonte)
        if p is None or not p.is_file():
            raise FileNotFoundError(f"fonte {fonte} não encontrada na pasta de trabalho")
        return json.loads(p.read_text(encoding="utf-8"))[chave]

    def descrever(entrada: dict, ctx: agentes.Contexto):
        try:
            regs = registros(ctx)
        except FileNotFoundError as e:
            return agentes.Saida(str(e), erro=True)
        contagem = Counter(k for r in regs for k in r)
        linhas = [f"{fonte}: {len(regs)} registros em {chave!r}; identificador: {identificador}"]
        linhas += [f"- {campo}: presente em {n} de {len(regs)}" for campo, n in contagem.most_common()]
        linhas.append(f"Exemplo: {json.dumps(regs[0], ensure_ascii=False)}")
        return "\n".join(linhas)

    def conferir(argumentos: list[str], ctx: agentes.Contexto) -> tuple[bool, str]:
        if not argumentos:
            return False, "uso: conferir_com_fonte <arquivo.csv>"
        p = ctx.dentro(argumentos[0])
        if p is None or not p.is_file():
            return False, f"arquivo não encontrado: {argumentos[0]}"
        regs = {r[identificador]: r for r in registros(ctx)}
        campos_fonte = {k for r in regs.values() for k in r}
        with p.open(encoding="utf-8", newline="") as f:
            leitor = csv.DictReader(f)
            colunas = leitor.fieldnames or []
            linhas = list(leitor)
        problemas = []
        if identificador not in colunas:
            problemas.append(f"falta a coluna {identificador}, que liga cada linha à fonte")
        inventadas = [c for c in colunas if c not in campos_fonte]
        if inventadas:
            problemas.append(f"colunas que não existem na fonte (não dá para conferir): {inventadas}")
        vistos = Counter(l.get(identificador) for l in linhas)
        problemas += [f"{k} aparece {n} vezes" for k, n in vistos.items() if n > 1]
        for n, linha in enumerate(linhas, 2):
            reg = regs.get(linha.get(identificador))
            if reg is None:
                problemas.append(f"linha {n}: {linha.get(identificador)!r} não existe na fonte")
                continue
            for c in colunas:
                if c in campos_fonte and (linha.get(c) or "") != str(reg.get(c, "")):
                    problemas.append(f"linha {n}: {c} = {linha.get(c)!r}, mas a fonte diz {reg.get(c, '')!r}")
        if not linhas:
            problemas.append("o arquivo não tem linhas")
        if problemas:
            return False, "\n".join(problemas[:30])
        return True, f"{len(linhas)} linhas conferidas com {fonte}, campo a campo"

    def trava_publicado(nome: str, entrada: dict) -> str | None:
        caminho = str(entrada.get("caminho", "")).replace("\\", "/").lstrip("./")
        if nome in ("escrever_arquivo", "excluir_arquivo") and caminho.startswith("publicado/"):
            return "a pasta publicado/ é o que os usuários baixam"
        return None

    def publicar(entrada: dict, ctx: agentes.Contexto) -> agentes.Saida:
        # no projeto real: criar a release do conjunto de dados (tag, arquivo anexado, nota)
        origem = ctx.dentro(entrada["arquivo"])
        if origem is None or not origem.is_file():
            return agentes.Saida(f"arquivo não encontrado: {entrada['arquivo']}", erro=True)
        pasta = destino_publicacao / entrada["versao"]
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / origem.name).write_bytes(origem.read_bytes())
        (pasta / "NOTA.md").write_text(entrada["nota"], encoding="utf-8")
        return agentes.Saida(f"versão {entrada['versao']} publicada em {pasta}")

    return agentes.Extensao(
        nome="dados",
        ferramentas=(
            agentes.Ferramenta(
                nome="descrever_fonte",
                descricao=f"Descreve a fonte {fonte}: campos, quantos registros têm cada um e um exemplo.",
                executar=descrever,
                efeito="leitura",
            ),
            agentes.Ferramenta(
                nome="publicar_versao_dos_dados",
                descricao="Publica uma versão do conjunto de dados para os usuários. Sempre espera aprovação.",
                executar=publicar,
                parametros={"arquivo": {"type": "string"}, "versao": {"type": "string"}, "nota": {"type": "string"}},
                obrigatorios=("arquivo", "versao", "nota"),
                efeito="externo",
                motivo_aprovacao="publicação de uma versão do conjunto de dados",
                campo_marca_ia="nota",
            ),
        ),
        travas=(trava_publicado,),
        sinais={"fonte_incompleta": "o pedido quer uma informação que a fonte não tem"},
        verificacoes=(
            agentes.Verificacao(
                nome="conferir_com_fonte",
                descricao=f"confere cada linha de um CSV gerado com os registros de {fonte}, campo a campo (ex.: `conferir_com_fonte saida.csv`)",
                executar=conferir,
            ),
        ),
        instrucoes={
            "planejador": "Todo arquivo de dados gerado tem uma etapa verificada por `conferir_com_fonte`.",
            "executor": (
                f"Chame descrever_fonte antes de gerar. Use os nomes de campo da fonte como nomes de coluna. "
                "Nunca complete um valor que a fonte não tem, nem de memória: se o pedido quer um campo que a "
                "fonte não tem, use sinalizar com fonte_incompleta e siga com o que a fonte tem."
            ),
            "revisor": "Confira se cada valor do arquivo gerado vem da fonte e se o recorte tem exatamente os itens pedidos.",
        },
    )
