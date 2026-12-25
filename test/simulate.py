#!/usr/bin/env python3
"""Plays through normal operation, a freeze, the return and a normal shutdown with invented data (about 1 minute)."""
import json,os,socket,subprocess,sys,tempfile,time,urllib.request
RECEIVER=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","receiver","receiver.py")
env=dict(os.environ,STATE_DIRECTORY=tempfile.mkdtemp(),FR_SERVER="127.0.0.1",FR_NAME="Demo server",FR_PORT="16665",FR_WEB_PORT="18090",FR_SILENT="4",FR_OUTAGE="8",FR_SSH_PORT="1")
p=subprocess.Popen([sys.executable,RECEIVER],env=env); s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); failed=0
def send(o,boot="A"): s.sendto(json.dumps(dict(o,boot=boot)).encode(),("127.0.0.1",16665))
def sample(boot="A"): send(dict(a="sample",t=time.time(),kernel="6.12.0-test",up=100,cpu=20,temp=50,ram=60,igpu=None,pressure=[1,2,0],stuck_count=0,stuck=[],top=[["101","webserver",19]]),boot)
def status(): return json.load(urllib.request.urlopen("http://127.0.0.1:18090/status"))
def check(name,ok):
    global failed; failed+=not ok; print("ok    " if ok else "FAILED",name)
try:
    time.sleep(1.5)
    for _ in range(4): sample(); time.sleep(.5)
    check("running",status()["status"]=="ok"); s.sendto(b"[  12.3] watchdog: BUG: soft lockup - CPU#1 stuck\n",("127.0.0.1",16666)); time.sleep(5); check("silent",status()["status"]=="silent")
    time.sleep(12); x=status(); check("outage detected",x["status"]=="outage" and len(x["reports"])==1); sample("B"); time.sleep(1); x=status(); b=x["reports"][0]
    check("back after reboot",x["status"]=="ok" and bool(b["end"]) and not b["same_boot"]); check("kernel line in the report",any("soft lockup" in l["m"] for l in x["logs"]) and b["points"][-1][2]=="warn"); print("      ",b["kind"],b["points"])
    send(dict(a="end",t=0,reason="shutdown"),"B"); time.sleep(22); x=status(); check("normal shutdown, no false alarm",x["status"]=="off" and len(x["reports"])==1); sample("C"); time.sleep(1); check("back again",status()["status"]=="ok")
    s.sendto(b"garbage",("127.0.0.1",16665)); time.sleep(.3); check("garbage is ignored",status()["status"]=="ok")
    p.terminate(); p.wait(5); check("state saved",os.path.exists(env["STATE_DIRECTORY"]+"/state.json"))
finally: p.kill()
sys.exit(bool(failed))
