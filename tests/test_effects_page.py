from parts_base import *
from PySide6.QtCore import QItemSelectionModel
go("Billy"); w.show_page("effects"); ef=w.pages["effects"]; idle(w); pump(until=lambda: ef.cat is not None,limit=20); idle(w)
ok("groups listed",ef.tree.topLevelItemCount()==7,[ef.tree.topLevelItem(i).text(0) for i in range(ef.tree.topLevelItemCount())]); ok("first ability open",ef.lbl.text()=="Bashdown",ef.lbl.text()); ok("swatches",len(ef.swatches.colors)>2,ef.swatches.colors); shot(w,"q1_start")
def change(**k):
    v={**ef.colors.value(),**k}; [ef.colors.sliders[a].setValue(b) for a,b in k.items() if a in ef.colors.sliders]; ef.colors.tint=v["tint"]; ef.colors.live.emit(ef.colors.value()); pump(.05); ef.colors.done.emit(ef.colors.value()); idle(w)
E_=lambda:{e["path"]:e.get("color") for e in st.edits if e["type"]=="effect"}
change(hue=120); ok("stored on the ability",E_()=={"hero_punkgoat/citadel_ability_punkgoat_bashdown":{"hue":120}} or list(E_().values())==[{"hue":120.0}],E_()); shot(w,"q1_hue")
top=ef.tree.topLevelItem(1); top.setExpanded(True); kid=top.child(2); ef.tree.setCurrentItem(kid); idle(w); ok("effect shows its ability's colour",ef.colors.value()["hue"]==120,ef.lbl.text())
change(hue=0); ok("the game's colours for one effect",list(E_().values())[-1]=={"own":True} and len(E_())==2,E_()); shot(w,"q1_single")
import effects
def plan(): m=effects.merged([e for e in st.edits if e["type"]=="effect" and e.get("on",True)]); return effects.plan(ef.cat,m[0]) if m else {}
f=kid.data(0,256) if False else kid.toolTip(0); p=plan(); ok("build plan",p.get(f)=={"own":True} and sum(c=={"hue":120.0} for c in p.values())==len(ef.cat["groups"][0]["files"])-1,len(p))
ef.colors.b_reset.click(); idle(w); ok("reset follows the ability again",len(E_())==1 and ef.colors.value()["hue"]==120,E_())
w.undo(); idle(w); ok("undo",len(E_())==2); w.redo(); idle(w); ok("redo",len(E_())==1)
a,b=ef.tree.topLevelItem(2),ef.tree.topLevelItem(5); ef.tree.setCurrentItem(a); ef.tree.selectionModel().select(ef.tree.indexFromItem(b),QItemSelectionModel.SelectionFlag.Select); idle(w); ok("two picked",ef.lbl.text().startswith("2 picked"),ef.lbl.text()); n=len(st._past); change(tint="#22cc55",tint_amount=.9); ok("both coloured, one undo",len(E_())==3 and len(st._past)==n+1,E_()); shot(w,"q1_two")
ef.tree.setCurrentItem(ef.tree.topLevelItem(0)); idle(w); change(saturation=1.5); ok("everything",len(plan())==sum(len(g["files"]) for g in ef.cat["groups"]),len(plan()))
rows=[w.changes.item(i).text() for i in range(w.changes.count())]; print(rows); ok("changes list",len(rows)>=4 and all("recoloured" in r for r in rows))
g2=[e for e in st.edits]; w.show_page("skins"); go("Haze"); w.jump(g2[0]["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]=="Billy",limit=25); idle(w); pump(until=lambda:ef.cat is not None and bool(ef.paths),limit=15); idle(w); ok("double-click goes back to it",w.page=="effects" and ef.paths and ef.paths[0]==g2[0]["path"],ef.paths)
go("Billy"); w.show_page("effects"); pump(until=lambda:ef.cat is not None,limit=20); idle(w)
def mv(k,v): ef.moves[k].setValue(v); ef.moves[k].edit_finished.emit(); idle(w)
M=lambda:{e["path"].split("/",1)[1]:e["motion"] for e in st.edits if e["type"]=="effect" and e.get("motion")}
top=ef.tree.topLevelItem(1); ef.tree.setCurrentItem(top); pump(.3); idle(w); G=top.data(0,256).split("/")[1]; mv("size",2); mv("speed",.5); ok("size and speed on the ability",M()=={G:{"size":2.0,"speed":.5}},M()); ok("says how many","size changes" in ef.lbl_can.text(),ef.lbl_can.text()); shot(w,"q1_moves")
top.setExpanded(True); kid=top.child(0); ef.tree.setCurrentItem(kid); idle(w); ok("a single one follows",ef.moves["size"].value()==2); mv("size",1); mv("speed",1); m=effects.moves(ef.cat,effects.merged([e for e in st.edits if e["type"]=="effect"])[0]); ok("as in the game for one",M().get(G+"/"+kid.toolTip(0))=={"own":True} and kid.toolTip(0) not in m and len(m)==len(ef.cat["groups"][0]["files"])-1,(M(),len(m))); mv("size",2); mv("speed",.5); ok("same as the ability again: nothing of its own",len(M())==1,M()); ok("in the list of changes",any("size 200%" in w.changes.item(i).text() for i in range(w.changes.count())))
files=modkit.build_files(w.game,st.project,lambda s:None); ok("whole mod built",sum(k.endswith("vpcf_c") for k in files)>=100,len(files))
end()
