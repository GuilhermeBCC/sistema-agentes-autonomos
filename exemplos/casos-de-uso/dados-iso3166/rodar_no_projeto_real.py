"""Confere o caso na base ISO 3166-1 completa que o pycountry distribui, com o modelo simulado (sem custo).

    pip download --no-deps --no-binary :all: pycountry==24.6.1 && tar xzf pycountry-24.6.1.tar.gz
    python rodar_no_projeto_real.py pycountry-24.6.1/src/pycountry/databases

Trabalha numa cópia em pasta temporária; os dados baixados não são alterados.
Com --real, usa o motor padrão (Claude Code logado no plano), o que gasta os limites do plano.
"""
import shutil
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import agentes  # noqa: E402
from extensao_dados import criar_extensao  # noqa: E402
from roteiro_dados import criar_roteiro, humano_do_caso  # noqa: E402


def main(pasta_dados: str, simulado: bool = True) -> int:
    base = Path(tempfile.mkdtemp(prefix="caso-dados-"))
    trabalho = base / "trabalho"
    shutil.copytree(Path(pasta_dados).resolve(), trabalho)
    opcoes = {"modelo": agentes.ModeloRoteirizado(criar_roteiro()), "humano": humano_do_caso()} if simulado else {}
    res = agentes.rodar(
        (AQUI / "pedido.txt").read_text(encoding="utf-8"),
        trabalho,
        extensoes=[criar_extensao(destino_publicacao=base / "versoes")],
        estado=base / "estado",
        **opcoes,
    )
    print(res.status, "-", res.motivo)
    print("entrega:", res.entrega)
    print((trabalho / "dados" / "cplp.csv").read_text(encoding="utf-8") if (trabalho / "dados" / "cplp.csv").exists() else "(sem CSV)")
    return 0 if res.status == "entregue" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], simulado="--real" not in sys.argv))
