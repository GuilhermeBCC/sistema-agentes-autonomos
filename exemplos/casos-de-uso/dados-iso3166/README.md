# Caso: repositório de dados abertos (ISO 3166-1)

- **Dados:** a base ISO 3166-1 do [iso-codes](https://salsa.debian.org/iso-codes-team/iso-codes), na versão que o [pycountry](https://github.com/pycountry/pycountry) 24.6.1 distribui (LGPL-2.1). A pasta `fixture/` tem só 11 registros.
- **Pedido:** [`pedido.txt`](pedido.txt). Recorte dos 9 países da CPLP em CSV, com teste e publicação. O pedido também quer o nome em português, que a fonte não tem.
- **Extensão:** [`extensao_dados.py`](extensao_dados.py), que serve a qualquer fonte JSON com uma lista de registros.

| Peça da extensão | Para quê |
|---|---|
| `descrever_fonte` (leitura) | campos de cada registro e quantos registros têm cada um |
| `conferir_com_fonte` (verificação) | cada linha do CSV bate, campo a campo, com a fonte; coluna que a fonte não tem reprova |
| trava da pasta `publicado/` | é o que os usuários baixam |
| `publicar_versao_dos_dados` (externo) | no projeto real criaria a versão do conjunto; para no portão |
| sinal `fonte_incompleta` | o pedido quer algo que a fonte não tem |

## Como rodar

```bash
pip install "sistema-agentes @ git+https://github.com/GuilhermeBCC/sistema-agentes-autonomos@v0.2.0"
pytest test_caso_dados.py

pip download --no-deps --no-binary :all: pycountry==24.6.1 && tar xzf pycountry-24.6.1.tar.gz
python rodar_no_projeto_real.py pycountry-24.6.1/src/pycountry/databases

# pela linha de comando, como faria um projeto que não é em Python
agentes rodar @pedido.txt --pasta trabalho --extensao extensao_dados:criar_extensao --motor roteiro_dados:fabrica
```

## O que mostrou

- Aqui o padrão do núcleo serviu sem ajuste: a fonte, que já estava na pasta, ficou somente
  leitura, e o sistema só criou arquivos novos.
- Na base completa (249 países), com o modelo simulado: **entregue**. O CSV foi gerado por um
  script que rodou dentro da guarda, e `conferir_com_fonte` conferiu as 9 linhas campo a campo.
- O pedido do nome em português virou o sinal `fonte_incompleta` para o humano, em vez de um dado
  inventado. Se o modelo tivesse inventado a coluna, `conferir_com_fonte` reprovaria (há teste).
- A linha de comando funcionou com `--extensao` e `--motor`. Quando a entrada do terminal acaba
  (por exemplo, rodando sem ninguém olhando), o canal do terminal quebra com `EOFError` em vez de
  parar com segurança, e a linha de comando não deixa trocar esse canal.
