# Caso: site de documentação (docs do Click, Sphinx)

- **Projeto:** [Click](https://github.com/pallets/click) 8.1.7, licença BSD-3-Clause. A documentação é em reST, montada pelo Sphinx.
- **Pedido:** [`pedido.txt`](pedido.txt). Uma página nova, `docs/recipes.rst`, com três receitas, ligada ao índice.
- **Extensão:** [`extensao_docs.py`](extensao_docs.py), que serve a qualquer documentação Sphinx.

| Peça da extensão | Para quê |
|---|---|
| `mapa_da_documentacao` (leitura) | páginas, títulos e em que índice (toctree) cada uma entra |
| `checar_docs` (verificação) | toda página num índice, índices sem página faltando, sublinhados certos, `:doc:` existentes, sem TODO. Só lê; não roda o Sphinx |
| travas de escopo | mexer em `docs/conf.py`, ou escrever fora de `docs/`, pede aprovação |
| `publicar_documentacao` (externo) | no projeto real dispararia o build do site; para no portão |
| sinal `afirmacao_nao_conferida` | quando a página afirmaria algo que o código não confirma |
| `entradas_fora_de(pasta, "docs")` | monta a lista de somente leitura: tudo menos `docs/` |

## Como rodar

```bash
pip install "sistema-agentes @ git+https://github.com/GuilhermeBCC/sistema-agentes-autonomos@v0.2.0"
pytest test_caso_docs.py

pip download --no-deps --no-binary :all: click==8.1.7 && tar xzf click-8.1.7.tar.gz
python rodar_no_projeto_real.py click-8.1.7            # documentação real, modelo simulado
python rodar_no_projeto_real.py click-8.1.7 --real     # modelo de verdade: gasta os limites do plano
```

`fixture/` é uma cópia mínima escrita para o teste, com a mesma estrutura de pastas do Click.

## O que mostrou

- `checar_docs` não acusou nada nas 23 páginas reais antes da mudança (sem falso positivo).
- No projeto real, com o modelo simulado: **entregue**, em duas tentativas. Na primeira, o
  roteiro esqueceu de ligar a página ao índice e `checar_docs` reprovou; na segunda passou. A trava
  segurou a escrita em `examples/` (fora de `docs/`) e o humano negou.
- O Briefing viu os 20 primeiros arquivos em ordem alfabética, de 128: `CHANGES.rst`, a licença,
  três imagens PNG... e nada de `src/`. O projeto não tem como dizer o que importa.
- O Revisor recebia 100 mil caracteres com todas as páginas de `docs/`, e 8 eram cortadas por
  tamanho. Corrigido no núcleo: agora ele vê só o que mudou (24 mil caracteres, nada cortado).
- Na rodada real, o plano dependia do Sphinx, que não estava instalado, e o caso parou. Agora o
  Planejador recebe a lista de pacotes instalados e a extensão proíbe gerar o site; scripts
  auxiliares vão em `.rascunho/`, que a trava libera.
- Conferir que o código dos exemplos roda pediria rodar texto escrito pelo modelo. Uma verificação
  de extensão roda fora da guarda, então isso ficou de fora.
- A interface pede a lista de arquivos protegidos. Para dizer "só `docs/` é editável", o projeto
  teve de montar essa lista com uma função própria.
