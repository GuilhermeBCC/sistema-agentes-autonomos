"""Orquestrador: o laço de controle que escolhe a próxima etapa.

Fases: Briefing -> Planejador -> (Executor -> Verificador)* -> Revisor -> entrega,
com o Porteiro em todo acesso a ferramentas e ao humano.

A execução só sai do laço por quatro motivos: entrega comprovada, dúvida que é do humano
(ele manda parar), trava acionada que o humano decide encerrar, ou orçamento esgotado.
Qualquer outra parada é defeito.
"""
from __future__ import annotations

import hashlib
import json
import shlex
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .ambiente import Ambiente, fora_da_listagem, ocultos_da_pasta
from .extensoes import Extensao, Extensoes, combinar
from .fases import ESQUEMA_BRIEFING, ESQUEMA_REVISAO, sistema
from .ferramentas import Caixa, ResultadoFerramenta
from .humano import Humano, Intervencao, RespostaHumano
from .modelo import Modelo, RecusaDoModelo, Resposta
from .orcamento import LimitesOrcamento, Orcamento
from .plano import (
    FERRAMENTAS_DE_ETAPA,
    comando_de_verificacao_valido,
    esquema_plano,
    excessos_do_plano,
    ordem_topologica,
    validar_plano,
)
from .porteiro import TRAVAS_FIXAS, Porteiro
from .quadro import Quadro
from .registro import Registro
from .verificador import Evidencia, Verificador

FERRAMENTAS_CORRECAO = ["listar_arquivos", "ler_arquivo", "escrever_arquivo", "rodar_python", "rodar_testes"]


def _hash(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 16), b""):
            h.update(bloco)
    return h.hexdigest()


def impressao_digital(pasta: Path) -> str:
    """SHA-256 dos arquivos da pasta (caminho e conteúdo): prova sobre qual estado um teste rodou."""
    h = hashlib.sha256()
    for p in _arquivos(pasta):
        h.update(p.relative_to(pasta).as_posix().encode("utf-8") + b"\0" + _hash(p).encode("ascii") + b"\n")
    return h.hexdigest()


def resumo_da_saida(saida: str) -> str:
    """A última linha com conteúdo (no pytest, "50 passed in 1.2s")."""
    linhas = [l.strip() for l in (saida or "").splitlines() if l.strip() and not l.strip().startswith("[stderr]")]
    return linhas[-1][:200] if linhas else "(sem saída)"


def pacotes_instalados(limite: int = 300) -> str:
    """Nomes dos pacotes Python do ambiente do Executor (o mesmo interpretador). Sem rede, o que
    não está aqui não pode ser instalado; o Planejador precisa saber disso antes de escolher a verificação."""
    try:
        from importlib.metadata import distributions

        nomes = sorted({(d.metadata["Name"] or "").lower() for d in distributions()} - {""})
    except Exception:  # metadados quebrados não podem derrubar o planejamento
        return "(não foi possível listar)"
    extra = f" ... e mais {len(nomes) - limite}" if len(nomes) > limite else ""
    return ", ".join(nomes[:limite]) + extra


class OrcamentoEsgotado(Exception):
    pass


class ReservaAtingida(Exception):
    """O trabalho comum gastou a parte dele do teto; o resto fecha a entrega."""


class Parada(Exception):
    """O humano mandou parar."""


class ErroDoModelo(Exception):
    """O modelo não respondeu (limite do plano, rede, login). O estado fica salvo para retomar."""


@dataclass
class Resultado:
    status: str  # entregue | entregue_com_pendencias | parado_pelo_humano | orcamento_esgotado | plano_invalido
    motivo: str
    entrega: Path
    pasta_estado: Path
    orcamento: dict


def _arquivos(pasta: Path) -> list[Path]:
    saida = []
    for p in sorted(pasta.rglob("*")):
        rel = p.relative_to(pasta)
        if p.is_file() and not any(x.startswith(".") or x == "__pycache__" for x in rel.parts):
            saida.append(p)
    return saida


class Orquestrador:
    def __init__(
        self,
        modelo: Modelo,
        humano: Humano,
        pasta_trabalho: Path,
        pasta_estado: Path | None = None,
        limites: LimitesOrcamento | None = None,
        entradas: list[str] | None = None,
        extensoes: "list[Extensao] | tuple[Extensao, ...] | Extensoes | None" = None,
    ):
        self.ext = extensoes if isinstance(extensoes, Extensoes) else combinar(extensoes)
        self.modelo = modelo
        self.humano = humano
        self.pasta = Path(pasta_trabalho).resolve()
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.estado = Path(pasta_estado or self.pasta.parent / f"{self.pasta.name}.estado").resolve()
        if self.estado == self.pasta or self.pasta in self.estado.parents:
            raise ValueError("a pasta de estado precisa ficar fora da pasta de trabalho")
        self.estado.mkdir(parents=True, exist_ok=True)
        self.limites = limites or LimitesOrcamento()
        self.registro = Registro(self.estado / "registro.jsonl")
        self.quadro = Quadro.carregar_ou_novo(self.estado / "quadro.json")
        if "arquivos_iniciais" not in self.quadro.dados:
            iniciais = [str(p) for p in _arquivos(self.pasta)]
            self.quadro.dados["arquivos_iniciais"] = iniciais
            # retrato do início: o Revisor vê o que a tarefa criou ou mudou, não o projeto inteiro
            self.quadro.dados["hashes_iniciais"] = {p: _hash(Path(p)) for p in iniciais}
            self.quadro.dados["entradas"] = [str((self.pasta / e).resolve()) for e in entradas] if entradas is not None else iniciais
            self.quadro.dados["extensoes"] = list(self.ext.nomes)
            self.quadro.dados["ocultos_iniciais"] = ocultos_da_pasta(self.pasta)
            self.quadro.salvar()
        faltando = [n for n in self.quadro.dados.get("extensoes", []) if n not in self.ext.nomes]
        if faltando:
            # retomar sem uma extensão poderia tirar travas que o projeto pôs: recusa
            raise ValueError(f"este estado foi criado com as extensões {faltando}; retome com elas carregadas")
        self.amb = Ambiente(self.pasta, protegidos=[Path(p) for p in self.quadro["entradas"]])
        self.porteiro = Porteiro(set(self.quadro["arquivos_iniciais"]), self.ext)
        self.orc = Orcamento(self.limites)
        self.verificador = Verificador(self.amb, self.ext.verificacoes, self.estado)
        self.caixa = Caixa(self.amb, self.porteiro, self.quadro, self.registro, self.estado, self._pedir_humano, self.ext)
        self.ferramentas_de_etapa = FERRAMENTAS_DE_ETAPA + [n for n, f in self.ext.ferramentas.items()]
        self._etapa_comum = False  # a etapa em curso respeita a reserva do teto?

    # ======================================================================
    def rodar(self, pedido: str) -> Resultado:
        isolamento = self.amb.conferir_isolamento()
        self.registro.evento("inicio", pedido=pedido, modelo=getattr(self.modelo, "nome", "?"), extensoes=list(self.ext.nomes), isolamento=isolamento, rede=self.amb.rede())
        try:
            if self.quadro["pedido"] is None:
                self.quadro["pedido"] = pedido
            # retomar depois de corrigir: as ações externas que ficaram para trás voltam à fila e
            # passam de novo pela revisão e pela aprovação
            for info in self.quadro["etapas"].values():
                if info.get("status") == "adiada":
                    info["status"] = "pendente"
            self.quadro.dados.pop("externas_adiadas", None)
            self._reabrir_cortadas()
            if self.quadro["briefing"] is None:
                self._briefing()
            if self.quadro["plano"] is None:
                if not self._planejar():
                    return self._fechar("plano_invalido", "o Planejador não produziu um plano válido em 3 tentativas")
            # o que alcança terceiros só roda depois que o Revisor viu a entrega: assim nada muda
            # nos arquivos depois de publicado, enviado ou proposto
            status = self._executar_plano(so_internas=True)
            if status:
                return self._fechar(status[0], status[1])
            status = self._revisar()
            if status:
                return self._fechar(status[0], status[1])
            self._segurar_externas_se_ha_pendencias()
            status = self._executar_plano()
            if status:
                return self._fechar(status[0], status[1])
            return self._verificacao_final()
        except OrcamentoEsgotado as e:
            return self._fechar("orcamento_esgotado", str(e))
        except Parada as e:
            return self._fechar("parado_pelo_humano", str(e))
        except ErroDoModelo as e:
            return self._fechar("erro_do_modelo", str(e))
        except RecusaDoModelo as e:
            r = self._pedir_humano(Intervencao("sinal", "sinal_ruim", None, f"O modelo recusou continuar: {e}", "revisar o pedido"))
            return self._fechar("parado_pelo_humano", f"recusa do modelo; humano: {r.texto}")

    # ======================================================================
    def _chamar(self, fase: str, **kw) -> Resposta:
        motivo = self.orc.esgotado()
        if motivo:
            raise OrcamentoEsgotado(motivo)
        if fase == "executor" and self._etapa_comum:
            motivo = self._reserva_atingida()
            if motivo:
                raise ReservaAtingida(motivo)
        try:
            r = self.modelo.responder(fase=fase, **kw)
        except RecusaDoModelo:
            raise
        except Exception as e:  # limite de uso, rede, login: para com o estado salvo
            raise ErroDoModelo(f"{type(e).__name__}: {e}") from e
        self.orc.registrar_uso(r.modelo, r.uso)
        self.registro.evento(
            "modelo",
            fase=fase,
            stop=r.stop_reason,
            uso=r.uso,
            texto=r.texto[:3000],
            ferramentas=[{"nome": c["name"], "entrada": c["input"]} for c in r.chamadas],
        )
        return r

    def _chamar_json(self, fase: str, sistema: str, mensagens: list[dict], esquema: dict) -> dict:
        for _ in range(2):
            r = self._chamar(fase, sistema=sistema, mensagens=mensagens, esquema=esquema)
            try:
                return r.json()
            except (json.JSONDecodeError, ValueError):
                mensagens = mensagens + [
                    {"role": "assistant", "content": r.conteudo_bruto},
                    {"role": "user", "content": "A resposta não veio como JSON válido no formato pedido. Responda de novo só com o JSON."},
                ]
        raise ValueError(f"fase {fase}: resposta fora do formato")

    def _pedir_humano(self, i: Intervencao) -> RespostaHumano:
        t0 = time.time()
        r = self.humano.intervir(i)
        espera = round(time.time() - t0, 2)
        dado = {
            "etapa": i.etapa,
            "tipo": i.tipo,
            "categoria": i.categoria,
            "pergunta": i.texto,
            "resposta": r.texto,
            "aprovado": r.aprovado,
            "parar": r.parar,
            "espera_s": espera,
        }
        self.registro.evento("intervencao", **dado)
        self.quadro["intervencoes"] = self.quadro["intervencoes"] + [dado]
        return r

    def _listagem(self, marcar_entradas: bool = False) -> str:
        """O que há na pasta de trabalho, para o Planejador e o Executor. Separa o que as etapas
        anteriores guardaram em pastas ocultas (`.tmp/`): existe, dura até o fim e é para aproveitar."""
        ocultos = self.quadro.dados.get("ocultos_iniciais")
        visiveis, trabalho = [], []
        for p in sorted(self.pasta.rglob("*")):
            rel = p.relative_to(self.pasta)
            if not p.is_file() or fora_da_listagem(rel, ocultos):
                continue
            if any(x.startswith(".") for x in rel.parts):
                trabalho.append(f"{rel.as_posix()} ({p.stat().st_size} bytes)")
            else:
                visiveis.append(rel.as_posix() + (" [entrada, somente leitura]" if marcar_entradas and self.amb.protegido(p) else ""))
        texto = "\n".join(visiveis) or "(vazia)"
        if trabalho:
            resto = f"\n(e mais {len(trabalho) - 100})" if len(trabalho) > 100 else ""
            texto += (
                "\n\nArquivos de trabalho que esta tarefa já deixou na mesma pasta (não vão na entrega; leia e aproveite em vez de refazer):\n"
                + "\n".join(trabalho[:100]) + resto
            )
        return texto

    def _amostras(self) -> str:
        partes = []
        citado_em = " ".join([self.quadro["pedido"] or "", *self.ext.instrucoes.values(), *self.ext.formatos.values()])
        for p in _arquivos(self.pasta)[:20]:
            rel = p.relative_to(self.pasta).as_posix()
            try:
                linhas = p.read_text(encoding="utf-8").splitlines()
            except UnicodeDecodeError:
                partes.append(f"### {rel}\n(binário)")
                continue
            # um arquivo que o pedido ou o projeto cita pode ser o que define a entrega: vai inteiro, até um limite
            n = 60
            if p.name in citado_em:
                total = 0
                for n, linha in enumerate(linhas, 1):
                    total += len(linha) + 1
                    if total > 12000:
                        break
                n = max(n, 60)
            amostra = "\n".join(linhas[:n])
            extra = f"\n[... mais {len(linhas) - n} linhas]" if len(linhas) > n else ""
            partes.append(f"### {rel} ({len(linhas)} linhas)\n```\n{amostra}{extra}\n```")
        return "\n\n".join(partes) or "(pasta de trabalho vazia)"

    # ======================================================================
    def _briefing(self) -> None:
        self.quadro["fase"] = "briefing"
        msg = f"Pedido do humano:\n{self.quadro['pedido']}\n\nArquivos de entrada (somente leitura):\n{self._amostras()}"
        b = self._chamar_json("briefing", sistema("briefing", self.ext), [{"role": "user", "content": msg}], ESQUEMA_BRIEFING)
        # o formato que o projeto declara vale como está: se o Briefing o reescreveu, volta ao declarado
        if self.ext.formatos:
            proprios = [f for f in b.get("formatos_de_saida") or [] if Path(f["arquivo"].replace("\\", "/")).as_posix() not in self.ext.formatos]
            b["formatos_de_saida"] = [{"arquivo": a, "formato": f, "origem": "projeto"} for a, f in self.ext.formatos.items()] + proprios
        para_humano, viram_suposicao = self.porteiro.triar_perguntas(b.get("perguntas", []))
        for s in b.get("suposicoes", []):
            self.quadro.adicionar_suposicao(s["tema"], s["texto"], "briefing")
        for p in viram_suposicao:
            self.registro.evento("pergunta_evitada", pergunta=p["pergunta"], categoria=p["categoria"], recomendacao=p["recomendacao"])
            self.quadro.adicionar_suposicao(p["pergunta"], p["recomendacao"], "briefing (pergunta resolvida sem o humano)")
        respostas = []
        for p in para_humano:
            r = self._pedir_humano(
                Intervencao("pergunta", p["categoria"], None, f"{p['pergunta']}\n(Por que importa: {p['por_que_importa']})", p["recomendacao"])
            )
            respostas.append({"pergunta": p["pergunta"], "resposta": r.texto})
            self.quadro.adicionar_decisao(f"{p['pergunta']} -> {r.texto}", "humano")
        self.quadro.dados["respostas_humano"] = respostas
        self.quadro["briefing"] = b

    # ======================================================================
    def _planejar(self, motivo_replanejamento: str = "") -> bool:
        self.quadro["fase"] = "planejamento"
        feitas = []
        if self.quadro["plano"]:
            feitas = [e for e in self.quadro["plano"]["etapas"] if self.quadro["etapas"].get(e["id"], {}).get("status") == "feita"]
        msg = (
            f"Briefing:\n{json.dumps(self.quadro['briefing'], ensure_ascii=False, indent=2)}\n\n"
            f"Respostas do humano: {json.dumps(self.quadro['respostas_humano'], ensure_ascii=False)}\n\n"
            f"{self.quadro.resumo_para_modelo()}\n\nArquivos na pasta de trabalho:\n"
            + self._listagem()
            + self._teto_para_o_plano()
            + f"\n\nAmbiente do Executor: Python {sys.version_info.major}.{sys.version_info.minor}, sem rede. "
            f"Pacotes instalados (o que não está aqui não existe e não dá para instalar): {pacotes_instalados()}"
        )
        if motivo_replanejamento:
            msg += (
                f"\n\nREPLANEJAMENTO. Motivo: {motivo_replanejamento}\n"
                f"Etapas já feitas e verificadas (continuam valendo, não as repita e não reuse os ids): "
                f"{json.dumps([e['id'] for e in feitas])}. Planeje só o que falta; pode depender das feitas."
            )
        mensagens = [{"role": "user", "content": msg}]
        guardado: dict | None = None  # plano válido, mas grande demais, devolvido uma vez para enxugar
        for tentativa in range(3):
            r = self._chamar("planejador", sistema=sistema("planejador", self.ext), mensagens=mensagens, esquema=esquema_plano(self.ferramentas_de_etapa))
            try:
                plano = r.json()
            except (json.JSONDecodeError, ValueError):
                plano = {}
            novo = {"etapas": feitas + list(plano.get("etapas") or []), "suposicoes": plano.get("suposicoes", [])}
            erros = validar_plano(novo, self.ferramentas_de_etapa, tuple(self.ext.verificacoes)) if plano else ["resposta não é um JSON de plano"]
            self.registro.evento("plano", tentativa=tentativa + 1, valido=not erros, erros=erros, plano=plano)
            if not erros:
                excessos = excessos_do_plano(plano, (self.quadro["briefing"] or {}).get("entrega_e_codigo", True)) if guardado is None else []
                if not excessos:
                    return self._adotar_plano(novo)
                guardado = novo
                self.registro.evento("plano_grande_demais", excessos=excessos)
                mensagens = mensagens + [
                    {"role": "assistant", "content": r.conteudo_bruto},
                    {"role": "user", "content": "O plano está no formato certo, mas é maior que a tarefa:\n- " + "\n- ".join(excessos) + "\nMande o plano completo, enxuto. Se algum desses pontos for mesmo necessário, mantenha-o."},
                ]
                continue
            mensagens = mensagens + [
                {"role": "assistant", "content": r.conteudo_bruto},
                {"role": "user", "content": "Plano recusado por estar fora do formato obrigatório:\n- " + "\n- ".join(erros) + "\nCorrija e mande o plano completo."},
            ]
        # enxugar é melhoria, não condição: se as respostas seguintes vieram quebradas, vale o plano válido
        return self._adotar_plano(guardado) if guardado else False

    def _adotar_plano(self, novo: dict) -> bool:
        for s in novo["suposicoes"]:
            self.quadro.adicionar_suposicao(s["tema"], s["texto"], "planejador")
        for e in novo["etapas"]:
            info = self.quadro.etapa(e["id"])
            if info["status"] != "feita":
                info.update(status="pendente", tentativas=0, evidencia=None)
        self.quadro["plano"] = novo
        return True

    def _teto_para_o_plano(self) -> str:
        lim = self.limites
        tetos = []
        if lim.custo_max_usd is not None:
            tetos.append(f"US$ {lim.custo_max_usd:.2f} de custo (já gastos US$ {self.orc.custo_usd:.2f})")
        if lim.tempo_max_s is not None:
            tetos.append(f"{lim.tempo_max_s / 60:.0f} minutos (já usados {self.orc.tempo_decorrido / 60:.0f})")
        if not tetos:
            return ""
        return (
            f"\n\nTeto desta rodada: {' e '.join(tetos)}. {lim.reserva_final:.0%} fica reservado para as etapas com final true e a revisão: "
            "quando o resto acaba, as outras etapas pendentes são cortadas. Ponha primeiro o que mais importa e marque como final só o que fecha a entrega."
        )

    # ======================================================================
    # reserva do teto: o fim da entrega não disputa dinheiro com o meio
    def _reserva_atingida(self) -> str | None:
        """Motivo para parar o trabalho comum, ou None. Só vale depois que alguma etapa ficou pronta:
        antes disso não há o que fechar, e o teto inteiro serve para conseguir a primeira."""
        if not any(i.get("status") == "feita" for i in self.quadro["etapas"].values()):
            return None
        return self.orc.na_reserva()

    def _entrar_em_fechamento(self, motivo: str, falhou: str | None = None) -> None:
        """Corta as etapas comuns que faltam. As finais rodam com o que existe, depois vem a revisão.
        falhou: uma etapa que não saiu e que não vale replanejar com o que sobrou do teto."""
        etapas = self.quadro["plano"]["etapas"]
        externas = self._etapas_externas(etapas)
        cortadas = [
            e["id"] for e in etapas
            if e["id"] == falhou or not e.get("final") and e["id"] not in externas and self.quadro.etapa(e["id"])["status"] in ("pendente", "falhou")
        ]
        if not cortadas:
            return
        for i in cortadas:
            self.quadro.etapa(i)["status"] = "cortada"
        self._fechamento(motivo)["cortadas"] += cortadas
        self.quadro.salvar()
        self.registro.evento("fechamento", motivo=motivo, cortadas=cortadas)

    def _fechamento(self, motivo: str) -> dict:
        return self.quadro.dados.setdefault("fechamento", {"motivo": motivo, "cortadas": [], "interrompidas": []})

    def _cortadas(self) -> list[dict]:
        ids = (self.quadro.dados.get("fechamento") or {}).get("cortadas", [])
        return [e for e in (self.quadro["plano"] or {}).get("etapas", []) if e["id"] in ids]

    def _reabrir_cortadas(self) -> None:
        """Retomar com mais orçamento: as cortadas voltam à fila, e o que foi fechado sem elas refaz."""
        fechamento = self.quadro.dados.pop("fechamento", None)
        if not fechamento:
            return
        reabertas = set(fechamento["interrompidas"]) | {i for i, info in self.quadro["etapas"].items() if info.get("status") == "cortada"}
        for e in self.quadro["plano"]["etapas"]:
            if e.get("final") and not e.get("correcao"):
                reabertas.add(e["id"])
        for i in reabertas:
            self.quadro.etapa(i).update(status="pendente", tentativas=0, evidencia=None)
        self.quadro.salvar()

    # ======================================================================
    def _etapas_externas(self, etapas: list[dict]) -> set[str]:
        """Etapas que alcançam terceiros (travas fixas ou ferramentas de extensão com efeito externo)
        e as que dependem delas. Rodam depois da revisão."""
        externas_ferr = set(TRAVAS_FIXAS) | {n for n, f in self.ext.ferramentas.items() if f.efeito == "externo"}
        ids = {e["id"] for e in etapas if externas_ferr & set(e.get("ferramentas", []))}
        mudou = True
        while mudou:
            mudou = False
            for e in etapas:
                if e["id"] not in ids and ids & set(e.get("depende_de", [])):
                    ids.add(e["id"])
                    mudou = True
        return ids

    def _executar_plano(self, so_internas: bool = False) -> tuple[str, str] | None:
        """Roda as etapas pendentes. Devolve (status, motivo) se o laço precisa parar.
        so_internas: deixa para depois as etapas que alcançam terceiros."""
        while True:
            plano = self.quadro["plano"]
            ordem = ordem_topologica(plano["etapas"]) or []
            por_id = {e["id"]: e for e in plano["etapas"]}
            adiadas = self._etapas_externas(plano["etapas"]) if so_internas else set()
            st = lambda i: self.quadro["etapas"].get(i, {}).get("status", "pendente")  # noqa: E731
            motivo = self._reserva_atingida()
            if motivo:
                self._entrar_em_fechamento(motivo)
            proxima = next(
                (
                    por_id[i]
                    for i in ordem
                    if i not in adiadas and st(i) == "pendente" and all(st(d) in ("feita", "cortada") for d in por_id[i].get("depende_de", []))
                ),
                None,
            )
            if proxima is None:
                return None
            self.quadro["fase"] = f"execucao:{proxima['id']}"
            resultado, detalhe = self._rodar_etapa(proxima)
            if resultado == "feita":
                continue
            if resultado == "reserva":
                continue  # a volta do laço corta o que falta e segue para as etapas finais
            if resultado == "parar":
                return ("parado_pelo_humano", detalhe)
            motivo = self._reserva_atingida()
            if motivo:
                # um plano novo gastaria a reserva: a etapa que não saiu fica declarada como cortada
                self._entrar_em_fechamento(motivo, falhou=proxima["id"])
                continue
            # replanejar (pedido do executor ou tentativas esgotadas)
            if self.quadro["replanejamentos"] < self.limites.replanejamentos:
                self.quadro["replanejamentos"] = self.quadro["replanejamentos"] + 1
                self.registro.evento("replanejamento", motivo=detalhe, numero=self.quadro["replanejamentos"])
                self._descartar_pendentes()
                if not self._planejar(detalhe):
                    return ("plano_invalido", "replanejamento sem plano válido")
                continue
            r = self.caixa._sinal_para_humano(
                "falha_repetida",
                proxima,
                f"a etapa continua falhando depois das tentativas e de {self.limites.replanejamentos} replanejamentos: {detalhe[-800:]}",
                "dar uma instrução ou mandar parar",
            )
            if r.controle == "parar":
                return ("parado_pelo_humano", r.texto)
            self._descartar_pendentes()
            if not self._planejar(f"{detalhe}\nInstrução do humano: {r.texto}"):
                return ("plano_invalido", "replanejamento sem plano válido")

    def _descartar_pendentes(self) -> None:
        plano = self.quadro["plano"]
        manter = [e for e in plano["etapas"] if self.quadro["etapas"].get(e["id"], {}).get("status") == "feita"]
        descartadas = [e["id"] for e in plano["etapas"] if e not in manter]
        for i in descartadas:
            self.quadro["etapas"][i]["status"] = "descartada"
        self.quadro["plano"] = {"etapas": manter, "suposicoes": plano.get("suposicoes", [])}

    def _rodar_etapa(self, etapa: dict) -> tuple[str, str]:
        e = self.quadro.etapa(etapa["id"])
        self.caixa.nova_etapa()
        feedback = ""
        while e["tentativas"] < self.limites.tentativas_por_etapa:
            e["tentativas"] += 1
            self.quadro.salvar()
            self._etapa_comum = not etapa.get("final") and etapa["id"] not in self._etapas_externas(self.quadro["plano"]["etapas"])
            try:
                controle, texto = self._executor(etapa, feedback, e["tentativas"])
            except ReservaAtingida as interrompida:
                e["tentativas"] -= 1  # interrompida não é o mesmo que tentada e reprovada
                # verificar não custa: o que já foi escrito pode bastar, e aí não se perde. Mas o Executor
                # não a deu por concluída, e uma verificação fraca passaria: a entrega diz isso
                if self._verificar_etapa(etapa).passou:
                    self._fechamento(str(interrompida))["interrompidas"].append(etapa["id"])
                    self._marcar_feita(etapa)
                    return ("feita", "")
                self.quadro.salvar()
                return ("reserva", str(interrompida))
            finally:
                self._etapa_comum = False
            if controle == "parar":
                return ("parar", texto)
            if controle == "replanejar":
                return ("replanejar", f"o executor pediu replanejamento na etapa {etapa['id']}: {texto}")
            ev = self._verificar_etapa(etapa)
            if ev.passou:
                self._marcar_feita(etapa)
                return ("feita", "")
            vezes = self.orc.registrar_falha(etapa["id"], ev.saida + ev.motivo)
            if vezes >= self.limites.repeticoes_para_sinal:
                self.quadro.salvar()
                return ("replanejar", f"a verificação da etapa {etapa['id']} falhou {vezes} vezes do mesmo jeito: {ev.motivo}\n{ev.saida[-1500:]}")
            if e["tentativas"] == 1:
                feedback = f"A verificação falhou ({ev.motivo}). Corrija com um ajuste.\nSaída:\n{ev.saida[-3000:]}"
            else:
                feedback = f"A verificação falhou de novo ({ev.motivo}). Não repita o mesmo caminho: tente uma abordagem diferente.\nSaída:\n{ev.saida[-3000:]}"
        e["status"] = "falhou"
        self.quadro.salvar()
        return ("replanejar", f"a etapa {etapa['id']} falhou {self.limites.tentativas_por_etapa} vezes. Última evidência: {e['evidencia']['motivo']}\n{e['evidencia']['saida'][-1500:]}")

    def _verificar_etapa(self, etapa: dict) -> Evidencia:
        e = self.quadro.etapa(etapa["id"])
        ev = self.verificador.verificar(etapa["verificacao"])
        self.registro.evento("verificacao", etapa=etapa["id"], tentativa=e["tentativas"], **ev.como_dict())
        e["evidencia"] = ev.como_dict()
        return ev

    def _marcar_feita(self, etapa: dict) -> None:
        e = self.quadro.etapa(etapa["id"])
        e["status"] = "feita"
        e["arquivos_criados"] = self._guardar_criados()
        self.quadro.salvar()

    def _executor(self, etapa: dict, feedback: str, tentativa: int) -> tuple[str, str]:
        cortadas = self._cortadas()
        texto = (
            f"{self.quadro.resumo_para_modelo(etapa['id'])}\n\n"
            f"ETAPA {etapa['id']}: {etapa['descricao']}\nCritério: {etapa['criterio']}\n"
            f"Verificação que o Verificador vai rodar: `{etapa['verificacao']}`\n"
            f"Tentativa {tentativa} de {self.limites.tentativas_por_etapa}.\n"
            + (f"\n{feedback}\n" if feedback else "")
            + (
                "\nO teto da rodada cortou estas etapas: " + "; ".join(f"{c['id']}: {c['descricao'][:200]}" for c in cortadas)
                + ". Feche a entrega com o que existe na pasta e diga nela, com clareza, o que ficou de fora. Não tente refazer o que foi cortado.\n"
                if cortadas else ""
            )
            + f"\nArquivos na pasta de trabalho:\n{self._listagem(marcar_entradas=True)}"
        )
        mensagens: list[dict] = [{"role": "user", "content": texto}]
        ferramentas = self.caixa.definicoes(etapa.get("ferramentas", []))
        ultimas: list[str] = []
        ultimo_texto = ""
        for _ in range(self.limites.turnos_por_tentativa):
            r = self._chamar("executor", sistema=sistema("executor", self.ext), mensagens=mensagens, ferramentas=ferramentas)
            mensagens.append({"role": "assistant", "content": r.conteudo_bruto})
            ultimo_texto = r.texto or ultimo_texto
            if not r.chamadas:
                if r.stop_reason == "max_tokens":
                    mensagens.append({"role": "user", "content": "A resposta foi cortada pelo limite de tamanho. Continue, em partes menores."})
                    continue
                return ("concluir", ultimo_texto)
            resultados = []
            controle: str | None = None
            for c in r.chamadas:
                assinatura = c["name"] + json.dumps(c["input"], sort_keys=True, ensure_ascii=False)
                ultimas = (ultimas + [assinatura])[-3:]
                if controle in ("parar", "replanejar"):
                    res = ResultadoFerramenta("não executado: a etapa foi encerrada", erro=True)
                elif c.get("erro_entrada"):
                    res = ResultadoFerramenta(f"entrada inválida ({c['erro_entrada']}); mande a chamada de novo, completa", erro=True)
                else:
                    res = self.caixa.executar(c["name"], c["input"], etapa)
                    if len(ultimas) == 3 and len(set(ultimas)) == 1:
                        res = ResultadoFerramenta(res.texto + "\n\nATENÇÃO: você repetiu a mesma chamada 3 vezes. Mude de abordagem.", res.erro, res.controle)
                        self.registro.evento("repeticao", etapa=etapa["id"], ferramenta=c["name"])
                if res.controle and (controle is None or res.controle in ("parar", "replanejar")):
                    controle = res.controle
                bloco = {"type": "tool_result", "tool_use_id": c["id"], "content": res.texto}
                if res.erro:
                    bloco["is_error"] = True
                resultados.append(bloco)
            mensagens.append({"role": "user", "content": resultados})
            if controle:
                return (controle, ultimo_texto)
        return ("concluir", "limite de turnos da tentativa atingido")

    # ======================================================================
    def _artefatos(self, limite_total: int = 80000) -> str:
        """Arquivos que a tarefa criou ou mudou, os criados primeiro. Os que continuam iguais ao
        início só são contados: num projeto grande, mostrá-los esconderia a mudança."""
        entradas = set(self.quadro["entradas"])
        hashes = self.quadro.dados.get("hashes_iniciais")  # estados antigos não têm: mostra tudo
        novos, alterados, iguais = [], [], 0
        for p in _arquivos(self.pasta):
            if str(p) in entradas:
                continue
            if hashes is not None and str(p) in hashes:
                if hashes[str(p)] == _hash(p):
                    iguais += 1
                else:
                    alterados.append(p)
            else:
                novos.append(p)
        partes, total = [], 0
        for p, rotulo in [(x, "novo") for x in novos] + [(x, "alterado") for x in alterados]:
            try:
                conteudo = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                partes.append(f"### {p.relative_to(self.pasta).as_posix()} ({rotulo}, binário)")
                continue
            conteudo = conteudo[:10000]
            if total + len(conteudo) > limite_total:
                partes.append(f"### {p.relative_to(self.pasta).as_posix()} ({rotulo}, omitido por tamanho)")
                continue
            total += len(conteudo)
            partes.append(f"### {p.relative_to(self.pasta).as_posix()} ({rotulo})\n```\n{conteudo}\n```")
        if iguais:
            partes.append(f"({iguais} arquivos do projeto continuam iguais ao início e não são mostrados)")
        return "\n\n".join(partes) or "(nenhum arquivo criado ou alterado)"

    def _externas_pendentes(self) -> str:
        plano = self.quadro["plano"]
        ids = self._etapas_externas(plano["etapas"])
        pend = [e for e in plano["etapas"] if e["id"] in ids and self.quadro["etapas"].get(e["id"], {}).get("status") == "pendente"]
        if not pend:
            return ""
        return (
            "\n\nEtapas que alcançam terceiros e rodam DEPOIS desta revisão (o que você aprovar é o que vai sair): "
            + "; ".join(f"{e['id']}: {e['descricao']}" for e in pend)
        )

    def _revisar(self) -> tuple[str, str] | None:
        for rodada in range(1, self.limites.rodadas_revisao + 1):
            self.quadro["fase"] = f"revisao:{rodada}"
            prova = self._regressao(f"prova_para_revisao:{rodada}")
            evid = {
                "rodou_em": prova["quando"],
                "impressao_digital_dos_arquivos": prova["impressao_digital"],
                "observacao": "o sistema rodou estes comandos agora, sobre os arquivos exatamente como aparecem acima",
                "verificacoes": [{k: i[k] for k in ("etapa", "comando", "passou", "saida", "repostos") if k in i} for i in prova["verificacoes"]],
            }
            b = self.quadro["briefing"]
            msg = (
                f"Objetivo: {b['objetivo']}\nPedido original: {self.quadro['pedido']}\n"
                f"Definição de pronto:\n- " + "\n- ".join(b["definicao_de_pronto"]) + "\n\n"
                + (f"Formatos de saída exigidos:\n{self.quadro.formatos_de_saida()}\n\n" if self.quadro.formatos_de_saida() else "")
                + (
                    "Etapas que o teto da rodada cortou (o sistema já as declara na entrega; não as aponte como problema, mas aponte se o texto entregue fingir que foram feitas):\n- "
                    + "\n- ".join(f"{c['id']}: {c['descricao']}" for c in self._cortadas()) + "\n\n"
                    if self._cortadas() else ""
                )
                + f"Suposições registradas:\n" + "\n".join(f"- [{s['tema']}] {s['texto']}" for s in self.quadro["suposicoes"]) + "\n\n"
                f"Ações que pediram aprovação e o resultado:\n"
                + json.dumps([{"etapa": i["etapa"], "pergunta": i["pergunta"][:200], "aprovado": i["aprovado"]} for i in self.quadro["intervencoes"] if i["tipo"] == "aprovacao"], ensure_ascii=False)
                + f"\n\nEntradas (amostra):\n{self._amostras_entradas()}\n\nEntrega (arquivos criados ou alterados pela tarefa):\n{self._artefatos()}\n\n"
                f"Evidência dos testes, executada agora no estado atual:\n{json.dumps(evid, ensure_ascii=False)[:20000]}"
                + self._externas_pendentes()
            )
            rev = self._chamar_json("revisor", sistema("revisor", self.ext), [{"role": "user", "content": msg}], ESQUEMA_REVISAO)
            self.quadro["revisoes"] = self.quadro["revisoes"] + [rev]
            relevantes = [p for p in rev.get("problemas", []) if p.get("gravidade") in ("alta", "media")]
            if not relevantes:
                return None
            if rodada == self.limites.rodadas_revisao:
                return None  # problemas que sobraram vão para a entrega como pendências
            for n, p in enumerate(relevantes, 1):
                verif = p.get("verificacao") or "pytest"
                if comando_de_verificacao_valido(verif, tuple(self.ext.verificacoes)):
                    verif = "pytest"
                eid = f"rev{rodada}_{n}"
                while eid in self.quadro["etapas"]:  # ao retomar, as correções da rodada anterior já usaram estes ids
                    eid += "b"
                etapa = {
                    "id": eid,
                    "descricao": f"Correção pedida pelo Revisor: {p['correcao']}",
                    "criterio": p["descricao"] + " está corrigido",
                    "verificacao": verif,
                    "depende_de": [],
                    "ferramentas": FERRAMENTAS_CORRECAO,
                    "correcao": True,
                    "final": True,  # corrigir faz parte de fechar a entrega: usa a reserva do teto
                }
                self.quadro["plano"]["etapas"].append(etapa)
                self.quadro.etapa(etapa["id"])
            self.quadro.salvar()
            status = self._executar_plano(so_internas=True)
            if status:
                return status
        return None

    def _pendencias_da_revisao(self) -> list[dict]:
        return [p for p in (self.quadro["revisoes"][-1:] or [{}])[0].get("problemas", []) if p.get("gravidade") in ("alta", "media")]

    def _segurar_externas_se_ha_pendencias(self) -> None:
        """Se a última revisão deixou problemas relevantes, ou o teto cortou ou interrompeu etapas, as etapas que alcançam terceiros não rodam:
        mandar, publicar ou propor uma entrega que o Revisor reprovou não tem volta. Ficam como
        adiadas, a entrega diz quais são, e retomar depois de corrigir as roda."""
        pendencias = self._pendencias_da_revisao()
        if not pendencias and not self.quadro.dados.get("fechamento"):  # cortada ou interrompida: a entrega não está inteira
            return
        plano = self.quadro["plano"]
        ids = self._etapas_externas(plano["etapas"])
        adiadas = []
        for e in plano["etapas"]:
            info = self.quadro["etapas"].get(e["id"], {})
            if e["id"] in ids and info.get("status", "pendente") == "pendente":
                self.quadro.etapa(e["id"])["status"] = "adiada"
                adiadas.append(e["id"])
        if adiadas:
            self.quadro.dados["externas_adiadas"] = adiadas
            self.quadro.salvar()
            self.registro.evento("externas_adiadas", etapas=adiadas, pendencias=[p.get("descricao", "")[:200] for p in pendencias])

    def _amostras_entradas(self) -> str:
        partes = []
        for caminho in self.quadro["entradas"][:10]:
            p = Path(caminho)
            try:
                partes.append(f"### {p.name}\n```\n" + "\n".join(p.read_text(encoding="utf-8").splitlines()[:80]) + "\n```")
            except (UnicodeDecodeError, FileNotFoundError):
                continue
        return "\n".join(partes)

    def _guardar_criados(self) -> dict[str, str]:
        """Copia para a pasta de estado os arquivos que a tarefa criou até aqui. Se uma etapa posterior
        tirar um teste do lugar, a prova ainda consegue rodar o mesmo teste sobre o código final."""
        iniciais = self.quadro.dados.get("hashes_iniciais")
        if iniciais is None:
            return {}
        copias = self.estado / "copias"
        copias.mkdir(exist_ok=True)
        criados = {}
        for p in _arquivos(self.pasta):
            if str(p) in iniciais:
                continue
            h = _hash(p)
            if not (copias / h).exists():
                shutil.copyfile(p, copias / h)
            criados[p.relative_to(self.pasta).as_posix()] = h
        return criados

    def _repor(self, etapa: dict) -> tuple[list[str], list[Path]]:
        """Se o comando da etapa cita um arquivo criado pela tarefa que saiu do lugar, repõe os que
        faltam. Nunca sobrescreve. Devolve o que repôs e o que precisa ser retirado depois."""
        criados = self.quadro.etapa(etapa["id"]).get("arquivos_criados") or {}
        try:
            citados = {Path(t.split("::")[0]).as_posix() for t in shlex.split(etapa["verificacao"])[1:]}
        except ValueError:
            return [], []
        if not any(c in criados and not (self.pasta / c).exists() for c in citados):
            return [], []
        repostos, retirar = [], []
        for rel, h in criados.items():
            destino = self.amb.dentro(rel)
            copia = self.estado / "copias" / h
            if destino is None or destino.exists() or not copia.is_file():
                continue
            novas = [d for d in destino.parents if not d.exists()]
            try:
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(copia, destino)
            except OSError:
                continue
            retirar.append(novas[-1] if novas else destino)
            repostos.append(rel)
        return repostos, retirar

    def _regressao(self, momento: str) -> dict:
        """Roda de novo as verificações de todas as etapas feitas, no estado atual dos arquivos, e
        devolve a prova: quando rodou, sobre qual impressão digital dos arquivos, e o resultado de cada
        comando. É o que o Revisor vê e o que vai para a entrega: uma evidência antiga, de antes de uma
        etapa posterior mudar os arquivos, não prova nada sobre o estado entregue."""
        itens = []
        for etapa in self.quadro["plano"]["etapas"]:
            if self.quadro["etapas"].get(etapa["id"], {}).get("status") != "feita":
                continue
            repostos, retirar = self._repor(etapa)
            try:
                ev = self.verificador.verificar(etapa["verificacao"])
            finally:
                for p in retirar:  # o estado entregue volta a ser o que era
                    if p.is_dir():
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        p.unlink(missing_ok=True)
            self.registro.evento(momento, etapa=etapa["id"], repostos=repostos, **ev.como_dict())
            item = {"etapa": etapa["id"], "comando": ev.comando, "passou": ev.passou, "motivo": ev.motivo,
                    "resumo": resumo_da_saida(ev.saida), "saida": ev.saida[-2500:]}
            if repostos:
                item["repostos"] = repostos
                item["resumo"] += f" (arquivos que saíram da pasta, repostos só para rodar: {', '.join(repostos[:5])})"
            itens.append(item)
        prova = {
            "momento": momento,
            "quando": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "impressao_digital": impressao_digital(self.pasta),
            "verificacoes": itens,
        }
        self.registro.evento("prova", **{k: v for k, v in prova.items() if k != "verificacoes"},
                             resultados=[{k: i[k] for k in ("etapa", "comando", "passou", "resumo")} for i in itens])
        return prova

    def _verificacao_final(self) -> Resultado:
        """Regressão: todas as verificações das etapas feitas rodam de novo no estado final."""
        self.quadro["fase"] = "verificacao_final"
        prova = self._regressao("verificacao_final")
        self.quadro.dados["prova_final"] = {**prova, "verificacoes": [{k: v for k, v in i.items() if k != "saida"} for i in prova["verificacoes"]]}
        self.quadro.salvar()
        falhas = [f"{i['etapa']}: {i['motivo']}" for i in prova["verificacoes"] if not i["passou"]]
        pendentes_revisao = self._pendencias_da_revisao()
        adiadas = self.quadro.dados.get("externas_adiadas") or []
        cortadas = [c["id"] for c in self._cortadas()]
        interrompidas = (self.quadro.dados.get("fechamento") or {}).get("interrompidas", [])
        if falhas or pendentes_revisao or cortadas or interrompidas:
            motivo = "; ".join(
                ([f"o teto cortou as etapas {', '.join(cortadas)}: {self.quadro['fechamento']['motivo']}"] if cortadas else [])
                + ([f"o teto interrompeu {', '.join(interrompidas)} antes de o Executor concluir; a verificação passou"] if interrompidas else [])
                + falhas + [f"revisor: {p['descricao']}" for p in pendentes_revisao]
                + ([f"ações externas não executadas por causa disso: {', '.join(adiadas)}"] if adiadas else [])
            )
            return self._fechar("entregue_com_pendencias", motivo)
        return self._fechar("entregue", "todas as verificações passaram no estado final e o Revisor não deixou pendências relevantes")

    # ======================================================================
    def _fechar(self, status: str, motivo: str) -> Resultado:
        q = self.quadro
        q.dados["status_final"] = {"status": status, "motivo": motivo}
        q.salvar()
        self.registro.evento("fim", status=status, motivo=motivo, orcamento=self.orc.resumo())
        linhas = [f"# Entrega\n\n**Status:** {status}\n\n**Motivo:** {motivo}\n"]
        b = q["briefing"] or {}
        if b.get("objetivo"):
            linhas.append(f"**Objetivo:** {b['objetivo']}\n")
        linhas.append("## Etapas e evidência\n")
        for e in (q["plano"] or {}).get("etapas", []):
            info = q["etapas"].get(e["id"], {})
            ev = info.get("evidencia") or {}
            linhas.append(f"- **{e['id']}** ({info.get('status', 'pendente')}, {info.get('tentativas', 0)} tentativa(s)): {e['descricao']}  \n  verificação: `{e['verificacao']}` -> {'passou' if ev.get('passou') else 'não passou'}")
        prova = q.dados.get("prova_final")
        if prova:
            linhas.append(f"\n## Prova da verificação final\n\nRodou em {prova['quando']}, sobre os arquivos com impressão digital `{prova['impressao_digital']}` (SHA-256 de caminhos e conteúdos da pasta de trabalho).\n")
            linhas += [f"- `{i['comando']}` ({i['etapa']}): {'passou' if i['passou'] else 'NÃO passou'} — {i['resumo']}" for i in prova["verificacoes"]] or ["- nenhuma etapa feita para verificar"]
        linhas.append("\n## Suposições (escolhas feitas sem perguntar)\n")
        linhas += [f"- [{s['tema']}] {s['texto']} _(origem: {s['origem']})_" for s in q["suposicoes"]] or ["- nenhuma"]
        linhas.append("\n## Intervenções do humano\n")
        linhas += [f"- [{i['categoria']}] etapa {i['etapa'] or 'briefing'}: {i['pergunta'][:200]} -> {i['resposta']}" for i in q["intervencoes"]] or ["- nenhuma"]
        adiadas = q.dados.get("externas_adiadas") or []
        if adiadas:
            por_id = {e["id"]: e for e in (q["plano"] or {}).get("etapas", [])}
            porque = "o Revisor deixou pendências" if self._pendencias_da_revisao() else "o teto não deixou a entrega inteira"
            linhas.append(f"\n## Ações externas não executadas ({porque})\n")
            linhas += [f"- etapa {i}: {por_id.get(i, {}).get('descricao', '')[:200]}" for i in adiadas]
            linhas.append("\nCorrija as pendências e retome: as etapas adiadas voltam a pedir aprovação.")
        if self._cortadas():
            linhas.append(f"\n## Etapas que o teto cortou\n\n{q['fechamento']['motivo']}.\n")
            linhas += [f"- {c['id']}: {c['descricao'][:300]}" for c in self._cortadas()]
            linhas.append("\nRetome com um teto maior: elas voltam à fila, e as etapas finais são refeitas com elas.")
        negadas = [i for i in q["intervencoes"] if i["tipo"] == "aprovacao" and not i["aprovado"]]
        if negadas:
            linhas.append("\n## Ações negadas pelo humano (rascunho guardado, pode ser aprovado depois)\n")
            linhas += [f"- etapa {i['etapa']}: {i['pergunta'][:200]} (rascunho em `rascunhos/`)" for i in negadas]
        if q["sinais"]:
            linhas.append("\n## Sinais de alerta registrados\n")
            linhas += [f"- {s['tipo']} (etapa {s['etapa']}): {s['descricao'][:200]}" for s in q["sinais"]]
        if q["revisoes"]:
            ultima = q["revisoes"][-1]
            linhas.append("\n## Última revisão\n")
            linhas.append(f"Aprovado: {ultima.get('aprovado')}")
            linhas += [f"- ({p['gravidade']}) {p['descricao']}" for p in ultima.get("problemas", [])]
        if status not in ("entregue",):
            linhas.append(f"\n## Próximo passo sugerido\n\nRetomar com `agentes retomar --estado {self.estado}` depois de resolver: {motivo}")
        o = self.orc.resumo()
        linhas.append(f"\n## Custo e tempo\n\n{o['chamadas']} chamadas, {o['tokens_entrada']} tokens de entrada, {o['tokens_saida']} de saída, US$ {o['custo_usd']:.4f}, {o['tempo_s']} s.")
        entrega = self.estado / "ENTREGA.md"
        entrega.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        return Resultado(status, motivo, entrega, self.estado, o)
