"""Concordia en Datos: del texto oficial del SMN al guion del video de alerta (formato "¿Salís hoy?").
No escribe libremente: completa frases aprobadas con los datos del SMN. Si no entiende algo, no arma el video."""
import json,re,sys
from datetime import datetime,timedelta
DIAS=["lunes","martes","miércoles","jueves","viernes","sábado","domingo"]
NIVEL={"Moderate":"amarilla","Severe":"naranja","Extreme":"roja"}
FENOMENO={"tormenta":("tormentas","ALERTA POR TORMENTAS","lluvia"),"lluvia":("lluvias","ALERTA POR LLUVIAS","lluvia"),"viento":("viento","ALERTA POR VIENTO","viento")}
PREGUNTAS={"roja":["¿Estás en un lugar seguro?"],
 "granizo":["¿El auto duerme en la calle?"],
 "rafagas":["¿Tenés algo suelto en el patio?","¿Guardaste las macetas?"],
 "lluvia":["¿Limpiaste las rejillas?","¿Se junta agua en tu calle?"],
 "hoy":["¿Salís hoy?","¿Tenés que viajar hoy?"],
 "noche":["¿Salís esta noche?","¿Volvés tarde hoy?"],
 "manana":["¿Tenés planes para mañana?","¿Mañana salís temprano?"]}
# clave: (qué tiene que decir el SMN, voz, cartel 1, cartel 2, dibujo, color)
CONSEJOS={"casa":(r"evit[áa] salir|permanec|qued[áa]te","Si podés, quedate en casa.","SI PODÉS,","QUEDATE EN CASA","casa","oscuro"),
 "agua":(r"no cruces|calles? (anegad|inundad|con agua)","Y no cruces calles con agua.","NO CRUCES","calles con agua","agua","rojo"),
 "suelto":(r"arrastrad|macetas","Entrá o asegurá lo que pueda volarse.","ENTRÁ LO QUE","PUEDA VOLARSE","maceta","oscuro"),
 "refugio":(r"al aire libre.*refugio","Si te agarra en la calle, buscá refugio en un lugar cerrado.","BUSCÁ REFUGIO","en un lugar cerrado","casa","rojo"),
 "arboles":(r"no te refugies debajo","No te refugies debajo de árboles ni carteles.","NO TE REFUGIES","bajo árboles ni carteles","arbol","rojo"),
 "desagues":(r"desag[üu]es","Limpiá los desagües y no saques la basura.","NO SAQUES LA BASURA","y limpiá los desagües","agua","oscuro"),
 "ventanas":(r"alejate de puertas","Alejate de puertas y ventanas.","ALEJATE DE","PUERTAS Y VENTANAS","casa","oscuro")}
class NoEntiendo(Exception): pass
def hora_voz(d):
    h=d.hour
    if d.minute: b=f"a las {h} y {d.minute}"; return b
    if h==0: return "a la medianoche"
    if h==12: return "al mediodía"
    n=["","una","dos","tres","cuatro","cinco","seis","siete","ocho","nueve","diez","once"][h%12]
    return f"a la{'' if h%12==1 else 's'} {n} de la "+("madrugada" if h<6 else "mañana" if h<12 else "tarde" if h<20 else "noche")
def hora_cartel(d): return f"{d.hour}:{d.minute:02d} h" if d.minute else f"{d.hour} h"
def redondear(d): return (d+timedelta(seconds=59)).replace(second=0,microsecond=0)
def elegir(grupos,usadas):
    """De las preguntas que corresponden a esta alerta, la que hace más que no se usa."""
    c=[q for g in grupos for q in PREGUNTAS[g]]
    ult={q:i for i,q in enumerate(usadas)}
    return min(c,key=lambda q:(ult.get(q,-1),c.index(q)))
def armar(a,usadas=(),ahora=None):
    desc=a["descripcion"];low=desc.lower();cons=a.get("consejos","")
    nivel=NIVEL.get(a["severidad"]);fen=next((v for k,v in FENOMENO.items() if k in a["evento"].lower()),None)
    if not nivel or not fen: raise NoEntiendo(f"nivel o fenómeno que no conozco: {a['severidad']} / {a['evento']}")
    emi=datetime.fromisoformat(a["emitida"]);ahora=ahora or emi
    d0,d1=datetime.fromisoformat(a["desde"]),redondear(datetime.fromisoformat(a["hasta"]))
    if d1<=ahora: raise NoEntiendo("la alerta ya venció")
    P={"nivel":nivel,"tema":fen[1],"fondo":fen[2],"emitida":f"{emi.day}/{emi.month}, {emi.hour}:{emi.minute:02d}","poligonos":a.get("poligonos",[])}
    L=[];E=[]  # frases y escenas
    # --- datos del SMN
    ll=re.search(r"precipitaci\w+[^.]*?entre (\d+) y (\d+) ?mm",low);vi=re.search(r"vientos?(?: del? (?:sector )?([\w ]+?))? con velocidades entre (\d+) y (\d+) ?km/h",low)
    rf=re.search(r"ráfagas[^.]*?(superar|alcanzar|superiores a|de hasta)[^.\d]*(\d+) ?km/h",low)
    gr="granizo" in low
    if not(ll or vi or rf): raise NoEntiendo("no encontré milímetros, viento ni ráfagas en el texto")
    # --- pregunta
    dd=(d0.date()-ahora.date()).days
    if nivel=="roja": grupos=["roja"]
    else:
        grupos=["manana"] if dd==1 else ["noche"] if dd<=0 and max(d0,ahora).hour>=18 else ["hoy"] if dd<=0 else []
        if rf and int(rf[2])>=70: grupos.append("rafagas")
        if ll and int(ll[2])>=50: grupos.append("lluvia")
        if gr: grupos.append("granizo")
        if not grupos: grupos=["rafagas"] if rf else ["lluvia"]
    P["pregunta"]=elegir(grupos,usadas);L+=[P["pregunta"],f"Concordia {'está en' if d0<=ahora else 'tiene'} alerta {nivel} por {fen[0]}."]
    P["cartel_fecha"]=f"Concordia · {DIAS[d0.weekday()]} {d0.day}" if d0>ahora else f"Concordia · {DIAS[ahora.weekday()]} {ahora.day}"
    E.append({"t":"inicio","l":0})
    # --- horario (las 0 h se dicen como la medianoche del día que termina)
    med=d1.hour==0 and d1.minute==0;u=d1-timedelta(minutes=1) if med else d1;ud=DIAS[u.weekday()]
    hasta=re.sub(r"^al ","el ",re.sub(r"^a ","",hora_voz(d1)));ch="24 h" if med else hora_cartel(d1)
    if d0<=ahora:
        hoy=u.date()==ahora.date()
        L.append("Rige hasta "+(hasta if hoy else f"la medianoche del {ud}" if med else f"el {ud} {hora_voz(d1)}")+".")
        E.append({"t":"hasta","l":2,"h0":ahora.hour+ahora.minute/60,"h1":d1.hour+d1.minute/60,"cartel":("HASTA LA MEDIANOCHE" if med else "HASTA EL MEDIODÍA" if d1.hour==12 and not d1.minute else f"HASTA LAS {ch}") if hoy else f"HASTA EL {ud.upper()}, {ch}"})
    else:
        p=DIAS[d0.weekday()];desde=re.sub(r"^al ","el ",re.sub(r"^a ","",hora_voz(d0)))
        L.append(f"El {p}, desde {desde} hasta {hasta}." if u.date()==d0.date() else f"Va del {p} {hora_voz(d0)} al {ud} {hora_voz(d1)}.")
        E.append({"t":"desde","l":2,"h0":d0.hour+d0.minute/60,"h1":d1.hour+d1.minute/60,"c0":f"{p.upper()} {d0.day} · {hora_cartel(d0)}","c1":f"{ud.upper()} {u.day} · {ch}"})
    # --- cuánto
    cj=[];s=""
    if rf: lim="hasta" if rf[1] in("alcanzar","de hasta") else "más de"
    if ll: s=f"Pueden caer entre {ll[1]} y {ll[2]} milímetros";cj.append({"t":"lluvia","a":int(ll[1]),"b":int(ll[2]),"mas":"superad" in low,"w":"pueden"})
    elif vi: s=f"Puede haber viento{' del '+vi[1] if vi[1] else ''} de entre {vi[2]} y {vi[3]} kilómetros por hora";cj.append({"t":"viento","a":int(vi[2]),"b":int(vi[3]),"de":vi[1] or "","w":"puede"})
    if rf: s=(s+", con ráfagas" if s else "Puede haber ráfagas")+f" de {lim} {rf[2]}"+("" if vi and not ll else " kilómetros por hora");cj.append({"t":"rafagas","v":int(rf[2]),"lim":lim,"w":"ráfagas"})
    L.append(s+".");E.append({"t":"datos","l":len(L)-1,"cajas":cj})
    if gr:  # siempre como posibilidad, con la fuerza que usa el SMN
        oc="ocasional" in low.split("granizo")[0][-30:]
        L.append("Y no se descarta que caiga granizo en algunos momentos." if oc else "Y es posible que caiga granizo." if "posible" in low.split("granizo")[0][-30:] else "El SMN advierte por posible caída de granizo.")
        E.append({"t":"granizo","l":len(L)-1,"sub":"en algunos momentos" if oc else "según el SMN"})
    # --- consejos: solo los que da el SMN en esta alerta
    orden=["suelto","arboles","casa","ventanas"] if fen[2]=="viento" else ["casa","agua","refugio","suelto","desagues"]
    if P["pregunta"] in PREGUNTAS["rafagas"]: orden=["suelto"]+orden
    if P["pregunta"] in PREGUNTAS["lluvia"]: orden=["desagues"]+orden
    ok=[k for k in dict.fromkeys(orden) if re.search(CONSEJOS[k][0],cons+" "+desc,re.I|re.S)][:2]
    if ok:
        E.append({"t":"consejos","l":len(L),"cajas":[dict(zip(("c1","c2","dib","color"),CONSEJOS[k][2:])) for k in ok]})
        L+=[CONSEJOS[k][1] if i or not CONSEJOS[k][1].startswith("Y ") else CONSEJOS[k][1][2:].capitalize() for i,k in enumerate(ok)]
    E.append({"t":"fin","l":len(L)});L.append("Ante una emergencia, llamá al 103.")
    # --- control: ningún número que no esté en el SMN
    for n in re.findall(r"\d+"," ".join(L[3:])):
        if n!="103" and not re.search(rf"\b{n}\b",desc): raise NoEntiendo(f"el número {n} no está en el texto del SMN")
    P["frases"]=L;P["escenas"]=E
    em={"lluvia":"⛈️","viento":"💨"}[fen[2]]
    P["descripcion"]="\n\n".join([f"{em} "+L[1]+" "+L[2]," ".join(L[3:-1]),"📞 Emergencias: Defensa Civil 103.",f"Fuente: Servicio Meteorológico Nacional, {P['emitida']}. El pronóstico puede cambiar: seguí los avisos oficiales.","Video hecho con IA. #Concordia #EntreRíos #Alerta"])
    return P
def tiempos(P):
    """Tiempos estimados para la prueba sin voz (con voz, salen de la grabación)."""
    t=.16;l=[]
    for i,f in enumerate(P["frases"]):
        w=[];i0=t
        for p in f.split():
            d=.10+.047*len(re.sub(r"\W","",p))+(.3 if p.strip(".,").isdigit() and len(p.strip('.,'))<3 else .42 if p.strip(".,").isdigit() else 0);w.append([p,round(t,3),round(t+d,3)]);t+=d+(.08 if p[-1]=="," else 0)
        l.append({"ini":round(i0,3),"fin":round(t,3),"w":w});t+=.33
    dur=t+1.4;amp=[0]*int(dur*30+30)
    for q in l:
        for _,a,b in q["w"]:
            for k in range(int(a*30),int(b*30)): amp[k]=.35+.45*abs(((k*7919)%97)/97-.5)*2
    return {"dur":round(dur,3),"l":l,"amp":amp}
