"""Several versions of one mod, and one hero's look copied onto another"""
from base import *
from things import thing
import copy_look, accessories as acc, model_parts, numpy as np, json
w=make((1500,900)); idle(w); st,pv,g=w.studio,w.preview,w.game
def go(h): w.heroes.select(g.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
go("Haze"); h=g.hero("Haze"); mats=g.materials(h["model"]); body=next(m for m in mats if copy_look.kind_of(m)=="body")
def paint(hue): st.put({"type":"material","path":body,"hero":h["id"],"label":"Haze: Body","color":{**modkit.COLOR_DEFAULTS,"hue":hue}})
hue=lambda:st.edit("material",body)["color"]["hue"]
paint(30); ok("no versions at first",not w.cmb_version.isVisible() and len(w._version_menu().actions())==1 and len(modkit.versions(st.project))==1)
core.ask_text=lambda *_a:"Blue"; w._new_version(); idle(w); ok("copy to begin with",hue()==30 and [v["name"] for v in st.versions]==["First version","Blue"] and w.cmb_version.currentText()=="Blue" and w.cmb_version.isVisible())
paint(200); st.put({"type":"material","path":mats[1],"hero":h["id"],"label":"x","color":{**modkit.COLOR_DEFAULTS,"hue":10}}); first,blue=[v["id"] for v in st.versions]
st.open_version(first); idle(w); ok("the first is as it was",hue()==30 and len(st.edits)==1); ok("undo of its own",st.can_undo()); st.open_version(blue); ok("and back",hue()==200 and len(st.edits)==2); st.undo(); ok("undo goes on in the other",len(st.edits)==1 and hue()==200); st.redo()
V=modkit.versions(st.project); ok("as mods",[v["name"] for v in V]==["My Mod - First version","My Mod - Blue"] and [len(v["edits"]) for v in V]==[1,2] and all("versions" not in v for v in V) and modkit.open_version(st.project)["name"]=="My Mod - Blue")
f=T/"v.json"; modkit.save_project(st.project,f); p=modkit.load_project(f); ok("saved",modkit.versions(p)==V); d=json.loads(f.read_text()); d["version_id"]="zz"; f.write_text(json.dumps(d)); p=modkit.load_project(f); ok("damaged: what was open stays","versions" not in p and len(p["edits"])==2)
w._new_version(); ok("names differ",st.versions[-1]["name"]=="Blue 2"); w.changes.item(0).setSelected(True); w._to_all_versions(); st.open_version(first); ok("in every version",hue()==200)
answers[:]=["go"]; w._remove_version(); ok("deleted",len(st.versions)==2 and hue()==200); answers[:]=["go"]; w._remove_version(); ok("one left: an ordinary mod",not st.versions and "version_id" not in st.project and len(st.edits)>=1 and not w.cmb_version.isVisible())
# all as mods of their own
w._new_version(); calls=[]; modkit.build=lambda p,o,log,game,**k:(calls.append(p),(T/"x.vpk").write_bytes(b"x"),T/"x.vpk")[2]
def dialog(job,title,done,**k): job(lambda *_a:None); told.append(done); return True
w._dialog=dialog; core.pick_folder=lambda *_a:str(T); answers[:]=["all"]; w.build("share"); ok("each its own zip",len(calls)==2 and len(list(T.glob("My Mod - *.zip")))==2,[x.name for x in T.glob("*.zip")])
# copy a look
st.start(modkit.new_project(),None); idle(w)
try: w.copy_look(); ok("nothing to copy",False)
except modkit.ModError as e: ok("nothing to copy","nothing yet" in str(e))
paint(140); w.show_page("models"); idle(w); pan=w.pages["models"].panel; w.wear("Top hat",thing("Top hat","hat").take); idle(w)
a=pv.look.asset; b=acc.body(a); c,n,face=copy_look._surface(pan.pieces); s=b.spot("chest"); i=int((np.linalg.norm(c-s.at,axis=1)+5*(1-n[:,0])).argmin()); sel=pan.pieces.pick(*face[i])
from PIL import Image; Image.new("RGB",(64,64),(255,0,0)).save(T/"logo.png"); logo=modkit.keep_import(T/"logo.png")
e=w.pages["models"]._edit(); e["parts"].append({"id":"pp","name":"Shirt","sel":model_parts.pack(sel),"prints":[{"file":logo,"at":c[i].tolist(),"normal":n[i].tolist(),"width":5}]}); w.pages["models"]._save(e); idle(w)
got=copy_look.found(st.project,h,mats); ok("what there is",(got["colors"],got["accessories"],got["prints"])==(1,1,1),got)
from app.copy_window import CopyLook
class D(CopyLook):
    def exec(self): [self.list.item(k).setCheckState(Qt.CheckState.Checked) for k in range(self.list.count()) if self.list.item(k).text() in ("Warden","Lady Geist")]; self.show() if False else None; return self.b_go.isEnabled()
mw.CopyLook=D; w.copy_look(); idle(w); W=g.hero("Warden"); mine=[e for e in st.edits if e["hero"]==W["id"]]; ok("on both",{e["hero"] for e in st.edits}=={h["id"],W["id"],g.hero("Lady Geist")["id"]} and any(e["type"]=="material" and e["color"]["hue"]==140 for e in mine),[(e["type"],e["label"]) for e in st.edits])
go("Warden"); m=next(e for e in mine if e["type"]=="model"); ok("hat and logo",len(m["parts"])==2 and m["parts"][1]["prints"][0]["file"]==logo); q=m["parts"][1]["prints"][0]; s=acc.body(pv.look.asset).spot("chest"); ok("logo on the chest",np.linalg.norm(np.array(q["at"])-s.at)<9 and q["normal"][0]>.3,(q,s.at)); pump(.5); shot(w,"copied_look")
k=len(st.edits); w.undo(); idle(w); ok("one undo",{e["hero"] for e in st.edits}=={h["id"]}); ok("no errors",not errors,errors)
ok("kinds",[copy_look.kind_of(x) for x in ("a/haze_v2_gun.vmat_c","a/x_eye.vmat_c","a/x_head.vmat_c","a/x_hair01.vmat_c","a/x_bodyarmor.vmat_c")]==["weapon","eyes","head","hair","body"])
sys.stdout.flush(); os._exit(0)
