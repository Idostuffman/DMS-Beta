from parts_base import *
import copy, surface_print as sp
# pattern looks the same way round as a single picture, on all six sides
im=Image.new("RGBA",(64,64),(0,0,0,255)); ImageDraw.Draw(im).rectangle((0,0,31,15),fill=(255,0,0,255)); ImageDraw.Draw(im).rectangle((32,0,63,15),fill=(0,255,0,255)); bad=[]
for n in np.vstack([np.eye(3),-np.eye(3)]):
    r,u,_=sp.frame(n); q=lambda a,b:r*a*8+u*b*8
    cor=np.array([[q(-1,-1),q(1,-1),q(1,1)],[q(-1,-1),q(1,1),q(-1,1)]],float); uv=np.array([[[0,1],[1,1],[1,0]],[[0,1],[1,0],[0,0]]],float)
    c=sp.Canvas(uv,cor,np.tile(n,(2,3,1)),64,64); base=np.full((64,64,4),128,np.uint8); p={"at":[0,0,0],"normal":n.tolist(),"width":16.0,"shade":0}
    a=sp.paint(c,base,[(p,im)]); b=sp.paint(c,base,[({**p,"mode":"pattern"},im)])
    if np.abs(a[4:60,4:60,:3].astype(int)-b[4:60,4:60,:3]).mean()>12: bad.append(n.tolist())
ok("pattern the same way round on all sides",not bad,bad)
go("Billy"); w.show_page("models"); pump(.3); x,y=vp.width()/2,vp.height()*.47
click(x,y); idle(w); small=dict(pn.sel); pn._step(1); idle(w); big=dict(pn.sel); ok("bigger",sum(m.sum() for m in big.values())>sum(m.sum() for m in small.values()))
pn._change(color={"hue":120.0}); idle(w); pn._take(small); idle(w); pn.add_picture(str(T/"logo.png")); idle(w)
D=lambda:pv.edited.plan.dresses
two=[d for d in D() if len(d.ids)==2]; ok("logo keeps the colour of the larger part",two and all(d.part.get("color",{}).get("hue")==120 and d.part.get("prints") for d in two),[d.id for d in D()])
own=[p.texture_rgba for p,o in zip(pv.edited.primitives,pv.owners) if o.startswith("part:") and "+" in o]; ok("both painted",own and all(o==f"part:{d.id}:{d.region.key}" and d.part is not None for d,o in [(d,f"part:{d.id}:{d.region.key}") for d in two]) and all(t[0]>=512 for t in own),[t[:2] for t in own]); shot(w,"p5_logo")
# quick undo and redo
tex=lambda:{o:np.asarray(p.texture_rgba[2]).copy() if not isinstance(p.texture_rgba[2],bytes) else np.frombuffer(p.texture_rgba[2],np.uint8) for p,o in zip(pv.edited.primitives,pv.owners) if o.startswith("part:")}
pn._change(color={"hue":200.0}); idle(w); pump(.3); after=tex(); w.undo(); idle(w); pump(.3); before=tex()
same_=lambda a,b:a.keys()==b.keys() and all(a[k].shape==b[k].shape and np.array_equal(a[k],b[k]) for k in a)
ok("undo looks different",not same_(before,after))
for rounds,want,name in ((4,before,"undone"),(5,after,"redone")):
    for i in range(rounds): (w.redo if i%2==0 else w.undo)(); pump(.004*i)
    idle(w); pump(.4); idle(w); ok(f"quick undo and redo ends {name}",same_(tex(),want)); 
    if name=="undone": pass
# two models on one part, a colour on the second entry
w.undo(); idle(w); pn._reset(); idle(w); pn._take(small); idle(w); pn.add_picture(str(T/"logo.png")); idle(w); pn.add_model(HAT,True); idle(w); first=pn.part["id"]; pn.add_model(HAT,True); idle(w); second=pn.part["id"]
ok("two entries",first!=second and sum("model" in p for p in parts())==2,[(p["name"],list(p)) for p in parts()])
pn._change(color={"hue":60.0}); idle(w); q=[d for d in D() if second in d.ids and first in d.ids]; ok("colour on the second keeps the first's logo",q and all(d.part.get("prints") and d.part["color"]["hue"]==60 for d in q),[d.ids for d in D()])
# a model on a moved part
pn._reset(); idle(w); pn.open(first); idle(w); where=lambda:np.concatenate([p.v_rest for p,o in zip(pv.edited.primitives,pv.owners) if o==f"model:{first}"]).mean(0)
a=where(); pn.what.setCurrent("part",emit=True); ok("choice shown",not pn.what.isHidden()); pn._target()["move"]=[0.0,0.0,20.0]; pn._commit(); idle(w); b=where(); ok("the model goes along with the part",abs((b-a)[2]-20)<.6,(b-a).round(2))
ok("the part moved",parts() and next(p for p in parts() if p["id"]==first).get("move")==[0.0,0.0,20.0]); pn.what.setCurrent("model",emit=True); pn._target()["move"]=[0.0,0.0,5.0]; pn._commit(); idle(w); ok("and moves alone",abs((where()-b)[2]-5)<.6,(where()-b).round(2)); shot(w,"p5_moved")
# original view
pv.compare.setCurrent("original",emit=True); pump(.2); at=vp.look_at(x,y); pt=pn._rest_point(at)[0]; ok("a point of the original is not moved back",np.allclose(pt,at["point"]))
pv.compare.setCurrent("edited",emit=True); pump(.2)
# picture gone
n=len(errors); f=[p for p in parts() if p.get("prints")][0]["prints"][0]["file"]; pf=Path(modkit.source_path(f)); hid=pf.with_suffix(".gone"); pf.rename(hid); pv.look._pictures.clear()
pn.open([p for p in parts() if p.get("prints")][0]["id"])
for i in range(6): move(x+i,y); pump(.02)
ok("no error window while the mouse moves",len(errors)-n<=1,[str(e)[:80] for e in errors[n:]]); hid.rename(pf); errors.clear(); end()
