# Notas para quem mexe no código

- Testes: `pytest` (sem rede; o modelo é `ModeloRoteirizado`). Rodadas reais: `avaliacao/rodar.py` (custa dinheiro).
- As travas ficam em dois lugares e os dois precisam continuar valendo: `porteiro.py` (portão das ferramentas) e `guarda/sitecustomize.py` (processo do Executor).
- O histórico enviado ao modelo é só de acréscimo: nunca edite mensagens antigas.
- `avaliacao/casos/*/oculto/` nunca entra na pasta de trabalho do sistema.
