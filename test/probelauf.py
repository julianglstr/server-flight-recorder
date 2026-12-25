#!/usr/bin/env python3
"""Spielt Betrieb, Einfrieren, Rueckkehr und geordnetes Herunterfahren mit erfundenen Daten durch (etwa 1 Minute). Aufruf: python3 test/probelauf.py [de|en]"""
import http.server,json,os,socket,subprocess,sys,tempfile,threading,time,urllib.request
O=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","empfaenger","flugschreiber.py"); SPR=(sys.argv[1:] or ["de"])[0]
env=dict(os.environ,STATE_DIRECTORY=tempfile.mkdtemp(),FS_SERVER="127.0.0.1",FS_NAME="Demo-Server",FS_PORT="16665",FS_WEB="18090",FS_STILL="4",FS_FEST="8",FS_SSH="1",FS_SPRACHE=SPR)
p=subprocess.Popen([sys.executable,O],env=env); s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); fehler=0
def se(o,b="A"): s.sendto(json.dumps(dict(o,boot=b)).encode(),("127.0.0.1",16665))
def w(b="A"): se(dict(a="wert",t=time.time(),kernel="6.12.0-test",up=100,cpu=20,temp=50,ram=60,igpu=None,druck=[1,2,0],hz=0,haengt=[],top=[["101","webserver",19]]),b)
def st(): return json.load(urllib.request.urlopen("http://127.0.0.1:18090/stand"))
def pr(n,ok):
    global fehler; fehler+=not ok; print("OK    " if ok else "FEHLER",n)
try:
    time.sleep(1.5)
    for _ in range(4): w(); time.sleep(.5)
    pr("laeuft",st()["status"]=="ok"); s.sendto(b"[  12.3] watchdog: BUG: soft lockup - CPU#1 stuck\n",("127.0.0.1",16666)); time.sleep(5); pr("meldet sich nicht",st()["status"]=="still")
    time.sleep(12); x=st(); pr("Ausfall erkannt",x["status"]=="ausfall" and len(x["berichte"])==1); w("B"); time.sleep(1); x=st(); b=x["berichte"][0]
    pr("Rueckkehr nach Neustart",x["status"]=="ok" and bool(b["bis"]) and not b["gleicher_start"]); pr("Kernel-Zeile im Bericht",any("soft lockup" in l["m"] for l in x["logs"]) and b["punkte"][-1][2]=="warn"); print("      ",b["art"],b["punkte"])
    se(dict(a="ende",t=0,grund="herunterfahren"),"B"); time.sleep(22); x=st(); pr("geordnetes Ende ohne Fehlalarm",x["status"]=="aus" and len(x["berichte"])==1); w("C"); time.sleep(1); pr("danach wieder da",st()["status"]=="ok")
    s.sendto(b"kaputt",("127.0.0.1",16665)); time.sleep(.3); pr("unsinnige Pakete werden verworfen",st()["status"]=="ok")
    if "--offen" in sys.argv: input("Seite: http://127.0.0.1:18090 – Eingabetaste beendet")
    p.terminate(); p.wait(5); pr("Stand gesichert",os.path.exists(env["STATE_DIRECTORY"]+"/stand.json"))
finally: p.kill()
sys.exit(bool(fehler))
