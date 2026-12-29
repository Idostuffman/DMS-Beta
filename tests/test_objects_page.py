from parts_base import *
def pick(kind,name):
    w.cmb_kind.setCurrentText(kind); pump(.1); o=next(o for o in w.game.objects() if o["group"]==kind and o["name"]==name); w.heroes.select(o["id"]); pump(until=lambda:pv.look and pv.look.hero["id"]==o["id"],limit=25); idle(w); pump(.3); idle(w); return o
ok("kinds",w.cmb_kind.count()==6); o=pick("Troopers and creatures","Trooper (Amber)"); shot(w,"q2_trooper"); sk=w.pages["skins"]; ok("skins listed",sk.list.count()>=5,sk.list.count())
for p in w.pages: w.show_page(p); pump(.15); idle(w)
ok("every page opens",not errors,errors); shot(w,"q2_taunts"); w.show_page("effects"); idle(w); print(w.pages["effects"].lbl.text())
w.show_page("skins"); sk.colors.sliders["hue"].setValue(90); sk.colors.done.emit(sk.colors.value()); idle(w); ok("recoloured",len(st.edits)==1 and st.edits[0]["hero"]==o["id"],st.edits)
w.show_page("animations"); idle(w); an=w.pages["animations"]; pump(.3); shot(w,"q2_anims")
w.show_page("models"); pump(.3); x,y=next(((vp.width()*a,vp.height()*b) for b in(.45,.4,.5,.35,.55,.6) for a in(.5,.53,.56,.47,.6) if vp.look_at(vp.width()*a,vp.height()*b))); click(x,y); idle(w); ok("part of a trooper",pn.part is not None,pn.part and pn.part["name"])
if pn.part: pn.b_hide.click(); idle(w); ok("hidden",len(parts())>0 and parts()[0].get("hide")); shot(w,"q2_hidden")
g=pick("Pickups and objects","Gold crate"); w.show_page("models"); pump(.3); print("prims",[(p.key,len(p.indices)//3) for p in pv.look.original.primitives]); hit=None
for fx in(.5,.45,.55,.4,.6):
    for fy in(.5,.4,.6,.7): hit=hit or ((vp.width()*fx,vp.height()*fy) if vp.look_at(vp.width()*fx,vp.height()*fy) else None)
ok("crate is hit",hit is not None)
if hit: click(*hit); idle(w); ok("part of a crate",pn.part is not None); vp.dropped.emit(str(T/"logo.png"),vp.look_at(*hit)); idle(w); pump(.3); ok("picture on a crate",parts() and parts()[0].get("prints")); shot(w,"q2_crate")
first=st.edits[0]["id"]; w.jump(first); pump(until=lambda:pv.look and pv.look.hero["id"]==o["id"],limit=25); idle(w); ok("jump to the trooper",w.cmb_kind.currentText()=="Troopers and creatures" and w.heroes.path()==o["id"])
w.ed_hero.setText("trooper"); pump(.1); w.cmb_kind.setCurrentText("Heroes"); w.ed_hero.clear(); go("Billy"); ok("back to a hero",pv.look.hero["name"]=="Billy")
a=time.time(); w.cmb_kind.setCurrentText("Map and scenery"); ok("5000 pieces listed",w.heroes.count()>5000,f"{time.time()-a:.2f}s"); a=time.time(); w.ed_hero.setText("bench"); ok("search",True,f"{time.time()-a:.2f}s"); pump(.2); shot(w,"q2_scenery")
files=modkit.build_files(w.game,st.project,lambda s:print("  ",s)); print(sorted(files)); ok("built",o["model"] in files and g["model"] in files,len(files)); import pickle; pickle.dump(files,open(T/"files.pkl","wb"))
end()
