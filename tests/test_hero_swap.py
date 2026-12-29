"""A whole body for a hero, from the import to the finished mod file: the hero must keep all that makes it move. Skeleton, animation lists,
attachment points (also the camera's) and bones are compared with the game. test_hero_swap.py words|Haze|Abrams|Warden|Paige
Whether it looks right can only be seen in the game."""
import json, re, shutil, struct
from where import *
import numpy as np
import modkit, model_build as mb, model_read as mr
from PIL import Image
n_ok = [0, 0]


def ok(name, c, extra=""):
    n_ok[0 if c else 1] += 1
    print("PASS" if c else "FAIL", name, "" if c else str(extra)[:1500], flush=True)


T = S / "hero_swap"
part=sys.argv[1] if len(sys.argv)>1 else "words Haze Abrams Warden Paige"
g=modkit.Game()
def weights(f):
    b=f.read_bytes(); k=struct.unpack_from("<I",b,12)[0]; j=json.loads(b[20:20+k]); return {m["name"].split(".")[-1]:max(4*sum(q.startswith("WEIGHTS") for q in p["attributes"]) for p in m["primitives"]) for m in j["meshes"]}
def glb(src,model,to,*more):
    to.mkdir(parents=True,exist_ok=True); g._cli("-i",str(src),"-f",model,"-o",str((to/"m.glb").resolve()),"-d","--gltf_export_format","glb",*more,"--game",str(g.dir)); return next(p for p in to.rglob("*.glb") if "physics" not in p.name)
NUM=r'(?<![\w"])-?\d+\.?\d*(?:e-?\d+)?(?![\w"])'
def block(t,k): a,b=mb._block(t,k); return t[a:b] if a>=0 else ""
def alike(a,b,far):
    x,y=(re.sub(r"\s+"," ",re.sub(NUM,"#",s)) for s in (a,b)); p,q=(np.array([float(v) for v in re.findall(NUM,s)]) for s in (a,b)); return x==y and len(p)==len(q) and (not len(p) or float(np.abs(p-q).max())<far)
if "words" in part:
    img=lambda v:np.full((4,4,3),v,np.uint8)
    keep=mr._picture; mr._picture=lambda g_,b,i,limit=2048:(Image.fromarray(img(0) if i==0 else np.dstack([np.zeros((4,4)),np.full((4,4),30),np.zeros((4,4))]).astype(np.uint8)),None)
    try: s=lambda i:mr.surface_of({},b"",{"pbrMetallicRoughness":{"metallicRoughnessTexture":{"index":i}}}); a,b=s(0),s(1)
    finally: mr._picture=keep
    ok("an empty picture of the shine makes no mirror",a["rough"]==0.8 and a["metal"]==0.0,a); ok("a real one counts",isinstance(b["rough"],np.ndarray) and b["rough"].max()==30)
    import model_fit as mf
    src=mf.hero_asset(g,g.hero("Abrams")["model"]); palm={i for i,b in enumerate(src.skeleton.bones) if "_meta_" in b.name}
    for n in ("Haze","Paige"):
        to=mf.hero_asset(g,g.hero(n)["model"]); hands={i for i,b in enumerate(to.skeleton.bones) if b.name.startswith(("hand","finger"))}; seen=bad=0
        for p,q in zip(src.primitives,mf.fit(src,to,{"file":"x"})[1]):
            on=((p.joint_weights>.5)&np.isin(p.joint_indices,list(palm))).any(1); seen+=on.sum(); bad+=(~np.isin(q["j"][np.arange(len(on)),q["w"].argmax(1)],list(hands)))[on].sum()
        ok(f"the palm stays with the hand on {n}",seen>50 and not bad,(int(seen),int(bad)))
    ok("the note about the game's material",mr._vmat({"extras":{"vmat":{"Name":"a/b.vmat"}},"alphaCutoff":.6})==("a/b.vmat",.6) and mr._vmat({"extras":{"vmat":"x"}}) is None and mr._vmat({}) is None)
    import anim_core
    hz=mf.hero_asset(g,g.hero("Haze")["model"]); hz_names=[b.name for b in hz.skeleton.bones]
    coat=next(d for d in mf.fit(src,hz,{"file":"x"})[1] if "coat" in d["material"])
    v0,n0,j,w,idx=coat["v"],coat["n"],coat["j"],coat["w"],coat["idx"]
    low_v=v0[:,2]<50; bad_b={i for i,b in enumerate(hz_names) if b.startswith(("leg_lower","ankle","ball"))}
    ok("long coat stays off lower legs and feet",not (np.isin(j[low_v],list(bad_b))&(w[low_v]>.01)).any())
    fps,bones,lp,lq=modkit.clip_motion(g,"models/heroes_staging/haze/clips/hideout_run_n.vnmclip_c")
    bmap={b["name"]:i for i,b in enumerate(bones)}
    rw=np.linalg.inv(hz.skeleton.inv_rest_w_mat.astype(np.float64)); rl=[rw[i] if b.parent<0 else np.linalg.inv(rw[b.parent])@rw[i] for i,b in enumerate(hz.skeleton.bones)]
    low_t=(v0[idx[:,0],2]<50)&(v0[idx[:,1],2]<50)&(v0[idx[:,2],2]<50); e0=np.linalg.norm(v0[idx[low_t,1]]-v0[idx[low_t,0]],axis=1)
    worst_inv=worst_stretch=0
    for fi in (0,4,6,8,12,14):
        W=np.zeros((len(hz_names),4,4),np.float64)
        for i,b in enumerate(hz.skeleton.bones):
            if b.name in bmap: L=np.eye(4); L[:3,:3]=anim_core.qto_mat(lq[fi,bmap[b.name]]); L[:3,3]=lp[fi,bmap[b.name]]
            else: L=rl[i]
            W[i]=W[b.parent]@L if b.parent>=0 else L
        turn=np.matmul(W,hz.skeleton.inv_rest_w_mat); v1=np.zeros_like(v0); vn1=np.zeros_like(n0)
        for k in range(j.shape[1]): m=turn[j[:,k]]; v1+=w[:,k:k+1]*(np.einsum("nij,nj->ni",m[:,:3,:3],v0)+m[:,:3,3]); vn1+=w[:,k:k+1]*np.einsum("nij,nj->ni",m[:,:3,:3],n0)
        e1=np.linalg.norm(v1[idx[low_t,1]]-v1[idx[low_t,0]],axis=1); worst_stretch=max(worst_stretch,int((e1/np.maximum(e0,1e-4)>2.0).sum()))
        tn=np.cross(v1[idx[low_t,1]]-v1[idx[low_t,0]],v1[idx[low_t,2]]-v1[idx[low_t,0]]); tn/=np.maximum(np.linalg.norm(tn,axis=1,keepdims=True),1e-9)
        tv=vn1[idx[low_t,0]]+vn1[idx[low_t,1]]+vn1[idx[low_t,2]]; tv/=np.maximum(np.linalg.norm(tv,axis=1,keepdims=True),1e-9)
        worst_inv=max(worst_inv,int(((tn*tv).sum(1)<0).sum()))
    ok("long coat does not invert or tear while running",worst_inv<20 and worst_stretch==0,(worst_inv,worst_stretch))
for name in ("Haze","Abrams","Warden","Paige"):
    if name not in part: continue
    h=g.hero(name); M=h["model"]; D=T/name; shutil.rmtree(D,ignore_errors=True); D.mkdir(parents=True); orig=(g.decompile(M)/M[:-2]).read_text(encoding="utf-8")
    own=g.hero("Haze" if name in ("Abrams","Warden") else "Abrams"); f=glb(g.pak,own["model"],D/"src","--gltf_export_materials")
    parts=[p for p in dict.fromkeys(mb.base_part(x[0]) for x in mb.mesh_files(orig)) if not re.search("gun|book_model|cage|hat",p)]
    p=modkit.new_project("Swap test"); p["edits"]=[{"id":"1","type":"model","path":M,"hero":h["id"],"label":name,"on":True,"file":str(f),"replace":parts,"hide":[]}]
    v=modkit.build(p,D/"swap.vpk",lambda s:None,g); V=modkit.read_vpk(v)
    ok(f"{name}: no copy of the game's skeleton or animations is packed",not [k for k in V if k.endswith((".vnmskel_c",".vnmclip_c",".vnmgraph_c"))])
    g._cli("-i",str(v.resolve()),"-f",M,"-o",str((D/"back").resolve())+"/","-d","--game",str(g.dir),"-q"); t=next((D/"back").rglob("*.vmdl")).read_text(encoding="utf-8")
    for k in ("AnimGraph2List","NmSkeletonList"): ok(f"{name}: {k} is the game's",block(orig,k) and re.sub(r"\s+"," ",block(orig,k))==re.sub(r"\s+"," ",block(t,k)),block(t,k)[:300])
    for k in ("AttachmentList","Skeleton","AnimConstraintList","GameDataList"): ok(f"{name}: {k} too",alike(block(orig,k),block(t,k),.01),[(x.strip(),y.strip()) for x,y in zip(block(orig,k).splitlines(),block(t,k).splitlines()) if x!=y][:12])
    boxes=lambda s:re.sub(r'\n\s*name = "[^"]*"',"",block(s,"HitboxSetList"))  # the compiler gives a second box of the same name another one; bone, place and size count
    ok(f"{name}: every hitbox has its bone, place and size",block(orig,"HitboxSetList") and alike(boxes(orig),boxes(t),.001))
    ok(f"{name}: with the camera's points","portrait_camera" in block(t,"AttachmentList"))
    # The tracks of AnimationList are of an older kind. The unpacker loses the way up in some, but the game moves heroes by its .vnmclip files: Abrams runs and shoots without any track (Sandbox, 28 December 2026)
    names=lambda s:re.findall(r'_class = "AnimFile"\s*name = "([^"]+)"',block(s,"AnimationList")); ok(f"{name}: all {len(names(orig))} older tracks are there",names(orig)==names(t))
    W=weights(glb(v.resolve(),M,D/"out")); ok(f"{name}: no bones of a point are cut off",W[parts[0]]==(4 if own["name"]=="Haze" else 8),W)
    if own["name"]=="Haze": keep=g.read; g.read=lambda q:V[M] if q==M else keep(q); refs=g.references(M); g.read=keep; ok(f"{name}: Haze's smoke is the game's own","models/heroes_staging/haze/materials/hazev2_headsmoke.vmat" in refs and not [k for k in V if "headsmoke" in k],refs)
print(f"{n_ok[0]} passed, {n_ok[1]} failed")
sys.stdout.flush()
os._exit(0 if not n_ok[1] else 1)
