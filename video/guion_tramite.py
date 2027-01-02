"""Concordia en Datos: noticia y guion de un vencimiento (ATER o Municipalidad). Completa frases fijas con las fechas oficiales."""
from datetime import date,timedelta
DIAS=["lunes","martes","miércoles","jueves","viernes","sábado","domingo"]
MESES=["enero","febrero","marzo","abril","mayo","junio","julio","agosto","septiembre","octubre","noviembre","diciembre"]
ATER={"Automotor":("el Impuesto Automotor","IMPUESTO AUTOMOTOR","Si tu patente termina",["¿Tenés auto?","¿Ya pagaste la patente?"]),
 "Inmobiliario Urbano":("el Impuesto Inmobiliario Urbano","INMOBILIARIO URBANO","Si el dígito verificador de tu partida va",["¿Tenés casa o terreno?","¿Ya pagaste el Inmobiliario?"]),
 "Inmobiliario Rural":("el Impuesto Inmobiliario Rural","INMOBILIARIO RURAL","Si el dígito verificador de tu partida va",["¿Tenés un campo?"])}
D=date.fromisoformat
def dia(d): return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month-1]}"
def cart(d): return f"{DIAS[d.weekday()].upper()} {d.day}/{d.month}"
def juntar(ater,muni):
    """Un vencimiento por tributo y fecha: [{clase, primero, ...}] ordenados por fecha."""
    G={}
    for v in ater:
        if v["impuesto"] in ATER:  # el pago anual y la cuota 1 vencen el mismo día: van juntos
            G.setdefault((v["impuesto"],D(v["fecha"]).year,D(v["fecha"]).month),{}).setdefault(v["grupo"],[]).append((v["fecha"],v["concepto"]))
    R=[]
    for (imp,_,_),g in G.items():
        f={k:sorted({a for a,_ in x}) for k,x in g.items()};con=[c for x in g.values() for _,c in x]
        if len(g)!=2 or any(len(x)!=1 for x in f.values()): continue  # algo raro en la página: no se arma guion
        R.append({"clase":"ater","impuesto":imp,"grupos":sorted((x[0],k) for k,x in f.items()),"cuota":next((c.split(" (")[0].lower() for c in con if c.startswith("Cuota")),"cuota 1"),"anual":any("10%" in c for c in con),"primero":min(x[0] for x in f.values())})
    for v in muni.get("inmobiliaria",[]): R.append({"clase":"tgi",**v})
    for v in muni.get("comercial",[]): R.append({"clase":"comercial","primero":v["fecha"],**v})
    return sorted(R,key=lambda v:v["primero"])
def marca(v): return f"{v['clase']}|{v.get('impuesto','')}|{v['primero']}"
def proximo(L,hoy,avisados,dias=5): return next((v for v in L if 1<=(D(v["primero"])-hoy).days<=dias and marca(v) not in avisados),None)
def armar(v,usadas=()):
    c=[]  # tarjetas de fecha: (título, fecha)
    if v["clase"]=="ater":
        nom,tema,si,qs=ATER[v["impuesto"]];a,b=v["grupos"];x,y=D(a[0]),D(b[0]);ga,gb=a[1],b[1]
        L1=f"Se viene el vencimiento de la {v['cuota']} de {nom}."
        L2=f"{si} de {ga}, vence el {dia(x)}.";L3=f"Y si {'termina' if v['impuesto']=='Automotor' else 'va'} de {gb}, el {dia(y)}."
        t="PATENTE" if v["impuesto"]=="Automotor" else "VERIFICADOR";c=[(f"{t} DE {ga.upper()}",x),(f"{t} DE {gb.upper()}",y)]
        sub=f"ATER · {v['cuota']}";extra=[("Si pagás todo el año junto, tenés un 10 por ciento de descuento.",("PAGO ANUAL","10 % de descuento","porc","oscuro"))] if v["anual"] else []
        pago=("Podés pagar desde la aplicación Mi Entre Ríos.",("PAGÁ DESDE","la app Mi Entre Ríos","celu","oscuro"));fuente="ATER";niv="provincia";reg="#EntreRíos #ATER"
    else:
        niv="municipal";fuente="Municipalidad de Concordia, Boletín Oficial";extra=[];pago=("Podés pagar desde el Portal del Ciudadano.",("PAGÁ DESDE","el Portal del Ciudadano","celu","oscuro"));reg="#TasasMunicipales #EntreRíos"
        if v["clase"]=="tgi":
            tema="TASAS MUNICIPALES";qs=["¿Tenés casa en Concordia?","¿Ya pagaste las tasas?"];x,y=D(v["primero"]),D(v["segundo"]);L1="Se viene el vencimiento de las tasas Inmobiliaria y Sanitaria de Concordia."
            n=f"anticipo {v['anticipo']}"+(f" de {v['anio']}" if x.year!=v["anio"] else "");sub=f"Inmobiliaria y Sanitaria · anticipo {v['anticipo']}"
            if x==y: L2=f"El {n} vence el {dia(x)}.";L3="Esta vez hay una sola fecha para pagar.";c=[("ÚNICA FECHA",x)]
            else: L2=f"El primer vencimiento del {n} es el {dia(x)}.";L3=f"Y el segundo, el {dia(y)}.";c=[("1º VENCIMIENTO",x),("2º VENCIMIENTO",y)]
        else:
            tema="TASA COMERCIAL";qs=["¿Tenés un comercio?","¿Tenés un negocio en Concordia?"];x=D(v["primero"]);sub=f"Concordia · pago de {v['mes']}";L1="Se viene el vencimiento de la Tasa Comercial de Concordia."
            L2=f"El pago de {v['mes']} vence el {dia(x)}.";L3="Ese día también vence la declaración jurada anual." if v["mes"]=="diciembre" else None;c=[("PAGO DE "+v["mes"].upper(),x)]
    ult={q:i for i,q in enumerate(usadas)};preg=min(qs,key=lambda q:(ult.get(q,-1),qs.index(q)))
    L1=L1.replace(" de el "," del ")
    L=[preg,L1,L2]+([L3] if L3 else []);k=len(L);C=extra+[pago];L+=[a for a,_ in C]+["Compartilo con quien tenga que pagar."]
    E=[{"t":"inicio","l":0},{"t":"vence","l":2,"cajas":[{"n":n,"f":cart(d)} for n,d in c],"cartel":" Y ".join(f"{d.day}/{d.month}" for _,d in c)},
       {"t":"consejos","l":k,"cajas":[dict(zip(("c1","c2","dib","color"),q)) for _,q in C]},{"t":"cierre","l":len(L)-1}]
    return {"tipo":"tramite","nivel":niv,"reel":True,"robot":"tramix","tema":"VENCIMIENTOS","fondo":"tramite","cartel":tema,"cartel_fecha":sub,"fuente":fuente,"emitida":"calendario "+str(v.get("anio") or D(v["primero"]).year) if v["clase"]!="comercial" else "calendario "+str(D(v["primero"]).year-(v["mes"]=="diciembre")),
     "comparti":"COMPARTILO CON QUIEN TENGA QUE PAGAR","poligonos":[],"pregunta":preg,"frases":L,"escenas":E,"cartel_prueba":"PRUEBA · FECHAS DE EJEMPLO",
     "descripcion":"\n\n".join(["🗓️ "+L1+" "+" ".join(L[2:k])," ".join(a for a,_ in C),f"Fuente: {fuente}. Si la fecha cae en día inhábil, pasa al siguiente día hábil. Puede haber prórrogas: confirmá antes de pagar.","Video hecho con IA. #Concordia "+reg])}
def mensaje(P,link,prueba=False):
    L=P["frases"];k=P["escenas"][2]["l"]
    return "\n".join((["🧪 ES UNA PRUEBA: son fechas de ejemplo.",""] if prueba else [])+["🟠 NOTICIA DE VENCIMIENTOS (Trámix 6)"]+L[1:k]+[f"Fuente: {P['fuente']}",link,"","🎬 GUION DEL VIDEO"]+[f"{i}. {f}" for i,f in enumerate(L,1)]
     +["",f"Iría como {'REEL' if P['reel'] else 'HISTORIA'} en Instagram y Facebook.","","¿Lo autorizás? Contestame acá:","SI = armo el video y te lo mando","NO = lo descarto","Si no contestás en 24 horas, no se hace. Nada se publica solo."])
