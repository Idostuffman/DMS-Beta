"""The check of finished models: no false alarm on any hero of the game, everything damaged is found, and a real model without links stops the build.
test_model_check.py words|heroes 1|heroes 2|real"""
import copy, shutil
from where import *
import numpy as np
import modkit, model_build as mb, model_check as mc, dmm
n_ok=[0,0]
def ok(name,c,extra=""): n_ok[0 if c else 1]+=1; print("PASS" if c else "FAIL",name,"" if c else str(extra)[:1500],flush=True)
part=" ".join(sys.argv[1:]) or "words heroes 1 2 real"
g=modkit.Game(); H=g.hero("Haze"); M=H["model"]; T=S/f"model_check_{part.replace(' ','_')}"; shutil.rmtree(T,ignore_errors=True); T.mkdir(parents=True)
states=lambda f:[x.state for x in f]
if "words" in part:
    was=mc._games(g,M); there=lambda p:p+"_c" in g.files; cmp=lambda **k:mc.compare(was,(lambda m:([setattr(m,a,b) for a,b in k.items()],m)[1])(copy.deepcopy(was)),"Haze",there)
    ok("all is read",len(was.links)==2 and was.skeletons and len(was.bones)>60 and "portrait_camera" in was.points and len(was.cloth)>5 and len(was.slots)>5 and any("gun" in a for a,_ in was.slots),(was.links,was.skeletons,len(was.bones),list(was.points)[:9],was.cloth[:5],was.slots[:5]))
    ok("the same is right",cmp()==[],cmp()); ok("no links stop it",states(cmp(links=[]))==["fix"] and "A-pose" in cmp(links=[])[0].text); ok("no skeleton either",states(cmp(skeletons=[]))==["fix"])
    f=cmp(links=["animgraphs/gone.vnmgraph"]); ok("a link to nowhere stops it",states(f)==["fix"] and "gone.vnmgraph" in f[0].text,f); ok("other animations are only said",states(cmp(links=was.links[:1]))==["note"])
    pts=dict(was.points); b,w,t=pts["portrait_camera"]
    ok("a camera point is lost",states(f:=cmp(points={k:v for k,v in pts.items() if k!="portrait_camera"}))==["note"] and "portrait_camera" in f[0].text,f)
    ok("a camera has moved",states(f:=cmp(points={**pts,"portrait_camera":(b,w+5,t)}))==["note"] and "another place" in f[0].text,f); ok("or is turned",len(cmp(points={**pts,"portrait_camera":(b,w,np.array([0,0,0,1.]))}))==1)
    ok("rounding and the other sign are the same",cmp(points={**pts,"portrait_camera":(b,w+.01,-t)})==[]); other=next(k for k in pts if "camera" not in k)
    ok("another point is lost",states(f:=cmp(points={k:v for k,v in pts.items() if k!=other}))==["note"] and other in f[0].text,f); ok("a bone is lost",any("bone" in x.text and was.bones[9] in x.text for x in cmp(bones=[x for x in was.bones if x!=was.bones[9]])))
    ok("cloth on no bone",any("cloth" in x.text and "nowhere_1" in x.text for x in cmp(cloth=[*was.cloth,"nowhere_1"]))); n=copy.deepcopy(was); n.slots=[("body","models/x/red coat.vmat"),*was.slots]
    f=mc.slots(n,"Haze",there); ok("a part without a material names the part",states(f)==["note"] and "\"red coat\" on the part body" in f[0].text,f); ok("all materials are there",mc.slots(was,"Haze",there)==[],mc.slots(was,"Haze",there))
    ok("a damaged file is no crash",states(mc.check(g,{M:b"\0"*40})[M])==["note"],mc.check(g,{M:b"\0"*40})); ok("pictures and small things aren't read",mc.check(g,{"a.vtex_c":b"x"})=={})
    P=T/"p.vpk"; modkit.build_mod.build_vpk_v2({M:g.read(M)},P); pts_=dmm.check(dmm.write_zip(T/"z.zip",[(P,"haze_dir.vpk")]),g,"Haze",["Haze"]); ok("the export says it is right",any(p.state=="ok" and "links to its animations" in p.text for p in pts_) and not any("Not checked" in p.text for p in pts_),[(p.state,p.text) for p in pts_])
if "heroes" in part:
    hs=[h for h in g.heroes()]; hs=hs[::2] if "1" in part else hs[1::2]; import time; t=time.time(); bad={}; links=0
    for h in hs:
        found=mc.check(g,{h["model"]:g.read(h["model"])}).get(h["model"],[]); links+=bool(mc._games(g,h["model"]).links) if found else 0
        if [f for f in found if f.state!="ok"]: bad[h["name"]]=[f.text for f in found]
    ok(f"no false alarm on {len(hs)} heroes, {links} with links ({time.time()-t:.0f} s)",not bad and links>len(hs)*.8,bad)
if "real" in part:
    e={"id":"1","type":"model","path":M,"hero":H["id"],"label":"Haze","on":True,"replace":[],"hide":["haze_gun_l"]}; p=modkit.new_project("Check"); p["edits"]=[e]; said=[]; P=modkit.build(p,T/"good.vpk",said.append,g)
    ok("a good model is built, and nothing is said",P.exists() and "Checking the models" in said and not [s for s in said if s.startswith(modkit.LOOK)],said)
    keep=mb.edit_vmdl
    def without(*a,**k):
        s=keep(*a,**k)
        for x in ("AnimGraph2List","NmSkeletonList"): i,j=mb._block(s,x); s=s[:i]+s[j:].lstrip(",") if i>=0 else s
        return s
    mb.edit_vmdl=without; p["edits"][0]={**e,"hide":["haze_gun_r"],"label":"Bare"}; said.clear()
    try: modkit.build(p,T/"bad.vpk",said.append,g); err=""
    except modkit.ModError as x: err=str(x)
    finally: mb.edit_vmdl=keep
    ok("a real model without its links stops the build","A-pose" in err and "Haze" in err and "Build once more" in err and not (T/"bad.vpk").exists(),err or said)
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0 if not n_ok[1] else 1)
