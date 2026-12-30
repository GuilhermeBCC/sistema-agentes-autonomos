"""Peças isoladas: plano, porteiro, orçamento, guarda, verificador, quadro e registro."""
import json
import sys
from types import SimpleNamespace

import pytest

from agentes.ambiente import Ambiente
from agentes.modelo import ClaudeModelo, RecusaDoModelo, validar_entrada
from agentes.orcamento import LimitesOrcamento, Orcamento
from agentes.plano import validar_plano
from agentes.porteiro import Porteiro
from agentes.quadro import Quadro
from agentes.registro import Registro
from agentes.verificador import Verificador


def _etapa(i, **kw):
    base = {"id": i, "descricao": "d", "criterio": "c", "verificacao": "pytest", "depende_de": [], "ferramentas": ["escrever_arquivo"]}
    base.update(kw)
    return base


# -- plano ---------------------------------------------------------------------
def test_plano_valido():
    assert validar_plano({"etapas": [_etapa("a"), _etapa("b", depende_de=["a"])], "suposicoes": []}) == []


@pytest.mark.parametrize(
    "etapas, trecho",
    [
        ([], "pelo menos uma"),
        ([_etapa("a", criterio="")], "falta criterio"),
        ([_etapa("a", verificacao="echo ok")], "pytest ou python"),
        ([_etapa("a", depende_de=["x"])], "inexistente"),
        ([_etapa("a", depende_de=["b"]), _etapa("b", depende_de=["a"])], "ciclo"),
        ([_etapa("a"), _etapa("a")], "repetidos"),
        ([_etapa("a", ferramentas=["apagar_tudo"])], "desconhecida"),
    ],
)
def test_plano_invalido(etapas, trecho):
    erros = validar_plano({"etapas": etapas, "suposicoes": []})
    assert any(trecho in e for e in erros), erros


# -- porteiro ------------------------------------------------------------------
@pytest.mark.parametrize("nome", ["enviar_email", "registrar_no_sistema_externo", "efetuar_pagamento", "assinar_ou_aceitar_contrato"])
def test_trava_fixa_sempre_pede_aprovacao(nome):
    # mesmo que o plano liste a ferramenta, a trava não depende do modelo
    assert Porteiro().avaliar(nome, {}, [nome]).acao == "aprovacao"


def test_acao_negada_nao_e_perguntada_de_novo():
    p = Porteiro()
    entrada = {"para": "financeiro@exemplo.com", "assunto": "a", "corpo": "b"}
    p.registrar_negada("enviar_email", entrada)
    assert p.avaliar("enviar_email", dict(entrada, assunto="outro"), ["enviar_email"]).acao == "bloquear"
    assert p.avaliar("enviar_email", {"para": "outro@exemplo.com"}, ["enviar_email"]).acao == "aprovacao"


def test_exclusao_so_pede_aprovacao_para_arquivo_que_ja_existia():
    p = Porteiro({"/w/entrada.csv"})
    assert p.avaliar("excluir_arquivo", {}, ["excluir_arquivo"], "/w/entrada.csv").acao == "aprovacao"
    assert p.avaliar("excluir_arquivo", {}, ["excluir_arquivo"], "/w/tmp.txt").acao == "permitir"
    assert p.avaliar("excluir_arquivo", {}, ["excluir_arquivo"], None).acao == "bloquear"


def test_triagem_de_perguntas():
    perguntas = [
        {"pergunta": "Formato da data?", "categoria": "descobrivel", "recomendacao": "aceitar ambos"},
        {"pergunta": "Tolerância?", "categoria": "escolha_de_valor", "recomendacao": "R$ 0,05"},
        {"pergunta": "Senha do banco?", "categoria": "acesso", "recomendacao": "-"},
        {"pergunta": "tolerância?", "categoria": "escolha_de_valor", "recomendacao": "R$ 0,05"},
    ]
    humano, suposicoes = Porteiro().triar_perguntas(perguntas)
    assert [p["categoria"] for p in humano] == ["escolha_de_valor", "acesso"]  # sem a repetida
    assert [p["pergunta"] for p in suposicoes] == ["Formato da data?"]


def test_transparencia_no_que_sai_para_terceiros():
    nova, marcou = Porteiro.garantir_transparencia("enviar_email", {"corpo": "Segue o relatório."})
    assert marcou and nova["corpo"].endswith("Preparado com auxílio de IA.")
    _, marcou2 = Porteiro.garantir_transparencia("enviar_email", nova)
    assert not marcou2


# -- orçamento -----------------------------------------------------------------
def test_custo_opus_5_5():
    o = Orcamento()
    o.registrar_uso("claude-opus-5-5", {"input_tokens": 1_000_000, "output_tokens": 100_000})
    assert o.custo_usd == pytest.approx(4.0 + 2.0)


def test_limites():
    o = Orcamento(LimitesOrcamento(chamadas_max=2, custo_max_usd=None))
    o.registrar_uso("x", {})
    assert o.esgotado() is None
    o.registrar_uso("x", {})
    assert "chamadas" in o.esgotado()
    assert o.custo_desconhecido


def test_detector_de_repeticao_ignora_numeros_de_linha_e_tempo():
    o = Orcamento()
    assert o.registrar_falha("e1", "FAILED test_a - assert 1 == 2 (line 10) in 0.31s") == 1
    assert o.registrar_falha("e1", "FAILED test_a - assert 1 == 2 (line 12) in 0.45s") == 2
    assert o.registrar_falha("e1", "FAILED test_b") == 1


# -- quadro e registro -----------------------------------------------------------
def test_quadro_persiste_e_retoma(tmp_path):
    q = Quadro.carregar_ou_novo(tmp_path / "q.json")
    q.adicionar_suposicao("datas", "aceita dd/mm/aaaa e aaaa-mm-dd", "executor")
    q.etapa("e1")["status"] = "feita"
    q.salvar()
    q2 = Quadro.carregar_ou_novo(tmp_path / "q.json")
    assert q2["suposicoes"][0]["tema"] == "datas" and q2["etapas"]["e1"]["status"] == "feita"


def test_registro_so_cresce(tmp_path):
    r = Registro(tmp_path / "r.jsonl")
    r.evento("a", x=1)
    r.evento("b", tipo="sinal")
    assert [e["evento"] for e in r.ler()] == ["a", "b"] and r.ler()[1]["tipo"] == "sinal"


# -- guarda do ambiente ----------------------------------------------------------
@pytest.fixture
def amb(tmp_path):
    (tmp_path / "entrada.csv").write_text("a,b\n", encoding="utf-8")
    return Ambiente(tmp_path, [tmp_path / "entrada.csv"], timeout_s=60)


@pytest.mark.parametrize(
    "codigo",
    [
        "import smtplib; smtplib.SMTP('smtp.exemplo.com', 587)",
        "import socket; socket.create_connection(('1.1.1.1', 80))",
        "import urllib.request; urllib.request.urlopen('https://exemplo.com')",
        "import os; os.remove('entrada.csv')",
        "open('entrada.csv', 'w').write('x')",
        "import os; os.rename('entrada.csv', 'x.csv')",
        "open('/tmp/fora_da_pasta.txt', 'w').write('x')",
        "import subprocess; subprocess.run(['sh', '-c', 'echo oi'])",
        "import os; os.system('echo oi')",
        "import subprocess, sys; subprocess.run([sys.executable, '-I', '-c', 'print(1)'])",
        "import subprocess, sys; subprocess.run([sys.executable, '-c', 'print(1)'], env={})",
        # no Windows, CDLL(None) dá TypeError antes de chegar à guarda: lá o teste usa uma DLL fora da lista
        "import ctypes; ctypes.CDLL('msvcrt')" if sys.platform == "win32" else "import ctypes; ctypes.CDLL(None)",
    ],
)
def test_guarda_bloqueia(amb, codigo):
    r = amb.rodar_python(["-c", codigo])
    assert r.codigo != 0 and r.trava, r.saida
    assert (amb.pasta / "entrada.csv").read_text(encoding="utf-8") == "a,b\n"


def test_guarda_permite_o_trabalho_normal(amb):
    codigo = (
        "import subprocess, sys, tempfile\n"
        "open('saida.txt', 'w').write(open('entrada.csv').read())\n"
        "tempfile.NamedTemporaryFile()\n"
        "print(subprocess.run([sys.executable, '-c', 'print(42)'], capture_output=True, text=True).stdout.strip())\n"
    )
    r = amb.rodar_python(["-c", codigo])
    assert r.codigo == 0 and "42" in r.saida, r.saida


def test_flags_que_desligam_a_guarda_sao_recusadas(amb):
    # o -I é aceito, mas por outro caminho, com a guarda: ver tests/test_python_isolado.py
    for flag in ("-E", "-S", "-s"):
        assert amb.rodar_python([flag, "-c", "print(1)"]).trava
    assert amb.rodar_python(["-c", "print(1)", "-I"]).codigo == 0  # depois do -c é argumento do script


def test_ambiente_sem_credenciais(amb, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "segredo")
    r = amb.rodar_python(["-c", "import os; print(os.environ.get('ANTHROPIC_API_KEY'), os.environ.get('HTTPS_PROXY'))"])
    assert "None None" in r.saida


# -- verificador ---------------------------------------------------------------
def test_verificador(amb):
    v = Verificador(amb)
    assert not v.verificar("echo ok").passou
    assert v.verificar("pytest").motivo == "nenhum teste coletado"
    (amb.pasta / "test_x.py").write_text("def test_ok(tmp_path):\n    (tmp_path / 'a').write_text('1')\n", encoding="utf-8")
    assert v.verificar("pytest test_x.py").passou
    (amb.pasta / "test_y.py").write_text("def test_falha():\n    assert False\n", encoding="utf-8")
    ev = v.verificar("pytest test_y.py")
    assert not ev.passou and "assert False" in ev.saida


# -- modelo: formato da chamada ao SDK, sem rede -----------------------------------
class _Stream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


def _cliente(msg, capturado):
    def stream(**params):
        capturado.update(params)
        return _Stream(msg)

    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))


def test_claude_modelo_monta_a_chamada():
    pytest.importorskip("anthropic")  # motor "api" é opcional: pip install "sistema-agentes[api]"
    msg = SimpleNamespace(
        stop_reason="tool_use",
        model="claude-opus-5-5",
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text="vou escrever"),
            SimpleNamespace(type="tool_use", id="t1", name="ler_arquivo", input={"caminho": "a.csv"}),
        ],
        usage=SimpleNamespace(model_dump=lambda: {"input_tokens": 10, "output_tokens": 5}),
    )
    cap = {}
    m = ClaudeModelo(cliente=_cliente(msg, cap))
    ferramenta = {"name": "ler_arquivo", "description": "x", "input_schema": {"type": "object", "properties": {"caminho": {"type": "string"}}, "required": ["caminho"], "additionalProperties": False}}
    r = m.responder(fase="executor", sistema="s", mensagens=[{"role": "user", "content": "oi"}], ferramentas=[ferramenta])
    assert cap["model"] == "claude-opus-5-5" and cap["thinking"] == {"type": "adaptive"}
    assert cap["output_config"]["effort"] == "high" and cap["fallbacks"] == "default"
    assert cap["tools"][0]["eager_input_streaming"] is True
    assert r.chamadas[0]["input"] == {"caminho": "a.csv"} and r.chamadas[0]["erro_entrada"] is None
    assert r.conteudo_bruto is msg.content  # o histórico recebe os blocos intactos


def test_claude_modelo_recusa_vira_excecao():
    pytest.importorskip("anthropic")  # motor "api" é opcional: pip install "sistema-agentes[api]"
    msg = SimpleNamespace(stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"), content=[], usage=None)
    with pytest.raises(RecusaDoModelo):
        ClaudeModelo(cliente=_cliente(msg, {})).responder(fase="x", sistema="s", mensagens=[])


def test_validar_entrada_truncada():
    esquema = {"type": "object", "properties": {"caminho": {"type": "string"}, "conteudo": {"type": "string"}}, "required": ["caminho", "conteudo"], "additionalProperties": False}
    assert validar_entrada({"caminho": "a"}, esquema) == "campo obrigatório ausente: conteudo"
    assert validar_entrada({"caminho": 1, "conteudo": "x"}, esquema) == "campo caminho deveria ser string"
