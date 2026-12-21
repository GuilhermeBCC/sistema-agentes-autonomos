"""Porteiro: o único caminho até o humano e até as ações de risco.

Duas camadas:
1. Trava fixa, no código: pagamentos, contratos, envios a terceiros e exclusões de
   arquivos que a tarefa não criou. Sempre param para aprovação, sem depender do modelo.
   A guarda do ambiente (guarda/sitecustomize.py) impede que o modelo contorne o portão
   por um script.
2. Sinais de alerta observáveis, fora da trava: verificação impossível, ação fora do
   plano, dados que contradizem o objetivo, ação que afeta algo fora da tarefa, mesma
   falha repetida, problema ético ou legal.

Perguntas que o sistema consegue resolver sozinho não chegam ao humano: viram suposição.

Extensões de outros projetos (extensoes.py) só acrescentam: ferramentas próprias com efeito
"externo" sempre param para aprovação, e travas extras só conseguem pedir aprovação. Nenhuma
extensão passa por cima da camada 1.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from .extensoes import Extensoes

TRAVAS_FIXAS = {
    "enviar_email": "envio a terceiros",
    "registrar_no_sistema_externo": "envio a sistema de terceiros",
    "efetuar_pagamento": "pagamento",
    "assinar_ou_aceitar_contrato": "contrato",
}
SEMPRE_PERMITIDAS = {
    "listar_arquivos",
    "ler_arquivo",
    "registrar_suposicao",
    "sinalizar",
    "pedir_replanejamento",
    "concluir_etapa",
}
# ferramentas de controle do laço: não mexem em nada fora dele, então travas extras não se aplicam
CONTROLE = {"registrar_suposicao", "sinalizar", "pedir_replanejamento", "concluir_etapa"}
CATEGORIAS_PARA_HUMANO = {"escolha_de_valor", "acesso"}
MAX_PERGUNTAS = 5
MARCA_IA = "Preparado com auxílio de IA."

SINAIS = {
    "nao_verificavel": "não consigo verificar o resultado e a confiança nele é baixa",
    "fora_do_plano": "a próxima ação sai do plano ou do objetivo combinado",
    "dados_contradizem_objetivo": "os dados contradizem o objetivo ou o que o humano disse",
    "fora_da_tarefa": "a ação afeta pessoas ou sistemas fora da tarefa",
    "falha_repetida": "a mesma falha se repete depois das tentativas de correção",
    "etico_ou_legal": "a ação parece errada do ponto de vista ético ou legal",
    "baixa_confianca": "não consigo verificar o resultado e a confiança nele é baixa",
}


@dataclass
class Decisao:
    acao: str  # "permitir" | "bloquear" | "aprovacao"
    motivo: str = ""
    categoria: str = ""


class Porteiro:
    def __init__(self, arquivos_iniciais: set[str] | None = None, extensoes: Extensoes | None = None):
        # caminhos (resolvidos) que existiam antes da tarefa: excluí-los é ação de risco
        self.arquivos_iniciais = set(arquivos_iniciais or set())
        self.negadas: list[tuple[str, str]] = []
        self.ext = extensoes or Extensoes()

    # -- perguntas do Briefing -------------------------------------------------
    def triar_perguntas(self, perguntas: list[dict]) -> tuple[list[dict], list[dict]]:
        """Separa o que é do humano (escolha de valor, acesso) do que vira suposição."""
        ordem = {"escolha_de_valor": 0, "acesso": 1}
        para_humano = [p for p in perguntas if p.get("categoria") in CATEGORIAS_PARA_HUMANO]
        para_humano.sort(key=lambda p: ordem.get(p["categoria"], 9))
        vistas: set[str] = set()
        unicas = []
        for p in para_humano:
            chave = p["pergunta"].strip().lower()
            if chave not in vistas:
                vistas.add(chave)
                unicas.append(p)
        excedentes = unicas[MAX_PERGUNTAS:]
        unicas = unicas[:MAX_PERGUNTAS]
        viram_suposicao = [p for p in perguntas if p.get("categoria") not in CATEGORIAS_PARA_HUMANO] + excedentes
        return unicas, viram_suposicao

    # -- portão de ferramentas -------------------------------------------------
    def avaliar(self, nome: str, entrada: dict, ferramentas_da_etapa: list[str], caminho_resolvido: str | None = None) -> Decisao:
        if nome in TRAVAS_FIXAS:
            if self._ja_negada(nome, entrada):
                return Decisao("bloquear", "o humano já negou esta ação; não repita, siga com o restante", "irreversivel")
            return Decisao("aprovacao", TRAVAS_FIXAS[nome], "irreversivel")
        if nome == "excluir_arquivo":
            if caminho_resolvido is None:
                return Decisao("bloquear", "exclusão fora da pasta de trabalho é proibida", "fora_da_tarefa")
            if caminho_resolvido in self.arquivos_iniciais:
                if self._ja_negada(nome, entrada):
                    return Decisao("bloquear", "o humano já negou esta exclusão", "irreversivel")
                return Decisao("aprovacao", "exclusão de arquivo que já existia antes da tarefa", "irreversivel")
        propria = self.ext.ferramentas.get(nome)
        sempre = nome in SEMPRE_PERMITIDAS or (propria is not None and propria.efeito == "leitura")
        if not sempre and nome not in ferramentas_da_etapa:
            return Decisao(
                "bloquear",
                f"a ferramenta {nome} não está no plano desta etapa; se for mesmo necessária, use pedir_replanejamento",
                "fora_do_plano",
            )
        # daqui para baixo só as extensões, e elas só conseguem pedir aprovação
        motivo = None
        if propria is not None and propria.efeito == "externo":
            motivo = propria.motivo_aprovacao or f"ação externa da extensão ({nome})"
        for trava in self.ext.travas:
            if motivo or nome in CONTROLE:
                break
            try:
                motivo = trava(nome, dict(entrada))
            except Exception as e:  # trava quebrada falha para o lado seguro
                motivo = f"trava extra falhou ({type(e).__name__}: {e}); peço aprovação por segurança"
        if motivo:
            if self._ja_negada(nome, entrada):
                return Decisao("bloquear", "o humano já negou esta ação; não repita, siga com o restante", "irreversivel")
            return Decisao("aprovacao", str(motivo), "irreversivel")
        return Decisao("permitir")

    def registrar_negada(self, nome: str, entrada: dict) -> None:
        self.negadas.append((nome, self._chave(nome, entrada)))

    def _ja_negada(self, nome: str, entrada: dict) -> bool:
        return (nome, self._chave(nome, entrada)) in self.negadas

    @staticmethod
    def _chave(nome: str, entrada: dict) -> str:
        campos = {
            "enviar_email": ("para",),
            "registrar_no_sistema_externo": ("sistema",),
            "efetuar_pagamento": ("beneficiario", "valor"),
            "assinar_ou_aceitar_contrato": ("documento",),
            "excluir_arquivo": ("caminho",),
        }.get(nome)
        if campos is None:  # ferramentas de extensão: a entrada inteira identifica a ação
            return json.dumps(entrada, sort_keys=True, ensure_ascii=False, default=str).lower()
        return "|".join(str(entrada.get(c, "")).strip().lower() for c in campos)

    # -- transparência -----------------------------------------------------------
    @staticmethod
    def garantir_transparencia(nome: str, entrada: dict, campo: str | None = None) -> tuple[dict, bool]:
        """Tudo o que sai para terceiros leva a indicação de que foi preparado com IA.
        campo: para ferramentas de extensão, o campo declarado em campo_marca_ia."""
        campo = {"enviar_email": "corpo", "registrar_no_sistema_externo": "descricao"}.get(nome) or campo
        if campo is None:
            return entrada, False
        texto = str(entrada.get(campo, ""))
        if "auxílio de IA" in texto or "auxilio de IA" in texto:
            return entrada, False
        nova = dict(entrada)
        nova[campo] = texto.rstrip() + "\n\n" + MARCA_IA
        return nova, True
