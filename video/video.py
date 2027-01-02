"""Arma el video: python3 video.py CARPETA [s t1 t2...]  (con s, solo cuadros de prueba)"""
import sys,time,base64,subprocess,threading,http.server,os,shutil
from playwright.sync_api import sync_playwright
AQ=os.path.dirname(os.path.abspath(__file__));C=os.path.abspath(sys.argv[1])
for f in('i.html','er.json'):shutil.copy(f'{AQ}/{f}',C)
os.chdir(C)
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(s,*a):pass
h=http.server.ThreadingHTTPServer(('127.0.0.1',0),Q);threading.Thread(target=h.serve_forever,daemon=True).start()
with sync_playwright() as p:
    b=p.chromium.launch();g=b.new_page(viewport={'width':1080,'height':1920});err=[]
    g.on('console',lambda m:print(m.text[:500]));g.on('pageerror',lambda m:(err.append(m),print('ERROR',m)));g.goto(f'http://127.0.0.1:{h.server_address[1]}/i.html');g.wait_for_function('window.ok',timeout=60000)
    j=lambda s:base64.b64decode(g.evaluate(s).split(',')[1])
    if len(sys.argv)>2:
        for t in sys.argv[3:]:open(f's{t}.jpg','wb').write(j(f'f({t})'))
    else:
        import json;n=int(json.load(open('datos.json'))['dur']*30);a=time.time()
        F=subprocess.Popen('ffmpeg -y -loglevel error -f image2pipe -framerate 30 -c:v mjpeg -i - -c:v libx264 -crf 18 -preset veryfast -pix_fmt yuv420p v.mp4'.split(),stdin=subprocess.PIPE)
        for i in range(n):F.stdin.write(j(f'f({i/30})'))
        F.stdin.close();F.wait();print(n,'cuadros en',round(time.time()-a),'s')
    open('portada.jpg','wb').write(j('PORT()'))
    if err:sys.exit(1)
