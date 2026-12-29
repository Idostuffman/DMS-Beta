"""Undo and redo, replaced mods, update note, missing project"""
from base import *
core.LAST_PROJECT.write_text(str(T/"was here.json"))
w=make((1280,720)); pump(until=lambda:w.preview.look is not None); idle(w); st=w.studio
ok("missing project is told",told and "could not be opened" in told[0][0] and "moved" in told[0][1],told[:1])
sk=w.pages["skins"]; mats=sk.list.paths()[:3]; m=mats[0]; col=lambda h:{"type":"material","path":m,"color":{"hue":h},"label":"Coat","hero":w.hero["id"]}
ok("nothing to undo",not w.b_undo.isEnabled()); w.undo()
st.put(col(120)); st.put(col(-60)); idle(w); look=w.preview.look
w.undo(); idle(w); ok("undo a value",st.edit("material",m)["color"]["hue"]==120); w.undo(); idle(w); ok("undo the first",not st.edits); w.redo(); w.redo(); idle(w); ok("redo twice",st.edit("material",m)["color"]["hue"]==-60 and not w.b_redo.isEnabled())
sk.select(m); idle(w); st.put({"type":"material","path":m}); idle(w); ok("reset",not st.edits); w.undo(); idle(w); ok("reset taken back, shown on the page",st.edit("material",m)["color"]["hue"]==-60 and w.changes.count()==1 and sk.colors.value().get("hue")==-60 if hasattr(sk,"colors") else st.edits)
for x in mats[1:]: st.put({**col(33),"path":x})
w.changes.selectAll(); w._remove_change(); ok("remove three",not st.edits); w.undo(); ok("back in one step",len(st.edits)==3 and [e["path"] for e in st.edits]==mats)
st.set_on(st.edits[0],False); w.undo(); ok("tick",st.edits[0].get("on",True))
w.pages["taunts"]._toggle(True); w.undo(); ok("taunts tick",not st.project["include_taunts"] and not w.pages["taunts"].chk.isChecked()); w.redo(); ok("taunts redo",st.project["include_taunts"])
st.put(col(5)); ok("new change ends redo",not st.can_redo()); st.save(); w.undo(); ok("undo is saved too",st.dirty); pump(1.2); ok("autosaved",not st.dirty and modkit.load_project(st.path)["edits"][0]["color"]["hue"]==-60)
from PySide6.QtTest import QTest
w.changes.setFocus(); n=len(st._past); w.activateWindow(); pump(.1); QTest.keyClick(w.changes,Qt.Key.Key_Z,Qt.KeyboardModifier.ControlModifier); pump(.1); ok("Ctrl+Z key",len(st._past)==n-1,f"{n} {len(st._past)}")
shot(w,"g1_undo")
# installing over another project
runs=[]; w._run_build=lambda *a:runs.append(a); modkit.deadlock_running=lambda:False; modkit.conflicts=lambda g,f,*_,**_k:{}; modkit.other_mods_of_ours=lambda g,p:["Sounds mod"]
st.project["include_taunts"]=True; asked.clear(); w.build("install"); idle(w); ok("asks before replacing",len(asked)==1 and "Sounds mod" in asked[0][1] and not runs,asked[:1]); answers.append("go"); w.build("install"); idle(w); ok("goes on when told",len(runs)==1)
modkit.other_mods_of_ours=lambda g,p:[]; runs.clear(); st.project["include_taunts"]=False; w.install_with_taunts(); idle(w); ok("editor's button builds the whole mod with taunts",len(runs)==1 and runs[0][1]["include_taunts"] and runs[0][1]["edits"])
real=modkit.installed_info; modkit.installed_info=lambda g:[{"file":"pak50_dir.vpk","name":st.project["name"],"project":"","old":True,"mine":True}]; w._check_installed(); idle(w); ok("update note",w.lbl_old.isVisible()); shot(w,"g1_old"); modkit.installed_info=real; w._check_installed(); idle(w); print("   real install:",real(w.game),w.lbl_old.isVisible())
w.game.stamp="other"
try: w.build("install"); r=None
except RuntimeError as e: r=e
ok("game updated meanwhile",r and "updated while" in str(r)); idle(w); ok("read again",not w.game.changed())
st.start(modkit.new_project("Other"),None); ok("other project starts clean",not st.can_undo()); ok("no crash errors",not errors,errors)
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
