"""Sistema de agentes que leva o trabalho até o fim.

Superfície pública e estável (versionamento semântico): os nomes em __all__.
Guia de incorporação: docs/INCORPORAR.md.
"""

__version__ = "0.2.0"

from .api import criar, retomar, rodar
from .extensoes import (
    VERSAO_API,
    Contexto,
    ErroDeExtensao,
    Extensao,
    Ferramenta,
    Saida,
    Trava,
    Verificacao,
    validar,
)
from .humano import Humano, HumanoRoteirizado, HumanoTerminal, Intervencao, RespostaHumano
from .modelo import Modelo, ModeloRoteirizado, Resposta
from .orcamento import LimitesOrcamento
from .orquestrador import Orquestrador, Resultado

__all__ = [
    "__version__",
    "VERSAO_API",
    # rodar
    "rodar",
    "retomar",
    "criar",
    "Orquestrador",
    "Resultado",
    "LimitesOrcamento",
    # estender
    "Extensao",
    "Ferramenta",
    "Saida",
    "Trava",
    "Verificacao",
    "Contexto",
    "ErroDeExtensao",
    "validar",
    # humano no laço
    "Humano",
    "Intervencao",
    "RespostaHumano",
    "HumanoTerminal",
    "HumanoRoteirizado",
    # motores
    "Modelo",
    "Resposta",
    "ModeloRoteirizado",
]
