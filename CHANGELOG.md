# Mudanças

## Ainda não lançado

- **Avaliação externa dos casos de uso** (`avaliacao/externa/`): testes de aceite escondidos por
  caso, rodados por fora numa cópia da entrega depois que o sistema termina, e `avaliar.py`, que mede
  entrega, acerto do Revisor, custo, tempo, travas, vazamento e repetição, grava um histórico em CSV
  para comparar versões e tem o portão `comparar` (a nota não pode cair). Cada caso ganhou
  `executar(projeto, base, simulado)` em `rodar_no_projeto_real.py`.
- **Guarda:** pastas em `AGENTES_LEITURA_PROIBIDA` (lista JSON no ambiente de quem roda o sistema)
  não podem ser lidas, listadas, copiadas, importadas nem rodadas pelo Executor. Só aperta: sem a
  variável, nada muda. Nada muda na API.
- **Caso da biblioteca:** `propor_mudanca` gera o patch do pull request comparando com a referência,
  no formato do git, com arquivos novos (mesmo vazios) e removidos, e deixa de fora pastas ocultas
  (`.tmp/`, `.rascunho/`...) e caches. Na rodada real de 25/12 à noite, o patch que o modelo montou
  com um script próprio não criava o `tests/__init__.py` vazio, e `python -m unittest` rodava 0 testes.
- **Fim de linha:** `escrever_arquivo` grava sem tradução e mantém o fim de linha que o arquivo já
  usava (arquivo novo usa LF). No Windows o modo texto trocava LF por CRLF, e na rodada real de
  25/12 o diff mostrou o `slugify.py` inteiro mudado por causa disso.
- **Ações externas seguram com pendências:** se a última revisão deixa problemas de gravidade alta ou
  média, as etapas que alcançam terceiros (enviar, publicar, propor) não rodam. Ficam como `adiada`,
  a entrega lista quais são em "Ações externas não executadas", e retomar depois de corrigir as põe
  de volta na fila, passando de novo pela revisão e pela aprovação. Na rodada real de 25/12, a
  proposta simulada da biblioteca saiu depois de o Revisor reprovar duas vezes.
- **Caso da biblioteca:** as instruções dizem que o pacote declara Python 3.7 (código e testes não
  usam nada posterior) e que, como o pacote baixado não traz o `test.py` citado no README, os testes
  novos rodam com pytest e o README passa a dizer como.
- **Prova final:** se uma etapa posterior tira do lugar um teste criado pela tarefa, o sistema o repõe
  só para rodar (a cópia fica na pasta de estado) e a entrega diz o que foi reposto. Antes a prova
  acusava "arquivo não encontrado". Mover um teste não esconde uma falha.
- **Caso da biblioteca:** `unique_slugify` levanta `TypeError` quando recebe um texto em vez de uma
  coleção de slugs.
- **Guarda no Windows:** subprocessos Python voltam a rodar no Python 3.11, em que o evento
  `_winapi.CreateProcess` entrega a linha de comando corrompida. A conferência fica no evento
  `subprocess.Popen`, e a chamada direta a `_winapi.CreateProcess` passa a ser sempre bloqueada.
- Casos de uso em `exemplos/casos-de-uso/`: uma biblioteca (python-slugify), uma documentação
  Sphinx (Click) e um repositório de dados (ISO 3166-1) incorporando a v0.2.0 com extensões
  próprias, testados com o modelo simulado. O README da pasta lista o que faltou na interface.
  Nada muda na API.
- Correções vindas das rodadas reais desses casos:
  - **Ordem:** etapas com ações que alcançam terceiros (travas fixas e ferramentas de extensão com
    efeito externo) rodam depois da revisão, para nada mudar nos arquivos depois de enviar ou publicar.
  - **Revisor:** vê só os arquivos criados ou alterados pela tarefa; os iguais ao início são contados.
  - **Planejador:** recebe a lista de pacotes instalados no ambiente do Executor.
  - **Windows:** saída dos comandos e do motor Claude Code lida em UTF-8; `SYSTEMROOT` e `WINDIR`
    passam para o processo do Executor.
  - **Terminal:** sem entrada, o canal do terminal nega a aprovação e para, em vez de quebrar.
  - **Entrega:** "Ações pendentes de aprovação" virou "Ações negadas pelo humano".
  - **Caminhos:** o que o modelo vê usa sempre `/`, também no Windows. Os testes que dependem do
    `claude` falso (script com shebang) ou do SDK opcional são pulados quando não podem rodar.
- Correções vindas da rodada de confirmação (22/12, noite):
  - **Prova dos testes:** antes de cada revisão, o sistema roda de novo as verificações de todas as
    etapas feitas, no estado atual, e o Revisor recebe essa prova com a hora e a impressão digital
    (SHA-256) dos arquivos. Antes ele via a evidência de quando cada etapa fechou, que ficava velha
    quando uma etapa posterior mudava os arquivos. A entrega ganhou a seção "Prova da verificação
    final", e o quadro guarda `prova_final`.
  - **Guarda no Windows:** libera só o que o colorama (do pytest) e o Click usam por ctypes: a
    kernel32 e a shell32 pelo nome curto e uma lista fechada de funções de console. Outras DLLs,
    DLL por caminho, outras funções e memória crua continuam bloqueadas. Aceita `NUL` como destino
    de escrita, compara caminhos sem diferenciar maiúsculas e bloqueia `os.startfile` e escrita no
    registro.
  - **Furo fechado no Windows:** o `subprocess` entrega a linha de comando como texto; a guarda agora
    a divide como o Windows faz, então `python -I` e programas que não são Python voltam a ser
    barrados. `_winapi.CreateProcess` e `_winapi.CreateFile` passam pelas mesmas regras. Em todo
    sistema, as opções do interpretador são lidas antes do script: `-Ic` ou `-sE` juntas também são
    barradas, e um `-s` do próprio pytest (`python -m pytest -s`) deixa de ser confundido com o do Python.
  - **Motor Claude Code:** as instruções vão por arquivo (`--system-prompt-file`), porque no Windows
    a linha de comando tem limite de 32.767 caracteres.
    O Claude Code também roda com a pasta temporária apontando para a pasta vazia em que roda, que é
    descartada no fim: ele não anuncia ao modelo a pasta temporária de quem chamou.
  - **Executor:** `SystemDrive`, `COMSPEC` e `PATHEXT` também passam no Windows, e `TEMP`/`TMP`
    apontam para `.tmp/` da pasta de trabalho; as instruções dizem que temporários vão em `.tmp/`.
  - **Testes portáveis:** arquivos lidos e gravados em UTF-8 nos testes e caminhos com `/` na
    extensão da documentação.

## 0.2.0

Interfaces para outros projetos incorporarem o sistema sem editar o núcleo.

- **Extensões** (`agentes.Extensao`): um projeto acrescenta ferramentas próprias, travas extras,
  sinais extras, verificações próprias e instruções por fase. Extensões só acrescentam: não
  substituem ferramentas do núcleo e não afrouxam as travas fixas nem a guarda.
- **API pública** em `agentes.__all__`: `agentes.rodar`, `agentes.retomar`, `agentes.criar`.
- **Linha de comando**: `--extensao modulo:objeto` (repetível), `--motor modulo:fabrica` e
  `agentes versao`.
- `VERSAO_API = 1` para o contrato das extensões; `VERSIONAMENTO.md` diz o que é público.
- Guia em `docs/INCORPORAR.md` e exemplo testado em `exemplos/blog/`.
- O estado guarda as extensões da rodada; retomar sem uma delas é recusado.
- **Mudança de instalação:** o SDK da Anthropic virou opcional. Quem usa `--motor api` instala
  com `pip install -e ".[api]"`. O motor padrão (Claude Code) não precisa dele.

## 0.1.0

Primeira versão: laço com 7 fases, travas no código, verificação por execução e suíte de avaliação.
