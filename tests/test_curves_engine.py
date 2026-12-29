"""Group 2: curves per key, retiming, planted feet, sound fitting."""
import sys, copy, wave, math, tempfile
from pathlib import Path
from where import R,S,HAT; sys.path[:0]=[str(R),str(R/"tools")]
import numpy as np
import modkit
from tools import anim_core as ac, rig_engine as re_, asset_catalog, taunt_studio_pipeline as pipe
from app import channels as chn, retime, plant
from app.scene_graph import *
from app.universal_glb import load_glb_asset
bad=0
def ok(name,c,info=""):
    global bad; bad+=not c; print("PASS" if c else "FAIL",name,info,flush=True)
rng=np.random.default_rng(1)
# 1 live and baked sampling agree for every mix
worst=0
for n in range(300):
    K=rng.integers(2,8); fr=np.sort(rng.choice(np.arange(0,61),K,False)); loop=None
    if n%3==0: fr[0],fr[-1]=0,60; loop=60.0
    keys=[{"frame":int(f),"r":rng.uniform(-80,80,3).tolist(),**({"i":str(rng.choice(ac.INTERP_MODES))} if rng.random()<.7 else {})} for f in fr]
    if loop: keys[-1]["r"]=list(keys[0]["r"])
    d=str(rng.choice(ac.INTERP_MODES)); x=np.linspace(0,60,121)
    vk=[{**{a:b for a,b in k.items() if a!="r"},"v":k["r"]} for k in keys]
    how=ac.key_modes(vk,d); A=ac.sample_curve(np.array(fr,float),np.array([k["v"] for k in vk]),x,how,loop)
    B=np.array([re_.eval_vec_keys(vk,"v",float(f),d,loop) for f in x]); worst=max(worst,np.abs(A-B).max())
    q=ac.sample_rot(np.array(fr,float),ac.euler_to_q(np.array([k["r"] for k in keys])),x,how,loop)
    Q=ac.euler_to_q(np.array([re_.eval_rot_tracks({"a":keys},float(f),d,loop)["a"] for f in x])); worst=max(worst,ac.qangle(q,Q).max()/10)
ok("live = baked for 300 mixes",worst<0.02,round(worst,5))
t=np.array([0.,10,20,30]); v=np.array([[0.],[10],[4],[9]])
for m in ac.INTERP_MODES: ok(f"all {m} = clip {m}",np.allclose(ac.sample_curve(t,v,np.linspace(0,30,91),m),ac.sample_curve(t,v,np.linspace(0,30,91),[m]*4)) if m!="x" else 0)
s=ac.sample_curve(t,v,np.arange(31.),["smooth","step","linear","smooth"])[:,0]
ok("hold stays",np.all(s[10:20]==10) and s[20]==4); ok("line is straight",np.allclose(np.diff(s[20:31]),.5)); ok("settles into hold",abs(s[9]-10)<.4 and s[:11].max()<=10)
# 2 retime on the laugh clip (3006 keys)
sc=create_default_scene(); glb=asset_catalog.extract_asset_glb(sc.get_active_hero().asset_vpk_path); asset=load_glb_asset(sc.get_active_hero().asset_vpk_path,glb)
rig=asset.skeleton.rig; bd=asset.skeleton.bone_dicts
def clip(s,n=None): return ac.tracks_to_local(bd,s.get_active_hero().tracks,(n or s.total_frames())+1,s.interpolation,s.loop_length())
P0,Q0=clip(sc); T=sc.total_frames(); nk=lambda s:sum(len(k) for _c,k in chn.channels(s.get_active_hero().tracks))
import time
for looping in (False,True):
    base=SceneDocument.from_dict(sc.to_dict()); base.looping=looping; P0,Q0=clip(base)
    def check(name,fn,back,skip=()):
        s=SceneDocument.from_dict(base.to_dict()); a=time.time(); fn(s); dt=time.time()-a; P,Q=clip(s); b=back(np.arange(s.total_frames()+1)); k=[i for i in range(len(b)) if i not in skip and abs(b[i]-round(b[i]))<1e-6]
        bi=np.round(b[k]).astype(int); e=ac.qangle(Q[k],Q0[bi]).max(); p=np.abs(P[k]-P0[bi]).max()
        dup=all(len({x["frame"] for x in kk})==len(kk) and [x["frame"] for x in kk]==sorted(x["frame"] for x in kk) for _c,kk in chn.channels(s.get_active_hero().tracks))
        ok(f"{name} loop={looping}",e<.8 and p<.12 and dup,f"{e:.3f} deg {p:.3f} in, {s.total_frames()} frames, keys {nk(base)}->{nk(s)}, {dt:.2f}s"); return s
    s=check("start here",lambda s:retime.start_here(s,37),lambda x:x+37); ok(" length",s.total_frames()==T-37)
    s=check("end here",lambda s:retime.end_here(s,61),lambda x:x); ok(" nothing after the end",max(k["frame"] for _c,kk in chn.channels(s.get_active_hero().tracks) for k in kk)<=61)
    check("double",lambda s:retime.stretch(s,T*2),lambda x:x/2); check("half",lambda s:retime.stretch(s,T//2),lambda x:x*2.0)
    s=check("pause",lambda s:retime.pause(s,40,20),lambda x:np.where(x<=40,x,np.where(x<=60,40,x-20))); check("pause at 0",lambda s:retime.pause(s,0,9),lambda x:np.maximum(0,x-9)); check("pause at end",lambda s:retime.pause(s,T,9),lambda x:np.minimum(T,x))
    s=check("cut",lambda s:retime.cut_out(s,50,30),lambda x:np.where(x<=47,x,x+30.0),range(48,53))
    P,Q=clip(s); st=ac.qangle(Q[1:],Q[:-1]).max(1); ok(" no jump at the cut",st[45:55].max()<max(25,st.max()+1),f"{st[45:55].max():.1f} deg/frame, elsewhere {np.delete(st,range(45,55)).max():.1f}")
# hold keys and switches survive
s=SceneDocument(fps=30,duration=2,looping=False,objects=[SceneObject(uid="h",name="h",obj_type="character")]); tr=s.objects[0].tracks
tr["bones"]["head"]=[{"frame":0,"r":[0,0,0]},{"frame":11,"r":[0,30,0],"i":"step"},{"frame":31,"r":[0,-30,0]},{"frame":60,"r":[0,0,0]}]; tr["visible"]=[{"frame":5,"b":False},{"frame":25,"b":True}]
a=SceneDocument.from_dict(s.to_dict()); retime.stretch(a,30); h=a.objects[0].tracks["bones"]["head"]; x=chn.sample(a.objects[0].tracks,"bone:head",np.arange(31.),"smooth",None)[:,1]
ok("hold survives halving",abs(x[6]-30)<.01 and abs(x[15]-30)<.01 and abs(x[16]+30)<.01,[k["frame"] for k in h])
a=SceneDocument.from_dict(s.to_dict()); retime.start_here(a,15); ok("start inside a hold",a.objects[0].tracks["bones"]["head"][0]=={"frame":0,"r":[0.0,30.0,0.0],"i":"step"},a.objects[0].tracks["bones"]["head"][0]); ok("visibility carried",a.objects[0].tracks["visible"]==[{"frame":0,"b":False},{"frame":10,"b":True}])
a=SceneDocument.from_dict(s.to_dict()); a.audio={"file":"x","start":20}; retime.cut_out(a,10,15); ok("cut keeps visibility and sound",a.objects[0].tracks["visible"][-1]["b"] and a.audio["start"]==10,(a.objects[0].tracks["visible"],a.audio))
b0={"path":"x","frames":60}; s.objects[0].base=b0; a=SceneDocument.from_dict(s.to_dict()); retime.start_here(a,20); u=ac.base_time(a.objects[0].base,np.arange(41),40); ok("base starts later",abs(u[0]-1/3)<1e-4 and abs(u[40]-1)<1e-4); retime.pause(a,10,10); u=ac.base_time(a.objects[0].base,np.arange(51),50); ok("base pauses twice edited",abs(u[10]-.5)<1e-4 and abs(u[20]-.5)<1e-4 and abs(u[50]-1)<1e-4)
# 3 planted feet
h=sc.get_active_hero(); from app import posing
def scene(shift):
    s=SceneDocument.from_dict(sc.to_dict()); o=s.get_active_hero(); o.tracks["bones"]={}; o.tracks["pelvis_pos"]=[]; s.duration=1; s.looping=False
    chn.set_value(o.tracks,"pelvis_pos",0,[0,0,0]); 
    for n in ("leg_upper_L","leg_lower_L","ankle_L","leg_upper_R","leg_lower_R","ankle_R"): chn.set_value(o.tracks,"bone:"+n,0,[0,0,0])
    held=posing.hold_limbs(asset.skeleton,([0,0,0],{}),(shift,{}),plant.FEET); chn.set_value(o.tracks,"pelvis_pos",30,shift)
    for c,v in held.items(): chn.set_value(o.tracks,c,30,v)
    return s
la={h.asset_vpk_path:asset}
def feet(s): return np.array([[s.evaluate_scene(float(f),la)[h.uid].rig_local_w_pos[rig.idx[e]] for e in plant.FEET] for f in range(31)])
for shift in ([0,0,-25],[0,14,-8]):
    s=scene(shift); a=feet(s); s.get_active_hero().planted=list(plant.FEET); b=feet(s)
    e=export_character_to_taunt_entry(s,s.get_active_hero(),asset,"t"); _f,fr=pipe.synthesize_studio_3d_frames(bd,e); lp,lq=ac.frames_to_arrays(bd,fr); wp,_=rig.fk(lp,lq); g=wp[:,[rig.idx[x] for x in plant.FEET]]
    d=lambda z:np.linalg.norm(z-z[0],axis=2).max(); ok(f"feet stay {shift}",d(a)>.7 and d(b)<.1 and d(g)<.1,f"before {d(a):.2f}, now {d(b):.3f}, built {d(g):.3f}")
s=SceneDocument.from_dict(sc.to_dict()); s.get_active_hero().planted=list(plant.FEET); a=time.time(); [s.evaluate_scene(f+.5,la) for f in range(100)]; t1=time.time()-a; a=time.time(); [sc.evaluate_scene(f+.5,la) for f in range(100)]; ok("fast enough",t1<1.5,f"{t1*10:.1f} ms a frame, was {(time.time()-a)*10:.1f}")
P,Q=clip(sc); e=export_character_to_taunt_entry(s,s.get_active_hero(),asset,"t"); P2,Q2=ac.tracks_to_local(bd,e["tracks"],T+1,"smooth",None); d=ac.qangle(Q,Q2).max(); w,_=rig.fk(P,Q); w2,_=rig.fk(P2,Q2); ok("moving feet left alone",np.abs(w-w2)[:,[rig.idx[x] for x in plant.FEET]].max()<2.5,f"{np.abs(w-w2)[:,[rig.idx[x] for x in plant.FEET]].max():.2f} in")
s=scene([0,0,-25]); o=s.get_active_hero(); [k.update(i="step") for _c,kk in chn.channels(o.tracks) for k in kk]; o.planted=list(plant.FEET); b=feet(s); ok("held pose stays held",np.linalg.norm(b-b[0],axis=2)[:30].max()<1e-3)
s=scene([0,0,-25]); s2=SceneDocument.from_dict(s.to_dict()); s2.get_active_hero().planted=["ankle_L"]; ok("saved",SceneDocument.from_dict(s2.to_dict()).get_active_hero().planted==["ankle_L"])
# 4 sound
with tempfile.TemporaryDirectory() as d:
    d=Path(d); r=44100
    def mk(sec): 
        with wave.open(str(d/"a.wav"),"wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(r); w.writeframes((np.sin(np.arange(int(sec*r))/20)*9000).astype(np.int16).repeat(2).tobytes())
        return d/"a.wav"
    f=lambda sec,*a: modkit.write_clip_sound(mk(sec),d/"b.wav",*a)
    ok("one shot late",abs(f(2,.5,3,False)-2.5)<1e-3); x=np.frombuffer(wave.open(str(d/"b.wav")).readframes(r),np.int16); ok(" silent before",not x[:int(.49*r)*2].any() and x[int(.51*r)*2:].any())
    ok("one shot early",abs(f(2,-.5,3,False)-1.5)<1e-3); ok("loop short fills round",abs(f(2,.5,3,True)-3)<1e-4); ok("loop long two rounds",abs(f(5,0,3,True)-6)<1e-4); ok("loop slightly too long is cut",abs(f(3.1,0,3,True)-3)<1e-4); ok("loop marks",b"smpl" in (d/"b.wav").read_bytes())
    try: f(1,-2,3,False); ok("nothing left",False)
    except modkit.ModError as e: ok("nothing left",True,e)
print("failed",bad)
