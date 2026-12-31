# Versões e compatibilidade

O pacote segue [versionamento semântico](https://semver.org/lang/pt-BR/): `MAIOR.MENOR.CORREÇÃO`.

## O que é público

Só isto tem promessa de compatibilidade:

1. Os nomes em `agentes.__all__` (`rodar`, `retomar`, `criar`, `Extensao`, `Ferramenta`,
   `Verificacao`, `Humano`, `Modelo` e os demais) e os seus parâmetros.
2. O contrato das extensões, numerado em `agentes.VERSAO_API`.
3. Os comandos e opções da linha de comando (`agentes rodar`, `retomar`, `versao`).
4. O formato da pasta de estado (`quadro.json`, `registro.jsonl`, `ENTREGA.md`), para que uma
   rodada parada possa ser retomada depois de uma atualização de CORREÇÃO ou MENOR.

O resto (módulos internos, métodos com `_`, os textos das fases) pode mudar em qualquer versão.
Não importe nada que não esteja em `agentes.__all__`.

## O que cada número promete

- **CORREÇÃO** (0.2.0 → 0.2.1): conserta defeitos. Nada público muda.
- **MENOR** (0.2 → 0.3): acrescenta coisas. Extensões e código que usam a API continuam
  funcionando. Enquanto o pacote estiver em 0.x, uma MENOR também pode trazer uma mudança
  incompatível, sempre anunciada no `CHANGELOG.md` com o que fazer.
- **MAIOR** (1.x → 2.0): pode quebrar a API pública.

`VERSAO_API` só sobe quando uma extensão escrita para o número anterior deixaria de funcionar.
Uma extensão declara para qual versão foi escrita (`Extensao(api=1)`, o padrão) e o núcleo
recusa, com mensagem clara, uma extensão de outra versão.

## O que nunca muda numa versão MENOR ou de CORREÇÃO

As travas fixas (pagamentos, contratos, envios a terceiros, exclusões) e o isolamento e a guarda do Executor
só podem ficar mais rígidas. Nenhuma atualização afrouxa uma trava sem uma versão MAIOR anunciada.

## Como lançar uma versão

1. Atualize `version` no `pyproject.toml` e `__version__` em `src/agentes/__init__.py`.
2. Escreva a entrada no `CHANGELOG.md`.
3. Depois do merge na `main`, marque o commit: `git tag -a v0.3.0 -m v0.3.0 && git push origin v0.3.0`.
