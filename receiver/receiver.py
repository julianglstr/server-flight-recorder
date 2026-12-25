#!/usr/bin/python3
"""Flight recorder, receiver (runs on a second device): keeps readings, detects outages, writes reports, shows a page."""
import collections,ipaddress,json,os,re,signal,socket,subprocess,sys,threading,time,urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
STATE=os.environ.get("STATE_DIRECTORY","/var/lib/flight-recorder"); HERE=os.path.dirname(os.path.abspath(__file__))
SERVER=os.environ.get("FR_SERVER",""); NAME=os.environ.get("FR_NAME","Server"); ROUTER=os.environ.get("FR_ROUTER",""); PORT=int(os.environ.get("FR_PORT","6665")); WEB=int(os.environ.get("FR_WEB_PORT","8090"))
SILENT=float(os.environ.get("FR_SILENT","30")); OUTAGE=float(os.environ.get("FR_OUTAGE","75")); UI_PORT=int(os.environ.get("FR_UI_PORT","0"))
NETWORKS=[ipaddress.ip_network(x.strip()) for x in os.environ.get("FR_NETWORKS","127.0.0.0/8").split(",") if x.strip()]   # who may open the page
L=threading.RLock()
samples=collections.deque(maxlen=900)      # 30 min in detail
minutes=collections.deque(maxlen=10080)  # 7 days, one value per minute
logs=collections.deque(maxlen=1500)
Z=dict(last_seen=0,boot=None,end=None,outage=None,start=time.time())
SEVERE=re.compile(r"(?i)panic|lockup|hung|blocked for more|call trace|oops|BUG:|watchdog|mce|hardware error|gpu hang|out of memory|oom|i/o error|link is down|general protection|rcu.*stall")
def path(n): return os.path.join(STATE,n)
def write(n,o):
    with open(path(n+".new"),"w") as f: json.dump(o,f,ensure_ascii=False,separators=(",",":"))
    os.replace(path(n+".new"),path(n))
def load_json(n,d):
    try:
        with open(path(n)) as f: return json.load(f)
    except (OSError,ValueError): return d
def save():
    with L: o=dict(minutes=list(minutes),logs=list(logs)[-400:],z=dict(Z))
    write("state.json",o)
def reports():
    r=[]
    for n in sorted(os.listdir(STATE),reverse=True):
        if re.fullmatch(r"outage-\d+\.json",n):
            b=load_json(n,None)
            if b: r.append(b)
    return r
def reachable():
    def ping(i): return subprocess.run(["ping","-c","2","-W","1",i],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
    def tcp(p):
        try: socket.create_connection((SERVER,p),2).close(); return True
        except OSError: return False
    def ssh():   # read the greeting: proves that programs are still running
        try:
            with socket.create_connection((SERVER,int(os.environ.get("FR_SSH_PORT","22"))),3) as c: c.settimeout(5); return c.recv(4)==b"SSH-"
        except OSError: return False
    return dict(ping=ping(SERVER),ssh=ssh(),ui=tcp(UI_PORT) if UI_PORT else None,router=ping(ROUTER) if ROUTER else None)
def mean(l,k):
    x=[w[k] for w in l if isinstance(w.get(k),(int,float))]; return round(sum(x)/len(x),1) if x else None
def findings(b):
    """Plain rules. Reports observations only."""
    w=b["samples"]; l=b["logs"]; e=b["checks"]; r=[]
    if e["ping"]: kind="The server still answered ping, but programs were no longer running."
    elif e["router"] is False: kind="The router was unreachable too. This points to a network problem."
    elif e["router"]: kind="The server was completely gone. The router still answered."
    else: kind="The server was completely gone."
    if b.get("same_boot"): kind="The server kept running, only the connection was lost. This points to network, cable or switch."
    if w:
        z=w[-15:]; h=w[-1]; early=w[:-60] or w
        t=max((x.get("temp") or 0) for x in z)
        r.append(["Temperature",f"{t:.0f} °C","warn" if t>=85 else "ok"])
        r.append(["Memory",f"{h.get('ram',0):.0f} % used","warn" if h.get("ram",0)>=95 else "ok"])
        c=mean(z,"cpu") or 0; r.append(["CPU",f"{c:.0f} % busy","warn" if c>=95 else "ok"])
        io=(h.get("pressure") or [0,0,0])[1] or 0; r.append(["Disk",f"{io:.0f} % waiting","warn" if io>=50 else "ok"])
        g=mean(z,"igpu")
        if g is not None: r.append(["GPU",f"{g:.0f} % busy","ok"])
        if h.get("stuck_count",0)>=3: r.append(["Stuck programs",str(h["stuck_count"])+": "+", ".join(h.get("stuck",[])[:4]),"warn"])
        if h.get("top"): r.append(["Top consumer",f"{h['top'][0][1] or h['top'][0][0]} ({h['top'][0][2]} %)","ok"])
        if h.get("fan")==0: r.append(["Fan","0 rpm","warn"])
    s=[x for x in l if x["t"]>b["start"]-600 and SEVERE.search(x["m"])]
    r.append(["System messages",str(len(s))+" suspicious shortly before" if s else "nothing unusual","warn" if s else "ok"])
    return kind,r
def outage_start():
    pr=reachable()
    if pr["ssh"]: time.sleep(20); return   # server is alive, only the readings are missing
    with L: start=Z["last_seen"]; w=[x for x in samples if x["t2"]>start-600]; l=[x for x in logs if x["t"]>start-1800]; boot=Z["boot"]
    b=dict(id=int(start),start=start,end=None,boot=boot,samples=w,logs=l,checks=pr,kernel=w[-1].get("kernel") if w else None)
    b["kind"],b["points"]=findings(b)
    with L:
        if time.time()-Z["last_seen"]<SILENT: return   # back in the meantime
        Z["outage"]=b["id"]
    write(f"outage-{b['id']}.json",b); save()
def outage_end(boot):
    n=f"outage-{Z['outage']}.json"; b=load_json(n,None); Z["outage"]=None
    if not b: return
    b["end"]=time.time(); b["same_boot"]=boot==b["boot"]
    with L: b["logs"]=[x for x in logs if b["start"]-1800<x["t"]<b["end"]-1] or b["logs"]
    b["kind"],b["points"]=findings(b); write(n,b)
    threading.Thread(target=notify,args=(b,),daemon=True).start()
def notify(b):
    """Sends {"text": "..."} by POST to the address in /etc/flight-recorder/webhook, e.g. a Home Assistant webhook."""
    try: target=open("/etc/flight-recorder/webhook").read().strip()
    except OSError: return
    if not target.startswith(("http://","https://")): return
    d=int((b["end"]-b["start"])/60); warn=[p[0]+": "+p[1] for p in b["points"] if p[2]=="warn"]; since=time.strftime("%H:%M",time.localtime(b["start"]))
    t=f"{NAME}: outage from {since}, {d} minutes. "+b["kind"]+" "+("Suspicious: "+"; ".join(warn[:3])+"." if warn else "Readings before were normal.")
    time.sleep(float(os.environ.get("FR_NOTIFY_DELAY","60")))   # the target often runs on the failed server itself
    for _ in range(60):
        try: urllib.request.urlopen(urllib.request.Request(target,json.dumps(dict(text=t)).encode(),{"Content-Type":"application/json"}),timeout=10); return
        except OSError: time.sleep(30)
def receive(port,kernel_port):
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(("0.0.0.0",port))
    line=""
    while True:
        d,(ip,_)=s.recvfrom(9000)
        if ip!=SERVER: continue
        try:
            if kernel_port:
                line+=d.decode("utf8","replace")
                *complete,line=line.split("\n"); line=line[-2000:]
                with L:
                    for x in complete:
                        x=re.sub(r"^\[\s*[\d.]+\]\s*","",x).strip()
                        if x and not any(y["m"]==x[:400] and time.time()-y["t"]<5 for y in list(logs)[-40:]): logs.append(dict(t=time.time(),k=2,p=4,q="kernel",m=x[:400]))
                continue
            o=json.loads(d); a=o.get("a"); now=time.time()
            if a=="log":
                with L:
                    if not any(y["k"]==2 and y["m"]==o["m"] and now-y["t"]<5 for y in list(logs)[-40:]): logs.append({k:o[k] for k in("t","k","p","q","m")})
            elif a=="end":
                with L: Z["end"]=dict(t=now,reason=o["reason"])
            elif a=="sample":
                o["t2"]=now; boot=o.pop("boot"); o.pop("a")
                with L:
                    was_out=Z["outage"]; Z["last_seen"]=now; Z["boot"]=boot; Z["end"]=None; samples.append(o)
                if was_out: outage_end(boot)
        except Exception as e: print("packet dropped:",repr(e)[:200],file=sys.stderr)
def watch():
    lm=int(time.time()/60); ls=time.time()
    while True:
        time.sleep(2); now=time.time()
        try:
            if int(now/60)!=lm:
                with L:
                    w=[x for x in samples if now-60<=x["t2"]]
                    minutes.append([lm*60]+([mean(w,"cpu"),max((x.get("temp") or 0) for x in w),mean(w,"ram"),mean(w,"igpu")] if w else [None]*4)); lm=int(now/60)
            if now-ls>900: ls=now; save()
            e=Z["end"]   # no false alarm after a normal shutdown
            if Z["last_seen"] and not Z["outage"] and now-Z["last_seen"]>OUTAGE and not e: outage_start()
        except Exception as x: print("watch:",repr(x)[:300],file=sys.stderr)
def status_json():
    with L:
        now=time.time(); age=now-Z["last_seen"] if Z["last_seen"] else None
        s="waiting" if age is None else "outage" if Z["outage"] else "off" if Z["end"] and age>10 else "silent" if age>SILENT else "ok"
        return dict(name=NAME,now=now,status=s,last_seen=Z["last_seen"],since=Z["start"],end=Z["end"],samples=[dict(t=x["t2"],**{k:x.get(k) for k in("cpu","temp","ram","igpu")}) for x in list(samples)[-300:]],
            current=samples[-1] if samples else None,minutes=list(minutes)[-1440:],logs=[x for x in list(logs)[-60:]][::-1],
            reports=[{k:b.get(k) for k in("id","start","end","kind","points","kernel","checks","same_boot")} for b in reports()[:20]])
class Web(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def reply(self,c,t,b):
        self.send_response(c); self.send_header("Content-Type",t); self.send_header("Content-Length",str(len(b))); self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'"); self.send_header("X-Content-Type-Options","nosniff"); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        ip=ipaddress.ip_address(self.client_address[0])
        if not any(ip in n for n in NETWORKS): return self.reply(403,"text/plain",b"not allowed")
        p=self.path.split("?")[0]
        if p=="/": return self.reply(200,"text/html; charset=utf-8",open(os.path.join(HERE,"page.html"),"rb").read())
        if p=="/status": return self.reply(200,"application/json",json.dumps(status_json()).encode())
        m=re.fullmatch(r"/report/(\d+)",p)
        if m:
            b=load_json(f"outage-{m.group(1)}.json",None)
            if b: return self.reply(200,"application/json",json.dumps(b).encode())
        self.reply(404,"text/plain",b"not found")
if __name__=="__main__":
    if not SERVER: sys.exit("FR_SERVER is missing in /etc/flight-recorder/flight-recorder.conf")
    a=load_json("state.json",{}); minutes.extend(a.get("minutes",[])); logs.extend(a.get("logs",[]))
    z=a.get("z",{}); Z.update({k:z.get(k) for k in("boot","outage")})
    if Z["outage"]: Z["last_seen"]=Z["outage"]
    def stop(*_): save(); os._exit(0)
    signal.signal(signal.SIGTERM,stop)
    for f,x in((receive,(PORT,0)),(receive,(PORT+1,1)),(watch,())): threading.Thread(target=f,args=x,daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0",WEB),Web).serve_forever()
