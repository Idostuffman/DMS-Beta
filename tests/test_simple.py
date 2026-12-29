"""Simple and Advanced, the finish buttons, the step bar, the first look around and the short list of animations"""
from base import *
from app import mod_page_animations
w=make((1400,860)); pump(until=lambda: w.game is not None,limit=60); idle(w); st=w.studio
def seen(x): return not x.isHidden()
def words(p): return [b.text() for b in w.findChildren(mw.QToolButton)+w.findChildren(mw.QLabel) if p in b.text()]
from PySide6.QtWidgets import QPushButton, QToolButton
def by(text): return [b for b in w.findChildren(QPushButton) if b.text()==text]
adv=[w.b_version,*[next(b for b in by(t) if not w.pages["models"].isAncestorOf(b)) for t in ("Open in Blender","For another program")],w.pages["skins"].adv,w.pages["skins"].more,w.pages["models"].sec_meshes]
ok("Advanced shows everything",all(map(seen,adv)))
mode.choose(True); pump(.2)
ok("Simple hides the rare things",not any(map(seen,adv)),str([seen(a) for a in adv])); ok("the choice is kept",mode._FILE.read_text()=="simple"); mode._simple=None; ok("and read again",mode.simple()); mode._simple=True
sk=w.pages["skins"]; w.show_page("skins"); idle(w)
from app.mod_pages import slot_base
rows=[r for i in range(sk.slots.count()) if seen(r:=sk.slots.itemAt(i).widget())]
ok("only the colour picture in Simple",rows and all(slot_base(r.key) not in("Normal","Roughness","Metalness","SelfIllumMask","AmbientOcclusion") for r in rows),str([r.key for r in rows]))
ok("grey button says why",not w.b_test.isEnabled() and seen(w.lbl_why) and "Change something first" in w.lbl_why.text())
ok("no top steps bar", not hasattr(w, "steps") and w.findChild(mw.QWidget, "Steps") is None)
ok("empty box is small",w.changes.isHidden() and seen(w.lbl_empty)); ok("the colour is the next step",sk.colors.b_tint.objectName()=="PrimaryBtn" and w.b_install.objectName()=="")
sk._done({**modkit.COLOR_DEFAULTS,"tint":"#cc2222","tint_amount":.8}); idle(w); pump(.2)
ok("a change opens the box",seen(w.changes) and w.lbl_empty.isHidden() and w.left.sizes()[1]>100,str(w.left.sizes())); ok("now the finish is",w.b_install.objectName()=="PrimaryBtn" and sk.colors.b_tint.objectName()=="")
ok("the test can start",w.b_test.isEnabled() and w.lbl_why.isHidden() and "Try it with" in w.b_test.text())
sk._done({**modkit.COLOR_DEFAULTS,"tint":"#22cc22","tint_amount":.8}); idle(w); pump(.2)
m=w._more_menu(); ok("More has the rest",[a.text() for a in m.actions()]==["Share","Build only","Uninstall"],str([a.text() for a in m.actions()]))
from tools import help_book as hb
who_text=" ".join(s["text"] for s in hb.topics()["who_sees"]["sections"])
ok("no Who can see this button",not by("Who can see this?")); ok("who can see it in help","only on your own screen" in who_text and "Valve's servers" in who_text)
st.add_version("Red"); idle(w); ok("Versions stay within reach once used",seen(w.b_version))
mp=w.pages["models"]; e=mp._edit(); part=mp.look.parts[-1]; mp._save({**e,"hide":[part]}); idle(w); pump(.2); mode.choose(False,keep=False); mode.choose(True,keep=False); ok("a hidden section stays within reach",seen(mp.sec_meshes))
an=w.pages["animations"]; an.chk_all.setChecked(False); w.show_page("animations"); idle(w); an._filter(); few=len([p for p in an.list.paths() if p]); an.chk_all.click(); pump(.1); al=len([p for p in an.list.paths() if p])
ok("the common animations first",10<few<al*.7 and al==len(an.clips),f"{few} of {al}"); an.chk_all.click(); rare=next(c for c in an.clips if core.clip_rare(c)); an.search.setText(Path(rare).name.split(".")[0]); pump(.4); ok("the search finds the others",rare in an.list.paths()); an.search.setText("")
an.chk_all.setChecked(False); an.cmb_group.setCurrentText("Changed ones"); an._filter(); ok("the promise counts only the chosen group","more" not in an.chk_all.text(),an.chk_all.text()); an.cmb_group.setCurrentIndex(0)
mode.choose(False,keep=False); w.show_page("skins"); idle(w); k0=next(k for k in sk.mat.vals if k not in modkit.texture_slots(sk.mat.vals) and k not in(sk.mat.key,"shader")); st.put({**sk._edit(),"settings":{k0:"1"}}); idle(w); mode.choose(True,keep=False); ok("a changed raw value stays in sight",seen(sk.adv)); w.undo(); idle(w); ok("and goes when it is gone",not seen(sk.adv))
ok("clear names",core.clip_name("a/out_of_combat_stand_idle.vnmclip")=="Standing, no fight" and core.clip_name("a/out_of_combat_run_n.x")=="Run, forward, no fight")
w.show_page("effects"); ok("effects: seen in the game",w.preview.vp.pick_hint=="You will see the effects in the game"); w.show_page("skins")
from app import tour
w.show_tour(); t=w.tour; ok("the first look around",t is not None and t.head.text().startswith("1 of 4")); n=0
while w.tour and n<9:
    s=t._spot(); ok(f"stop {t.at+1} is on screen and beside its note",s.width()>20 and s.height()>10 and t.rect().contains(t.note.geometry()) and not t.note.geometry().intersects(s.adjusted(5,5,-5,-5)) ); t.next(); n+=1
ok("it ends after four",n==4 and w.tour is None and tour.seen())
w.open_editor(); pump(.5); ed=w.editor; tl=ed.timeline
ok("the editor is simple too",tl._mode_btns["graph"].isHidden() and tl.chk_all.isHidden() and tl.cmb_interp.isHidden() and seen(tl.btn_play) and not any(a.isVisible() for a in ed._advanced)); tl.set_mode("graph")
mode.choose(False); pump(.1); ok("and advanced",seen(tl._mode_btns["graph"]) and all(a.isVisible() for a in ed._advanced) and mode._FILE.read_text()=="advanced")
ok("no errors",not errors,str(errors)); print(n_ok); os._exit(bool(n_ok[1]))
