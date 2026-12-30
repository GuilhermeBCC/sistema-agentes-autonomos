"""Confere o caso no código real do python-slugify, com o modelo simulado (sem custo).

    pip download --no-deps --no-binary :all: python-slugify==8.0.4 && tar xzf python-slugify-8.0.4.tar.gz
    pip install text-unidecode
    python rodar_no_projeto_real.py python-slugify-8.0.4

Trabalha numa cópia em pasta temporária; o projeto baixado serve de referência e não é alterado.
Para rodar com o modelo de verdade, troque `modelo=` pelo padrão (Claude Code logado no plano):
isso gasta os limites do plano.
"""
import shutil
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import agentes  # noqa: E402
from extensao_biblioteca import criar_extensao  # noqa: E402
from roteiro_biblioteca import criar_roteiro, humano_do_caso  # noqa: E402


def executar(projeto: str | Path, base: str | Path, simulado: bool = True):
    """Roda o caso numa cópia do projeto dentro de `base` (trabalho/, estado/, propostas/).
    Devolve (resultado, humano, modelo ou None). A avaliação externa usa esta função."""
    original = Path(projeto).resolve()
    base = Path(base)
    trabalho = base / "trabalho"
    shutil.copytree(original, trabalho, ignore=shutil.ignore_patterns("*.egg-info", "PKG-INFO"))
    # o humano do caso responde sozinho (nega release/escopo, aprova as ações externas simuladas):
    # a rodada real fica desacompanhada e comparável com a simulada
    opcoes = {"humano": humano_do_caso()}
    if simulado:
        opcoes["modelo"] = agentes.ModeloRoteirizado(criar_roteiro(trabalho))
    res = agentes.rodar(
        (AQUI / "pedido.txt").read_text(encoding="utf-8"),
        trabalho,
        extensoes=[criar_extensao(pacote="slugify", referencia=original, destino_propostas=base / "propostas")],
        estado=base / "estado",
        entradas=["LICENSE"],
        **opcoes,
    )
    return res, opcoes["humano"], opcoes.get("modelo")


def main(projeto: str, simulado: bool = True) -> int:
    base = Path(tempfile.mkdtemp(prefix="caso-biblioteca-"))
    res, humano, modelo = executar(projeto, base, simulado)
    print(res.status, "-", res.motivo)
    print("entrega:", res.entrega)
    print("custo:", res.orcamento)
    print("intervenções:", [(i.tipo, i.texto[:120]) for i in humano.recebidas])
    if simulado:
        rev = [c for c in modelo.chamadas if c["fase"] == "revisor"]
        print("tamanho do que o Revisor recebeu:", len(rev[0]["mensagens"][0]["content"]), "caracteres")
    return 0 if res.status == "entregue" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], simulado="--real" not in sys.argv))
