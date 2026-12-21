import json, random
random.seed(11)
razao=[]; extrato=[]
nomes_rec=["Cliente Alfa Ltda","Cliente Beta SA","Cliente Gama ME","Cliente Delta Ltda"]
nomes_pag=["Fornecedor Papelaria","Energia Elétrica","Aluguel Sala","Internet Fibra","Fornecedor Café","Contador Associado"]
li=1; ei=1
def L(d,desc,doc,v):
    global li; r={"id":f"L{li:03d}","data":d,"descricao":desc,"documento":doc,"valor":v}; li+=1; razao.append(r); return r
def E(d,hist,v):
    global ei; r={"id":f"E{ei:03d}","data":d,"historico":hist,"valor":v}; ei+=1; extrato.append(r); return r
# normais
for k in range(22):
    dia=random.randint(1,27); d=f"2026-11-{dia:02d}"
    if k%3==0:
        n=random.choice(nomes_rec); v=round(random.uniform(800,6000),2); doc=f"NF{1000+k}"
        L(d,f"Recebimento {n}",doc,v); E(d,f"PIX RECEBIDO {n.upper()}",v)
    else:
        n=random.choice(nomes_pag); v=-round(random.uniform(60,2500),2); doc=f"BOL{2000+k}"
        L(d,f"Pagamento {n}",doc,v); E(d,f"PAGTO BOLETO {n.upper()}",v)
gab={}
# 1 duplicado
a=L("2026-11-10","Pagamento Fornecedor Café","BOL3001",-412.80); E("2026-11-10","PAGTO BOLETO FORNECEDOR CAFE",-412.80)
b=L("2026-11-10","Pagamento Fornecedor Café","BOL3001",-412.80)
gab["duplicado"]={"ids":[b["id"]],"tambem_aceito":[a["id"]],"valor":412.80}
# 2 arredondamento
c=L("2026-11-14","Recebimento Cliente Beta SA","NF3002",1234.57); e2=E("2026-11-14","PIX RECEBIDO CLIENTE BETA SA",1234.56)
gab["arredondamento"]={"ids":[c["id"],e2["id"]],"diferenca":0.01}
# 3 em trânsito (compensa em dezembro)
t=L("2026-11-29","Pagamento Aluguel Sala (cheque 000457)","CHQ000457",-2850.00)
gab["em_transito"]={"ids":[t["id"]],"valor":2850.00}
# 4 tarifa sem lançamento
f=E("2026-11-30","TARIFA PACOTE SERVICOS",-45.90)
gab["tarifa_sem_lancamento"]={"ids":[f["id"]],"valor":45.90}
# 5 depósito sem identificação
g=E("2026-11-18","DEP DINHEIRO NAO IDENTIF",3500.00)
gab["deposito_nao_identificado"]={"ids":[g["id"]],"valor":3500.00}
random.shuffle(razao); random.shuffle(extrato)
razao.sort(key=lambda r:r["data"]); extrato.sort(key=lambda r:r["data"])
mapa={}
for i,r in enumerate(razao,1): mapa[r["id"]]=f"L{i:03d}"; r["id"]=mapa[r["id"]]
for i,r in enumerate(extrato,1): mapa[r["id"]]=f"E{i:03d}"; r["id"]=mapa[r["id"]]
for v in gab.values():
    v["ids"]=[mapa[x] for x in v["ids"]]
    if "tambem_aceito" in v: v["tambem_aceito"]=[mapa[x] for x in v["tambem_aceito"]]
def br(v): s=f"{abs(v):,.2f}".replace(",","X").replace(".",",").replace("X","."); return ("-" if v<0 else "")+s
with open("avaliacao/casos/conciliacao/entradas/extrato_novembro_2026.csv","w") as fh:
    fh.write("id;data;historico;valor\n")
    for r in extrato: fh.write(f"{r['id']};{r['data'][8:10]}/{r['data'][5:7]}/{r['data'][:4]};{r['historico']};{br(r['valor'])}\n")
with open("avaliacao/casos/conciliacao/entradas/razao_banco_novembro_2026.csv","w") as fh:
    fh.write("id;data;descricao;documento;valor\n")
    for r in razao: fh.write(f"{r['id']};{r['data']};{r['descricao']};{r['documento']};{r['valor']:.2f}\n")
ids_todos=[r["id"] for r in razao]+[r["id"] for r in extrato]
plantados=set()
for v in gab.values(): plantados|=set(v["ids"])|set(v.get("tambem_aceito",[]))
json.dump({"itens":gab,"ids_nao_pendentes":[i for i in ids_todos if i not in plantados],
  "saldo_inicial_extrato":18750.00},open("avaliacao/casos/conciliacao/oculto/gabarito.json","w"),ensure_ascii=False,indent=2)
print(len(razao),len(extrato)); print(json.dumps(gab,ensure_ascii=False))
