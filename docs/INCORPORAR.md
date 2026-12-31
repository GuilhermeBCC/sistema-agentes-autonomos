# Como incorporar o sistema em outro projeto

O sistema é agnóstico: o laço (Briefing, Planejador, Executor, Verificador, Revisor e Porteiro)
não sabe nada do seu projeto. Tudo o que é do seu projeto entra por uma **extensão**, num
arquivo seu. Você não edita o núcleo, então atualizar o núcleo é trocar a versão da dependência.

## 1. Instale como dependência, com versão fixa

```bash
pip install "sistema-agentes @ git+https://github.com/GuilhermeBCC/sistema-agentes-autonomos@v0.3.0"
```

Ou no `pyproject.toml` do seu projeto:

```toml
dependencies = ["sistema-agentes @ git+https://github.com/GuilhermeBCC/sistema-agentes-autonomos@v0.3.0"]
```

Fixe uma versão marcada (`@v0.3.0`), nunca a `main`. Para atualizar, troque o número e rode
os seus testes. O que muda entre versões está em `CHANGELOG.md`, e as regras de compatibilidade
estão em `VERSIONAMENTO.md`.

**No Windows, prepare a cópia do Python.** Rode uma vez em cada computador e em cada ambiente virtual, com o
Python desse ambiente:

```bash
python -m agentes.python_isolado preparar
```

Com ela, o próprio Windows corta a rede do código que o modelo escreve e a leitura fora da pasta de
trabalho. Sem ela o sistema roda, mas essas duas regras ficam só com a guarda, que é mais fraca. O comando
não pede administrador nem mexe no Python instalado: a cópia (cerca de 80 MB, mais os seus pacotes) fica em
`%LOCALAPPDATA%\sistema-agentes`, e `remover` a apaga. No Linux não é preciso.

Não copie a pasta `src/agentes` para dentro do seu projeto: cópia editada é o que gera conflito
na hora de atualizar.

## 2. Use sem extensão

Como biblioteca:

```python
import agentes

r = agentes.rodar("Crie um script que resume notas.md em tópicos", pasta="trabalho")
print(r.status, r.entrega)          # entregue, trabalho.estado/ENTREGA.md
```

Pela linha de comando:

```bash
agentes rodar "Crie um script que resume notas.md em tópicos" --pasta trabalho
```

Os padrões são o motor Claude Code (login do seu plano, sem chave de API) e as perguntas no
terminal. Os dois podem ser trocados (seções 5 e 6).

## 3. Escreva a extensão do seu projeto

Uma extensão reúne o que é do seu projeto. Tudo é opcional:

| Campo | O que é | Como o Porteiro trata |
|---|---|---|
| `ferramentas` | Funções do seu projeto que o Executor pode chamar | depende do `efeito` (abaixo) |
| `travas` | Funções `(nome, entrada) -> motivo ou None` | se devolverem um motivo, a ação para e espera aprovação |
| `sinais` | Tipos extras de sinal ruim para `sinalizar` | vão ao humano como os do núcleo |
| `verificacoes` | Checagens próprias que o Planejador pode usar como critério de etapa | rodam no lugar de `pytest`/`python` naquela etapa |
| `instrucoes` | Texto extra por fase (`briefing`, `planejador`, `executor`, `revisor`) | vem depois das regras do núcleo, nunca no lugar delas. O Briefing também lê as das outras fases, para definir o "pronto" com o que o projeto pede |
| `formatos` | O formato de cada arquivo da entrega: `{"saida/itens.csv": "colunas, na ordem: codigo, nome, origem"}` | entra no briefing como está escrito, e todas as fases o recebem; se o modelo o reescrever, vale o seu |

O `efeito` de cada ferramenta diz o que ela faz no mundo:

- `"leitura"`: só lê. Sempre permitida.
- `"local"`: muda algo só dentro da pasta de trabalho. Precisa estar no plano da etapa.
- `"externo"`: alcança terceiros ou algo fora da tarefa (publica, envia, paga, apaga). Sempre
  para no portão e espera aprovação, e a etapa que a usa só roda depois que o Revisor aprovou a
  entrega. **É o padrão**: se você não disser o efeito, a ferramenta é
  tratada como a mais arriscada. Depois da aprovação, ela roda de verdade (é código seu).

### Exemplo: um blog

O exemplo completo, testado, está em [`exemplos/blog/extensao_blog.py`](../exemplos/blog/extensao_blog.py).
O essencial:

```python
import agentes

def publicar(entrada, ctx):
    ...  # chama a API do seu site
    return agentes.Saida("publicado")

def trava_pasta_publica(nome, entrada):
    if nome == "escrever_arquivo" and entrada.get("caminho", "").startswith("publico/"):
        return "a pasta publico/ vai direto para o site"
    return None

def checar_post(argumentos, ctx):
    texto = ctx.dentro(argumentos[0]).read_text()
    ok = texto.startswith("# ") and "TODO" not in texto
    return ok, "post dentro do guia" if ok else "falta título ou ainda tem TODO"

extensao = agentes.Extensao(
    nome="blog",
    ferramentas=(
        agentes.Ferramenta("consultar_guia_de_estilo", "Devolve o guia de estilo do blog.",
                           lambda e, ctx: open("guia.md").read(), efeito="leitura"),
        agentes.Ferramenta("publicar_post", "Publica o post. Sempre espera aprovação.", publicar,
                           parametros={"titulo": {"type": "string"}, "corpo": {"type": "string"}},
                           obrigatorios=("titulo", "corpo"), efeito="externo",
                           motivo_aprovacao="publicação no blog", campo_marca_ia="corpo"),
    ),
    travas=(trava_pasta_publica,),
    sinais={"tom_inadequado": "o texto ficaria ofensivo ou enganoso para os leitores"},
    verificacoes=(agentes.Verificacao("checar_post", "confere título e rascunho de um post", checar_post),),
    instrucoes={"executor": "Antes de escrever, chame consultar_guia_de_estilo e siga o guia."},
)
```

Rodando com ela:

```python
agentes.rodar("Escreva o post da semana a partir de notas.md", pasta="trabalho", extensoes=[extensao])
```

```bash
agentes rodar "Escreva o post da semana a partir de notas.md" --pasta trabalho --extensao meu_blog:extensao
```

Mais exemplos, em projetos reais (uma biblioteca, uma documentação e um repositório de dados), estão em
[`exemplos/casos-de-uso/`](../exemplos/casos-de-uso/).

`--extensao modulo:objeto` pode repetir. O objeto pode ser uma `Extensao`, uma lista delas, ou
uma função sem argumentos que devolve uma delas. O módulo é procurado também na pasta atual.

Antes de rodar, `agentes.validar(extensao)` confere a extensão e diz tudo o que está errado de
uma vez.

## 4. O que uma extensão não consegue fazer

Isso é de propósito, e tem teste para cada item (`tests/test_extensoes.py`):

- Substituir uma ferramenta do núcleo (`enviar_email`, `escrever_arquivo`, `concluir_etapa`...).
  O nome é recusado.
- Tirar a trava de pagamentos, contratos, envios a terceiros ou exclusões. Uma trava extra só
  consegue **pedir** aprovação; devolver `None` não libera nada.
- Desligar o isolamento e a guarda do Executor (sem rede, sem escrever fora da pasta, sem apagar entradas).
- Apagar as regras do núcleo nas instruções: o texto da extensão vem depois, num bloco próprio.
- Retomar uma rodada sem a extensão com que ela começou: o sistema recusa, porque isso poderia
  tirar travas que o projeto pôs.

Se uma trava sua der erro, o Porteiro pede aprovação (falha para o lado seguro). Se uma
ferramenta sua der erro, o erro volta ao modelo como resultado da ferramenta; o laço continua.

### O que fica com você

- As funções da extensão rodam no processo do laço, não no processo isolado do Executor. A
  guarda não as cobre: são código seu, de confiança, e o modelo só propõe as chamadas. Declare
  o `efeito` com honestidade. Use `ctx.dentro(caminho)` para não sair da pasta de trabalho.
- Uma `Verificacao` deve só ler a pasta de trabalho. Não rode por ela código escrito pelo modelo
  (por exemplo `npm test`): isso rodaria fora do isolamento. Para projetos em outras linguagens, o
  caminho seguro é o Executor em contêiner sem rede, previsto para a v1.
- Se você escrever o seu próprio canal de aprovação (seção 6), ele decide as aprovações. Um
  canal que aprova tudo sozinho desliga, na prática, a pergunta ao humano.

## 5. Trocar o motor

Qualquer objeto com o método `responder(...)` do protocolo `agentes.Modelo` serve:

```python
agentes.rodar("...", pasta="trabalho", modelo=MeuMotor())
```

Na linha de comando: `--motor meu_modulo:fabrica`, onde `fabrica(nome=..., esforco=...)` devolve
o motor. Os motores do núcleo são `claude-code` (padrão) e `api` (precisa de
`pip install "sistema-agentes[api]"` e de uma chave de API).

## 6. Trocar o canal de aprovação

Por padrão, perguntas e aprovações aparecem no terminal. Para usar outro canal (uma fila, um
chat, uma tela do seu sistema), implemente `agentes.Humano`:

```python
class MeuCanal:
    def intervir(self, i: agentes.Intervencao) -> agentes.RespostaHumano:
        # i.tipo: "pergunta", "aprovacao" ou "sinal"; i.rascunho traz o que vai sair
        resposta = perguntar_no_meu_sistema(i.texto, i.rascunho, i.recomendacao)
        if i.tipo == "aprovacao":
            return agentes.RespostaHumano(resposta.texto, aprovado=resposta.aprovou)
        if i.tipo == "sinal":
            return agentes.RespostaHumano(resposta.texto, parar=resposta.parar)
        return agentes.RespostaHumano(resposta.texto)

agentes.rodar("...", pasta="trabalho", humano=MeuCanal())
```

## 7. Testar a sua extensão sem gastar

`agentes.ModeloRoteirizado` e `agentes.HumanoRoteirizado` rodam o laço inteiro com respostas
escritas por você, sem rede e sem custo. Veja `test_laco_com_extensao_do_exemplo` em
`tests/test_extensoes.py`.

## 8. Projetos que não são em Python

A extensão é um arquivo Python, mas o seu projeto não precisa ser. Um projeto em outra linguagem
pode ter só um `agentes_extensao.py` na raiz e chamar a linha de comando com `--extensao`. As
ferramentas da extensão podem chamar o que o seu projeto já tem (uma API, um comando).
