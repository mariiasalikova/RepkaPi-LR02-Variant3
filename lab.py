import argparse, csv, time, math, threading, json, platform
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cv2
import numpy as np
import psutil

ROOT=Path(__file__).resolve().parent
LABELS='background aeroplane bicycle bird boat bottle bus car cat chair cow diningtable dog horse motorbike person pottedplant sheep sofa train tvmonitor'.split()
def red_object(frame):
    hsv=cv2.cvtColor(frame,cv2.COLOR_BGR2HSV)
    mask=cv2.inRange(hsv,(0,100,70),(10,255,255)) | cv2.inRange(hsv,(170,100,70),(179,255,255))
    k=np.ones((5,5),np.uint8)
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,k)
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,k)
    contours=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[-2]
    candidates=[]
    for c in contours:
        a=cv2.contourArea(c); p=cv2.arcLength(c,True)
        if a<400 or p==0: continue
        (x,y),r=cv2.minEnclosingCircle(c)
        if 4*math.pi*a/p**2>=0.78 and a/(math.pi*r*r)>=0.80:
            candidates.append((a,int(x),int(y),int(r)))
    return max(candidates,default=None),mask

def next_angle(angle,x,width,direction):
    error=(x-width/2)/(width/2)
    return angle if abs(error)<=0.10 else max(-45,min(45,angle+direction*max(-3,min(3,8*error))))

def selftest():
    f=np.zeros((480,640,3),np.uint8)
    assert red_object(f)[0] is None
    cv2.circle(f,(450,220),50,(0,0,255),-1)
    obj,_=red_object(f); assert obj and abs(obj[1]-450)<2
    f[:]=0; cv2.rectangle(f,(100,100),(250,160),(0,0,255),-1)
    assert red_object(f)[0] is None
    f[:]=0; cv2.circle(f,(200,200),50,(255,0,0),-1)
    assert red_object(f)[0] is None
    assert next_angle(0,320,640,1)==0 and next_angle(44,630,640,1)==45
    assert next_angle(0,10,640,1)<0
    print('PASS: 7 synthetic checks (not hardware tests)')

def main():
    p=argparse.ArgumentParser(); p.add_argument('mode',choices=['selftest','gpio','idle','camera','track','mobilenet']); p.add_argument('--hardware',action='store_true'); p.add_argument('--camera',type=int,default=0); p.add_argument('--seconds',type=int,default=60); p.add_argument('--direction',type=int,choices=[-1,1],default=1); p.add_argument('--port',type=int,default=8080); p.add_argument('--confirm-wiring',action='store_true'); a=p.parse_args()
    if a.mode=='selftest': selftest(); return
    if a.seconds<1: p.error('seconds must be positive')
    if a.mode=='gpio' and not a.hardware: p.error('gpio requires --hardware after teacher approval')
    if a.hardware and a.mode not in ('gpio','track'): p.error('hardware only for gpio or track')
    if a.hardware: p.error('Old variant hardware disabled; use variant3.py')
    out=ROOT/'results'/time.strftime('%Y%m%d-%H%M%S'); out.mkdir(parents=True,exist_ok=False)
    state={'mode':a.mode,'status':'starting'}; shared={'jpg':None}; lock=threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            with lock: jpg=shared['jpg']; status=json.dumps(state).encode()
            if self.path=='/frame.jpg' and jpg: data=jpg; typ='image/jpeg'
            elif self.path=='/status': data=status; typ='application/json'
            elif self.path=='/': data=b'<html><meta charset=utf-8><title>Pi lab</title><h1>Repka Pi 3 lab</h1><img id=f width=640><pre id=s></pre><script>setInterval(()=>{document.getElementById("f").src="/frame.jpg";fetch("/status").then(r=>r.text()).then(t=>document.getElementById("s").textContent=t)},700)</script></html>'; typ='text/html'
            elif self.path.startswith('/frame.jpg') and jpg: data=jpg; typ='image/jpeg'
            else: self.send_error(404); return
            self.send_response(200); self.send_header('Content-Type',typ); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(data)
        def log_message(self,*args): pass
    server=None; cap=None; devices=[]; led=buzz=servo=None; net=None
    try:
        if a.hardware:
            if not a.confirm_wiring: p.error('Use --confirm-wiring only after teacher approval')
            from repka_gpio import DigitalOutput, Servo, init_gpio
            init_gpio()
            led=DigitalOutput(11); devices.append(led)
            buzz=DigitalOutput(13); devices.append(buzz)
            servo=Servo(); devices.append(servo)
            servo.angle=0
        if a.mode in ('camera','track','mobilenet'):
            cap=cv2.VideoCapture(a.camera,cv2.CAP_V4L2)
            if not cap.isOpened(): raise RuntimeError('USB camera unavailable; check v4l2-ctl --list-devices')
            cap.set(cv2.CAP_PROP_FRAME_WIDTH,640); cap.set(cv2.CAP_PROP_FRAME_HEIGHT,480)
        if a.mode=='mobilenet':
            net=cv2.dnn.readNetFromCaffe(str(ROOT/'models/deploy.prototxt'),str(ROOT/'models/mobilenet_iter_73000.caffemodel'))
        server=ThreadingHTTPServer(('0.0.0.0',a.port),Handler); threading.Thread(target=server.serve_forever,daemon=True).start()
        (out/'environment.json').write_text(json.dumps({'platform':platform.platform(),'opencv':cv2.__version__,'mode':a.mode,'hardware':a.hardware,'cpu_count':psutil.cpu_count()},indent=2))
        proc=psutil.Process(); proc.cpu_percent(); psutil.cpu_percent(); start=last=time.monotonic(); frames=0; angle=0; previous=False; beep_until=0; saved=set()
        with (out/'metrics.csv').open('w',newline='') as file:
            w=csv.writer(file); w.writerow(['elapsed_s','system_cpu_pct','process_cpu_pct','ram_pct','rss_mib','fps','temp_c'])
            while time.monotonic()-start<a.seconds:
                now=time.monotonic(); elapsed=now-start; found=False; frame=None; details=''
                if a.mode=='gpio':
                    phase=int(elapsed)%8; led.value=phase<4; buzz.value=1 if phase==4 else 0; servo.angle=[0,20,0,-20][phase//2]; details=f'phase={phase}'; time.sleep(.1)
                elif cap is not None:
                    ok,frame=cap.read()
                    if not ok: raise RuntimeError('Camera frame read failed')
                    h,width=frame.shape[:2]; frames+=1
                    if a.mode=='camera':
                        gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY); frame=cv2.cvtColor(cv2.Canny(gray,80,160),cv2.COLOR_GRAY2BGR)
                    elif a.mode=='track':
                        obj,mask=red_object(frame); found=obj is not None
                        if found:
                            _,x,y,r=obj; cv2.circle(frame,(x,y),r,(0,255,0),2); angle=next_angle(angle,x,width,a.direction)
                            if servo: servo.angle=angle
                        if led: led.value=found
                        if found and not previous: beep_until=now+.25
                        if buzz: buzz.value=1 if now<beep_until else 0
                        previous=found; details=f'found={found} angle={angle:.1f}'
                        cv2.line(frame,(width//2,0),(width//2,h),(255,255,255),1)
                        if 'mask' not in saved: cv2.imwrite(str(out/'mask.png'),mask); saved.add('mask')
                    else:
                        blob=cv2.dnn.blobFromImage(frame,1/127.5,(300,300),(127.5,127.5,127.5),swapRB=False,crop=False); net.setInput(blob); det=net.forward(); names=[]
                        for d in det.reshape(-1,7):
                            idx=int(d[1]); conf=float(d[2]);
                            if conf<.5 or not 0<idx<len(LABELS): continue
                            x1,y1,x2,y2=np.clip(d[3:7],0,1)*[width,h,width,h]; pt=(int(x1),int(y1)); cv2.rectangle(frame,pt,(int(x2),int(y2)),(0,255,0),2); label=f'{LABELS[idx]} {conf:.2f}'; names.append(label); cv2.putText(frame,label,(pt[0],max(15,pt[1]-5)),cv2.FONT_HERSHEY_SIMPLEX,.5,(0,255,0),1)
                        found=bool(names); details=', '.join(names)
                    cv2.putText(frame,details[:75],(10,25),cv2.FONT_HERSHEY_SIMPLEX,.5,(255,255,255),1)
                    key='detected' if found else 'other'
                    if key not in saved: cv2.imwrite(str(out/(key+'.jpg')),frame); saved.add(key)
                    ok,jpg=cv2.imencode('.jpg',frame)
                    if ok:
                        with lock: shared['jpg']=jpg.tobytes()
                else: time.sleep(.1)
                with lock: state.update(status='running',elapsed=round(elapsed,1),details=details,detected=found)
                now=time.monotonic()
                if now-last>=1:
                    try: temp=float(Path('/sys/class/thermal/thermal_zone0/temp').read_text())/1000
                    except (OSError,ValueError): temp=''
                    row=[round(now-start,2),psutil.cpu_percent(),proc.cpu_percent(),psutil.virtual_memory().percent,round(proc.memory_info().rss/2**20,2),round(frames/(now-last),2),temp]; w.writerow(row); file.flush(); print(row,flush=True); frames=0; last=now
        print('Saved:',out)
    finally:
        for d in reversed(devices):
            try: d.close()
            except Exception as exc: print('Cleanup error:',exc)
        if cap is not None: cap.release()
        if server: server.shutdown(); server.server_close()
if __name__=='__main__': main()
