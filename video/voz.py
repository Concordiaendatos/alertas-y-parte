"""Voz de ElevenLabs con los tiempos de cada palabra. Un solo intento por video y tope mensual de caracteres."""
import base64,json,os,re,subprocess,urllib.request,urllib.error
import numpy as np,soundfile as sf
API="https://api.elevenlabs.io/v1"
class SinVoz(Exception): pass
def pedir(ruta,cuerpo=None):
    r=urllib.request.Request(API+ruta,data=json.dumps(cuerpo).encode() if cuerpo else None,headers={"xi-api-key":os.environ["ELEVENLABS_API_KEY"],"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(r,timeout=120) as x: return json.loads(x.read())
    except urllib.error.HTTPError as e: raise SinVoz(f"ElevenLabs respondió {e.code}")
    except Exception as e: raise SinVoz(f"no pude conectar con ElevenLabs ({type(e).__name__})")
def grabar(P,C,cfg):
    """Pide la voz y deja en la carpeta C: voz.wav (48 kHz) y datos.json (tiempos y boca)."""
    F=P["frases"];txt=" ".join(F);vid=cfg.get("voz_id")
    if not vid:
        v=[x for x in pedir("/voices").get("voices",[]) if x["name"].lower().startswith(cfg["voz"].lower())]
        if not v: raise SinVoz(f"no encontré la voz {cfg['voz']} en la cuenta")
        vid=v[0]["voice_id"]
    r=pedir(f"/text-to-speech/{vid}/with-timestamps?output_format=mp3_44100_128",{"text":txt,"model_id":cfg["modelo"],"voice_settings":{"stability":cfg["estabilidad"],"similarity_boost":cfg["similitud"]}})
    open(f"{C}/a.mp3","wb").write(base64.b64decode(r["audio_base64"]))
    subprocess.run(["ffmpeg","-y","-loglevel","error","-i",f"{C}/a.mp3","-ac","1","-af","highpass=f=60","-ar","48000",f"{C}/a.wav"],check=True)
    montar(F,r.get("alignment"),C);return len(txt)
def palabras(al):
    W=[];n=True
    for c,a,b in zip(al["characters"],al["character_start_times_seconds"],al["character_end_times_seconds"]):
        if not c.strip(): n=True;continue
        if n: W.append([c,a,b]);n=False
        else: W[-1][0]+=c;W[-1][2]=b
    return W
def montar(F,al,C,SR=48000,PAUSA=.33,COLA=1.75):
    x,_=sf.read(f"{C}/a.wav");dur=len(x)/SR;esp=" ".join(F).split();W=palabras(al) if al else []
    if [w[0] for w in W]!=esp:  # sin tiempos confiables: se reparten según el largo de cada palabra
        on=np.flatnonzero(np.abs(x)>.02*np.abs(x).max());a,b=on[0]/SR,on[-1]/SR;L=[len(p)+(9 if re.search(r"\d",p) else 1)+(5 if p[-1] in ".?!" else 2 if p[-1]=="," else 0) for p in esp];k=(b-a)/sum(L);W=[];t=a
        for p,l in zip(esp,L): W.append([p,t,t+l*k]);t+=l*k
    G=[];i=0
    for f in F: n=len(f.split());G.append(W[i:i+n]);i+=n
    out=[np.zeros(int(.16*SR))];l=[];t=.16;q=int(.008*SR)
    for j,g in enumerate(G):
        a=max(0,g[0][1]-.04,(G[j-1][-1][2]+g[0][1])/2 if j else 0);b=min(dur,g[-1][2]+.14,(g[-1][2]+G[j+1][0][1])/2 if j+1<len(G) else dur)
        s=x[int(a*SR):int(b*SR)].copy();s[:q]*=np.linspace(0,1,q);s[-q:]*=np.linspace(1,0,q);d=t-a
        l.append({"ini":round(g[0][1]+d,3),"fin":round(g[-1][2]+d,3),"w":[[p,round(u+d,3),round(v+d,3)] for p,u,v in g]})
        pa=max(0,PAUSA-(b-g[-1][2])) if j+1<len(G) else COLA;out+=[s,np.zeros(int(pa*SR))];t+=len(s)/SR+int(pa*SR)/SR
    y=np.concatenate(out);y=y/np.abs(y).max()*.9;sf.write(f"{C}/voz.wav",y,SR);h=SR//30
    e=np.array([np.sqrt((y[k:k+h]**2).mean()) for k in range(0,len(y),h)]);e=np.clip(e/np.percentile(e[e>.005],95),0,1);e[e<.12]=0
    json.dump({"dur":round(len(y)/SR,3),"l":l,"amp":[round(float(v),3) for v in e]+[0]*30},open(f"{C}/datos.json","w"),ensure_ascii=False)
