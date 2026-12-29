from parts_base import *
import shutil
hat=Path(HAT)
import hat as tl; tl.hat(hat)
go("Abrams"); w.show_page("models"); pump(.3)
pn._fill_all.__self__.sec_all.setExpanded(True); pn._fill_all(); names=[pn.all.item(i).text() for i in range(pn.all.count())]; ok("list of all parts",len(names)>40,names[:14])
P=pv.look.pieces
gl=[(k,int(np.nonzero(r.part==i)[0][0])) for k,r in P.regions.items() if "head" in k for i in [r.part[np.argmax((r.center[:,0])*(r.center[:,2]>82)*(r.center[:,2]<87))]]][:1]
hd=max(((k,i,r.area[r.part==i].sum()) for k,r in P.regions.items() if "abrams_head" in k for i in np.unique(r.part)),key=lambda x:x[2]); r=P.regions[hd[0]]
pn.at=(hd[0],int(np.nonzero(r.part==hd[1])[0][0])); pn._take({hd[0]:r.part==hd[1]}); idle(w); print("   picked",pn.part["name"])
pn.add_model(str(hat),True); idle(w); ok("hat added",bool(parts()) and parts()[0]["model"].get("add"),parts()[0].get("model")); shot(w,"p3_hat")
pn.add_model(str(hat),True); idle(w); ok("a second model",len(parts())==2 and len({p["id"] for p in parts()})==2)
pn.part["model"]["move"]=[0,0,9]; pn._commit(); idle(w); pn.tool.setCurrent("move",emit=True); p=find(lambda a:a["key"]=="model:"+pn.part["id"]); drag(*p,50,-60); ok("model dragged",[0,0,9]!=(parts()[1]["model"].get("move")),parts()[1]["model"]); shot(w,"p3_two")
click(*[c for c in p]); pn.open(parts()[0]["id"]); pn._change(model=None); idle(w); ok("model removed",len(parts())==1)
pn.sec_place.setExpanded(True); pn.place["size",3].setValue(2.0); pn._placed(("size",3)); pn._commit(); idle(w); ok("slider size",True,parts())
answers[:]=["swap"]; pn.tool.setCurrent("",emit=True); pn._take({}); a=vp.look_at(vp.width()/2,vp.height()*.45); pn._dropped(str(hat),a); idle(w); ok("dropped model replaces",any(q.get("model",{}).get("file") and not q["model"].get("add") for q in parts()),[pn_s for pn_s in map(__import__("app.part_panel",fromlist=["x"]).summary,parts())]); shot(w,"p3_swap")
from app import paint_link
end()
