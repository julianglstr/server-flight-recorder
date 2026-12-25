#!/usr/bin/python3
"""Flugschreiber, Empfaenger (laeuft auf einem zweiten Geraet): merkt sich Messwerte, erkennt Ausfaelle, schreibt Berichte, zeigt eine Seite."""
import collections,ipaddress,json,os,re,signal,socket,subprocess,sys,threading,time,urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
ORT=os.environ.get("STATE_DIRECTORY","/var/lib/flugschreiber"); HIER=os.path.dirname(os.path.abspath(__file__))
SERVER=os.environ.get("FS_SERVER",""); NAME=os.environ.get("FS_NAME","Server"); ROUTER=os.environ.get("FS_ROUTER",""); PORT=int(os.environ.get("FS_PORT","6665")); WEB=int(os.environ.get("FS_WEB","8090"))
STILL=float(os.environ.get("FS_STILL","30")); FEST=float(os.environ.get("FS_FEST","75")); OBERFLAECHE=int(os.environ.get("FS_OBERFLAECHE","0"))
DE=os.environ.get("FS_SPRACHE","de").lower().startswith("de")
def T(de,en): return de if DE else en
NETZE=[ipaddress.ip_network(x.strip()) for x in os.environ.get("FS_NETZE","127.0.0.0/8").split(",") if x.strip()]   # wer die Seite sehen darf
L=threading.RLock()
werte=collections.deque(maxlen=900)      # 30 min genau
minuten=collections.deque(maxlen=10080)  # 7 Tage, 1 Wert je Minute
logs=collections.deque(maxlen=1500)
Z=dict(letzter=0,boot=None,ende=None,ausfall=None,start=time.time())
SCHWER=re.compile(r"(?i)panic|lockup|hung|blocked for more|call trace|oops|BUG:|watchdog|mce|hardware error|gpu hang|out of memory|oom|i/o error|link is down|general protection|rcu.*stall")
def datei(n): return os.path.join(ORT,n)
def schreibe(n,o):
    with open(datei(n+".neu"),"w") as f: json.dump(o,f,ensure_ascii=False,separators=(",",":"))
    os.replace(datei(n+".neu"),datei(n))
def lade(n,d):
    try:
        with open(datei(n)) as f: return json.load(f)
    except (OSError,ValueError): return d
def sichern():
    with L: o=dict(minuten=list(minuten),logs=list(logs)[-400:],z=dict(Z))
    schreibe("stand.json",o)
def berichte():
    r=[]
    for n in sorted(os.listdir(ORT),reverse=True):
        if re.fullmatch(r"ausfall-\d+\.json",n):
            b=lade(n,None)
            if b: r.append(b)
    return r
def erreichbar():
    def ping(i): return subprocess.run(["ping","-c","2","-W","1",i],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
    def tcp(p):
        try: socket.create_connection((SERVER,p),2).close(); return True
        except OSError: return False
    def ssh():   # Begruessung lesen: beweist, dass Programme noch laufen
        try:
            with socket.create_connection((SERVER,int(os.environ.get("FS_SSH","22"))),3) as c: c.settimeout(5); return c.recv(4)==b"SSH-"
        except OSError: return False
    return dict(ping=ping(SERVER),ssh=ssh(),oberflaeche=tcp(OBERFLAECHE) if OBERFLAECHE else None,router=ping(ROUTER) if ROUTER else None)
def mittel(l,k):
    x=[w[k] for w in l if isinstance(w.get(k),(int,float))]; return round(sum(x)/len(x),1) if x else None
def befund(b):
    """Einfache Regeln, keine KI. Gibt nur Beobachtungen an."""
    w=b["werte"]; l=b["logs"]; e=b["pruefung"]; r=[]
    if e["ping"]: art=T("Der Server antwortete noch auf Ping, aber die Programme liefen nicht mehr.","The server still answered ping, but programs were no longer running.")
    elif e["router"] is False: art=T("Auch der Router war nicht erreichbar. Das spricht für ein Netzwerkproblem.","The router was unreachable too. This points to a network problem.")
    elif e["router"]: art=T("Der Server war komplett weg. Der Router antwortete noch.","The server was completely gone. The router still answered.")
    else: art=T("Der Server war komplett weg.","The server was completely gone.")
    if b.get("gleicher_start"): art=T("Der Server lief durch, nur die Verbindung war weg. Das spricht für Netzwerk, Kabel oder Switch.","The server kept running, only the connection was lost. This points to network, cable or switch.")
    if w:
        z=w[-15:]; h=w[-1]; frueh=w[:-60] or w
        t=max((x.get("temp") or 0) for x in z)
        r.append([T("Temperatur","Temperature"),f"{t:.0f} °C","warn" if t>=85 else "ok"])
        r.append([T("Arbeitsspeicher","Memory"),f"{h.get('ram',0):.0f} % "+T("belegt","used"),"warn" if h.get("ram",0)>=95 else "ok"])
        c=mittel(z,"cpu") or 0; r.append([T("Prozessor","CPU"),f"{c:.0f} % "+T("ausgelastet","busy"),"warn" if c>=95 else "ok"])
        io=(h.get("druck") or [0,0,0])[1] or 0; r.append([T("Festplatte","Disk"),f"{io:.0f} % "+T("Wartezeit","waiting"),"warn" if io>=50 else "ok"])
        g=mittel(z,"igpu")
        if g is not None: r.append([T("Grafikeinheit","GPU"),f"{g:.0f} % "+T("ausgelastet","busy"),"ok"])
        if h.get("hz",0)>=3: r.append([T("Hängende Programme","Stuck programs"),str(h["hz"])+": "+", ".join(h.get("haengt",[])[:4]),"warn"])
        if h.get("top"): r.append([T("Größter Verbraucher","Top consumer"),f"{h['top'][0][1] or h['top'][0][0]} ({h['top'][0][2]} %)","ok"])
        if h.get("luefter")==0: r.append([T("Lüfter","Fan"),T("0 Umdrehungen","0 rpm"),"warn"])
    s=[x for x in l if x["t"]>b["von"]-600 and SCHWER.search(x["m"])]
    r.append([T("Systemmeldungen","System messages"),str(len(s))+T(" auffällige kurz vorher"," suspicious shortly before") if s else T("nichts Auffälliges","nothing unusual"),"warn" if s else "ok"])
    return art,r
def ausfall_start():
    pr=erreichbar()
    if pr["ssh"]: time.sleep(20); return   # Server lebt, nur die Messung fehlt
    with L: von=Z["letzter"]; w=[x for x in werte if x["t2"]>von-600]; l=[x for x in logs if x["t"]>von-1800]; boot=Z["boot"]
    b=dict(id=int(von),von=von,bis=None,boot=boot,werte=w,logs=l,pruefung=pr,kernel=w[-1].get("kernel") if w else None)
    b["art"],b["punkte"]=befund(b)
    with L:
        if time.time()-Z["letzter"]<STILL: return   # inzwischen wieder da
        Z["ausfall"]=b["id"]
    schreibe(f"ausfall-{b['id']}.json",b); sichern()
def ausfall_ende(boot):
    n=f"ausfall-{Z['ausfall']}.json"; b=lade(n,None); Z["ausfall"]=None
    if not b: return
    b["bis"]=time.time(); b["gleicher_start"]=boot==b["boot"]
    with L: b["logs"]=[x for x in logs if b["von"]-1800<x["t"]<b["bis"]-1] or b["logs"]
    b["art"],b["punkte"]=befund(b); schreibe(n,b)
    threading.Thread(target=melden,args=(b,),daemon=True).start()
def melden(b):
    """Schickt {"text": "..."} per POST an die Adresse in /etc/flugschreiber/webhook, z. B. einen Webhook von Home Assistant."""
    try: ziel=open("/etc/flugschreiber/webhook").read().strip()
    except OSError: return
    if not ziel.startswith(("http://","https://")): return
    d=int((b["bis"]-b["von"])/60); warn=[p[0]+": "+p[1] for p in b["punkte"] if p[2]=="warn"]; ab=time.strftime("%H:%M",time.localtime(b["von"]))
    t=T(f"{NAME}: Ausfall ab {ab} Uhr, {d} Minuten. ",f"{NAME}: outage from {ab}, {d} minutes. ")+b["art"]+" "+(T("Auffällig: ","Suspicious: ")+"; ".join(warn[:3])+"." if warn else T("Messwerte vorher unauffällig.","Readings before were normal."))
    time.sleep(float(os.environ.get("FS_WARTE","60")))   # das Ziel laeuft oft selbst auf dem ausgefallenen Server
    for _ in range(60):
        try: urllib.request.urlopen(urllib.request.Request(ziel,json.dumps(dict(text=t)).encode(),{"Content-Type":"application/json"}),timeout=10); return
        except OSError: time.sleep(30)
def empfang(port,kern):
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(("0.0.0.0",port))
    zeile=""
    while True:
        d,(ip,_)=s.recvfrom(9000)
        if ip!=SERVER: continue
        try:
            if kern:
                zeile+=d.decode("utf8","replace")
                *ganz,zeile=zeile.split("\n"); zeile=zeile[-2000:]
                with L:
                    for x in ganz:
                        x=re.sub(r"^\[\s*[\d.]+\]\s*","",x).strip()
                        if x and not any(y["m"]==x[:400] and time.time()-y["t"]<5 for y in list(logs)[-40:]): logs.append(dict(t=time.time(),k=2,p=4,q="kernel",m=x[:400]))
                continue
            o=json.loads(d); a=o.get("a"); jetzt=time.time()
            if a=="log":
                with L:
                    if not any(y["k"]==2 and y["m"]==o["m"] and jetzt-y["t"]<5 for y in list(logs)[-40:]): logs.append({k:o[k] for k in("t","k","p","q","m")})
            elif a=="ende":
                with L: Z["ende"]=dict(t=jetzt,grund=o["grund"])
            elif a=="wert":
                o["t2"]=jetzt; boot=o.pop("boot"); o.pop("a")
                with L:
                    weg=Z["ausfall"]; Z["letzter"]=jetzt; Z["boot"]=boot; Z["ende"]=None; werte.append(o)
                if weg: ausfall_ende(boot)
        except Exception as e: print("Paket verworfen:",repr(e)[:200],file=sys.stderr)
def waechter():
    lm=int(time.time()/60); ls=time.time()
    while True:
        time.sleep(2); jetzt=time.time()
        try:
            if int(jetzt/60)!=lm:
                with L:
                    w=[x for x in werte if jetzt-60<=x["t2"]]
                    minuten.append([lm*60]+([mittel(w,"cpu"),max((x.get("temp") or 0) for x in w),mittel(w,"ram"),mittel(w,"igpu")] if w else [None]*4)); lm=int(jetzt/60)
            if jetzt-ls>900: ls=jetzt; sichern()
            e=Z["ende"]   # nach geordnetem Herunterfahren kein Fehlalarm
            if Z["letzter"] and not Z["ausfall"] and jetzt-Z["letzter"]>FEST and not e: ausfall_start()
        except Exception as x: print("Waechter:",repr(x)[:300],file=sys.stderr)
def stand():
    with L:
        jetzt=time.time(); alt=jetzt-Z["letzter"] if Z["letzter"] else None
        s="wartet" if alt is None else "ausfall" if Z["ausfall"] else "aus" if Z["ende"] and alt>10 else "still" if alt>STILL else "ok"
        return dict(name=NAME,sprache="de" if DE else "en",jetzt=jetzt,status=s,letzter=Z["letzter"],seit=Z["start"],ende=Z["ende"],werte=[dict(t=x["t2"],**{k:x.get(k) for k in("cpu","temp","ram","igpu")}) for x in list(werte)[-300:]],
            jetzt_wert=werte[-1] if werte else None,minuten=list(minuten)[-1440:],logs=[x for x in list(logs)[-60:]][::-1],
            berichte=[{k:b.get(k) for k in("id","von","bis","art","punkte","kernel","pruefung","gleicher_start")} for b in berichte()[:20]])
class Web(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def aus(self,c,t,b):
        self.send_response(c); self.send_header("Content-Type",t); self.send_header("Content-Length",str(len(b))); self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'"); self.send_header("X-Content-Type-Options","nosniff"); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        ip=ipaddress.ip_address(self.client_address[0])
        if not any(ip in n for n in NETZE): return self.aus(403,"text/plain",b"nicht erlaubt")
        p=self.path.split("?")[0]
        if p=="/": return self.aus(200,"text/html; charset=utf-8",open(os.path.join(HIER,"seite.html"),"rb").read())
        if p=="/stand": return self.aus(200,"application/json",json.dumps(stand()).encode())
        m=re.fullmatch(r"/bericht/(\d+)",p)
        if m:
            b=lade(f"ausfall-{m.group(1)}.json",None)
            if b: return self.aus(200,"application/json",json.dumps(b).encode())
        self.aus(404,"text/plain",b"gibt es nicht")
if __name__=="__main__":
    if not SERVER: sys.exit("FS_SERVER fehlt in /etc/flugschreiber/flugschreiber.conf")
    a=lade("stand.json",{}); minuten.extend(a.get("minuten",[])); logs.extend(a.get("logs",[]))
    z=a.get("z",{}); Z.update({k:z.get(k) for k in("boot","ausfall")})
    if Z["ausfall"]: Z["letzter"]=Z["ausfall"]
    def stop(*_): sichern(); os._exit(0)
    signal.signal(signal.SIGTERM,stop)
    for f,x in((empfang,(PORT,0)),(empfang,(PORT+1,1)),(waechter,())): threading.Thread(target=f,args=x,daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0",WEB),Web).serve_forever()
