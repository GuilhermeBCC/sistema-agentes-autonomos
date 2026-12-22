# Casos de uso: o sistema dentro de outros projetos

Três projetos públicos, de tipos diferentes, incorporando a v0.2.0 do jeito que qualquer projeto
faria: a dependência fixada na tag e uma extensão própria, sem editar o núcleo.

```bash
pip install "sistema-agentes @ git+https://github.com/GuilhermeBCC/sistema-agentes-autonomos@v0.2.0"
```

| Caso | Projeto (licença) | Pedido | Resultado no projeto real |
|---|---|---|---|
| [biblioteca-slugify](biblioteca-slugify/) | python-slugify 8.0.4 (MIT) | função nova com testes, sem quebrar a API | entregue |
| [documentacao-click](documentacao-click/) | docs do Click 8.1.7 (BSD-3) | página nova ligada ao índice do Sphinx | entregue, na 2ª tentativa |
| [dados-iso3166](dados-iso3166/) | base ISO 3166-1 do pycountry 24.6.1 (LGPL-2.1) | recorte em CSV conferido com a fonte | entregue, com um sinal ao humano |

Cada pasta tem a extensão, o pedido, um teste com o modelo simulado numa cópia mínima
(`fixture/`) e `rodar_no_projeto_real.py`, que roda o mesmo roteiro no código real baixado do PyPI.
Os testes entram no `pytest` do repositório e não usam rede.

**O que ainda não foi feito:** rodar os casos com o modelo de verdade (`--real`, Claude Code
logado no plano). Até lá, o que está provado é o encaixe: extensão, travas, portão, guarda e
verificações funcionando em projetos reais. A qualidade do trabalho do modelo nesses pedidos ainda
não foi medida.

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
3. **O Revisor recebe tudo, não o que mudou.** Ele lê todos os arquivos que não são entrada, em
   ordem alfabética, cortando em 80 mil caracteres. No Click, 8 páginas foram cortadas e a página
   nova só entrou pela ordem do nome. Proposta: mostrar primeiro os arquivos criados e alterados,
   com a diferença em relação ao início.
4. **Verificação que roda dentro da guarda.** Uma verificação de extensão roda fora da guarda, então
   não pode executar o que o modelo escreveu (por exemplo, os exemplos de código da documentação).
   Proposta: a extensão declara um script do projeto, e o núcleo o roda no processo guardado, como
   já faz com `pytest`.
5. **Canal do terminal sem entrada.** Quando a entrada acaba, `HumanoTerminal` quebra com
   `EOFError`. Deveria tratar como "não aprovado" e "parar", e a linha de comando deveria aceitar
   outro canal (`--humano modulo:fabrica`).
6. **Texto da entrega.** Ações que o humano negou aparecem em "Ações pendentes de aprovação", o que
   parece que ainda esperam resposta. Melhor: "Ações negadas (rascunho guardado)".

## Como foi escolhido

Os projetos vieram do código publicado no PyPI, com licença que permite uso, e cobrem três jeitos
diferentes de trabalhar: mudar código (biblioteca), escrever texto com estrutura rígida
(documentação) e gerar dados conferíveis (repositório de dados). Nada aqui é de um domínio
específico do núcleo: o que é de cada projeto está na extensão dele.
