"""Taunts page: watch with sound, edit, save back, remove"""
from base import *
from app import taunts as TA, main_window as M
import numpy as np, copy
B=QMessageBox.StandardButton; QMessageBox.question=lambda *a,**k:B.Discard; warn=[]; QMessageBox.warning=lambda *a,**k:(warn.append(a[2]),B.Cancel)[1]
w=make((1400,860)); idle(w); pv,st,ta=w.preview,w.studio,w.pages["taunts"]
def go(h): w.heroes.select(w.game.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
go("Haze"); w.show_page("taunts"); ok("buttons off with nothing picked",not ta.b_watch.isEnabled() and ta.list.count()==2); w.heroes
def click(i): ta.list.setCurrentRow(i); ta._watch()
click(1); pump(until=lambda:pv.look and pv.look.hero["name"]=="Abrams" and pv.title,limit=60); idle(w); pump(until=lambda:ta.player.playing(),limit=15); ok("switches to Abrams and plays",pv.title=="Kazotsky Kick" and pv.playing and pv.motion.count==337,(pv.title,pv.motion and pv.motion.count)); m1=pv.motion; ok("with its sound",ta.player.playing()); pump(2.2)
pos=ta.player._player.position()/1000; ok("in step",abs(pos-pv._time)<.2,(round(pos,2),round(pv._time,2))); shot(w,"h5_watch"); print("  ",pv.lbl_clip.text())
pv.toggle_play(); pump(.2); ok("pause stops the sound",not ta.player.playing()); pv.toggle_play(); pump(.4); ok("and it goes on",ta.player.playing())
click(0); idle(w); pump(until=lambda:pv.title=="Laughing Taunt",limit=20); pump(until=lambda:ta.player.playing(),limit=10); ok("the other one",pv.title=="Laughing Taunt" and ta.player.playing())
w.show_page("skins"); pump(.2); ok("leaving the page stops it",not ta.player.playing() and not pv.title); ok("no change to the mod",not st.edits,st.edits)
# edit
w.show_page("taunts"); man0=copy.deepcopy(p2.load_manifest()); ta.list.setCurrentRow(1); tt=time.time(); ta._edit(); E=w.editor; E.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); ok("opens as keys",E.taunt_id=="kazotsky" and E.scene.name=="Kazotsky Kick" and E.scene.looping,f"{time.time()-tt:.1f} s, {E.scene.total_frames()} frames"); pump(.4); ok("nothing unsaved, button there",not E.unsaved() and E.act_taunt.isVisible())
E.resize(1400,860); E.refresh(); pump(.3); E.grab().save(str(S/"h5_editor.png"))
h=E.scene.get_active_hero(); print("   keys",sum(len(k) for k in h.tracks["bones"].values()))
E._set_frame(10); E._begin_edit("x"); [k["r"].__setitem__(1,k["r"][1]+20) for k in h.tracks["bones"]["spine_1"]] if "spine_1" in h.tracks["bones"] else None; E._changed(); E._end_edit(); ok("unsaved",E.unsaved()); 
r=E._save_scene(); m=p2.load_manifest(); t=next(x for x in m["taunts"] if x["id"]=="kazotsky"); o=next(x for x in man0["taunts"] if x["id"]=="kazotsky"); ok("saved into the same place",r and [x["id"] for x in m["taunts"]]==["laugh","kazotsky"] and t["source_type"]=="studio_3d" and t.get("scene") and not E.unsaved(),t["source_type"]); ok("kept title, badge, sound",all(t.get(k)==o.get(k) for k in ("title","badge","camera_distance","audio_tf2_sources","audio_mode","audio_volume")),{k:(t.get(k),o.get(k)) for k in ("title","badge","camera_distance","audio_mode")})
sz=len(__import__("json").dumps(t)); print(f"   entry {sz/1e6:.1f} MB")
# built = shown
cc=pv.look; w.show_page("taunts"); click(1); idle(w); pump(until=lambda:pv.title=="Kazotsky Kick",limit=20); idle(w); m2=pv.motion; j=m2.names.index("spine_1"); print("   turned by",round(float(np.degrees(2*np.arccos(np.clip(np.abs((m2.rot[5:300,j]*m1.rot[5:300,j]).sum(-1)),0,1))).mean()),1)); ok("the change is seen",np.abs(m2.rot[5:300,j]-m1.rot[5:300,j]).max()>.05); b=m2.names.index("book_0") if "book_0" in m2.names else None; ok("book hidden as in the game",b is None or m2.pos[:,b].min()<-100,b); ok("the page shows the edited one",pv.motion.count==337)
# reopen: whole
E._start_scene(__import__("app.scene_graph",fromlist=["x"]).create_default_scene(),None); tt=time.time(); ta.list.setCurrentRow(1); ta._edit(); ok("comes back whole",E.taunt_id=="kazotsky" and len(E.scene.get_active_hero().tracks["bones"])>10 and not E.unsaved(),f"{time.time()-tt:.1f} s")
# own sound via editor
import wave
wv=T/"b.wav"
with wave.open(str(wv),"wb") as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(44100); f.writeframes((np.sin(np.arange(44100)/9)*9000).astype("<i2").tobytes())
E.use_sound(str(wv)); E._set_sound("s",start=30); E._save_taunt(); t=next(x for x in p2.load_manifest()["taunts"] if x["id"]=="kazotsky"); ok("own sound stored",abs(t["audio_start"]-30/E.scene.fps)<1e-6 and t["audio_import_path"] and "audio_tf2_sources" not in t,{k:v for k,v in t.items() if k.startswith("audio")})
E._clip_tool("sound_off"); E._save_taunt(); t=next(x for x in p2.load_manifest()["taunts"] if x["id"]=="kazotsky"); ok("sound off again","audio_start" not in t and not t.get("audio_import_path"),{k:v for k,v in t.items() if k.startswith("audio")})
# rename in the wheel dialog after editing, then edit keeps the id
answers[:]=["go"]; ta.refresh(); ta.list.setCurrentRow(1); ta._remove(); ok("removed",[x["id"] for x in p2.load_manifest()["taunts"]]==["laugh"] and ta.list.count()==1); ta.list.setCurrentRow(0)
try: ta._remove(); ok("last one stays",False)
except modkit.ModError as x: ok("last one stays",True,str(x)[:50])
E._changed(); E.refresh(); E._save_taunt(); m=p2.load_manifest(); ok("saving a removed one adds it again",len(m["taunts"])==2 and E.taunt_id==m["taunts"][1]["id"],[x["id"] for x in m["taunts"]])
# use taunt on a clip: no scene inside
ok("clip version without the scene","scene" not in TA.without_scene(m["taunts"][1]))
w.editor.close(); w.close(); pump(.2); ok("closes clean",not w.isVisible() and not warn,warn); ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
