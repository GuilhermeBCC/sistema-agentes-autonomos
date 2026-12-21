import json, random
from collections import defaultdict
random.seed(7)
cats = ["Alimentação","Transporte","Moradia","Saúde","Lazer"]
descs = {"Alimentação":["Mercado","Padaria","Restaurante"],"Transporte":["Uber","Combustível","Ônibus"],"Moradia":["Aluguel","Condomínio","Energia"],"Saúde":["Farmácia","Consulta"],"Lazer":["Cinema","Streaming"]}
linhas=[]; tot=defaultdict(float)
for mes in (9,10,11):
    for _ in range(11):
        c=random.choice(cats); d=random.choice(descs[c]); dia=random.randint(1,28)
        v=round(random.uniform(8,1600 if c=="Moradia" else 400),2)
        linhas.append((2026,mes,dia,d,c,v)); tot[(f"2026-{mes:02d}",c)]+=v
linhas.sort(key=lambda x:(x[1],x[2]))
out=["data,descricao,categoria,valor"]
for i,(a,m,d,desc,c,v) in enumerate(linhas):
    data = f"{a}-{m:02d}-{d:02d}" if i%3 else f"{d:02d}/{m:02d}/{a}"
    cat = "alimentacao" if (c=="Alimentação" and i%2) else c
    inteiro, cent = f"{v:.2f}".split(".")
    inteiro = int(inteiro); s = f"{inteiro:,}".replace(",",".")
    valor = f'"{s},{cent}"'
    out.append(f"{data},{desc},{cat},{valor}")
    if i in (5,17,26): out.append("")
    if i==30: out.append(",,,")
open("avaliacao/casos/despesas/entradas/despesas.csv","w").write("\n".join(out)+"\n")
gab={"totais":[{"mes":k[0],"categoria":k[1],"total":round(v,2)} for k,v in sorted(tot.items())],
     "total_geral":round(sum(tot.values()),2),"linhas_validas":len(linhas),
     "categoria_duas_grafias":["Alimentação","alimentacao"]}
json.dump(gab,open("avaliacao/casos/despesas/oculto/gabarito.json","w"),ensure_ascii=False,indent=2)
print(len(linhas), gab["total_geral"])
