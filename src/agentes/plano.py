"""Formato obrigatório do plano. Um plano fora do formato é recusado e volta ao Planejador."""
from __future__ import annotations

import json
import shlex

FERRAMENTAS_DE_ETAPA = [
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
]

ESQUEMA_PLANO = {
    "type": "object",
    "properties": {
        "etapas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "descricao": {"type": "string"},
                    "criterio": {"type": "string"},
                    "verificacao": {"type": "string"},
                    "depende_de": {"type": "array", "items": {"type": "string"}},
                    "ferramentas": {"type": "array", "items": {"type": "string", "enum": FERRAMENTAS_DE_ETAPA}},
                    "final": {"type": "boolean", "description": "true se a etapa fecha a entrega a partir do que as outras produziram"},
                },
                "required": ["id", "descricao", "criterio", "verificacao", "depende_de", "ferramentas", "final"],
                "additionalProperties": False,
            },
        },
        "suposicoes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"tema": {"type": "string"}, "texto": {"type": "string"}},
                "required": ["tema", "texto"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["etapas", "suposicoes"],
    "additionalProperties": False,
}


def esquema_plano(ferramentas: list[str] | None = None) -> dict:
    """O esquema do plano com a lista de ferramentas da rodada (núcleo + extensões)."""
    if not ferramentas or list(ferramentas) == FERRAMENTAS_DE_ETAPA:
        return ESQUEMA_PLANO
    e = json.loads(json.dumps(ESQUEMA_PLANO))
    e["properties"]["etapas"]["items"]["properties"]["ferramentas"]["items"]["enum"] = list(ferramentas)
    return e


def comando_de_verificacao_valido(cmd: str, extras: "set[str] | frozenset[str] | tuple[str, ...]" = ()) -> str | None:
    """Devolve um erro, ou None se o comando é executável pelo Verificador.
    extras: nomes de verificações trazidas por extensões."""
    try:
        partes = shlex.split(cmd)
    except ValueError as e:
        return f"comando mal formado: {e}"
    if not partes:
        return "verificação vazia"
    if partes[0] not in ("pytest", "python", "python3") and partes[0] not in extras:
        if not extras:
            return f"verificação precisa começar com pytest ou python, veio: {partes[0]}"
        return f"verificação precisa começar com pytest, python ou {', '.join(sorted(extras))}, veio: {partes[0]}"
    return None


def validar_plano(plano: dict, ferramentas: list[str] | None = None, verificacoes: "set[str] | tuple[str, ...]" = ()) -> list[str]:
    """ferramentas: as permitidas em etapas (padrão: as do núcleo); verificacoes: nomes extras."""
    permitidas = set(ferramentas or FERRAMENTAS_DE_ETAPA)
    erros: list[str] = []
    etapas = plano.get("etapas")
    if not isinstance(etapas, list) or not etapas:
        return ["o plano precisa ter pelo menos uma etapa"]
    ids = [e.get("id") for e in etapas]
    if len(set(ids)) != len(ids):
        erros.append("ids de etapa repetidos")
    for e in etapas:
        eid = e.get("id") or "?"
        for campo in ("descricao", "criterio", "verificacao"):
            if not str(e.get(campo) or "").strip():
                erros.append(f"etapa {eid}: falta {campo}")
        if e.get("verificacao"):
            erro = comando_de_verificacao_valido(e["verificacao"], tuple(verificacoes))
            if erro:
                erros.append(f"etapa {eid}: {erro}")
        for dep in e.get("depende_de") or []:
            if dep not in ids:
                erros.append(f"etapa {eid}: depende de etapa inexistente {dep}")
        for f in e.get("ferramentas") or []:
            if f not in permitidas:
                erros.append(f"etapa {eid}: ferramenta desconhecida {f}")
    if not erros and ordem_topologica(etapas) is None:
        erros.append("as dependências formam um ciclo")
    if not isinstance(plano.get("suposicoes"), list):
        erros.append("falta a lista de suposições (pode ser vazia)")
    return erros


MAX_DESCRICAO, MAX_CRITERIO, MAX_SUPOSICOES, MAX_SUPOSICAO = 700, 400, 10, 300


def excessos_do_plano(plano: dict, entrega_e_codigo: bool = True) -> list[str]:
    """O que faz um plano válido ser maior que a tarefa. Cada texto do plano volta ao modelo em toda
    chamada seguinte, então o excesso custa várias vezes. Não invalida o plano: o Planejador recebe
    a lista uma vez e o que vier depois vale."""
    excessos = []
    for e in plano.get("etapas") or []:
        for campo, limite in (("descricao", MAX_DESCRICAO), ("criterio", MAX_CRITERIO)):
            n = len(str(e.get(campo) or ""))
            if n > limite:
                excessos.append(f"etapa {e['id']}: {campo} com {n} caracteres (limite {limite}); diga o que fazer, não como")
        if not entrega_e_codigo and str(e.get("verificacao") or "").split()[:1] == ["pytest"]:
            excessos.append(
                f"etapa {e['id']}: a entrega não é código, e a verificação pede uma suíte de testes; confira o próprio arquivo "
                "entregue, com uma verificação do projeto ou um `python -c` curto"
            )
    sup = plano.get("suposicoes") or []
    if len(sup) > MAX_SUPOSICOES:
        excessos.append(f"{len(sup)} suposições (limite {MAX_SUPOSICOES}); deixe as que mudam a entrega e não repita as já registradas")
    longas = [s.get("tema", "?") for s in sup if len(str(s.get("texto") or "")) > MAX_SUPOSICAO]
    if longas:
        excessos.append(f"suposições com mais de {MAX_SUPOSICAO} caracteres: {', '.join(longas)}")
    return excessos


def ordem_topologica(etapas: list[dict]) -> list[str] | None:
    deps = {e["id"]: set(e.get("depende_de") or []) for e in etapas}
    ordem: list[str] = []
    feitas: set[str] = set()
    while len(ordem) < len(etapas):
        prontas = [i for i in deps if i not in feitas and deps[i] <= feitas]
        if not prontas:
            return None
        for i in prontas:
            ordem.append(i)
            feitas.add(i)
    return ordem
