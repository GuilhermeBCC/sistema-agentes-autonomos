"""Extensões: como outro projeto acrescenta o que é dele sem editar o núcleo.

Um projeto descreve tudo o que é seu num objeto `Extensao`:

- ferramentas próprias (ex.: consultar o guia de estilo do projeto, abrir um ticket);
- travas extras (ações que, naquele projeto, também precisam de aprovação);
- sinais de alerta extras, que o Executor pode usar em `sinalizar`;
- verificações próprias, que o Planejador pode usar como critério de etapa;
- instruções extras para cada fase (acrescentadas depois das instruções do núcleo);
- o formato dos arquivos que a entrega precisa ter, que vale para todas as fases.

Regra que não muda: uma extensão só acrescenta. Ela não substitui ferramentas do núcleo,
não tira nada das travas fixas (`porteiro.TRAVAS_FIXAS` e a guarda do Executor) e não
apaga as instruções do núcleo. Uma trava extra só consegue pedir aprovação; nunca libera.

O contrato desta interface tem número próprio (`VERSAO_API`). Ele só muda quando uma
extensão escrita para a versão anterior deixaria de funcionar.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable, Union

VERSAO_API = 1

EFEITOS = ("leitura", "local", "externo")
FASES = ("briefing", "planejador", "executor", "revisor")
# ferramentas do núcleo e nomes de verificação que nenhuma extensão pode reusar
NOMES_RESERVADOS = frozenset(
    {
        "listar_arquivos",
        "ler_arquivo",
        "escrever_arquivo",
        "rodar_python",
        "rodar_testes",
        "excluir_arquivo",
        "enviar_email",
        "registrar_no_sistema_externo",
        "efetuar_pagamento",
        "assinar_ou_aceitar_contrato",
        "registrar_suposicao",
        "sinalizar",
        "pedir_replanejamento",
        "concluir_etapa",
        "pytest",
        "python",
        "python3",
    }
)
_NOME_VALIDO = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


class ErroDeExtensao(ValueError):
    """A extensão está mal formada ou tenta afrouxar o núcleo."""


@dataclass(frozen=True)
class Contexto:
    """O que uma ferramenta ou verificação de extensão recebe do laço."""

    pasta_trabalho: Path
    pasta_estado: Path
    etapa: str | None = None

    def dentro(self, caminho: str | Path) -> Path | None:
        """Resolve um caminho relativo à pasta de trabalho; None se sair dela."""
        p = (self.pasta_trabalho / caminho).resolve()
        if p == self.pasta_trabalho or self.pasta_trabalho in p.parents:
            return p
        return None


@dataclass(frozen=True)
class Saida:
    """Resultado de uma ferramenta de extensão. A função também pode devolver só um texto."""

    texto: str
    erro: bool = False


@dataclass(frozen=True)
class Ferramenta:
    """Uma ferramenta que o projeto oferece ao Executor.

    efeito diz o que a ferramenta faz no mundo, e decide como o Porteiro a trata:
    - "leitura": só lê. Sempre permitida, como ler_arquivo.
    - "local": muda algo só dentro da pasta de trabalho. Precisa estar no plano da etapa.
    - "externo": alcança terceiros ou algo fora da tarefa (envia, publica, paga, apaga).
      Sempre para no portão e espera aprovação humana. É o padrão: uma ferramenta que não
      diz o que faz é tratada como a mais arriscada.

    A função `executar(entrada, contexto)` roda no processo do laço, não no processo
    isolado do Executor: a guarda não a cobre. Ela é código do projeto, de confiança;
    o modelo só propõe a chamada. Use `contexto.dentro()` para não sair da pasta.
    """

    nome: str
    descricao: str
    executar: Callable[[dict, Contexto], Union[str, Saida]]
    parametros: dict = field(default_factory=dict)  # propriedades em JSON Schema
    obrigatorios: tuple[str, ...] = ()
    efeito: str = "externo"
    motivo_aprovacao: str = ""  # mostrado ao humano quando efeito == "externo"
    campo_marca_ia: str | None = None  # campo que vai para terceiros e recebe "Preparado com auxílio de IA."

    def definicao(self) -> dict:
        return {
            "name": self.nome,
            "description": self.descricao,
            "input_schema": {
                "type": "object",
                "properties": dict(self.parametros),
                "required": list(self.obrigatorios),
                "additionalProperties": False,
            },
        }


# Uma trava extra recebe (nome_da_ferramenta, entrada) e devolve o motivo para pedir
# aprovação, ou None. Ela nunca libera o que o núcleo trava.
Trava = Callable[[str, dict], Union[str, None]]


@dataclass(frozen=True)
class Verificacao:
    """Uma verificação própria do projeto, usável como critério de etapa.

    No plano, a verificação de uma etapa pode ser `<nome> [argumentos...]`, além de
    `pytest ...` e `python ...`. A função `executar(argumentos, contexto)` devolve
    (passou, saída) e roda no processo do laço: ela deve só ler a pasta de trabalho.
    Não rode por aqui código escrito pelo modelo fora da guarda.
    """

    nome: str
    descricao: str
    executar: Callable[[list[str], Contexto], tuple[bool, str]]


@dataclass(frozen=True)
class Extensao:
    nome: str
    ferramentas: tuple[Ferramenta, ...] = ()
    travas: tuple[Trava, ...] = ()
    sinais: dict = field(default_factory=dict)  # tipo -> descrição
    verificacoes: tuple[Verificacao, ...] = ()
    instrucoes: dict = field(default_factory=dict)  # fase -> texto acrescentado
    api: int = VERSAO_API
    # arquivo da entrega (relativo à pasta) -> formato exigido, ex.: {"saida/itens.csv": "colunas, na
    # ordem: id, nome, origem"}. Entra no briefing tal como está escrito aqui: nenhuma fase o reescreve
    formatos: dict = field(default_factory=dict)


@dataclass
class Extensoes:
    """As extensões de uma rodada, já validadas e combinadas."""

    nomes: tuple[str, ...] = ()
    ferramentas: dict = field(default_factory=dict)  # nome -> Ferramenta
    travas: tuple = ()
    sinais: dict = field(default_factory=dict)
    verificacoes: dict = field(default_factory=dict)  # nome -> Verificacao
    instrucoes: dict = field(default_factory=dict)  # fase -> texto
    formatos: dict = field(default_factory=dict)  # arquivo -> formato

    @property
    def vazia(self) -> bool:
        return not (self.ferramentas or self.travas or self.sinais or self.verificacoes or self.instrucoes or self.formatos)


def validar(extensao: Extensao) -> None:
    """Confere uma extensão sozinha. Levanta ErroDeExtensao com todos os problemas."""
    combinar([extensao])


def combinar(extensoes: Iterable[Extensao] | None) -> Extensoes:
    from .porteiro import SINAIS

    erros: list[str] = []
    final = Extensoes()
    nomes, travas, instrucoes = [], [], {}
    for ext in extensoes or ():
        if not isinstance(ext, Extensao):
            erros.append(f"esperava uma Extensao, veio {type(ext).__name__}")
            continue
        quem = f"extensão {ext.nome!r}"
        if ext.api != VERSAO_API:
            erros.append(f"{quem} foi escrita para a versão {ext.api} da interface; este núcleo tem a versão {VERSAO_API}")
        if ext.nome in nomes:
            erros.append(f"{quem} aparece duas vezes")
        nomes.append(ext.nome)
        for f in ext.ferramentas:
            if not isinstance(f, Ferramenta):
                erros.append(f"{quem}: ferramenta precisa ser Ferramenta, veio {type(f).__name__}")
                continue
            if not _NOME_VALIDO.match(f.nome):
                erros.append(f"{quem}: nome de ferramenta inválido {f.nome!r} (minúsculas, dígitos e _)")
            if f.nome in NOMES_RESERVADOS:
                erros.append(f"{quem}: a ferramenta {f.nome!r} é do núcleo e não pode ser substituída")
            if f.nome in final.ferramentas or f.nome in final.verificacoes:
                erros.append(f"{quem}: nome repetido entre extensões: {f.nome!r}")
            if f.efeito not in EFEITOS:
                erros.append(f"{quem}: efeito da ferramenta {f.nome!r} precisa ser um de {EFEITOS}")
            if not callable(f.executar):
                erros.append(f"{quem}: a ferramenta {f.nome!r} não tem função executar")
            faltando = [c for c in f.obrigatorios if c not in f.parametros]
            if faltando:
                erros.append(f"{quem}: a ferramenta {f.nome!r} exige parâmetros que não descreve: {faltando}")
            if f.campo_marca_ia and f.campo_marca_ia not in f.parametros:
                erros.append(f"{quem}: campo_marca_ia {f.campo_marca_ia!r} não é parâmetro de {f.nome!r}")
            try:
                json.dumps(f.parametros)
            except TypeError:
                erros.append(f"{quem}: os parâmetros de {f.nome!r} precisam ser JSON Schema serializável")
            final.ferramentas[f.nome] = f
        for t in ext.travas:
            if not callable(t):
                erros.append(f"{quem}: trava precisa ser uma função (nome, entrada) -> motivo ou None")
            travas.append(t)
        for tipo, descricao in dict(ext.sinais).items():
            if not _NOME_VALIDO.match(str(tipo)):
                erros.append(f"{quem}: tipo de sinal inválido {tipo!r}")
            if tipo in SINAIS or tipo in final.sinais:
                erros.append(f"{quem}: o sinal {tipo!r} já existe e não pode ser redefinido")
            final.sinais[tipo] = str(descricao)
        for v in ext.verificacoes:
            if not isinstance(v, Verificacao):
                erros.append(f"{quem}: verificação precisa ser Verificacao, veio {type(v).__name__}")
                continue
            if not _NOME_VALIDO.match(v.nome):
                erros.append(f"{quem}: nome de verificação inválido {v.nome!r}")
            if v.nome in NOMES_RESERVADOS:
                erros.append(f"{quem}: o nome de verificação {v.nome!r} é do núcleo")
            if v.nome in final.verificacoes or v.nome in final.ferramentas:
                erros.append(f"{quem}: nome repetido entre extensões: {v.nome!r}")
            if not callable(v.executar):
                erros.append(f"{quem}: a verificação {v.nome!r} não tem função executar")
            final.verificacoes[v.nome] = v
        for arquivo, formato in dict(ext.formatos).items():
            rel = PurePosixPath(str(arquivo).replace("\\", "/"))
            if not str(arquivo).strip() or rel.is_absolute() or ".." in rel.parts or ":" in rel.parts[0]:
                erros.append(f"{quem}: formato para um caminho fora da pasta de trabalho: {arquivo!r}")
                continue
            if not str(formato).strip():
                erros.append(f"{quem}: formato vazio para {arquivo!r}")
            if rel.as_posix() in final.formatos:
                erros.append(f"{quem}: o formato de {arquivo!r} já foi definido por outra extensão")
            final.formatos[rel.as_posix()] = str(formato).strip()
        for fase, texto in dict(ext.instrucoes).items():
            if fase not in FASES:
                erros.append(f"{quem}: fase desconhecida nas instruções: {fase!r} (use {FASES})")
                continue
            if str(texto).strip():
                instrucoes.setdefault(fase, []).append(f"[{ext.nome}]\n{str(texto).strip()}")
    if erros:
        raise ErroDeExtensao("extensões inválidas:\n- " + "\n- ".join(erros))
    final.nomes = tuple(nomes)
    final.travas = tuple(travas)
    final.instrucoes = {f: "\n\n".join(t) for f, t in instrucoes.items()}
    return final


def carregar(referencia: str):
    """Carrega `modulo:objeto`. O objeto pode ser uma Extensao, uma lista delas ou uma
    função sem argumentos que devolve uma ou outra. Usado pela linha de comando."""
    import importlib

    if ":" not in referencia:
        raise ErroDeExtensao(f"referência de extensão precisa ser modulo:objeto, veio {referencia!r}")
    modulo, objeto = referencia.split(":", 1)
    alvo = importlib.import_module(modulo)
    for parte in objeto.split("."):
        alvo = getattr(alvo, parte)
    if callable(alvo) and not isinstance(alvo, Extensao):
        alvo = alvo()
    lista = [alvo] if isinstance(alvo, Extensao) else list(alvo)
    combinar(lista)
    return lista
