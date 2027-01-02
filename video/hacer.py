"""Concordia en Datos: arma los videos de alerta pendientes y se los manda SOLO a Jorge por Telegram. No publica nada."""
import json,os,re,shutil,subprocess,sys,tempfile,uuid,urllib.request
from datetime import datetime,timedelta,timezone
AQ=os.path.dirname(os.path.abspath(__file__));sys.path.insert(0,AQ)
import guion,voz
ESTADO=os.path.join(AQ,"..","estado","videos.json");AR=timezone(timedelta(hours=-3))
def telegram(metodo,campos,archivo=None):
    b=uuid.uuid4().hex;c=b""
    for k,v in {"chat_id":re.sub(r"[^0-9-]","",os.environ["TELEGRAM_CHAT_ID"]),**campos}.items(): c+=f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    if archivo:
        k,ruta=archivo;c+=f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{os.path.basename(ruta)}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()+open(ruta,"rb").read()+b"\r\n"
    c+=f"--{b}--\r\n".encode();r=urllib.request.Request(f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/{metodo}",data=c,headers={"Content-Type":f"multipart/form-data; boundary={b}"})
    try: urllib.request.urlopen(r,timeout=180).read()
    except Exception as e: raise RuntimeError(f"Telegram no aceptó {metodo} ({type(e).__name__})") from None  # sin mostrar la clave en el registro
def correr(*a): subprocess.run([sys.executable,*a],check=True)
def un_video(a,E,cfg,ahora,guardar=lambda:None):
    rio=a.get("tipo")=="rio";P=a["plan"] if a.get("plan") else guion.armar(a,E["preguntas"],ahora)
    if cfg.get("auspicio") and not rio and (P["nivel"]!="roja" or cfg.get("auspicio_en_roja")): P["auspicio"]=cfg["auspicio"]
    if a.get("prueba"): P["prueba"]=True
    C=tempfile.mkdtemp();n=len(" ".join(P["frases"]));mes=ahora.strftime("%Y-%m");G=E["gasto"]
    if G.get("mes")!=mes: G.clear();G.update(mes=mes,caracteres=0)
    if P.get("auspicio",{}).get("logo"): shutil.copy(os.path.join(AQ,P["auspicio"]["logo"]),C)
    falta=""
    try:
        if not os.environ.get("ELEVENLABS_API_KEY"): raise voz.SinVoz("falta cargar la clave de ElevenLabs")
        if G["caracteres"]+n>cfg["tope_caracteres_mes"]: raise voz.SinVoz("se llegó al tope mensual de voz")
        G["caracteres"]+=n;guardar();voz.grabar(P,C,cfg)
    except voz.SinVoz as e: falta=str(e);json.dump(guion.tiempos(P),open(f"{C}/datos.json","w"),ensure_ascii=False)
    json.dump(P,open(f"{C}/plan.json","w"),ensure_ascii=False)
    correr(f"{AQ}/son.py",C);correr(f"{AQ}/video.py",C);v=f"{C}/{a.get('tipo','alerta')}-{P['nivel']}.mp4"
    subprocess.run(["ffmpeg","-y","-loglevel","error","-i",f"{C}/v.mp4","-i",f"{C}/mix.wav","-c:v","copy","-c:a","aac","-b:a","192k","-movflags","+faststart",v],check=True)
    reel=P.get("reel",P["nivel"]!="amarilla")
    telegram("sendVideo",{"caption":("🧪 ES UNA PRUEBA: no lo publiques." if P.get("prueba") else "🎬 Video listo. Subilo como "+("REEL" if reel else "HISTORIA")+" en Instagram y Facebook.\nNo se publicó: queda en vos.")+(f"\n⚠️ Va SIN VOZ: {falta}." if falta else ""),"width":1080,"height":1920,"supports_streaming":"true"},("video",v))
    if reel: telegram("sendDocument",{"caption":"Portada del Reel"},("document",f"{C}/portada.jpg"));telegram("sendMessage",{"text":P["descripcion"]})
    if not P.get("prueba"): E["preguntas"]=(E["preguntas"]+[P["pregunta"]])[-30:]
    return C
def main(ahora=None):
    ahora=ahora or datetime.now(AR)
    try: E=json.load(open(ESTADO,encoding="utf-8"))
    except FileNotFoundError: return
    cfg=json.load(open(f"{AQ}/config.json",encoding="utf-8"));E.setdefault("preguntas",[]);E.setdefault("gasto",{})
    def guardar(): json.dump(E,open(ESTADO,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
    for a in list(E.get("cola",[])):
        a["intentos"]=a.get("intentos",0)+1;guardar()  # se anota antes: si se corta, no reintenta (ni gasta voz) sin fin
        ultimo=a["intentos"]>=2
        try:
            if a["intentos"]>2: raise RuntimeError("se cortó dos veces")
            un_video(a,E,cfg,ahora,guardar);E["cola"].remove(a)
        except guion.NoEntiendo as e:
            E["cola"].remove(a);telegram("sendMessage",{"text":f"🎬 No armé el video de «{a['titulo']}»: {e}. Los datos siguen valiendo: miralos en el aviso anterior."})
        except Exception as e:
            print("Falló el video:",type(e).__name__,e)
            if ultimo: E["cola"].remove(a);guardar();telegram("sendMessage",{"text":f"🎬 No pude armar el video de «{a['titulo']}» después de 2 intentos. Hay que revisarlo."})
        guardar()
if __name__=="__main__": main()
