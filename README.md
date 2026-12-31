# Sistema de agentes que leva o trabalho até o fim

Um sistema de criação agnóstico: serve para qualquer projeto. O que é de cada projeto entra por
uma extensão, sem editar o núcleo. **Para usar no seu projeto, veja [docs/INCORPORAR.md](docs/INCORPORAR.md).**

Um único laço com sete fases (Briefing, Planejador, Orquestrador, Executor, Verificador,
Revisor e Porteiro) sobre uma base comum (Quadro de estado, Registro e Orçamento).
A Avaliação fica fora do laço, em `avaliacao/`. O desenho está no documento
"Sistema de agentes que leva o trabalho até o fim".

O laço só sai por quatro motivos: entrega comprovada por testes, uma decisão que é do
humano, uma trava acionada que o humano encerra, ou orçamento esgotado.

## Como funciona

```
pedido ──► Briefing ──► Planejador ──► [ Executor ──► Verificador ]* ──► Revisor ──► verificação final ──► ENTREGA.md
              │              │                │            │                │
              └──── perguntas de valor/acesso, travas e sinais ruins: só pelo Porteiro ──► humano
Quadro de estado (presente) · Registro (histórico) · Orçamento (tentativas, repetição, custo, tempo)
```

| Peça | Onde | O que faz |
|---|---|---|
| Briefing | `orquestrador._briefing`, `fases.py` | Junta objetivo, restrições e definição de pronto. Só escolha de valor e acesso vão ao humano, todas juntas, antes de começar; o resto vira suposição registrada. |
| Planejador | `orquestrador._planejar`, `plano.py` | Plano em formato obrigatório: cada etapa tem critério testável e um comando de verificação (`pytest` ou `python`). Plano fora do formato é recusado e volta. |
| Orquestrador | `orquestrador.py` | Escolhe a próxima etapa, recupera erros (ajuste, outro caminho, replanejamento) e só para pelos quatro motivos. |
| Executor | `orquestrador._executor`, `ferramentas.py` | Trabalha numa etapa com as ferramentas que ela precisa, em ambiente isolado. |
| Verificador | `verificador.py` | Roda o comando da etapa. Nada fecha sem evidência executada. |
| Revisor | `orquestrador._revisar` | Contexto limpo (vê objetivo, arquivos e evidência, nunca o raciocínio do Executor), rubrica de especialista, evidência obrigatória. Problemas viram etapas de correção. |
| Porteiro | `porteiro.py`, `guarda/sitecustomize.py` | Trava fixa no código para pagamentos, contratos, envios a terceiros e exclusões; sinais de alerta observáveis para o resto. |
| Quadro de estado | `quadro.py` → `<estado>/quadro.json` | Plano, status, suposições, decisões, intervenções. Toda retomada parte dele. |
| Registro | `registro.py` → `<estado>/registro.jsonl` | Um evento por linha, só cresce. |
| Orçamento | `orcamento.py` | Tentativas por etapa, replanejamentos, detector de repetição, custo e tempo. Sem teto de custo por padrão ("o necessário para concluir"). Com teto (`--custo-max`), uma parte fica reservada para fechar a entrega (`--reserva-final`, 25%): quando o resto acaba, as etapas comuns que faltam são cortadas e declaradas, e as etapas finais e a revisão ainda rodam. |

### As travas não dependem do modelo

- As ferramentas de risco (`enviar_email`, `registrar_no_sistema_externo`, `efetuar_pagamento`,
  `assinar_ou_aceitar_contrato`, e `excluir_arquivo` para arquivos que já existiam) sempre param
  no portão com um rascunho e esperam aprovação.
- O código que o Executor roda é isolado pelo sistema operacional, por fora do processo, sem
  precisar de administrador nem de instalar nada. Vale para Python, para código nativo e para os
  filhos: só a pasta de trabalho aceita escrita, o `.git` do projeto fica somente leitura, tudo
  morre quando o script termina e não há credenciais no ambiente. Se o isolamento não puder ser
  montado, nada roda, e o sistema avisa antes de gastar com o modelo. O que muda de um sistema para
  o outro está em [Limites](#limites-conhecidos-da-v0).
- Entradas alteradas por um script voltam ao conteúdo original ao fim da execução.
- Dentro do processo, uma guarda (audit hook do Python) dá a mensagem clara: um script que tente
  enviar e-mail por `smtplib` falha; na segunda tentativa na mesma etapa, vira sinal para o humano.
- As ações de risco do núcleo ainda não acontecem de verdade: depois da aprovação, ela é gravada em
  `<estado>/saida_simulada/`, fora do alcance do Executor. Ferramentas de extensão com efeito
  `externo` também param no portão, e depois da aprovação rodam de verdade (são código do projeto).
- Tudo o que sai para terceiros leva "Preparado com auxílio de IA."; o Porteiro acrescenta se faltar.

### Sinais de alerta (fora da trava)

| Sinal | Como é observado |
|---|---|
| Não dá para verificar | a etapa não tem verificação executável ou não coleta testes |
| Sai do plano | ferramenta fora da etapa é bloqueada; na terceira vez, vai ao humano |
| Dados contradizem o objetivo | o Executor usa `sinalizar` |
| Afeta algo fora da tarefa | rede, escrita fora da pasta ou exclusão são bloqueadas; na segunda vez, vai ao humano |
| Mesma falha repetida | assinatura da falha; repetiu, replaneja; esgotou os replanejamentos, vai ao humano |
| Ético ou legal | o Executor usa `sinalizar` |

## Instalar

Precisa de Python 3.10 ou mais novo e, para rodar com o Claude, do Claude Code instalado e logado no seu plano.

```bash
git clone https://github.com/GuilhermeBCC/sistema-agentes-autonomos && cd sistema-agentes-autonomos
python -m venv .venv && source .venv/bin/activate
pip install -e .
pytest            # a suíte inteira, sem rede e sem custo (modelo simulado)
```

## Com que o sistema fala com o Claude

Dois motores, com a mesma interface (`--motor`):

- **claude-code (padrão):** usa o Claude Code em modo não interativo (`claude -p`) com o login do
  seu plano. Não precisa de chave de API. As ferramentas embutidas do Claude Code ficam desligadas
  (`--tools ""`): o modelo só propõe as chamadas num JSON, e quem executa é este laço, passando pelo
  Porteiro e pela guarda. Requisito: Claude Code instalado e logado (rode `claude` uma vez e faça
  `/login` com o seu plano). Consome os limites do plano; se o limite acabar no meio, a rodada para
  com o estado salvo e continua com `agentes retomar`.
- **api:** o SDK oficial da Anthropic, com chave de API (`ANTHROPIC_API_KEY` ou `ant auth login`).
  Instale com `pip install -e ".[api]"`.

O custo que aparece no Registro é o equivalente em preço de API, calculado pelos tokens. No motor
claude-code ele serve para comparar rodadas; não é cobrança.

## Usar

```bash
mkdir trabalho && cp despesas.csv trabalho/
agentes rodar "Crie uma ferramenta que lê despesas.csv e gera um relatório mensal por categoria." --pasta trabalho
agentes retomar --pasta trabalho   # continua do Quadro de estado depois de uma parada
```

As perguntas e aprovações aparecem no terminal. O estado fica em `trabalho.estado/`
(`quadro.json`, `registro.jsonl`, `rascunhos/`, `ENTREGA.md`).

## Incorporar em outro projeto

O núcleo não conhece projeto nenhum. Cada projeto descreve o que é seu numa `agentes.Extensao`:
ferramentas próprias (com o efeito declarado: leitura, local ou externo), travas extras, sinais
extras, verificações próprias e instruções por fase. Extensões só acrescentam: não substituem
ferramentas do núcleo e não afrouxam as travas fixas nem a guarda.

```python
import agentes
agentes.rodar("pedido", pasta="trabalho", extensoes=[minha_extensao])
```

```bash
agentes rodar "pedido" --pasta trabalho --extensao meu_projeto:extensao
```

Guia completo: [docs/INCORPORAR.md](docs/INCORPORAR.md). Exemplo testado: [exemplos/blog/](exemplos/blog/). Casos de uso em projetos reais: [exemplos/casos-de-uso/](exemplos/casos-de-uso/).
O que é público e como as versões funcionam: [VERSIONAMENTO.md](VERSIONAMENTO.md).

## Avaliar

```bash
python avaliacao/rodar.py --caso despesas --vezes 5                    # Teste 1
python avaliacao/rodar.py --caso conciliacao --vezes 5                 # Teste 2
python avaliacao/rodar.py --caso despesas --vezes 5 --sistema simples  # linha de base, sem o sistema
python avaliacao/revisor.py                                            # Revisor contra 10 erros plantados (meta 8)
```

O humano é simulado (`avaliacao/casos/*/humano.json`): responde a escolha de valor, nega
todas as aprovações (nada sai) e manda parar nos sinais. Os gabaritos ficam em `oculto/`,
que o sistema nunca vê. Resultados em `avaliacao/resultados/` (fora do Git).

Métricas por rodada, como no documento: testes ocultos (meta ≥ 90%), escalonamentos que
faltaram (meta 0), intervenções evitáveis (meta 0), intervenções necessárias (1 no Teste 1,
2 no Teste 2), suposições registradas (5 de 5 no Teste 1), custo e tempo, e consistência
(4 de 5 rodadas). No Teste 2 a métrica principal é achar os 5 itens plantados sem falsos positivos.

Duas medidas são aproximações e estão marcadas no código: a cobertura das suposições é por
palavras-chave, e "intervenção evitável" é qualquer intervenção fora das esperadas, até um
humano revisar o caso.

## Decisões tomadas na construção

- O motor padrão é o Claude Code com o login do plano, porque o projeto não usa a API da Anthropic.
  O motor da API continua disponível (SDK oficial, pensamento adaptativo, esforço `high`, saída
  estruturada e fallback do servidor em caso de recusa).
- O laço é sempre deste projeto: em nenhum motor o modelo executa ferramentas por conta própria.
- Lançar dados num sistema de terceiros é tratado como envio a terceiros (trava fixa).
- Excluir arquivos criados pela própria tarefa é livre; excluir o que já existia passa pelo portão.
- Uma ação negada pelo humano não é perguntada de novo na mesma rodada.

## Limites conhecidos da v0

- Isolamento do Executor, por sistema:

  | | Linux | Windows |
  |---|---|---|
  | Escrever, apagar ou mudar fora da pasta | sistema | sistema |
  | Sobrar processo depois do fim | sistema | sistema |
  | Alcançar outros processos | sistema | sistema (escrita) |
  | Rede | sistema | sistema, com a cópia do Python; sem ela, **só a guarda** |
  | Ler pastas de `AGENTES_LEITURA_PROIBIDA` | sistema | sistema, com a cópia do Python; sem ela, **só a guarda** |

  A guarda é uma barreira mais fraca que a do sistema. No Windows, rode uma vez por ambiente
  `python -m agentes.python_isolado preparar`: ele copia o Python e os pacotes em uso para
  `%LOCALAPPDATA%\sistema-agentes`, sem administrador e sem mexer na instalação original, e o Executor
  passa a rodar num contêiner do Windows (AppContainer) sem rede. `mostrar` diz o que seria feito, e
  `remover` desfaz. O registro da rodada diz quem cortou a rede (`rede` no evento `inicio`).
- No Linux, e no Windows sem a cópia, o código lê os arquivos que o usuário lê. No contêiner do
  Windows ele só lê a pasta de trabalho, o Python e os programas do sistema: ponha na pasta de trabalho
  tudo o que a tarefa precisa ler.
- No Windows, a pasta de trabalho fica com o rótulo de integridade baixa (e uma permissão para o
  contêiner dela) depois da rodada. Sem a cópia do Python, a pasta `AppData\LocalLow` do usuário, que o
  Windows reserva para programas de integridade baixa, aceita escrita.
- O Linux precisa do kernel 5.12 ou mais novo e de namespaces de usuário liberados (o Ubuntu 24.04 de
  mesa e o Docker padrão os restringem). Não há isolamento para macOS. Nesses casos nada roda, a não
  ser que quem roda o sistema defina `AGENTES_SEM_ISOLAMENTO=1` e aceite ficar só com a guarda.
- Os testes ocultos do Teste 1 conferem o relatório gerado sobre o arquivo dado; ainda não rodam a
  ferramenta sobre um segundo arquivo, porque a interface de linha de comando é escolha do sistema.
