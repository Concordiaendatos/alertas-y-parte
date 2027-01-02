"""Concordia en Datos: noticia y guion del río Uruguay en Concordia.
No escribe libremente: completa frases fijas con la medición oficial. Jorge lo lee en Telegram y decide si se hace el video."""
ALERTA,EVACUACION=11.0,12.5
PREGUNTAS={"cerca":["¿Vivís cerca del río?","¿Tenés pensado ir a la costa?"],"alerta":["¿Vivís cerca del río?","¿Tenés familia cerca del río?"],
 "evacuacion":["¿Vivís en una zona baja?","¿Tenés familia cerca del río?"],"baja":["¿Cómo está el río?","¿Ya bajó el río?"]}
CARTEL={"cerca":"CERCA DE LA ALERTA","alerta":"NIVEL DE ALERTA","evacuacion":"NIVEL DE EVACUACIÓN","baja":"EL RÍO BAJÓ"}
ICONO={"cerca":"🔵","alerta":"🟠","evacuacion":"🔴","baja":"🟢"}
def m(v): return f"{v:.2f}".replace(".",",")
def cms(n): return f"{n} centímetro{'' if n==1 else 's'}"
def nivel(h): return 3 if h>=EVACUACION else 2 if h>=ALERTA else 1 if h>=10.7 else 0
def decidir(h,antes,ultima):
    """Qué contar: compara la altura con el último nivel avisado. Devuelve (caso, nivel nuevo) o (None, nivel)."""
    n=nivel(h)
    if n>antes: return {1:"cerca",2:"alerta",3:"evacuacion"}[n],n
    if antes==3 and n<3: return ("baja_evac" if n==2 else "baja",n) if h<=EVACUACION-.05 else (None,3)  # margen: que no vaya y venga por 1 cm
    if antes==2 and n<2: return ("baja",n) if h<=ALERTA-.05 else (None,2)
    if antes==1 and n==0: return None,(0 if h<10.5 else 1)
    if n>=2 and ultima is not None and abs(h-ultima)>=.5: return "sigue",n
    return None,n
def armar(r,caso,usadas=()):
    """r = {altura, variacion (m o None), perspectiva, fuente, fecha}"""
    h=r["altura"];n=nivel(h)
    tipo={"baja_evac":"alerta","sigue":"evacuacion" if n==3 else "alerta"}.get(caso,caso)
    ult={q:i for i,q in enumerate(usadas)};preg=min(PREGUNTAS[tipo],key=lambda q:(ult.get(q,-1),PREGUNTAS[tipo].index(q)))
    falta=round((ALERTA-h)*100);R="El río Uruguay"
    que={"cerca":f"{R} está a {cms(falta)} del nivel de alerta en Concordia.","alerta":f"{R} está en nivel de alerta en Concordia.",
     "evacuacion":f"{R} llegó al nivel de evacuación en Concordia.","baja":f"{R} bajó del nivel de alerta en Concordia.",
     "baja_evac":f"{R} bajó del nivel de evacuación en Concordia, pero sigue en alerta.",
     "sigue":f"{R} sigue en nivel de {'evacuación' if n==3 else 'alerta'} en Concordia."}[caso]
    v=r.get("variacion");cm=round(v*100) if v is not None else None
    mide=f"Mide {m(h)} metros"+("" if cm is None else ", igual que en la medición anterior" if cm==0 else f", y {'subió' if cm>0 else 'bajó'} {cms(abs(cm))} desde la medición anterior")+"."
    ref=f"La alerta es a los 11 metros{'' if n==1 or caso=='baja' else ', y la evacuación, a los 12,50'}."
    pe=(r.get("perspectiva") or "").lower()
    hacia=[t for k,t in (("ascen","en ascenso"),("crec","en ascenso"),("descen","en descenso"),("baja","en descenso"),("establ","estable"),("estac","estable"),("perman","estable")) if k in pe and not(k=="crec" and "decrec" in pe)]
    if "decrec" in pe: hacia.append("en descenso")
    hacia=hacia[0] if len(set(hacia))==1 else None  # si el informe no es claro, no se dice nada
    L=[preg,que,mide,ref];
    if hacia: L.append(f"Según el INA, en los próximos días seguiría {hacia}.")
    k=len(L);zona=("SI VIVÍS EN ZONA BAJA","seguí a Defensa Civil","casa","oscuro")
    if tipo=="baja": C=[("Puede volver a subir: seguí los partes oficiales.",("PUEDE VOLVER A SUBIR","seguí los partes oficiales","agua","oscuro"))]
    else:
        C=[(f"Si vivís en una zona baja, seguí {'las indicaciones' if n==3 else 'los avisos'} de Defensa Civil.",zona)]
        C.append(("Y mirá el parte oficial antes de ir a la costa.",("ANTES DE IR A LA COSTA","mirá el parte oficial","agua","oscuro")) if tipo=="cerca" else ("Y no cruces calles con agua.",("NO CRUCES","calles con agua","agua","rojo")))
    L+=[a for a,_ in C]+["Ante una emergencia, llamá al 103."]
    E=[{"t":"inicio","l":0},{"t":"rio","l":2,"altura":h,"antes":round(h-(v or 0),2),"cm":cm,"cartel":f"{m(h)} m"},
       {"t":"consejos","l":k,"cajas":[dict(zip(("c1","c2","dib","color"),c)) for _,c in C]},{"t":"fin","l":len(L)-1}]
    nom="Instituto Nacional del Agua" if r.get("fuente")=="INA" else "Prefectura Naval Argentina"
    fe="/".join(str(int(q)) if len(q)<3 else q for q in r["fecha"].split("/")[:2]) if r.get("fuente")=="INA" else r["fecha"]
    return {"tipo":"rio","nivel":tipo,"reel":tipo in("alerta","evacuacion"),"tema":"RÍO URUGUAY","fondo":"rio","cartel":"EL RÍO SIGUE EN ALERTA" if caso=="baja_evac" else CARTEL[tipo],
     "cartel_fecha":f"Concordia · {m(h)} metros","fuente":nom,"emitida":fe,"comparti":"COMPARTILO CON QUIEN VIVA CERCA DEL RÍO","poligonos":[],"pregunta":preg,"frases":L,"escenas":E,
     "descripcion":"\n\n".join(["🌊 "+que+" "+mide," ".join(L[3:-1]),"📞 Emergencias: Defensa Civil 103.",f"Fuente: {nom}, medición del {fe}. La situación puede cambiar: seguí los avisos oficiales.","Video hecho con IA. #Concordia #RíoUruguay #EntreRíos"])}
def mensaje(P,prueba=False):
    """Lo que le llega a Jorge: noticia, guion y cómo contestar."""
    L=P["frases"];mi=next(x for x in P["escenas"] if x["t"]=="rio")
    return "\n".join(([ "🧪 ES UNA PRUEBA: los datos son de ejemplo.",""] if prueba else [])+[f"🌊 NOTICIA DEL RÍO {ICONO[P['nivel']]}",L[1],L[2],f"Fuente: {P['fuente']}, medición del {P['emitida']}.","",
     "🎬 GUION DEL VIDEO"]+[f"{i}. {f}" for i,f in enumerate(L,1)]+["",f"Iría como {'REEL' if P['reel'] else 'HISTORIA'} en Instagram y Facebook.","",
     "¿Lo autorizás? Contestame acá:","SI = armo el video y te lo mando","NO = lo descarto","Si no contestás en 24 horas, no se hace. Nada se publica solo."])
