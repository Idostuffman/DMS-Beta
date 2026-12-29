from parts_base import *
from pathlib import Path
go("Billy"); w.show_page("models"); pump(.3); x,y=vp.width()/2,vp.height()*.47
click(x,y); idle(w); n0=sum(m.sum() for m in pn.sel.values()); P=pv.look.pieces
C_=Qt.KeyboardModifier.ControlModifier
far=next((a,b) for b in(.75,.8,.7,.85) for a in(.45,.47,.5,.53,.55,.43) if (q:=vp.look_at(vp.width()*a,vp.height()*b)) and q["key"] and not pn._mine(q)); fx,fy=vp.width()*far[0],vp.height()*far[1]
click(fx,fy,C_); idle(w); n1=sum(m.sum() for m in pn.sel.values()); ok("Ctrl+click adds",n1>n0,(n0,n1)); click(fx,fy,C_); idle(w); ok("Ctrl+click takes away",sum(m.sum() for m in pn.sel.values())==n0)
# matching: an eyelet, a stud
s=next((s for s in P.all_parts() if 4<sum(m.sum() for m in s.values())<400 and not __import__("app.part_panel",fromlist=["same"]).same(P.alike(s),s)),None); pn.at=(next(iter(s)),int(np.nonzero(next(iter(s.values())))[0][0])); pn._take(s); idle(w); a=sum(m.sum() for m in pn.sel.values()); pn._alike(); idle(w); b=sum(m.sum() for m in pn.sel.values()); ok("matching ones too",b>=2*a,(pn.part["name"],a,b))
# brush
click(x,y); idle(w); click(x,y); idle(w); n0=sum(m.sum() for m in pn.sel.values())
pn.sec_brush.setExpanded(True); pn.brush.setCurrent("add",emit=True); drag(fx,fy,8,8,4); n1=sum(m.sum() for m in pn.sel.values()); ok("brush adds",n1>n0,(n0,n1)); pn.brush.setCurrent("cut",emit=True); drag(fx,fy,8,8,4); drag(x,y,15,10,5); n2=sum(m.sum() for m in pn.sel.values()); ok("brush takes away",n2<n1,n2); shot(w,"p4_brush"); pn.brush.setCurrent("",emit=True)
# paint
click(x,y); idle(w)
if not pn._mine(vp.look_at(x,y)): click(x,y); idle(w)
at=vp.look_at(x,y)["point"]; got={}; realopen=w.paint.open; w.paint.open=lambda key,title,mine,write,use:got.update(key=key,title=title,write=write,use=use); pn._paint(); f=T/"paint.png"; got["write"](f); im=Image.open(f).convert("RGB"); print("   to paint:",im.size,got["title"]); ImageDraw.Draw(im).rectangle((0,0,*im.size),fill=(20,200,60)); im.save(f); got["use"](modkit.keep_import(f)); idle(w); w.paint.open=realopen; ok("painted texture on the part",len(parts())==1 and parts()[0].get("picture"),parts()[0].get("picture") if parts() else ""); pump(.3); shot(w,"p4_paint"); x,y=there(at)
c=np.asarray(Image.fromarray(np.zeros((1,1,3),np.uint8))); q=vp.grabFramebuffer().toImage() if hasattr(vp.grabFramebuffer(),"toImage") else vp.grabFramebuffer(); col=q.pixelColor(int(x*q.width()/vp.width()),int(y*q.height()/vp.height())); ok("and it is green",col.green()>col.red()+20,col.name())
# hide, switch hero with the part open, come back
pn.b_hide.click(); idle(w); pid=pn.part["id"]; go("Haze"); ok("other hero is clean",pn.part is None and not parts()); go("Billy"); ok("list is back",pn.done.count()==1,pn.done.item(0).text() if pn.done.count() else ""); pn.done.itemClicked.emit(pn.done.item(0)); idle(w); ok("hidden part opens again",pn.part and pn.part["id"]==pid and pn.part.get("hide")); pn.b_hide.click(); idle(w); ok("shown again",not parts()[0].get("hide"))
# switch off
pn.done.item(0).setCheckState(Qt.CheckState.Unchecked); pump(.1); idle(w); ok("ticked off",parts()[0].get("on") is False); w.undo(); idle(w); ok("undo ticks it on",parts()[0].get("on",True))
# new model for the whole body and a part together
go("Billy"); hat=Path(HAT); mo.import_model(str(hat)); idle(w); e=ed(); ok("whole import keeps the parts",e.get("file") and e.get("parts"),{k:v for k,v in e.items() if k!="parts"}); pump(.3); shot(w,"p4_whole"); mo._remove(); idle(w); ok("removing it keeps them",not ed().get("file") and parts())
# the game changed the mesh
import copy; e=copy.deepcopy(ed()); p2=copy.deepcopy(e["parts"][0]); p2["id"]="zz"; p2["name"]="Old"; k,v=next(iter(p2["sel"].items())); p2["sel"]={k+"_gone":v}; e["parts"].append(p2); st.put(e); idle(w); t=[pn.done.item(i).text() for i in range(pn.done.count())]; ok("told in the list",any("game update" in s for s in t),t)
log=[]
try: files=modkit.build_files(w.game,st.project,log.append); ok("still builds",True,(len(files),log[-3:]))
except modkit.ModError as x: ok("says why it does not build","Old" in str(x),str(x)[:300])
end()
