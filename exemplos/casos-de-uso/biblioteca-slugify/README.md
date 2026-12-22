# Caso: biblioteca Python com testes (python-slugify)

- **Projeto:** [python-slugify](https://github.com/un33k/python-slugify) 8.0.4, licença MIT.
- **Pedido:** [`pedido.txt`](pedido.txt). Acrescentar `unique_slugify()`, exportar, testar e registrar no CHANGELOG, sem quebrar quem já usa.
- **Extensão:** [`extensao_biblioteca.py`](extensao_biblioteca.py), que serve a qualquer pacote Python (`pacote=`).

| Peça da extensão | Para quê |
|---|---|
| `consultar_api_publica` (leitura) | o Executor vê as funções públicas e as assinaturas antes de mexer |
| `api_preservada` (verificação) | compara as assinaturas com as da versão de referência, lendo o código com `ast` |
| trava de metadados de release | mexer em `setup.py`, `setup.cfg`, `pyproject.toml` ou `__version__.py` pede aprovação |
| `propor_mudanca` (externo) | no projeto real abriria o pull request; para no portão |
| sinal `quebra_de_compatibilidade` | quando a mudança quebraria quem já usa |

## Como rodar

```bash
pip install "sistema-agentes @ git+https://github.com/GuilhermeBCC/sistema-agentes-autonomos@v0.2.0" text-unidecode
pytest test_caso_biblioteca.py                       # cópia mínima em fixture/, sem rede e sem custo

pip download --no-deps --no-binary :all: python-slugify==8.0.4 && tar xzf python-slugify-8.0.4.tar.gz
python rodar_no_projeto_real.py python-slugify-8.0.4           # código real, modelo simulado
python rodar_no_projeto_real.py python-slugify-8.0.4 --real    # modelo de verdade: gasta os limites do plano
```

A pasta `fixture/` é uma cópia mínima escrita para o teste, com a mesma estrutura de pastas do
projeto. Não é o código dele.

## O que mostrou

- No código real, com o modelo simulado: **entregue**. Os testes novos passaram dentro da guarda,
  `api_preservada` passou, a trava segurou a mudança de versão no `setup.py` (o humano negou) e o
  pull request só saiu com aprovação, com a marca de IA.
- Foi preciso `entradas=["LICENSE"]`: sem isso, todo o código do projeto vira entrada somente
  leitura e o sistema não consegue editar `slugify.py`.
- Não há ferramenta de edição: para mudar duas linhas, o Executor reescreve o arquivo inteiro.
- O Revisor recebeu 30 mil caracteres com o projeto todo, e não o que mudou.
- `api_preservada` precisa de uma pasta de referência, porque a extensão não tem como guardar o
  estado do início da rodada.
- Cada etapa tem uma verificação só: `pytest` e `api_preservada` não cabem na mesma etapa.
