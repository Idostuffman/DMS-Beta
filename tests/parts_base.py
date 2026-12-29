from base import *
import numpy as np, model_parts, part_edit
from PIL import Image, ImageDraw
import faulthandler; faulthandler.dump_traceback_later(70,exit=True)
_t0=time.time(); _ok=ok
def ok(n,c,e=''): _ok(f'[{time.time()-_t0:5.1f}s] {n}',c,e)
from PySide6.QtTest import QTest
from PySide6.QtGui import QMouseEvent, QWheelEvent
w=make((1500,900)); idle(w); pv,st,mo=w.preview,w.studio,w.pages["models"]; pn=mo.panel; vp=pv.vp
def go(h): w.heroes.select(w.game.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w); pump(.3); idle(w)
ed=lambda:modkit.find_edit(st.project,"model",pv.look.hero["model"]) or {}
parts=lambda:ed().get("parts") or []
def ev(t,x,y,b=Qt.MouseButton.LeftButton,bs=None,mod=Qt.KeyboardModifier.NoModifier):
    bs=b if bs is None else bs; app.sendEvent(vp,QMouseEvent(t,QPointF(x,y),QPointF(x,y),b,bs,mod))
E=QEvent.Type
def move(x,y): ev(E.MouseMove,x,y,Qt.MouseButton.NoButton,Qt.MouseButton.NoButton)
def click(x,y,mod=Qt.KeyboardModifier.NoModifier): ev(E.MouseButtonPress,x,y,mod=mod); ev(E.MouseButtonRelease,x,y,bs=Qt.MouseButton.NoButton,mod=mod); pump(.05)
def drag(x,y,dx,dy,n=10,each=.03):
    ev(E.MouseButtonPress,x,y); t=[]
    for i in range(1,n+1): a=time.time(); ev(E.MouseMove,x+dx*i/n,y+dy*i/n,Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton); t.append(time.time()-a); pump(each)
    ev(E.MouseButtonRelease,x+dx,y+dy,bs=Qt.MouseButton.NoButton); idle(w); return max(t)
def there(point):
    """where a point of the model (still pose) is on the screen now: the first change opens the box below, and the view gets smaller"""
    pump(.2); x,y,best=vp.width()/2,vp.height()*.47,1e9
    for step in (16,5,2):
        for i in range(-5,6):
            for j in range(-5,6):
                X,Y=x+i*step,y+j*step; a=vp.look_at(X,Y); d=float(np.linalg.norm(np.asarray(a["point"])-point)) if a else 1e9
                if d<best: best,at=d,(X,Y)
        x,y=at
    return x,y
def wheel(x,y,s,mod): app.sendEvent(vp,QWheelEvent(QPointF(x,y),QPointF(x,y),QPoint(0,0),QPoint(0,120*s),Qt.MouseButton.NoButton,mod,Qt.ScrollPhase.NoScrollPhase,False))
def find(test=None):
    """a screen point on the picked part, as far inside as possible"""
    test=test or pn._mine; pts=[]
    vp._eye,vp._view_mat,vp._proj_mat=vp._eye_pos(),*vp._compute_camera_matrices()[1:]
    for p,(v,_n) in zip(vp.shown.primitives,vp._instance_buffers["hero"]):
        tri=p.indices.reshape(-1,3); m=pn.sel.get(p.key)
        if p.key=="model:"+(pn.part or {}).get("id",""): f=np.ones(len(tri),bool)
        elif m is None: continue
        else: f=m if p.faces is None else m[p.faces]
        c=v[tri[f]].mean(1)
        for q in c[:: max(1,len(c)//150)]:
            if (a:=vp.project_point(q)): pts.append(a[:2])
    pts=np.array(pts); pts=pts[((pts-np.median(pts,0))**2).sum(1).argsort()]
    return next(((float(x),float(y)) for x,y in pts[:60] if (a:=vp.look_at(x,y)) and test(a)),None)
logo=Image.new("RGBA",(400,300),(255,255,255,255)); d=ImageDraw.Draw(logo); d.rectangle((10,10,390,290),outline=(200,0,0),width=14); d.ellipse((130,80,270,220),fill=(220,0,180)); d.text((40,30),"HELLO",fill=(0,0,0),font_size=60); logo.save(T/"logo.png")
def end(): ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
