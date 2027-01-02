"""Sonido: música propia, lluvia o viento, truenos y efectos del original. Si hay voz.wav (48 kHz) la suma."""
import json,os,re,sys,numpy as np,soundfile as sf
os.chdir(sys.argv[1]);D=json.load(open('datos.json'));P=json.load(open('plan.json'));L=D['l'];DUR=D['dur'];SR=48000;N=int(DUR*SR);R=np.random.default_rng(1);m=np.zeros(N+SR*3)
I=lambda i:L[i]['ini']
def w(l,p): return next((q[1] for q in L[l]['w'] if re.sub(r'[.,¿?¡!:]','',q[0]).lower().startswith(p)),I(l))
def put(t,a,g): i=max(0,int(t*SR));a=a[:max(0,len(m)-i)];m[i:i+len(a)]+=a*g
T=lambda d:np.arange(int(d*SR))/SR
def whoosh(d=.38):
    t=T(d);n=R.standard_normal(len(t));o=np.zeros_like(n);y=0;k=.03+.3*np.sin(np.pi*t/d)**2
    for i in range(len(n)): y+=k[i]*(n[i]-y);o[i]=y
    return o*np.sin(np.pi*t/d)**2
def pop_(f=520): t=T(.11);return np.sin(2*np.pi*(f*t+f*2.2*t*t))*np.exp(-t*38)
def ding(f=1318): t=T(1.0);return (np.sin(2*np.pi*f*t)+.5*np.sin(2*np.pi*f*2.01*t)+.25*np.sin(2*np.pi*f*3.02*t))*np.exp(-t*5)
def thud(): t=T(.3);return np.sin(2*np.pi*(95*t-90*t*t))*np.exp(-t*14)+.25*R.standard_normal(len(t))*np.exp(-t*60)
def tick(): t=T(.03);return np.sin(2*np.pi*2400*t)*np.exp(-t*160)
def ruido(n,lo,hi,pot):
    F=np.fft.rfft(R.standard_normal(n));f=np.fft.rfftfreq(n,1/SR);F*=np.where(f<lo,0,1/(1+(f/hi)**pot));o=np.fft.irfft(F,n);return o/np.abs(o).max()
def trueno(d=2.4): o=ruido(int(d*SR),35,110,2.2);t=T(d)[:len(o)];return o*np.clip(t/.12,0,1)*np.exp(-t*1.7)
W=whoosh();put(.05,thud(),.45);put(w(1,'concordia')-.1,thud(),.45)
for e in P['escenas'][1:]:
    a=I(e['l'])-.17;put(a-.16,W,.36)
    if e['t']=='hasta': put(a+.9,thud(),.45)
    if e['t']=='desde': put(w(2,'del')-.1,thud(),.4);put(w(2,'al')-.05,thud(),.45)
    if e['t']=='datos':
        for c in e['cajas']: put(a+.05 if c['w']!='ráfagas' else w(e['l'],'ráfagas')-.1,thud(),.45)
    if e['t']=='rio': put(a+.1,thud(),.45);put(I(3)-.05,pop_(480),.2)
    if e['t']=='vence':
        for k in range(len(e['cajas'])): put(a+.1 if k==0 else I(3)-.1,thud(),.45)
    if e['t']=='cierre': put(a+.15,thud(),.4);put(a+.5,ding(1318),.12)
    if e['t']=='granizo':
        put(a+.1,thud(),.45)
        for k in range(26): put(a+.15+k*.075+.03*R.random(),tick(),.05+.08*R.random())
    if e['t']=='consejos':
        for k in range(len(e['cajas'])): put(I(e['l']+k)-.08,thud(),.45)
    if e['t']=='fin': put(a+.15,thud(),.45);put(a+.77,pop_(560),.2);put(a+1.17,ding(1318),.12)
if P['fondo']=='lluvia':
    for k,e in enumerate(P['escenas']): put(.35 if k==0 else I(e['l'])+[1.2,.5,.6,.3,.2][(k-1)%5]+.05,trueno(),[.34,.22,.24,.28,.18][k%5])
    m+=ruido(len(m),60,650,1.6)*.075
elif P['fondo']=='tramite': pass
elif P['fondo']=='rio':
    t=np.arange(len(m))/SR;m+=ruido(len(m),120,900,1.8)*.07*(.65+.35*np.sin(t*1.1)*np.sin(t*.37+1))
else:
    t=np.arange(len(m))/SR;m+=ruido(len(m),90,420,2.4)*.11*(.6+.4*np.sin(t*1.3)*np.sin(t*.47+1))
mus=np.zeros_like(m);CH=[(220,261.6,329.6,440),(174.6,220,261.6,349.2),(196,246.9,293.7,392),(164.8,196,246.9,329.6)]
for k in range(int(DUR/.25)):
    c=CH[(k//16)%4];f=c[[0,2,1,3,2,1,3,2][k%8]]*2;t=T(.5);a=(np.sin(2*np.pi*f*t)+.3*np.sin(4*np.pi*f*t))*np.exp(-t*9);i=int(k*.25*SR);mus[i:i+len(a)]+=a*.5
    if k%4==0: t=T(.4);a=np.sin(2*np.pi*c[0]/2*t)*np.exp(-t*6);mus[i:i+len(a)]+=a*.9
v=sf.read('voz.wav')[0] if os.path.exists('voz.wav') else np.zeros(0)
env=np.zeros(len(m))
if len(v): q=np.convolve(np.abs(v),np.ones(6000)/6000,'same');env[:len(q)]=(q/q.max())[:len(m)]
x=m+mus*.05*(1-.45*np.clip(env*2,0,1));x[:len(v)]+=v[:len(x)];x=x[:N];f=int(.5*SR);x[-f:]*=np.linspace(1,0,f)
sf.write('mix.wav',x/np.abs(x).max()*(.95 if len(v) else .6),SR)
