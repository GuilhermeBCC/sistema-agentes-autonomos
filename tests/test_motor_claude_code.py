"""Motor Claude Code testado com um `claude` falso: confere a linha de comando e a leitura da saída."""
import json
import os
import stat
import sys

import pytest

from agentes.ferramentas import FERRAMENTAS
from agentes.modelo import RecusaDoModelo
from agentes.motor_claude_code import ClaudeCodeModelo, ErroDoClaudeCode, renderizar

FALSO = """#!{py}
import json, os, sys
arq = sys.argv[sys.argv.index("--system-prompt-file") + 1] if "--system-prompt-file" in sys.argv else None
sistema = open(arq, encoding="utf-8").read() if arq else None
open(os.environ["FALSO_ARGS"], "w", encoding="utf-8").write(json.dumps({{"argv": sys.argv[1:], "stdin": sys.stdin.read(), "api_key": os.environ.get("ANTHROPIC_API_KEY"), "sistema": sistema, "tmp": [os.environ.get(k) for k in ("TMPDIR", "TEMP", "TMP")], "cwd": os.getcwd()}}))
print(open(os.environ["FALSO_SAIDA"]).read())
"""


@pytest.fixture
def falso(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("o claude falso é um script com shebang, que o Windows não executa")
    exe = tmp_path / "claude"
    exe.write_text(FALSO.format(py=sys.executable), encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("FALSO_ARGS", str(tmp_path / "args.json"))
    monkeypatch.setenv("FALSO_SAIDA", str(tmp_path / "saida.json"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "nao-deve-passar")

    def _usar(saida: dict):
        (tmp_path / "saida.json").write_text(json.dumps(saida), encoding="utf-8")
        return ClaudeCodeModelo(executavel=str(exe))

    _usar.args = lambda: json.loads((tmp_path / "args.json").read_text(encoding="utf-8"))
    return _usar


def test_fase_estruturada(falso):
    m = falso({"is_error": False, "structured_output": {"objetivo": "x"}, "usage": {"input_tokens": 7, "output_tokens": 3}})
    r = m.responder(fase="briefing", sistema="S", mensagens=[{"role": "user", "content": "pedido"}], esquema={"type": "object"})
    assert r.json() == {"objetivo": "x"} and r.uso["input_tokens"] == 7
    a = falso.args()
    argv = a["argv"]
    assert argv[argv.index("--tools") + 1] == ""  # sem ferramentas embutidas: quem executa é o laço
    assert argv[argv.index("--model") + 1] == "claude-opus-5-5"
    assert "--json-schema" in argv and "--no-session-persistence" in argv
    assert a["api_key"] is None  # usa o login do plano, não a chave
    assert "pedido" in a["stdin"]
    # as instruções vão por arquivo (limite da linha de comando no Windows), não na linha de comando
    assert "--system-prompt" not in argv and a["sistema"].startswith("S")


def test_executor_vira_chamadas_de_ferramenta(falso):
    saida = {"is_error": False, "structured_output": {"texto": "vou ler", "chamadas": [
        {"nome": "ler_arquivo", "entrada": {"caminho": "a.csv"}},
        {"nome": "escrever_arquivo", "entrada": {"caminho": "b.py"}},
    ]}, "usage": {}}
    m = falso(saida)
    ferr = [FERRAMENTAS["ler_arquivo"], FERRAMENTAS["escrever_arquivo"]]
    r = m.responder(fase="executor", sistema="S", mensagens=[{"role": "user", "content": "etapa"}], ferramentas=ferr)
    assert r.texto == "vou ler" and r.stop_reason == "tool_use"
    assert r.chamadas[0]["name"] == "ler_arquivo" and r.chamadas[0]["erro_entrada"] is None
    assert "conteudo" in r.chamadas[1]["erro_entrada"]  # entrada incompleta volta como erro para o modelo
    esquema = json.loads(falso.args()["argv"][falso.args()["argv"].index("--json-schema") + 1])
    assert esquema["properties"]["chamadas"]["items"]["properties"]["nome"]["enum"] == ["ler_arquivo", "escrever_arquivo"]


def test_erro_e_recusa(falso):
    with pytest.raises(ErroDoClaudeCode, match="limite"):
        falso({"is_error": True, "result": "limite de uso atingido"}).responder(fase="x", sistema="s", mensagens=[{"role": "user", "content": "a"}])
    with pytest.raises(RecusaDoModelo):
        falso({"is_error": True, "stop_reason": "refusal", "result": "não"}).responder(fase="x", sistema="s", mensagens=[{"role": "user", "content": "a"}])


def test_historico_vai_inteiro_no_texto():
    msgs = [
        {"role": "user", "content": "etapa e1"},
        {"role": "assistant", "content": [{"type": "text", "text": "ok"}, {"type": "tool_use", "id": "c1", "name": "ler_arquivo", "input": {"caminho": "a"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "conteúdo", "is_error": True}]},
    ]
    t = renderizar(msgs)
    assert "etapa e1" in t and "[chamada c1] ler_arquivo" in t and "[resultado de c1 (ERRO)]" in t and t.endswith("Sua vez: responda à última mensagem do LAÇO. ===")


def test_laco_para_com_estado_salvo_se_o_modelo_falha(montar):
    from conftest import BRIEFING_PADRAO, Roteiro

    def falha(mensagens):
        raise ErroDoClaudeCode("limite de uso do plano atingido")

    orq, _, _ = montar(Roteiro(briefing=[{"json": BRIEFING_PADRAO}], planejador=[falha]))
    res = orq.rodar("x")
    assert res.status == "erro_do_modelo" and "limite" in res.motivo
    assert orq.quadro["briefing"] is not None  # retomar começa do planejamento


def test_claude_code_roda_com_pasta_temporaria_propria(falso, monkeypatch, tmp_path):
    """O Claude Code não vê a pasta temporária de quem o chamou (na rodada de 22/12 o Executor tentou
    gravar no scratchpad de outra sessão); a dele é a pasta vazia em que roda."""
    monkeypatch.setenv("TMP", str(tmp_path / "scratchpad-de-outra-sessao"))
    m = falso({"is_error": False, "structured_output": {"a": 1}})
    m.responder(fase="planejador", sistema="s", mensagens=[{"role": "user", "content": "x"}], esquema={"type": "object"})
    a = falso.args()
    assert all(v == a["cwd"] for v in a["tmp"]), a
