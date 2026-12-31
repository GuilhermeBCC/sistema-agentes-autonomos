# Casos de uso: o sistema dentro de outros projetos

Três projetos públicos, de tipos diferentes, incorporando a v0.3.0 do jeito que qualquer projeto
faria: a dependência fixada na tag e uma extensão própria, sem editar o núcleo.

```bash
pip install "sistema-agentes @ git+https://github.com/GuilhermeBCC/sistema-agentes-autonomos@v0.3.0"
python -m agentes.python_isolado preparar   # só no Windows, uma vez por ambiente
```

| Caso | Projeto (licença) | Pedido | Resultado no projeto real |
|---|---|---|---|
| [biblioteca-slugify](biblioteca-slugify/) | python-slugify 8.0.4 (MIT) | função nova com testes, sem quebrar a API | entregue |
| [documentacao-click](documentacao-click/) | docs do Click 8.1.7 (BSD-3) | página nova ligada ao índice do Sphinx | entregue, na 2ª tentativa |
| [dados-iso3166](dados-iso3166/) | base ISO 3166-1 do pycountry 24.6.1 (LGPL-2.1) | recorte em CSV conferido com a fonte | entregue, com um sinal ao humano |

Cada pasta tem a extensão, o pedido, um teste com o modelo simulado numa cópia mínima
(`fixture/`) e `rodar_no_projeto_real.py`, que roda o mesmo roteiro no código real baixado do PyPI.
Os testes entram no `pytest` do repositório e não usam rede.

## Rodadas com o modelo de verdade (22/12/2026)

Os 3 casos rodaram uma vez cada no Windows, com o Claude Code logado no plano: cerca de US$ 23 e
metade da janela de 5 horas. Nenhum saiu como `entregue`.

| Caso | Resultado | O que deu errado | Correção |
|---|---|---|---|
| biblioteca | com pendências (52 chamadas, US$ 13) | a função ficou certa (74 testes passam), mas o README mudou depois do pull request simulado; duas etapas "falharam" por erro de leitura da saída | ações externas só depois da revisão; saída lida em UTF-8 |
| documentação | parou (13 chamadas, US$ 3) | o plano dependia do Sphinx, que não estava instalado; o humano automático do caso mandava parar em todo sinal | o Planejador recebe a lista de pacotes instalados; o caso proíbe gerar o site e tem pasta `.rascunho/` para scripts; o humano automático segue a recomendação |
| dados | com pendências (45 chamadas, US$ 8) | o CSV saiu certo, mas a nota publicada dizia "nada será publicado" | o Executor escreve o texto de uma ação que espera aprovação como texto final; ações externas só depois da revisão |

Depois das correções, os 3 casos voltam a entregar com o modelo simulado no código real, e o Revisor
recebe bem menos texto: 14 mil caracteres na biblioteca (eram 30 mil) e 24 mil na documentação (eram
100 mil, com 8 páginas cortadas). A qualidade com o modelo de verdade, depois das correções, ainda
precisa de uma nova rodada.

## Rodada de confirmação (22/12/2026, noite)

Os 3 casos rodaram de novo no Windows, com as correções acima: cerca de US$ 30 e a janela de 5 horas
de 5% para 68%. Os três entregaram o que foi pedido, mas só o de dados saiu como `entregue`.

| Caso | Resultado | O que deu errado | Correção |
|---|---|---|---|
| biblioteca | com pendências (58 chamadas, US$ 11,80) | o Revisor não achou prova de que os testes rodaram depois que foram traduzidos (numa cópia, 50 testes e 92 subtestes passam); o Executor tentou gravar na pasta temporária de outro programa | antes de cada revisão o sistema roda as verificações de novo e entrega a prova ao Revisor, com hora e impressão digital dos arquivos; a entrega registra a prova final; o Executor sabe que temporários vão em `.tmp/` |
| documentação | com pendências (60 chamadas, US$ 11,54) | a guarda bloqueava o ctypes no Windows, então `import click` falhava e os exemplos nunca rodaram (numa cópia fora da guarda, os 14 testes gerados passam); o humano automático repetia "siga a recomendação" quando ela era um passo manual | a guarda libera só as funções de console da kernel32/shell32 que o Click e o colorama usam; o humano automático diz que ninguém acompanha a rodada e manda seguir sem o passo manual, registrando o que não deu para verificar |
| dados | entregue (41 chamadas, US$ 6,28) | nada | — |

O build do Sphinx continua fora do caso: não está instalado no ambiente do Executor e o caso proíbe
gerar o site. A prova de que os testes rodaram depois destas correções está em
[`avaliacao/provas/2026-12-23-testes.md`](../../avaliacao/provas/2026-12-23-testes.md).

## Rodadas de 24 e 25/12/2026

Depois das correções, só a documentação e a biblioteca rodaram de novo no Windows (o caso de dados
já tinha saído `entregue`).

| Caso | Resultado | O que deu errado | Correção |
|---|---|---|---|
| documentação (24/12) | entregue (US$ 5,06) | nada; os exemplos rodaram dentro da guarda pela primeira vez. O Sphinx continua sem build | — |
| biblioteca (24/12) | com pendências (US$ 7,39) | a prova final procurou testes que uma etapa tinha movido; `unique_slugify` não avisava ao receber texto | a prova repõe o teste movido só para rodar; a função levanta `TypeError` |
| biblioteca (25/12) | com pendências (40 chamadas, US$ 8,04, 28 min) | o Revisor apontou um teste que quebra no Python 3.7 que o pacote declara, testes novos que o README não manda rodar e um erro genérico para item não *hashable*; a proposta simulada saiu mesmo assim | ações externas não rodam com pendências da revisão; o caso diz que o pacote é 3.7 e que o README deve explicar como rodar os testes novos |

| biblioteca (25/12, depois das correções) | **entregue** (45 chamadas, US$ 7,48, 22 min) | o `slugify.py` saiu com todos os fins de linha trocados de LF para CRLF no Windows; a entrega levou junto scripts de verificação da própria tarefa e a pasta `.tmp/` | `escrever_arquivo` mantém o fim de linha do arquivo; os arquivos auxiliares na proposta ficam em aberto |

| biblioteca (25/12, noite) | com pendências (47 chamadas, US$ 9,08, 26 min) | o `slugify.py` ficou em LF; o Revisor viu que o patch montado pelo modelo não criava o `tests/__init__.py` vazio, então `python -m unittest` rodava 0 testes, e a proposta ficou adiada | `propor_mudanca` gera o patch ela mesma, com arquivos novos vazios e sem as pastas auxiliares |

Com isso, os 3 casos já saíram `entregue` com o modelo de verdade: dados em 22/12, documentação em
24/12 e biblioteca em 25/12.

## Avaliação externa

Os resultados acima vêm do próprio sistema. A avaliação de fora do laço, com testes de aceite que o
sistema não vê, está em [`avaliacao/externa/`](../../avaliacao/externa/).

## O que funcionou

- **Instalação pela tag** num ambiente limpo, sem copiar o núcleo.
- **Três extensões diferentes** na mesma interface, cada uma com ferramenta de leitura, ferramenta
  externa, trava, sinal, verificação e instruções próprias.
- **Travas do projeto seguraram o que deviam:** mudar a versão no `setup.py`, escrever fora de
  `docs/`. As duas pararam para aprovação e respeitaram o "não" do humano.
- **Ferramentas externas** (pull request, publicar o site, publicar os dados) só rodaram com
  aprovação, com a marca de IA no texto.
- **Verificações do projeto pegaram erros reais:** página fora do índice, coluna inventada,
  assinatura pública alterada. Nenhuma acusou erro nos projetos reais antes da mudança.
- **O sinal extra** (`fonte_incompleta`) levou ao humano o que o modelo não devia inventar.
- **A linha de comando** funcionou com `--extensao` e `--motor` de outro projeto.

## O que faltou na interface

Coisas que dá para resolver acrescentando à API, sem afrouxar nada:

1. **Utilitários de teste públicos.** O `Roteiro` por fase e o briefing de exemplo moram em
   `tests/conftest.py`. Cada caso precisou copiar uma classe `Roteiro`. Proposta: `agentes.testes`.
2. **Estado do início da rodada.** `api_preservada` precisa de uma pasta de referência porque a
   extensão não tem como guardar o estado inicial. Proposta: o núcleo guarda um retrato dos
   arquivos iniciais e o `Contexto` dá acesso a ele (ou um gancho `ao_iniciar`).
3. **Uma verificação por etapa.** `pytest` e `api_preservada` não cabem na mesma etapa. Proposta:
   `verificacao` aceitar uma lista de comandos, todos precisando passar.
4. **O que o Briefing deve ver.** O projeto não tem como apontar os arquivos que importam.
   Proposta: um campo `contexto` na extensão com caminhos ou padrões a mostrar primeiro.

## O que precisaria mudar no núcleo

1. **Arquivos editáveis.** Hoje tudo o que está na pasta vira entrada somente leitura, e
   `entradas` é a lista de protegidos, sem padrões e sem opção na linha de comando. Serve para
   dados, mas não para código ou documentação. Proposta: `editaveis=["docs/**"]` como alternativa a
   `entradas`, também na linha de comando.
2. **Editar em vez de reescrever.** Só existe `escrever_arquivo` com o conteúdo inteiro. Em arquivos
   grandes isso é caro e arriscado. Proposta: uma ferramenta de troca de trecho, com a mesma trava.
3. ~~**O Revisor recebe tudo, não o que mudou.**~~ Feito: o núcleo guarda um retrato do início e o
   Revisor vê só os arquivos criados e alterados (os iguais ao início são só contados).
4. **Verificação que roda dentro da guarda.** Uma verificação de extensão roda fora da guarda, então
   não pode executar o que o modelo escreveu (por exemplo, os exemplos de código da documentação).
   Proposta: a extensão declara um script do projeto, e o núcleo o roda no processo guardado, como
   já faz com `pytest`.
5. **Canal do terminal sem entrada.** Feito em parte: sem entrada, `HumanoTerminal` nega e para em
   vez de quebrar. Falta a linha de comando aceitar outro canal (`--humano modulo:fabrica`).
6. ~~**Texto da entrega.**~~ Feito: agora é "Ações negadas pelo humano (rascunho guardado)".
7. **Feito, vindo das rodadas reais:** ações que alcançam terceiros rodam depois da revisão; saída dos
   comandos lida em UTF-8 e `SYSTEMROOT`/`WINDIR` mantidos no Windows; o Planejador recebe os
   pacotes instalados.

## Como foi escolhido

Os projetos vieram do código publicado no PyPI, com licença que permite uso, e cobrem três jeitos
diferentes de trabalhar: mudar código (biblioteca), escrever texto com estrutura rígida
(documentação) e gerar dados conferíveis (repositório de dados). Nada aqui é de um domínio
específico do núcleo: o que é de cada projeto está na extensão dele.
