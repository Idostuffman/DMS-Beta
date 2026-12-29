"""The review's ways to lose work: each must be closed now"""
from base import *
from app import main_window as mm; from PySide6.QtCore import QTimer
w=make((1280,720)); pump(until=lambda:w.preview.look is not None); idle(w); st,an=w.studio,w.pages["animations"]; w.show_page("animations"); pump(until=lambda:an.clips); idle(w)
c=next(x for x in an.clips if x.endswith("hideout_stand_idle.vnmclip_c")); an.select(c); idle(w)
B=QMessageBox.StandardButton; q=[]; reply=[B.Save]
QMessageBox.question=staticmethod(lambda *a,**k:(q.append(a[2]),reply[0])[1])
def head(p): e=modkit.find_edit(p,"animation",c); return e and [k["r"][1] for k in e["taunt"]["tracks"]["bones"]["head"] if k["frame"]==0][0]
disk=lambda p:head(modkit.load_project(p))
def pose(v): e._set_frame(0); e._apply_values(e.scene.get_active_hero().uid,{"bone:head":[0.0,float(v),0.0]})
w._make_editor(); w.editor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); e=w.editor
an._edit(); idle(w); ok("open",e._is_clip() and e.clip_project["id"]==st.project["id"])
pose(10); e._save_scene(); ok("save goes to disk at once",disk(st.path)==10 and not st.dirty); A=st.path
# edit again while unsaved
pose(77); an._edit(); idle(w); ok("same clip: brought to the front, changes kept",e.unsaved() and not q and any(k["r"][1]==77 for k in e.scene.get_active_hero().tracks["bones"]["head"]))
other=next(x for x in an.clips if x.endswith("dash_ground.vnmclip_c")); an.select(other); idle(w); an._edit(); idle(w); ok("another clip: saved first",len(q)==1 and disk(A)==77 and e.holds_clip(other)); q.clear()
an.select(c); idle(w); an._edit(); idle(w); ok("comes back with the saved version",e.holds_clip(c) and [k["r"][1] for k in e.scene.get_active_hero().tracks["bones"]["head"] if k["frame"]==0]==[77])
# project switch
pose(20); B_=T/"projects"/"B.json"; modkit.save_project(modkit.new_project("B"),B_); w.load(B_); idle(w); ok("switch saves into the old mod first",len(q)==1 and disk(A)==20 and st.project["name"]=="B" and not st.edits)
pose(33); asked.clear(); answers[:]=[]; r=e._save_scene(); ok("asks before another mod gets it",r is False and "belongs to the mod" in asked[-1][1] and not st.edits and e.unsaved(),asked[-1][1][:120])
answers[:]=["go"]; r=e._save_scene(); idle(w); ok("goes in when told",r and disk(B_)==33 and disk(A)==20); q.clear()
pose(34); reply[0]=B.Cancel; w.load(A); ok("cancel keeps mod and scene",st.project["name"]=="B" and e.unsaved()); reply[0]=B.Save; q.clear()
# recovery keeps the project; unkeyed poses
e.autokey=False; pose(55); ok("pose without a key counts as unsaved",e.unsaved() and e.pending); e._keep_recovery(); import json; d=json.loads(e._recovery.file.read_text()); ok("recovery copy has it",d["project"]["name"]=="B" and [k["r"][1] for k in next(o for o in d["scene"]["objects"] if o["obj_type"]=="character")["tracks"]["bones"]["head"] if k["frame"]==0]==[55])
def press(word):
    def go():
        b=app.activeModalWidget(); x=next(x for x in b.buttons() if word in x.text()); x.click()
    QTimer.singleShot(150,go)
mm.QMessageBox.exec=lambda self,_o=real_exec:(self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True),_o(self))[1]
press("Cancel" if False else "Key It"); r=e._save_scene(); ok("keys it when asked",r and disk(B_)==55 and not e.pending)
pose(66); press("Without"); r=e._save_scene(); ok("or leaves it out",r and disk(B_)==55)
# reload the open project with unsaved changes
st._timer.stop(); st.put({"type":"animation","path":c}); st._timer.stop(); ok("change waits",st.dirty and disk(B_)==55); w.load(B_); idle(w); ok("reopening keeps the change",not st.edits)
# names and ids
info=lambda **k:[{"file":"pak50_dir.vpk","name":"Old","project":st.project["id"],"old":False,"mine":True,**k}]
real=modkit.installed_info; modkit.installed_info=lambda g:info(); ok("renamed mod is still mine",modkit.other_mods_of_ours(w.game,st.project)==[]); modkit.installed_info=lambda g:info(name="",project="",file="pak60_dir.vpk"); ok("an old taunt pack is named",modkit.other_mods_of_ours(w.game,st.project)==["Taunt pack pak60_dir.vpk"]); modkit.installed_info=real
bak=p1._backup(); m=p1.load_manifest(); m["taunts"]=m["taunts"][:1]; m["taunts"][0]["title"]="MINE"; p1.save_manifest(m); p1.save_manifest(m); p1.MANIFEST_PATH.unlink(); ok("backup of the taunt list is used",p1.load_manifest()["taunts"][0]["title"]=="MINE" and bak.exists())
# closing the studio with an open unsaved clip
e.autokey=True; an.select(c); idle(w); an._edit(); idle(w); pose(99); q.clear(); w.close(); ok("closing saves both",disk(B_)==99 and len(q)==1 and not e.isVisible() and not w.isVisible())
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
