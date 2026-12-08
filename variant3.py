#!/usr/bin/env python3
"""HC-SR04-triggered person motion analysis. Physical pin numbering."""
import argparse, csv, json, time, threading, platform
from collections import deque
from statistics import median
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cv2
import numpy as np
import psutil
ROOT=Path(__file__).resolve().parent

def measure(g):
    if g.input(13): return None
    g.output(11,g.HIGH); time.sleep(.00005); g.output(11,g.LOW)
    end=time.monotonic()+.04
    while not g.input(13):
        if time.monotonic()>=end: return None
    start=time.monotonic(); end=start+.04
    while g.input(13):
        if time.monotonic()>=end: return None
    d=(time.monotonic()-start)*17150
    return d if 2<=d<=400 else None

class Trigger:
    def __init__(self,threshold=5,hold=8):
        self.history=deque(maxlen=3); self.reference=None; self.last_valid=None
        self.until=0; self.threshold=threshold; self.hold=hold
    def update(self,d,t):
        if d is not None:
            if self.last_valid is not None and t-self.last_valid>2:
                self.history.clear(); self.reference=None
            self.last_valid=t; self.history.append(d)
            if len(self.history)==3:
                m=median(self.history)
                if self.reference is None: self.reference=m
                elif abs(m-self.reference)>=self.threshold:
                    self.until=t+self.hold; self.reference=m
        return t<self.until

def people(net,frame):
    h,w=frame.shape[:2]
    net.setInput(cv2.dnn.blobFromImage(frame,1/127.5,(300,300),(127.5,)*3,swapRB=False,crop=False))
    boxes=[]
    for d in net.forward().reshape(-1,7):
        if int(d[1])!=15 or float(d[2])<.5: continue
        x1,y1,x2,y2=(np.clip(d[3:7],0,1)*[w,h,w,h]).astype(int)
        if x2-x1>=15 and y2-y1>=15: boxes.append((int(x1),int(y1),int(x2),int(y2),float(d[2])))
    return boxes

def motion(prev,gray,old,new):
    if prev is None or old is None or new is None: return 'UNKNOWN',None
    x1,y1,x2,y2=new[:4]; a,b,c,d=old[:4]
    # Reject ambiguous association (different people or a large detection jump).
    inter=max(0,min(x2,c)-max(x1,a))*max(0,min(y2,d)-max(y1,b))
    union=(x2-x1)*(y2-y1)+(c-a)*(d-b)-inter
    if not union or inter/union<.15: return 'UNKNOWN',None
    l,t,r,bt=min(a,x1),min(b,y1),max(c,x2),max(d,y2)
    delta=cv2.absdiff(prev[t:bt,l:r],gray[t:bt,l:r]); mask=cv2.threshold(delta,25,255,cv2.THRESH_BINARY)[1]
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    ratio=cv2.countNonZero(mask)/mask.size
    shift=np.hypot((x1+x2-a-c)/2,(y1+y2-b-d)/2)/max(x2-x1,y2-y1)
    return ('MOVING' if ratio>=.035 or shift>=.06 else 'STILL'),float(ratio)

def selftest():
    t=Trigger(); assert not any(t.update(30,i*.2) for i in range(3)); assert not t.update(100,.6); assert not t.update(30,.8); assert not t.update(30,1); assert not t.update(50,1.2); assert t.update(50,1.4); assert not t.update(None,10)
    a=np.zeros((100,100),np.uint8); b=a.copy(); b[30:60,30:60]=255; box=(10,10,90,90,.9)
    assert motion(a,a,box,box)[0]=='STILL'; assert motion(a,b,box,box)[0]=='MOVING'; assert motion(None,b,None,box)[0]=='UNKNOWN'; assert motion(a,b,box,None)[0]=='UNKNOWN'; print('PASS: trigger and person-motion synthetic checks; no hardware tested')

def main():
    p=argparse.ArgumentParser(); p.add_argument('--selftest',action='store_true'); p.add_argument('--confirm-wiring',action='store_true'); p.add_argument('--camera',type=int,default=1); p.add_argument('--seconds',type=int,default=120); p.add_argument('--port',type=int,default=8080); a=p.parse_args()
    if a.selftest: selftest(); return
    if not a.confirm_wiring or a.seconds<1: p.error('Teacher wiring approval and positive duration required')
    import RepkaPi.GPIO as g
    net=cv2.dnn.readNetFromCaffe(str(ROOT/'models/deploy.prototxt'),str(ROOT/'models/mobilenet_iter_73000.caffemodel'))
    out=ROOT/'results'/('variant3_'+time.strftime('%Y%m%d-%H%M%S')); out.mkdir(parents=True)
    shared={'state':{'status':'WAITING'},'jpg':None}; lock=threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            with lock: s=dict(shared['state']); jpg=shared['jpg']
            if self.path=='/status': data=json.dumps(s).encode(); typ='application/json'
            elif self.path.startswith('/frame.jpg') and jpg: data=jpg; typ='image/jpeg'
            elif self.path=='/': data=b'<html><meta charset=utf-8><h1>Variant 3: human motion</h1><img id=f width=640><pre id=s></pre><script>async function tick(){try{let r=await fetch("/status");let s=await r.json();document.getElementById("s").textContent=JSON.stringify(s,null,2);let f=document.getElementById("f");if(s.active && s.frame_ready){f.style.display="";f.src="/frame.jpg?t="+Date.now()}else{f.style.display="none"}}catch(e){}setTimeout(tick,500)}tick()</script></html>';typ='text/html'
            else: self.send_error(404);return
            self.send_response(200);self.send_header('Content-Type',typ);self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
        def log_message(self,*args): pass
    cap=server=None; configured=False; prev=old=None; trig=Trigger(); saved=set(); proc=psutil.Process(); proc.cpu_percent(); psutil.cpu_percent()
    try:
        g.setmode(g.BOARD); configured=True; g.setup(13,g.IN);g.setup(11,g.OUT);g.output(11,g.LOW);g.setup(15,g.OUT);g.output(15,g.LOW)
        server=ThreadingHTTPServer(('0.0.0.0',a.port),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
        (out/'environment.json').write_text(json.dumps({'platform':platform.platform(),'opencv':cv2.__version__,'mode':'variant3','hardware':True,'cpu_count':psutil.cpu_count()},indent=2))
        start=last=time.monotonic(); frames=0
        with (out/'events.csv').open('w',newline='') as ef,(out/'metrics.csv').open('w',newline='') as mf:
            ew=csv.writer(ef);mw=csv.writer(mf);ew.writerow(['elapsed_s','distance_cm','active','person_count','person_motion','changed_fraction']);mw.writerow(['elapsed_s','system_cpu_pct','process_cpu_pct','ram_pct','rss_mib','fps','temp_c'])
            while time.monotonic()-start<a.seconds:
                now=time.monotonic(); d=measure(g); active=trig.update(d,now);g.output(15,g.HIGH if active else g.LOW); status='WAITING'; boxes=[]; ratio=None; jpg=None
                if active:
                    if cap is None:
                        cap=cv2.VideoCapture(a.camera,cv2.CAP_V4L2);cap.set(cv2.CAP_PROP_FRAME_WIDTH,640);cap.set(cv2.CAP_PROP_FRAME_HEIGHT,480)
                        if not cap.isOpened(): raise RuntimeError('Camera unavailable')
                    ok,frame=cap.read()
                    if not ok: raise RuntimeError('Camera read failed')
                    frames+=1;boxes=people(net,frame);gray=cv2.GaussianBlur(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),(5,5),0)
                    box=boxes[0] if len(boxes)==1 else None
                    status='NO_PERSON' if not boxes else 'MULTIPLE_UNKNOWN' if len(boxes)>1 else motion(prev,gray,old,box)[0]
                    if box is not None: status,ratio=motion(prev,gray,old,box)
                    prev,old=gray,box
                    for x1,y1,x2,y2,conf in boxes:
                        cv2.rectangle(frame,(x1,y1),(x2,y2),(0,255,0),2);cv2.putText(frame,'person %.2f'%conf,(x1,max(15,y1-5)),0,.5,(0,255,0),1)
                    cv2.putText(frame,status,(10,25),0,.7,(0,255,255),2)
                    if status not in saved: cv2.imwrite(str(out/(status+'.jpg')),frame);saved.add(status)
                    ok,enc=cv2.imencode('.jpg',frame);jpg=enc.tobytes() if ok else None
                else:
                    if cap is not None: cap.release();cap=None
                    prev=old=None
                state={'active':active,'distance_cm':None if d is None else round(d,2),'person_count':len(boxes),'status':status,'frame_ready':jpg is not None}
                with lock: shared.update(state=state,jpg=jpg)
                ew.writerow([round(now-start,3),state['distance_cm'],active,len(boxes),status,ratio]);ef.flush();print(json.dumps(state),flush=True)
                now=time.monotonic()
                if now-last>=1:
                    try: temp=float(Path('/sys/class/thermal/thermal_zone0/temp').read_text())/1000
                    except (OSError,ValueError): temp=''
                    mw.writerow([round(now-start,2),psutil.cpu_percent(),proc.cpu_percent(),psutil.virtual_memory().percent,round(proc.memory_info().rss/2**20,2),round(frames/(now-last),2),temp]);mf.flush();frames=0;last=now
                time.sleep(.2)
    finally:
        if cap is not None: cap.release()
        if configured:
            try: g.output(15,g.LOW);g.output(11,g.LOW)
            finally: g.cleanup()
        if server: server.shutdown();server.server_close()
        print('Saved:',out)
if __name__=='__main__': main()
