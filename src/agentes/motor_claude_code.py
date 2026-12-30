"""Motor que usa o Claude Code em modo não interativo (`claude -p`), com o plano do usuário.

Não precisa de chave de API: o `claude` usa o login que a pessoa já fez no Claude Code.
As ferramentas embutidas do Claude Code ficam desligadas (`--tools ""`): o modelo só
propõe chamadas num JSON, e quem executa é o laço deste projeto, passando pelo Porteiro
e pela guarda. Assim as travas continuam no código, como no motor da API.

Cada chamada é independente: o histórico vai inteiro no texto da mensagem.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from typing import Any

from .modelo import MODELO_PADRAO, RecusaDoModelo, Resposta, validar_entrada


class ErroDoClaudeCode(RuntimeError):
    pass


PROTOCOLO = """

## Como responder neste ambiente
Você não chama ferramentas diretamente. Responda SEMPRE com um JSON no formato pedido:
- "texto": o que você quer dizer (pode ser vazio);
- "chamadas": a lista de ferramentas que quer usar agora, cada uma com "nome" e "entrada" (objeto com os parâmetros).
O laço executa as chamadas na ordem e devolve os resultados na próxima mensagem. Lista vazia encerra sua vez.

Ferramentas disponíveis (nome, descrição, parâmetros em JSON Schema):
"""


# o `claude` roda numa pasta vazia, outra a cada chamada, e a anuncia ao modelo como a pasta atual. No
# piloto de 29/12/2026 ele a tomou pela pasta de trabalho e concluiu que o trabalho anterior sumira
AVISO_PASTAS = """

## Pastas
A pasta atual e a pasta temporária ou de rascunho (scratchpad) que o seu ambiente anuncia são do programa que chama você: vazias e trocadas a cada chamada. Nenhuma delas é a pasta de trabalho. A pasta de trabalho é uma só, dura a tarefa inteira, e o que há nela é o que as mensagens do LAÇO mostram. Use sempre caminhos relativos a ela e nunca escreva os caminhos anunciados num plano, num arquivo ou numa suposição."""


def _esquema_chamadas(nomes: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "texto": {"type": "string"},
            "chamadas": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"nome": {"type": "string", "enum": nomes}, "entrada": {"type": "object"}},
                    "required": ["nome", "entrada"],
                },
            },
        },
        "required": ["texto", "chamadas"],
    }


def _bloco_para_texto(b: Any) -> str:
    if isinstance(b, str):
        return b
    t = b.get("type")
    if t == "text":
        return b["text"]
    if t == "tool_use":
        return f"[chamada {b['id']}] {b['name']}({json.dumps(b['input'], ensure_ascii=False)})"
    if t == "tool_result":
        erro = " (ERRO)" if b.get("is_error") else ""
        return f"[resultado de {b['tool_use_id']}{erro}]\n{b['content']}"
    return json.dumps(b, ensure_ascii=False, default=str)


def renderizar(mensagens: list[dict]) -> str:
    partes = []
    for m in mensagens:
        quem = "VOCÊ (respostas anteriores)" if m["role"] == "assistant" else "LAÇO"
        conteudo = m["content"]
        texto = conteudo if isinstance(conteudo, str) else "\n".join(_bloco_para_texto(b) for b in conteudo)
        partes.append(f"=== {quem} ===\n{texto}")
    if len(mensagens) > 1:
        partes.append("=== Sua vez: responda à última mensagem do LAÇO. ===")
    return "\n\n".join(partes)


class ClaudeCodeModelo:
    def __init__(self, nome: str = MODELO_PADRAO, esforco: str = "high", executavel: str | None = None, timeout_s: int = 1800):
        self.nome = nome
        self.esforco = esforco
        self.executavel = executavel or shutil.which("claude")
        if not self.executavel:
            raise ErroDoClaudeCode("o comando `claude` não foi encontrado; instale o Claude Code e faça login com o seu plano")
        self.timeout_s = timeout_s
        self._n = 0

    def responder(self, *, fase, sistema, mensagens, ferramentas=None, esquema=None, max_tokens=32000) -> Resposta:
        if ferramentas:
            nomes = [f["name"] for f in ferramentas]
            lista = "\n".join(
                f"- {f['name']}: {f['description']}\n  parâmetros: {json.dumps(f['input_schema'], ensure_ascii=False)}" for f in ferramentas
            )
            sistema_total = sistema + AVISO_PASTAS + PROTOCOLO + lista
            esquema_saida = _esquema_chamadas(nomes)
        else:
            sistema_total = sistema + AVISO_PASTAS + "\n\nResponda só com o JSON no formato pedido."
            esquema_saida = esquema
        cmd = [
            self.executavel, "-p",
            "--output-format", "json",
            "--tools", "",
            "--model", self.nome,
            "--effort", self.esforco,
            "--setting-sources", "",
            "--strict-mcp-config",
            "--no-session-persistence",
        ]
        if esquema_saida is not None:
            cmd += ["--json-schema", json.dumps(esquema_saida, ensure_ascii=False)]
        # roda numa pasta vazia, para o Claude Code não carregar nada do projeto
        with tempfile.TemporaryDirectory(prefix="agentes-cc-") as vazio:
            # as instruções vão por arquivo: no Windows a linha de comando inteira tem um limite de
            # 32.767 caracteres, e as do Executor com a lista de ferramentas passam disso
            arq_sistema = os.path.join(vazio, "sistema.md")
            with open(arq_sistema, "w", encoding="utf-8") as f:
                f.write(sistema_total)
            cmd += ["--system-prompt-file", arq_sistema]
            env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}  # usa o login do plano
            # a pasta temporária do Claude Code é a própria pasta vazia, descartada no fim: assim ele não
            # anuncia ao modelo a pasta temporária de quem chamou, nem deixa arquivos nela
            env.update({"TMPDIR": vazio, "TEMP": vazio, "TMP": vazio})
            proc = subprocess.run(cmd, input=renderizar(mensagens), capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=vazio, env=env, timeout=self.timeout_s)
        try:
            dados = json.loads(proc.stdout)
        except json.JSONDecodeError:
            raise ErroDoClaudeCode(f"saída inesperada do claude (código {proc.returncode}): {proc.stdout[-500:]} {proc.stderr[-500:]}")
        if dados.get("is_error"):
            texto = str(dados.get("result", ""))
            if "refus" in str(dados.get("stop_reason", "")).lower():
                raise RecusaDoModelo(texto)
            raise ErroDoClaudeCode(f"o claude devolveu erro: {texto[:500]}")
        estruturado = dados.get("structured_output")
        if estruturado is None:
            try:
                estruturado = json.loads(dados.get("result") or "")
            except (json.JSONDecodeError, TypeError):
                estruturado = None
        uso = {k: (dados.get("usage") or {}).get(k, 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}

        if not ferramentas:
            texto = json.dumps(estruturado, ensure_ascii=False) if estruturado is not None else str(dados.get("result", ""))
            blocos = [{"type": "text", "text": texto}]
            return Resposta(blocos, "end_turn", uso, [{"type": "text", "text": texto}], self.nome)

        blocos: list[dict] = []
        if not isinstance(estruturado, dict):
            blocos.append({"type": "text", "text": str(dados.get("result", ""))})
        else:
            if estruturado.get("texto"):
                blocos.append({"type": "text", "text": estruturado["texto"]})
            esquemas = {f["name"]: f["input_schema"] for f in ferramentas}
            for c in estruturado.get("chamadas") or []:
                self._n += 1
                entrada = c.get("entrada") if isinstance(c.get("entrada"), dict) else {}
                nome = c.get("nome", "")
                erro = validar_entrada(entrada, esquemas.get(nome)) if nome in esquemas else f"ferramenta desconhecida: {nome}"
                blocos.append({"type": "tool_use", "id": f"c{self._n}", "name": nome, "input": entrada, "erro_entrada": erro})
        bruto = [{k: v for k, v in b.items() if k != "erro_entrada"} for b in blocos]
        stop = "tool_use" if any(b["type"] == "tool_use" for b in blocos) else "end_turn"
        return Resposta(blocos, stop, uso, bruto, self.nome)
