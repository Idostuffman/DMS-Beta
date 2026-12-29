"""One part of a hero in Blender: out, changed there, back. Only it changes, nothing tears, bones and the game's materials stay. Also the button, the card and a real build."""
from base import *
import subprocess, numpy as np; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
from app import blender_window as bw, part_in_blender as pb
from app.mod_preview import Look
from tools import blender_part as bp
import part_edit, model_swap as ms
part=sys.argv[1]; name=sys.argv[2] if len(sys.argv)>2 else "Abrams"
def inside(f,code):
    s=T/"do.py"; s.write_text(f"import bpy,math\nfrom mathutils import Vector\nbpy.ops.wm.open_mainfile(filepath={str(f)!r})\no=next(x for x in bpy.data.objects if 'dms_part' in x)\n{code}\nbpy.ops.wm.save_mainfile()\nprint('DONE')",encoding="utf-8")
    r=subprocess.run([g.blender,"-b","--factory-startup","--python-exit-code","1","--python",str(s)],capture_output=True,text=True,errors="replace"); assert "DONE" in r.stdout,(r.stdout+r.stderr)[-1500:]
def biggest(L,want):
    """A whole piece of the hero on the bones that match."""
    names=[b.name for b in L.asset.skeleton.bones]; best=None
    for k,r in L.pieces.regions.items():
        if not r.prim.shown: continue
        on=np.array([bool(re.search(want,names[i])) for i in r.prim.joint_indices[np.arange(len(r.prim.v_rest)),r.prim.joint_weights.argmax(1)]])[r.tri].all(1)
        if best is None or on.sum()>best[1].sum(): best=(k,on)
    return {best[0]:best[1]}
import re
def pts(ds): return np.concatenate([d["v"] for d in ds])
def far(a,b): b=b[::max(1,len(b)//1200)]; return max(float(np.sqrt(((a-q)**2).sum(1).min())) for q in b)
if part=="colors": name=" ".join(sys.argv[2:])
if part=="window":
    w=make(); pump(until=lambda:w.game and w.hero and w.preview.look,limit=90); idle(w); g=w.game
else: g=core.SafeGame()
if not setup_window.check.is_it(setup_window.check.BY_KEY["blender"],g.blender): print("SKIP no Blender on this PC",flush=True); os._exit(0)

if part=="engine":
    h=g.hero(name); L=Look(g,h); sel=biggest(L,r"^head|hat|neck|hair"); edit={"parts":[]}; a,own,_k=L.compose({}); mine,rest=bp.gather(a,own,sel); n=sum(len(t) for _p,t,_d in mine); print("  ",list(sel),n,"triangles")
    f=T/"part.blend"; t=time.time(); bp.make(g.blender,"Hat",L.asset,mine,rest,f,{}); print("   made in",round(time.time()-t,1)); got=bp.read(g.blender,f); ok("saved without a change: nothing is different",not got["changed"])
    was=np.concatenate([p.v_rest[np.unique(t)] for p,t,_d in mine]); bp.keep(got,f,L.asset,T/"same.glb"); place=lambda x:part_edit.place_model(ms.load_source(x,""),L.asset,L.pieces,{"model":{"file":"","exact":True}},sel); same=place(T/"same.glb")
    ok("it comes back exactly where it was",max(far(pts(same),was),far(was,pts(same)))<.002,(far(pts(same),was),far(was,pts(same)))); ok("with all its triangles",abs(sum(len(d["idx"]) for d in same)-n)<=max(3,n*.01),(sum(len(d["idx"]) for d in same),n))
    B=len(L.asset.skeleton.bones); full=lambda j,k:np.stack([np.bincount(a,weights=b,minlength=B) for a,b in zip(j,k)]); p,t,_d=mine[0]; u=np.unique(t)[::97]; d0=same[0]; V=pts(same); J=np.concatenate([d["j"] for d in same]); K=np.concatenate([d["w"] for d in same]); near=[int(((V-x)**2).sum(1).argmin()) for x in p.v_rest[u]]; e=np.abs(full(J[near],K[near])-full(p.joint_indices[u],p.joint_weights[u])).max(); ok("it hangs on the same bones",e<.02,round(float(e),4))
    uv=np.concatenate([d["uv"] for d in same]); miss=sum(float((((V-x)/10)**2).sum(1).__add__(((uv-y)**2).sum(1)).min())>1e-5 for x,y in zip(p.v_rest[u],p.uvs[u])); ok("the texture lies as before",miss<=len(u)*.05,(miss,len(u)))
    ok("and it keeps the game's own material",{ms.material_slug(d["material"]) for d in same}<={ms.material_slug(p.material_name) for p in L.asset.primitives},{d["material"] for d in same})
    inside(f,"o.scale=(2,2,2)\nm=o.modifiers.new('x','SUBSURF'); m.levels=0\nbpy.ops.mesh.primitive_cube_add(size=.1,location=o.location+Vector((0,0,.4))); c=bpy.context.object; c.name='Cube of mine'; m=bpy.data.materials.new('Red'); m.use_nodes=True; next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED').inputs['Base Color'].default_value=(1,0,0,1); c.data.materials.append(m)\nr=next(x for x in bpy.data.objects if x.get('dms_locked')); r.location.x+=5")
    got=bp.read(g.blender,f); ok("a change is seen",got["changed"]); bp.keep(got,f,L.asset,T/"big.glb"); big=place(T/"big.glb"); a=[d for d in big if "red" not in d["material"]]; c=[d for d in big if "red" in d["material"]]; s=np.ptp(pts(a),axis=0)/np.ptp(was,axis=0); ok("twice as big, around its middle",np.allclose(s,2,atol=.02) and np.allclose((pts(a).min(0)+pts(a).max(0))/2,(was.min(0)+was.max(0))/2,atol=.05),s); ok("the locked rest doesn't come along",len(a)==len(same))
    ok("a new thing comes along, in its colour, on the bones next to it",len(c)==1 and np.allclose(np.ptp(c[0]["v"],axis=0),.1/.0254,atol=.02) and tuple(np.round(c[0]["color"][:3],2))==(1,0,0) and np.allclose(c[0]["w"].sum(1),1),[(d["material"],d["color"]) for d in c])
    inside(f,"for x in list(bpy.data.objects):\n    if not x.get('dms_locked'): bpy.data.objects.remove(x)")
    try: bp.keep(bp.read(g.blender,f),f,L.asset,T/"no.glb"); ok("an empty file says so",False)
    except modkit.ModError as x: ok("an empty file says so","Hide it" in str(x),str(x))
elif part=="colors":  # what the game paints without a picture, and its tints
    h=g.hero(name); L=Look(g,h); a,own,_k=L.compose({}); sel={p.key:np.ones(len(L.pieces.regions[p.key].tri),bool) for p in a.primitives if p.shown and p.blend not in("blend","add") and (p.vcolors is not None or min(p.base_color[:3])<.95)}
    mine,rest=bp.gather(a,own,sel); f=T/"part.blend"; bp.make(g.blender,"Colours",L.asset,mine,rest,f,{}); got=bp.read(g.blender,f); ok("saved without a change: nothing is different",not got["changed"]); bp.keep(got,f,L.asset,T/"c.glb"); back=part_edit.place_model(ms.load_source(T/"c.glb",""),L.asset,L.pieces,{"model":{"file":"","exact":True}},sel)
    at=lambda t,uv:np.frombuffer(bytes(t[2]),np.uint8).reshape(t[1],t[0],4)[np.floor(uv[:,1]%1*t[1]).astype(int)%t[1],np.floor(uv[:,0]%1*t[0]).astype(int)%t[0],:3].astype(float)
    want=np.concatenate([at(p.texture_rgba,p.uvs[t].mean(1))*(p.vcolors[t][...,:3].mean(1)/255 if p.vcolors is not None else np.array(p.base_color[:3])) for p,t,_d in mine]); spot=np.concatenate([p.v_rest[t].mean(1) for p,t,_d in mine]); far=[]
    for d in back:
        c=at(d["texture"],np.asarray(d["uv"])[d["idx"]].mean(1)); mid=np.asarray(d["v"])[d["idx"]].mean(1)
        for i in range(0,len(mid),max(1,len(mid)//200)):
            near=np.nonzero(((spot-mid[i])**2).sum(1)<2e-3)[0]
            if len(near): far.append(np.abs(want[near]-c[i]).mean(1).min())
    ok("the game's colours, in Blender and back",len(far)>50 and np.mean(far)<5 and np.percentile(far,95)<25,(len(far),round(float(np.mean(far)),1),round(float(np.percentile(far,95)),1)))
    lost={ms.material_slug(d["material"]) for d in back}&ms.in_points(L.asset); ok("no painted part gets the game's material, which would show it white",not lost,lost)
else:
    opened=[]; bw.launch=lambda b,f:opened.append(Path(f)); H=w.hero; w.show_page("models"); idle(w); L=w.preview.look; panel=w.pages["models"].panel; P=w.preview
    sel=biggest(L,r"^head|hat|neck|hair"); panel._take(sel); panel.part["name"]="Hat"; idle(w); pid=panel.part["id"]; before={p.key:len(p.indices) for p in P.edited.primitives}; ok("the button is there",not panel.b_blender.isHidden()); shot(w,"panel")
    real=bw.there; bw.there=lambda _w:False; later=[]; w.need=lambda keys,then:later.append((keys,then)); panel.b_blender.click(); ok("without Blender, the setup asks for just that",later and later[0][0]==["blender"] and not opened); bw.there=real; panel.part,panel.sel=None,{}; later[0][1](); idle(w); pump(until=lambda:opened,limit=40); ok("and then goes on with the same part",len(opened)==1 and opened[0].exists(),w._said); ok("the card tells what is needed",not w.blender.card.isHidden() and "Hat" in w.blender.card.lbl.text()); shot(w,"card")
    f=opened[0]; inside(f,"o.scale=(1.5,1.5,1.5)"); seen=lambda:next((p for p in w.studio.edit("model",H["model"]).get("parts") or [] if p["id"]==pid),None); t=time.time(); ok("a save shows up by itself",pump(until=lambda:seen() and not w.jobs.has(("blender read",f.name)),limit=30),(round(time.time()-t,1),w._said)); idle(w); pump(1.5); idle(w)
    p=seen(); ok("as the model of that part",p["model"].get("exact") and p["model"].get("game") and p["name"]=="Hat",p.get("model")); new=[q for q in P.edited.primitives if q.key==f"model:{pid}"]; k,m=next(iter(sel.items())); r=L.pieces.regions[k]; was=r.prim.v_rest[np.unique(r.tri[m])]; s=np.ptp(np.concatenate([q.v_rest for q in new]),axis=0)/np.ptp(was,axis=0); ok("half again as big in the preview",np.allclose(s,1.5,atol=.02),s); ok("with the game's picture",all(q.texture_rgba and q.texture_rgba[0]>4 for q in new)); shot(w,"big")
    others={q.key:len(q.indices) for q in P.edited.primitives if q.key!=f"model:{pid}"}; ok("everything else is as it was",all(others.get(x,0)==n for x,n in before.items() if x!=k) and others.get(k,0)==before[k]-3*int(m.sum()),(others.get(k),before[k],int(m.sum())))
    panel.open(pid); idle(w); panel.b_blender.click(); idle(w); ok("the button opens the same file again",len(opened)==2 and opened[1]==f,opened); panel._change(model={**panel.part["model"],"move":[0,0,3]}); idle(w); panel.b_blender.click(); pump(until=lambda:len(opened)>2,limit=40); idle(w); ok("moved in the studio since: a new file, as it is now",len(opened)==3 and opened[2]!=f)
    d=np.load(bw.blender_link.side_file(opened[2]))["v"]; ok("which has it where it is",abs((d[:,2].min()+d[:,2].max()-was[:,2].min()-was[:,2].max())/2-3)<.1,float(d[:,2].min()+d[:,2].max()-was[:,2].min()-was[:,2].max())/2)
    w.studio.undo(); w.studio.undo(); idle(w); ok("undo takes it back",seen() is None or not seen().get("model"),seen()); w.studio.redo(); idle(w); e=w.studio.edit("model",H["model"]); t=time.time(); files=modkit.build_edit(g,{**e,"on":True},lambda s:None); ok("it builds",any(x.endswith("vmdl_c") for x in files),(round(time.time()-t,1),[Path(x).name for x in files])); ok("without a material of its own, as it has the game's",not any(x.endswith("vmat_c") for x in files))
    import accessories; thing=accessories.of_part(L.asset,L.pieces,sel,"My hat"); panel.wear("My hat",thing.take); idle(w); pid=panel.part["id"]; spot=panel.part["model"]["spot"]; at=lambda:np.concatenate([q.v_rest for q in P.edited.primitives if q.key==f"model:{pid}"]); old=at(); n=len(opened); panel.b_blender.click(); pump(until=lambda:len(opened)>n,limit=40); idle(w); inside(opened[-1],"o.location.z+=.0254*5"); pump(until=lambda:(seen() or {}).get("model",{}).get("exact"),limit=30); idle(w); pump(1); idle(w); new=at(); ok("something worn: five inches higher, and nothing else",np.allclose(new.min(0)-old.min(0),[0,0,5],atol=.02) and np.allclose(new.max(0)-old.max(0),[0,0,5],atol=.02) and seen()["model"]["spot"]==spot,(new.min(0)-old.min(0),seen())); ok("no errors",not errors,errors)
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
