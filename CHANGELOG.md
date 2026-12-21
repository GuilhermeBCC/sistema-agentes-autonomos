# Mudanças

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
