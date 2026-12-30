# Notas para quem mexe no código

- Testes: `pytest` (sem rede; o modelo é `ModeloRoteirizado`). Rodadas reais: `avaliacao/rodar.py` (custa dinheiro).
- As travas ficam em três lugares e os três precisam continuar valendo: `porteiro.py` (portão das ferramentas), `guarda/confinar_*.py` (isolamento do sistema operacional, quem segura o Executor) e `guarda/sitecustomize.py` (guarda dentro do processo, quem explica o bloqueio).
- Código escrito pelo modelo só roda por `Ambiente.executar` (ou `rodar_python`/`rodar_pytest`), nunca por `subprocess` direto. `tests/test_isolamento.py` mede o isolamento sem a guarda.
- O histórico enviado ao modelo é só de acréscimo: nunca edite mensagens antigas.
- `avaliacao/casos/*/oculto/` e `avaliacao/externa/aceite/` nunca entram na pasta de trabalho do sistema. A avaliação externa (`avaliacao/externa/avaliar.py`) esconde `aceite/` do Executor com `AGENTES_LEITURA_PROIBIDA`; não afrouxe isso.
- Extensões (`extensoes.py`) só acrescentam: nunca deixe uma extensão substituir ferramenta do núcleo ou afrouxar uma trava. `tests/test_extensoes.py` cobre isso.
- O que é público está em `agentes.__all__` (veja `VERSIONAMENTO.md`); mudar algo dali pede entrada no `CHANGELOG.md`.
- O sistema é agnóstico: nada de exemplos de um domínio específico no núcleo.
