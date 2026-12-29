"""Playback in the preview: right points, in-between steps, and enough pictures a second on heavy heroes"""
from base import *
import numpy as np
from app.universal_glb import _SkinTable
w=make((1400,860)); idle(w); pv,g=w.preview,w.game
paints=[0]; old=pv.vp.paintGL
def counted(): paints[0]+=1; old()
pv.vp.paintGL=counted
for n in ("Silver","Deadman Danny","Nurse Harrow","Haze","Rat King"):
    w.heroes.select(g.hero(n)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==n,limit=40); idle(w)
    a=pv.showing(); c=next(x for x in g.clips(pv.look.hero) if "weapon_stand_idle" in x); m=pv.look.motion(c,None); M=m.pose(a,3.5); b=[None]*len(a.primitives); a.skin_into(M,b); D=np.matmul(M.astype(np.float32),a.skeleton.inv_rest_w_mat); d=max(float(np.abs(_SkinTable(p).apply(D)[0]-x[0]).max()) for p,x in zip(a.primitives,b)); ok(f"{n}: same points as part by part",d<1e-4,d)
    p0,p1,ph=(m.pose(a,f)[:,:3,3] for f in (3,4,3.5)); ok(f"{n}: in between lies between",np.abs(ph-(p0+p1)/2).max()<.25,np.abs(ph-(p0+p1)/2).max())
    pv.motion,pv.clip=m,c; pv.toggle() if hasattr(pv,"toggle") else pv.b_play.click(); pump(1); seen=[]; show=pv._show_pose
    k=[0]; real=pv.vp._instance_buffers
    paints[0]=0; ids=set(); t=time.time()
    while time.time()-t<2: app.processEvents(); ids.add(id(pv.vp._instance_buffers["hero"])) or seen.append(pv.vp._instance_buffers["hero"]) if id(pv.vp._instance_buffers["hero"]) not in ids else None
    s=time.time()-t; print("info",n,"new poses/s",round(len(ids)/s),"paints/s",round(paints[0]/s)); ok(f"{n}: smooth",pv.playing and len(ids)/s>=24,round(len(ids)/s)); pv.playing=False
# two threads may want the same model at once
import threading
t=_SkinTable(max(a.primitives,key=lambda p:len(p.v_rest))); Ds=[D*k for k in (1,2,3,4)]; want=[t.apply(d)[0] for d in Ds]; bad=[]
T=[threading.Thread(target=lambda i=i:[bad.append(i) for _ in range(40) if not np.allclose(t.apply(Ds[i])[0],want[i])]) for i in range(4)]; [x.start() for x in T]; [x.join() for x in T]; ok("two threads don't mix their points",not bad,len(bad))
ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
