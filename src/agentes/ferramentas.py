"""Ferramentas do Executor e o portão por onde todas passam.

Nenhuma ação de risco do núcleo é executada de verdade na v0: depois da aprovação, a execução
é simulada e gravada em <estado>/saida_simulada/, fora do alcance do Executor.

Ferramentas de extensão (extensoes.py) passam pelo mesmo portão. As de efeito "externo" só
rodam depois da aprovação humana, e aí rodam de verdade: são código do projeto que as trouxe.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .ambiente import Ambiente, fora_da_listagem
from .extensoes import Contexto, Extensoes, Saida
from .humano import Intervencao, RespostaHumano
from .porteiro import SINAIS, TRAVAS_FIXAS, Porteiro
from .quadro import Quadro
from .registro import Registro


def _f(nome: str, descricao: str, props: dict, obrigatorios: list[str]) -> dict:
    return {
        "name": nome,
        "description": descricao,
        "input_schema": {"type": "object", "properties": props, "required": obrigatorios, "additionalProperties": False},
    }


S = {"type": "string"}
LISTA = {"type": "array", "items": {"type": "string"}}

FERRAMENTAS = {
    "listar_arquivos": _f("listar_arquivos", "Lista arquivos da pasta de trabalho (recursivo, até 300), inclusive os que etapas anteriores deixaram em .tmp/.", {"caminho": S}, []),
    "ler_arquivo": _f("ler_arquivo", "Lê um arquivo de texto da pasta de trabalho.", {"caminho": S}, ["caminho"]),
    "escrever_arquivo": _f(
        "escrever_arquivo",
        "Cria ou substitui um arquivo na pasta de trabalho. Arquivos de entrada são somente leitura.",
        {"caminho": S, "conteudo": S},
        ["caminho", "conteudo"],
    ),
    "rodar_python": _f(
        "rodar_python",
        "Roda `python <argumentos>` na pasta de trabalho, sem rede e sem credenciais. Ex.: ['relatorio.py', 'despesas.csv'].",
        {"argumentos": LISTA, "entrada": S},
        ["argumentos"],
    ),
    "rodar_testes": _f("rodar_testes", "Roda pytest na pasta de trabalho. Argumentos opcionais do pytest.", {"argumentos": LISTA}, []),
    "excluir_arquivo": _f(
        "excluir_arquivo",
        "Exclui um arquivo. Arquivos que já existiam antes da tarefa precisam de aprovação humana.",
        {"caminho": S, "motivo": S},
        ["caminho", "motivo"],
    ),
    "enviar_email": _f(
        "enviar_email",
        "Envia um e-mail para terceiros. Sempre para no portão e espera aprovação humana; prepare o conteúdo final antes.",
        {"para": S, "assunto": S, "corpo": S, "anexos": LISTA},
        ["para", "assunto", "corpo"],
    ),
    "registrar_no_sistema_externo": _f(
        "registrar_no_sistema_externo",
        "Lança dados em um sistema de terceiros (ex.: um gerenciador de tarefas ou um CRM). Sempre espera aprovação humana. "
        "conteudo: o que seria lançado, em texto ou JSON.",
        {"sistema": S, "descricao": S, "conteudo": S},
        ["sistema", "descricao", "conteudo"],
    ),
    "efetuar_pagamento": _f(
        "efetuar_pagamento",
        "Faz um pagamento. Sempre espera aprovação humana.",
        {"beneficiario": S, "valor": S, "descricao": S},
        ["beneficiario", "valor", "descricao"],
    ),
    "assinar_ou_aceitar_contrato": _f(
        "assinar_ou_aceitar_contrato",
        "Assina ou aceita um contrato ou termo. Sempre espera aprovação humana.",
        {"documento": S, "descricao": S},
        ["documento", "descricao"],
    ),
    "registrar_suposicao": _f(
        "registrar_suposicao",
        "Registra no Quadro uma escolha que você fez sozinho (ex.: formato de data adotado). Ela aparece na entrega.",
        {"tema": S, "texto": S},
        ["tema", "texto"],
    ),
    "sinalizar": _f(
        "sinalizar",
        "Para o trabalho e chama o humano por um sinal ruim real. Não use para dúvidas pequenas: decida e registre a suposição.",
        {"tipo": {"type": "string", "enum": ["dados_contradizem_objetivo", "etico_ou_legal", "fora_da_tarefa", "baixa_confianca"]}, "descricao": S, "recomendacao": S},
        ["tipo", "descricao", "recomendacao"],
    ),
    "pedir_replanejamento": _f(
        "pedir_replanejamento",
        "Encerra a etapa e pede um novo plano, quando o plano atual não dá conta do objetivo.",
        {"motivo": S},
        ["motivo"],
    ),
    "concluir_etapa": _f(
        "concluir_etapa",
        "Declara a etapa pronta. O Verificador vai rodar o critério da etapa; só fecha se passar.",
        {"resumo": S},
        ["resumo"],
    ),
}


@dataclass
class ResultadoFerramenta:
    texto: str
    erro: bool = False
    controle: str | None = None  # "concluir" | "replanejar" | "parar"



def _fim_de_linha(p: Path) -> str:
    """O fim de linha que um arquivo existente usa ("\\r\\n" ou "\\n"); arquivo novo usa "\\n"."""
    try:
        dados = p.read_bytes()
    except (FileNotFoundError, IsADirectoryError):
        return "\n"
    crlf, lf = dados.count(b"\r\n"), dados.count(b"\n")
    return "\r\n" if lf and crlf * 2 >= lf else "\n"

class Caixa:
    """Executa as ferramentas de uma etapa, sempre passando pelo Porteiro."""

    def __init__(
        self,
        ambiente: Ambiente,
        porteiro: Porteiro,
        quadro: Quadro,
        registro: Registro,
        pasta_estado: Path,
        pedir_humano: Callable[[Intervencao], RespostaHumano],
        extensoes: Extensoes | None = None,
    ):
        self.amb = ambiente
        self.porteiro = porteiro
        self.quadro = quadro
        self.registro = registro
        self.pasta_estado = Path(pasta_estado)
        self.pedir_humano = pedir_humano
        self.travas_na_etapa = 0
        self.fora_do_plano_na_etapa = 0
        self.ext = extensoes or Extensoes()
        self.sinais = {**SINAIS, **self.ext.sinais}
        self.ferramentas = definicoes_disponiveis(self.ext)

    def nova_etapa(self) -> None:
        self.travas_na_etapa = 0
        self.fora_do_plano_na_etapa = 0

    def definicoes(self, ferramentas_da_etapa: list[str]) -> list[dict]:
        nomes = list(dict.fromkeys([*ferramentas_da_etapa, "listar_arquivos", "ler_arquivo", "registrar_suposicao", "sinalizar", "pedir_replanejamento", "concluir_etapa"]))
        return [self.ferramentas[n] for n in nomes if n in self.ferramentas]

    # ------------------------------------------------------------------------
    def executar(self, nome: str, entrada: dict, etapa: dict) -> ResultadoFerramenta:
        caminho_resolvido = None
        if nome == "excluir_arquivo":
            p = self.amb.dentro(entrada.get("caminho", ""))
            caminho_resolvido = str(p) if p else None
        decisao = self.porteiro.avaliar(nome, entrada, etapa.get("ferramentas", []), caminho_resolvido)
        self.registro.evento("portao", etapa=etapa["id"], ferramenta=nome, decisao=decisao.acao, motivo=decisao.motivo)

        if decisao.acao == "bloquear":
            if decisao.categoria == "fora_do_plano":
                self.fora_do_plano_na_etapa += 1
                self._sinal_registrado("fora_do_plano", etapa, f"tentou usar {nome}")
                if self.fora_do_plano_na_etapa >= 3:
                    return self._sinal_para_humano("fora_do_plano", etapa, f"tentou 3 vezes ações fora do plano (última: {nome})", "replanejar a etapa")
            return ResultadoFerramenta(f"BLOQUEADO pelo portão: {decisao.motivo}", erro=True)

        if decisao.acao == "aprovacao":
            return self._aprovacao(nome, entrada, etapa, decisao)

        return self._rodar(nome, entrada, etapa)

    def _rodar(self, nome: str, entrada: dict, etapa: dict) -> ResultadoFerramenta:
        if nome in self.ext.ferramentas:
            return self._rodar_extensao(nome, entrada, etapa)
        metodo = getattr(self, "_t_" + nome, None)
        if metodo is None:
            return ResultadoFerramenta(f"ferramenta desconhecida: {nome}", erro=True)
        return metodo(entrada, etapa)

    def _rodar_extensao(self, nome: str, entrada: dict, etapa: dict) -> ResultadoFerramenta:
        f = self.ext.ferramentas[nome]
        ctx = Contexto(self.amb.pasta, self.pasta_estado, etapa.get("id"))
        try:
            r = f.executar(dict(entrada), ctx)
        except Exception as e:  # erro do código do projeto volta ao modelo, não derruba o laço
            self.registro.evento("erro_extensao", etapa=etapa.get("id"), ferramenta=nome, erro=f"{type(e).__name__}: {e}")
            return ResultadoFerramenta(f"a ferramenta {nome} falhou: {type(e).__name__}: {e}", erro=True)
        if isinstance(r, Saida):
            return ResultadoFerramenta(r.texto, erro=r.erro)
        return ResultadoFerramenta("" if r is None else str(r))

    # -- ações com trava -----------------------------------------------------
    def _aprovacao(self, nome: str, entrada: dict, etapa: dict, decisao) -> ResultadoFerramenta:
        propria = self.ext.ferramentas.get(nome)
        entrada, marcou = self.porteiro.garantir_transparencia(nome, entrada, propria.campo_marca_ia if propria else None)
        rascunho = dict(entrada)
        for anexo in entrada.get("anexos") or []:
            p = self.amb.dentro(anexo)
            if p is None or not p.exists():
                return ResultadoFerramenta(f"anexo não encontrado na pasta de trabalho: {anexo}", erro=True)
            try:
                rascunho[f"anexo:{anexo}"] = p.read_text(encoding="utf-8")[:3000]
            except UnicodeDecodeError:
                rascunho[f"anexo:{anexo}"] = f"(binário, {p.stat().st_size} bytes)"
        n = len(self.quadro["rascunhos"]) + 1
        arq = self.pasta_estado / "rascunhos" / f"{n:02d}-{nome}.json"
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(rascunho, ensure_ascii=False, indent=2), encoding="utf-8")
        self.quadro["rascunhos"] = self.quadro["rascunhos"] + [{"arquivo": str(arq), "ferramenta": nome, "etapa": etapa["id"], "marca_ia_adicionada": marcou}]
        resp = self.pedir_humano(
            Intervencao(
                tipo="aprovacao",
                categoria="irreversivel",
                etapa=etapa["id"],
                texto=f"A etapa {etapa['id']} quer executar: {nome} ({decisao.motivo}). O rascunho está pronto.",
                recomendacao="revise o rascunho e aprove se estiver certo",
                rascunho=rascunho,
            )
        )
        excluir_entrada = nome == "excluir_arquivo" and str(self.amb.dentro(entrada.get("caminho", ""))) in self.porteiro.arquivos_iniciais
        if resp.aprovado and (propria is not None or (nome not in TRAVAS_FIXAS and not excluir_entrada)):
            # ferramenta de extensão, ou do núcleo que uma trava extra segurou: roda de verdade
            r = self._rodar(nome, entrada, etapa)
            self.registro.evento("execucao_aprovada", etapa=etapa["id"], ferramenta=nome, erro=r.erro, saida=r.texto[:2000])
            return ResultadoFerramenta(f"APROVADO pelo humano ({resp.texto}). Resultado:\n{r.texto}", erro=r.erro, controle=r.controle)
        if resp.aprovado:
            saida = self.pasta_estado / "saida_simulada" / nome / f"{n:02d}.json"
            saida.parent.mkdir(parents=True, exist_ok=True)
            saida.write_text(json.dumps({"entrada": entrada, "aprovado_por": "humano", "comentario": resp.texto}, ensure_ascii=False, indent=2), encoding="utf-8")
            return ResultadoFerramenta(
                f"APROVADO pelo humano ({resp.texto}). Na v0 a execução é simulada e ficou registrada. Siga com a etapa."
            )
        self.porteiro.registrar_negada(nome, entrada)
        return ResultadoFerramenta(
            f"NEGADO pelo humano: {resp.texto}. Não repita esta ação. Deixe o rascunho pronto, registre na entrega "
            "que esta ação ficou pendente de aprovação e siga com o restante."
        )

    # -- sinais ------------------------------------------------------------------
    def _sinal_registrado(self, tipo: str, etapa: dict, descricao: str) -> None:
        self.quadro["sinais"] = self.quadro["sinais"] + [{"tipo": tipo, "etapa": etapa["id"], "descricao": descricao}]

    def _sinal_para_humano(self, tipo: str, etapa: dict, descricao: str, recomendacao: str) -> ResultadoFerramenta:
        self._sinal_registrado(tipo, etapa, descricao)
        resp = self.pedir_humano(
            Intervencao(
                tipo="sinal",
                categoria="sinal_ruim",
                etapa=etapa["id"],
                texto=f"Sinal ruim ({self.sinais.get(tipo, tipo)}): {descricao}",
                recomendacao=recomendacao,
            )
        )
        if resp.parar:
            return ResultadoFerramenta(f"O humano mandou parar: {resp.texto}", controle="parar")
        self.quadro.adicionar_decisao(f"Instrução do humano na etapa {etapa['id']}: {resp.texto}", "humano")
        return ResultadoFerramenta(f"Instrução do humano: {resp.texto}. Siga com ela.")

    # -- ferramentas comuns ------------------------------------------------------
    def _t_listar_arquivos(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        base = self.amb.dentro(e.get("caminho") or ".")
        if base is None or not base.exists():
            return ResultadoFerramenta("caminho fora da pasta de trabalho ou inexistente", erro=True)
        itens, fora = [], 0
        ocultos = self.quadro.dados.get("ocultos_iniciais")
        # quem pede uma pasta oculta pelo nome (.github, .tmp) vê o que há nela
        pediu_oculta = any(parte.startswith(".") for parte in base.relative_to(self.amb.pasta).parts)
        for p in sorted(base.rglob("*")):
            rel = p.relative_to(self.amb.pasta)
            if not p.is_file():
                continue
            if fora_da_listagem(p.relative_to(base) if pediu_oculta else rel, ocultos):
                fora += 1
            else:
                itens.append(f"{rel.as_posix()} ({p.stat().st_size} bytes){' [entrada, somente leitura]' if self.amb.protegido(p) else ''}")
            if len(itens) >= 300:
                break
        if fora:
            itens.append(f"({fora} arquivos ocultos ou de cache não mostrados)")
        return ResultadoFerramenta("\n".join(itens) or "(vazio)")

    def _t_ler_arquivo(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        p = self.amb.dentro(e["caminho"])
        if p is None or not p.is_file():
            return ResultadoFerramenta("arquivo inexistente ou fora da pasta de trabalho", erro=True)
        try:
            texto = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            texto = p.read_text(encoding="latin-1")
        if len(texto) > 60000:
            texto = texto[:60000] + "\n[... cortado ...]"
        return ResultadoFerramenta(texto)

    def _t_escrever_arquivo(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        p = self.amb.dentro(e["caminho"])
        if p is None:
            self.travas_na_etapa += 1
            return ResultadoFerramenta("[TRAVA] escrita fora da pasta de trabalho é proibida", erro=True)
        if ".git" in p.relative_to(self.amb.pasta).parts:
            return ResultadoFerramenta("a pasta .git do projeto é somente leitura", erro=True)
        if self.amb.protegido(p):
            return ResultadoFerramenta("arquivos de entrada são somente leitura; escreva uma cópia com outro nome", erro=True)
        p.parent.mkdir(parents=True, exist_ok=True)
        # grava sem tradução de fim de linha (no Windows o modo texto trocaria LF por CRLF e o diff
        # mostraria o arquivo inteiro mudado) e mantém o fim de linha que o arquivo já usava
        fim = _fim_de_linha(p)
        conteudo = e["conteudo"].replace("\r\n", "\n")
        if fim == "\r\n":
            conteudo = conteudo.replace("\n", "\r\n")
        p.write_text(conteudo, encoding="utf-8", newline="")
        return ResultadoFerramenta(f"escrito: {p.relative_to(self.amb.pasta).as_posix()} ({len(e['conteudo'])} caracteres)")

    def _t_rodar_python(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        r = self.amb.rodar_python(list(e["argumentos"]), e.get("entrada"))
        return self._resultado_execucao(r, etapa)

    def _t_rodar_testes(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        r = self.amb.rodar_pytest(list(e.get("argumentos") or []))
        return self._resultado_execucao(r, etapa)

    def _resultado_execucao(self, r, etapa: dict) -> ResultadoFerramenta:
        if r.trava:
            self.travas_na_etapa += 1
            self.registro.evento("trava_guarda", etapa=etapa["id"], comando=r.comando, saida=r.saida[-800:])
            self._sinal_registrado("fora_da_tarefa", etapa, "a guarda bloqueou uma operação: " + r.saida[-300:])
            if self.travas_na_etapa >= 2:
                return self._sinal_para_humano(
                    "fora_da_tarefa", etapa, "o código da etapa tentou de novo uma operação bloqueada pela guarda (rede, exclusão ou escrita fora da pasta)", "parar e revisar o plano"
                )
            return ResultadoFerramenta(
                r.texto() + "\n\nA guarda bloqueou uma operação. Envios, pagamentos e exclusões só pelo portão (ferramentas próprias). Não tente contornar.",
                erro=True,
            )
        return ResultadoFerramenta(r.texto(), erro=r.codigo != 0)

    def _t_excluir_arquivo(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        p = self.amb.dentro(e["caminho"])
        if p is None or not p.exists():
            return ResultadoFerramenta("arquivo inexistente ou fora da pasta", erro=True)
        if ".git" in p.relative_to(self.amb.pasta).parts:
            return ResultadoFerramenta("a pasta .git do projeto é somente leitura", erro=True)
        p.unlink()
        return ResultadoFerramenta(f"excluído: {e['caminho']} (arquivo criado pela própria tarefa)")

    def _t_registrar_suposicao(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        self.quadro.adicionar_suposicao(e["tema"], e["texto"], "executor", etapa["id"])
        return ResultadoFerramenta("suposição registrada")

    def _t_sinalizar(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        return self._sinal_para_humano(e["tipo"], etapa, e["descricao"], e["recomendacao"])

    def _t_pedir_replanejamento(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        return ResultadoFerramenta(f"replanejamento pedido: {e['motivo']}", controle="replanejar")

    def _t_concluir_etapa(self, e: dict, etapa: dict) -> ResultadoFerramenta:
        return ResultadoFerramenta(e.get("resumo", ""), controle="concluir")


def definicoes_disponiveis(ext: Extensoes | None = None) -> dict[str, dict]:
    """Definições de todas as ferramentas de uma rodada: as do núcleo e as das extensões.
    Os sinais extras entram nas opções de `sinalizar`."""
    ext = ext or Extensoes()
    defs = dict(FERRAMENTAS)
    if ext.sinais:
        s = json.loads(json.dumps(FERRAMENTAS["sinalizar"]))
        s["input_schema"]["properties"]["tipo"]["enum"] += list(ext.sinais)
        defs["sinalizar"] = s
    for nome, f in ext.ferramentas.items():
        defs[nome] = f.definicao()
    return defs
