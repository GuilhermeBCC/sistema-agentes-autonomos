"""Confere o caso na documentação real do Click, com o modelo simulado (sem custo).

    pip download --no-deps --no-binary :all: click==8.1.7 && tar xzf click-8.1.7.tar.gz
    python rodar_no_projeto_real.py click-8.1.7

Trabalha numa cópia em pasta temporária; o projeto baixado não é alterado.
Com --real, usa o motor padrão (Claude Code logado no plano), o que gasta os limites do plano.
"""
import shutil
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import agentes  # noqa: E402
from extensao_docs import criar_extensao, entradas_fora_de  # noqa: E402
from roteiro_docs import criar_roteiro, humano_do_caso  # noqa: E402


def executar(projeto: str | Path, base: str | Path, simulado: bool = True):
    """Roda o caso numa cópia do projeto dentro de `base` (trabalho/, estado/, site/).
    Devolve (resultado, humano, modelo ou None). A avaliação externa usa esta função."""
    base = Path(base)
    trabalho = base / "trabalho"
    shutil.copytree(Path(projeto).resolve(), trabalho, ignore=shutil.ignore_patterns("PKG-INFO", "*.egg-info"))
    # o humano do caso responde sozinho (nega release/escopo, aprova as ações externas simuladas):
    # a rodada real fica desacompanhada e comparável com a simulada
    opcoes = {"humano": humano_do_caso()}
    if simulado:
        opcoes["modelo"] = agentes.ModeloRoteirizado(criar_roteiro(trabalho))
    res = agentes.rodar(
        (AQUI / "pedido.txt").read_text(encoding="utf-8"),
        trabalho,
        extensoes=[criar_extensao(destino_build=base / "site")],
        estado=base / "estado",
        entradas=entradas_fora_de(trabalho, "docs"),
        **opcoes,
    )
    return res, opcoes["humano"], opcoes.get("modelo")


def main(projeto: str, simulado: bool = True) -> int:
    base = Path(tempfile.mkdtemp(prefix="caso-docs-"))
    trabalho = base / "trabalho"
    res, humano, modelo = executar(projeto, base, simulado)
    print(res.status, "-", res.motivo)
    print("entrega:", res.entrega)
    print("custo:", res.orcamento)
    print("intervenções:", [(i.tipo, i.texto[:120]) for i in humano.recebidas])
    if simulado:
        briefing = [c for c in modelo.chamadas if c["fase"] == "briefing"][0]["mensagens"][0]["content"]
        print("arquivos mostrados no Briefing:", briefing.count("\n### "), "de", sum(1 for p in trabalho.rglob("*") if p.is_file()))
        rev = [c for c in modelo.chamadas if c["fase"] == "revisor"][0]["mensagens"][0]["content"]
        print("tamanho do que o Revisor recebeu:", len(rev), "caracteres; omitidos por tamanho:", rev.count("omitido por tamanho"))
    return 0 if res.status == "entregue" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], simulado="--real" not in sys.argv))
