# Mudanças

## Ainda não lançado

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
