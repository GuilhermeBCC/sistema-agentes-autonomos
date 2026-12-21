"""Acesso ao modelo.

Duas implementações com a mesma interface:
- ClaudeModelo: o SDK oficial da Anthropic (claude-opus-5-5, pensamento adaptativo, streaming).
- ModeloRoteirizado: respostas pré-escritas, para testar o laço sem rede e sem custo.

O laço sempre devolve ao modelo o conteúdo bruto da resposta, sem editar (o histórico
só cresce), porque blocos de pensamento precisam voltar intactos.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

MODELO_PADRAO = "claude-opus-5-5"


class RecusaDoModelo(Exception):
    """O modelo recusou a tarefa (stop_reason == 'refusal'). Vira sinal para o humano."""


class EntradaInvalida(Exception):
    """A entrada de uma ferramenta não bate com o esquema (ex.: JSON truncado)."""


@dataclass
class Resposta:
    blocos: list[dict]  # {"type": "text", "text"} | {"type": "tool_use", "id", "name", "input"}
    stop_reason: str
    uso: dict = field(default_factory=dict)
    conteudo_bruto: Any = None  # o que volta para o histórico como mensagem do assistente
    modelo: str = MODELO_PADRAO

    @property
    def texto(self) -> str:
        return "".join(b["text"] for b in self.blocos if b["type"] == "text")

    @property
    def chamadas(self) -> list[dict]:
        return [b for b in self.blocos if b["type"] == "tool_use"]

    def json(self) -> Any:
        """Para fases com saída estruturada: o texto é JSON válido."""
        return json.loads(self.texto)


class Modelo(Protocol):
    nome: str

    def responder(
        self,
        *,
        fase: str,
        sistema: str,
        mensagens: list[dict],
        ferramentas: list[dict] | None = None,
        esquema: dict | None = None,
        max_tokens: int = 32000,
    ) -> Resposta: ...


class ClaudeModelo:
    """Chama a API da Anthropic com o SDK oficial.

    Credenciais: o cliente sem argumentos lê ANTHROPIC_API_KEY (ou um login do `ant auth login`).
    Nunca coloque a chave no código.
    """

    def __init__(self, nome: str = MODELO_PADRAO, esforco: str = "high", cliente: Any = None):
        import anthropic

        self.nome = nome
        self.esforco = esforco
        self.cliente = cliente or anthropic.Anthropic()

    def responder(self, *, fase, sistema, mensagens, ferramentas=None, esquema=None, max_tokens=32000) -> Resposta:
        output_config: dict[str, Any] = {"effort": self.esforco}
        if esquema is not None:
            output_config["format"] = {"type": "json_schema", "schema": esquema}
        params: dict[str, Any] = dict(
            model=self.nome,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            messages=mensagens,
            thinking={"type": "adaptive"},
            output_config=output_config,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if ferramentas:
            params["tools"] = [{**f, "eager_input_streaming": True} for f in ferramentas]
        with self.cliente.beta.messages.stream(**params) as stream:
            msg = stream.get_final_message()

        if msg.stop_reason == "refusal":
            categoria = getattr(getattr(msg, "stop_details", None), "category", None)
            raise RecusaDoModelo(f"o modelo recusou (categoria: {categoria})")

        blocos: list[dict] = []
        esquemas = {f["name"]: f["input_schema"] for f in (ferramentas or [])}
        for b in msg.content:
            if b.type == "text":
                blocos.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                entrada = b.input if isinstance(b.input, dict) else {}
                erro = validar_entrada(entrada, esquemas.get(b.name))
                blocos.append({"type": "tool_use", "id": b.id, "name": b.name, "input": entrada, "erro_entrada": erro})
        uso = msg.usage.model_dump() if hasattr(msg.usage, "model_dump") else dict(msg.usage)
        return Resposta(
            blocos=blocos,
            stop_reason=msg.stop_reason,
            uso=uso,
            conteudo_bruto=msg.content,
            modelo=getattr(msg, "model", self.nome) or self.nome,
        )


def validar_entrada(entrada: dict, esquema: dict | None) -> str | None:
    """Validação mínima (campos obrigatórios e tipos simples). Com streaming de entrada,
    o SDK pode devolver uma entrada truncada sem avisar; aqui ela vira erro para o modelo."""
    if not esquema:
        return None
    tipos = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}
    for campo in esquema.get("required", []):
        if campo not in entrada:
            return f"campo obrigatório ausente: {campo}"
    for campo, valor in entrada.items():
        prop = esquema.get("properties", {}).get(campo)
        if prop is None:
            if esquema.get("additionalProperties") is False:
                return f"campo não esperado: {campo}"
            continue
        t = prop.get("type")
        if t in tipos and not isinstance(valor, tipos[t]):
            return f"campo {campo} deveria ser {t}"
        if "enum" in prop and valor not in prop["enum"]:
            return f"campo {campo} fora das opções {prop['enum']}"
    return None


Roteiro = Callable[[str, str, list[dict]], dict | Resposta]


class ModeloRoteirizado:
    """Modelo falso para testes. Recebe uma função (fase, sistema, mensagens) -> resposta.

    A resposta pode ser um dict {"texto": ...} / {"json": ...} / {"ferramentas": [(nome, entrada), ...]}
    ou uma Resposta pronta. Guarda todas as chamadas recebidas em self.chamadas.
    """

    def __init__(self, roteiro: Roteiro, nome: str = "roteirizado"):
        self.roteiro = roteiro
        self.nome = nome
        self.chamadas: list[dict] = []
        self._n = 0

    def responder(self, *, fase, sistema, mensagens, ferramentas=None, esquema=None, max_tokens=32000) -> Resposta:
        self.chamadas.append({"fase": fase, "sistema": sistema, "mensagens": mensagens, "ferramentas": ferramentas})
        r = self.roteiro(fase, sistema, mensagens)
        if isinstance(r, Resposta):
            return r
        blocos: list[dict] = []
        if "json" in r:
            blocos.append({"type": "text", "text": json.dumps(r["json"], ensure_ascii=False)})
        if "texto" in r:
            blocos.append({"type": "text", "text": r["texto"]})
        for nome, entrada in r.get("ferramentas", []):
            self._n += 1
            blocos.append({"type": "tool_use", "id": f"t{self._n}", "name": nome, "input": entrada, "erro_entrada": None})
        stop = "tool_use" if r.get("ferramentas") else "end_turn"
        bruto = [{k: v for k, v in b.items() if k != "erro_entrada"} for b in blocos]
        return Resposta(blocos=blocos, stop_reason=stop, uso={"input_tokens": 100, "output_tokens": 50}, conteudo_bruto=bruto, modelo=self.nome)
