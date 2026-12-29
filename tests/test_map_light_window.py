"""Light of the map: the window, its picture, what is kept, and putting it into a made-up game"""
from base import *
import json, struct, types
import numpy as np
from PySide6.QtWidgets import QAbstractButton, QColorDialog, QLabel
from PySide6.QtGui import QColor
import sandbox
from app import map_light_window as M, world_window as W
from tools import map_light as L
D0=modkit.Game().dir/"maps"
def real(m,rel):
    """One file of the game's own map; it is only read."""
    with (D0/f"{m}.vpk").open("rb") as h: head,i=L._index(h); e=i[f"maps/{m}/{rel}"]; h.seek(28+head[2]+e.at); return h.read(e.size)
from where import need
need("the Sandbox and the Hideout",all((D0/f"{m}.vpk").is_file() for _n,m in L.PLACES.values()))
# a made-up game with the real suns and small light pictures
G=T/"game"; (G/"maps").mkdir(parents=True); (G/"addons").mkdir(); (G/"gameinfo.gi").write_text("SearchPaths\n{\n\tGame citadel/addons\n}\n"); r=np.random.default_rng(2); rnd=lambda n:r.integers(0,256,n,np.uint8).tobytes(); vents={m:real(m,"entities/default_ents.vents_c") for _n,m in L.PLACES.values()}
def texture(blocks,w,h,deep=1):
    head=bytearray(struct.pack("<IHHII",0,12,1,8,1)+b"DATA"+struct.pack("<II",8,40)+struct.pack("<HH4fHHHBBI",1,0,0,0,0,0,w,h,deep,19,1,0)+bytes(8)); struct.pack_into("<I",head,0,len(head)); return bytes(head)+blocks
def fill(place,seed=b""):
    m=L.PLACES[place][1]; p=f"maps/{m}/lightmaps/"
    modkit.build_mod.build_vpk_v2({p+"directional_irradiance_sh2_dc.vtex_c":texture(rnd(65536),256,256),p+"env_light_probe_volume_atlas.vtex_c":texture(rnd(6144),32,32,6),p+"fog_irradiance_volume.vtex_c":texture(rnd(16),4,4),f"maps/{m}/entities/default_ents.vents_c":vents[m],"readme":b"x"+seed},G/f"maps/{m}.vpk")
for p in L.PLACES: fill(p)
dst=lambda p:G/f"addons/maps/{L.PLACES[p][1]}.vpk"; running=[]; modkit.deadlock_running=lambda:bool(running)
menus=[]

# the picture
s=M.Scene(120,75); one={"walls":[1,1,1],"heroes":[1,1,1]}; a=s.draw(one,[1,1,1],1,130,60).astype(int); th=s.thing.reshape(75,120); sky=s.sky.reshape(75,120); wall=~th&~sky
ok("wall, figure and sky",all(x.sum()>300 for x in (wall,th,sky)),[int(x.sum()) for x in (wall,th,sky)])
b=s.draw({**one,"walls":[3,.5,.2]},[1,1,1],1,130,60).astype(int); ok("walls alone",(b[th]==a[th]).all() and (b[sky]==a[sky]).all() and (b[wall][:,0]>a[wall][:,0]).all()); b=s.draw({**one,"heroes":[0,0,0]},[1,1,1],0,130,60); ok("heroes alone, without a sun",not b[th].any() and b[wall].all())
b=s.draw(one,[1,1,1],1,-60,60).astype(int); ok("the sun turns",np.abs(a-b).mean()>5); ok("a stronger sun is brighter",s.draw(one,[1,1,1],3,130,60).mean()>a.mean()); ok("straight up and at the horizon",all(np.isfinite(s.draw(one,[1,1,1],1,130,h)).all() for h in (0,90)))
ok("nothing outdated",M.outdated({"sandbox":{"state":"ours"},"hideout":{"state":"other"}})=="" and "the Sandbox and the Hideout" in M.outdated({"sandbox":{"state":"old"},"hideout":{"state":"old"}}))

# finding it
w=make((1500,900)); idle(w); w.game.dir=G; w._check_installed(); idle(w)
menu=w._map_menu(); w._map_menu=lambda:types.SimpleNamespace(exec=lambda _at:menus.append(menu.actions())); w.b_map.click(); ok("Map offers both",len(menus)==1 and [x.text().split(":")[0] for x in menus[0]]==["Colours, sky and posters","Light of the map"],[x.text() for x in menus[0]])
menus[0][1].trigger(); D=w.map_light; D.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); ok("opens",D.isVisible() and D.pic.image is not None and not errors)
w.open_world(); w.world.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); ok("from the other window too",any(b.text()=="Light of the map" for b in w.world.findChildren(QAbstractButton))); w.world.close()
said=" ".join(x.text() for x in D.findChildren(QLabel)); ok("says what it is for",all(x in said for x in ("only the Sandbox and the Hideout on this PC","not part of the mod you share","real matches stays as it is","lamps","rough")))
S=lambda part,k:D.sliders[part,k]
def drag(part,k,v): s=S(part,k); s.setValue(v); s.value_changed.emit(s.value()); s.edit_finished.emit()
go=lambda p:(D.place._buttons[p].click(),idle(w))
ok("starts as in the game",L.unchanged(D.now()) and not D.b_put.isEnabled() and not D.b_out.isEnabled() and not any(b.isEnabled() for b in D.b_game.values()) and "game's own light" in D.lbl_state.text() and not M._kept().exists(),D.lbl_state.text())
ok("the game's sun",[round(S("sun",k).value()) for k in ("turn","height")]==[17,61],D.suns["sandbox"]); go("hideout"); ok("another one in the Hideout",[round(S("sun",k).value()) for k in ("turn","height")]==[167,25] and not D.b_try.isVisible()); go("sandbox")

# changing
before=D.pic.image.copy(); drag("walls","strength",.5); idle(w); ok("the picture moves along",D.pic.image!=before); ok("kept for this PC, not in the mod",json.loads(M._kept().read_text())["sandbox"]["walls"]["strength"]==.5 and M._kept().parent==T and not w.studio.edits); ok("only this part",[p for p,b in D.b_game.items() if b.isEnabled()]==["walls"] and D.b_put.isEnabled())
drag("sun","height",20); ok("only what was changed of the sun",D.now()["sun"]=={"height":20},D.now()); S("sun","height").mouseDoubleClickEvent(None); ok("double click takes it back","sun" not in D.now(),D.now())
def dialog(self): self.setCurrentColor(QColor("#ff7030")); return pick[0]
QColorDialog.exec=dialog; pick=[0]; D.b_color["walls"].click(); ok("a colour not wanted",D.now()["walls"]=={"strength":.5,"color":[1,1,1]},D.now()); pick=[1]; D.b_color["walls"].click(); D.b_color["sun"].click(); ok("a colour",D.now()["walls"]["color"]==D.now()["sun"]["color"]==[1,.439,.188],D.now()); D.b_game["sun"].click(); ok("the sun as in the game","sun" not in D.now() and not D.b_game["sun"].isEnabled())
shown=lambda:[p for p,a in D.areas.items() if a.isVisible()]; ok("the Sandbox has a sky",shown()==["walls","heroes","sky"],shown()); go("hideout"); ok("the Hideout has a sun",shown()==["walls","heroes","sun"],shown()); go("sandbox"); x=D.pic.image.copy(); drag("sky","strength",3); idle(w); ok("the sky in the picture",D.pic.image!=x and D.now()["sky"]["strength"]==3)
drag("heroes","strength",2); drag("sun","turn",-90); s0=L.check(D.now()); go("hideout"); ok("each place has its own",L.unchanged(D.now())); go("sandbox"); shot(D,"map_light")

# in and out
def quiet(): idle(w); pump(until=lambda:D.stop is None,limit=20); idle(w)
D.b_put.click(); quiet(); ok("put in",dst("sandbox").exists() and L.state(w.game)["sandbox"]["settings"]==s0 and "with this light" in D.lbl_state.text() and D.b_out.isEnabled() and "has your light" in w.lbl_status.text(),(D.lbl_state.text(),w.lbl_status.text())); L.verify(dst("sandbox"))
ok("nothing left on the screen",not D.bar.isVisible() and not D.b_stop.isVisible()); got=modkit.read_vpk(dst("sandbox")); from tools import map_ents; ok("with the sky",got["maps/new_player_basics/entities/default_ents.vents_c"]!=map_ents.change_sun(vents["new_player_basics"],{"turn":-90})); ok("with the sun",abs(map_ents.read_sun(got["maps/new_player_basics/entities/default_ents.vents_c"])["turn"]+90)<.01)
drag("walls","strength",.7); ok("newer settings","without your latest changes" in D.lbl_state.text())
running[:]=[1]; D.b_put.click(); idle(w); ok("Deadlock is open",asked[-1][0]=="Deadlock is open" and [k for k,_ in asked[-1][2]]==["again"] and L.state(w.game)["sandbox"]["settings"]==s0 and not errors); D.b_out.click(); idle(w); ok("nor out",dst("sandbox").exists() and len(asked)==2); running.clear()
wm=L.write_map
def slow(src,part,change,stop):
    part.write_bytes(b"half")
    while not stop.is_set(): time.sleep(.01)
    L._check_stop(stop)
L.write_map=slow; D.b_put.click(); pump(until=lambda:D.stop is not None,limit=5); pump(.1); busy=D.bar.isVisible() and D.b_stop.isVisible() and not D.b_put.isEnabled() and not D.b_out.isEnabled() and not D.b_try.isEnabled(); D.b_stop.click(); quiet(); ok("can be stopped",busy and "Stopped" in D.lbl_work.text() and L.state(w.game)["sandbox"]["settings"]==s0 and len(list(dst("sandbox").parent.iterdir()))==1 and not errors,D.lbl_work.text())
def broken(*_a): raise ValueError("test")
L.write_map=broken; D.b_put.click(); quiet(); ok("an error is shown",len(errors)==1 and "without mistakes" in str(errors[0]) and "didn't work" in D.lbl_work.text() and D.b_put.isEnabled(),D.lbl_work.text()); errors.clear(); L.write_map=wm
w._loads=False; D._show(); ok("mods are switched off","does not load mods" in D.lbl_state.text()); w._loads=True

# Blender puts its light in while something is set here
import copy, threading; was=copy.deepcopy(D.now()); gate=threading.Event(); L.write_map=lambda *a:(gate.wait(20),wm(*a))[1]; got=[]; blender=lambda **k:D.from_blender({"place":"sandbox",**k},False,lambda _t:None,got.append,errors.append)
blender(walls={"strength":3}); pump(until=lambda:D.stop is not None,limit=5); drag("heroes","strength",3.5); drag("walls","strength",1.5); gate.set(); quiet(); there=L.state(w.game)["sandbox"]["settings"]; ok("what is changed here meanwhile stays, beside Blender's light",D.now()["heroes"]["strength"]==3.5 and D.now()["walls"]["strength"]==1.5 and D.now()["sky"]["strength"]==1 and "sun" not in D.now() and M.load()["sandbox"]==D.now() and there["walls"]["strength"]==3 and there["heroes"]["strength"]==1,(D.now(),there)); ok("and it is said that it is not in yet","not in it yet" in D.lbl_work.text() and "without your latest changes" in D.lbl_state.text() and "has your light now" in got[-1],(D.lbl_work.text(),got))
blender(walls={"strength":3}); quiet(); ok("nothing changed here: Blender's light is shown, and that is said",D.now()["heroes"]["strength"]==1 and D.now()["walls"]["strength"]==3 and "from Blender" in D.lbl_work.text() and "with this light" in D.lbl_state.text(),(D.now(),D.lbl_work.text()))
def dialog2(self): self.setCurrentColor(QColor("#ff7030")); D.settings["sandbox"]["heroes"]={"strength":2.0,"color":[1,1,1]}; return 0
keep_=QColorDialog.exec; QColorDialog.exec=dialog2; D.b_color["walls"].click(); QColorDialog.exec=keep_; ok("a colour not wanted: only that one goes back",D.now()["walls"]=={"strength":3.0,"color":[1.0,1.0,1.0]} and D.now()["heroes"]["strength"]==2,D.now())
ok("what the strength of the walls does not touch is said as it is",any("one by one in Blender" in x.text() for x in D.findChildren(QLabel)) and not any("keep their own light" in x.text() for x in D.findChildren(QLabel)))
D.settings["sandbox"]=was; D._keep(); D._show(); idle(w); L.write_map=wm; errors.clear() if not errors else ok("no errors",False,errors)

# Steam updates the map
fill("sandbox",b"2"); D._look(); idle(w); ok("made for an older map","no longer fits" in D.lbl_state.text() and D.b_put.text()=="Make it again",D.lbl_state.text()); shot(D,"map_light_old"); n=len(asked); opened=[]; L_=L.verify; L.verify=lambda *a:opened.append(1) or L_(*a)
w._check_map_light(""); idle(w); ok("said in the usual line, without a window","the Sandbox no longer fits" in w.lbl_status.text() and len(asked)==n and not told and not opened,w.lbl_status.text()); w._check_map_light("Blender has moved."); idle(w); ok("beside another message",w.lbl_status.text().startswith("Blender has moved.  Your light")); sg=core.SafeGame; core.SafeGame=lambda:w.game; w.pick_hero=lambda _h:True; w._load_game(); idle(w); del w.pick_hero; ok("said by itself once the game is read","the Sandbox no longer fits" in w.lbl_status.text(),w.lbl_status.text()); core.SafeGame=sg; L.verify=L_
D.b_put.click(); quiet(); ok("made again",L.state(w.game)["sandbox"]["state"]=="ours" and D.b_put.text()=="Put into Deadlock"); w.say("x"); w._check_map_light(""); idle(w); ok("then nothing is said",w.lbl_status.text()=="x")

# trying it
tests=[]; w.test_in_game=lambda *a:tests.append("mod"); w._start_test=lambda h,lone=False:tests.append((bool(h.get("id")),lone)); sandbox.steam_exe=lambda g:Path("steam.exe")
t0=dst("sandbox").stat().st_mtime_ns; D.b_try.click(); idle(w); ok("an empty mod: only a hero is picked",tests==[(True,True)] and dst("sandbox").stat().st_mtime_ns==t0,tests); drag("walls","strength",.9); D.b_try.click(); quiet(); ok("the newest light goes in first",tests==[(True,True)]*2 and L.state(w.game)["sandbox"]["settings"]["walls"]["strength"]==.9)
w.studio.put({"type":"material","path":"models/x.vmat_c","hero":"hero_haze","color":{"hue":90},"on":True}); D.b_try.click(); idle(w); ok("with a mod its own test",tests[2:]==["mod"],tests)
class FG: dir=G; pak=G/"pak"; cache=G
sandbox.pids=lambda:[5] if (G/"console.log").exists() else []; run=sandbox.Run(FG,""); sandbox.subprocess.Popen=lambda *a,**k:(G/"console.log").write_text(f"-dmstest {run.mark}\nOnGameStateChanged: GameInProgress (7)\n"); run.start(); ok("the Sandbox without a hero to pick",run.wait() is True and run.pid==5 and not list((G/"cfg").iterdir()))

# somebody else's map, and taking out
D.b_out.click(); quiet(); ok("taken out",not dst("sandbox").exists() and "game's own light" in D.lbl_state.text() and D.now()["walls"]["strength"]==.9,D.lbl_state.text())
dst("sandbox").parent.mkdir(exist_ok=True); dst("sandbox").write_bytes(b"theirs"); D._look(); idle(w); ok("another mod's stays","Another mod" in D.lbl_state.text() and not any(b.isEnabled() for b in (D.b_put,D.b_out,D.b_try))); dst("sandbox").unlink()

# the next start
D.close(); w.map_light=None; w.open_map_light(); D=w.map_light; D.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); ok("still there after a restart",D.now()["walls"]["strength"]==.9 and D.now()["sky"]["strength"]==3 and "sun" not in D.now(),D.now())
f=M._kept(); f.write_text(json.dumps({"sandbox":{"place":"sandbox","walls":{"strength":99}},"hideout":{"place":"hideout","walls":{"strength":2}}})); ok("a damaged part is left out",list(M.load())==["hideout"]); f.write_text("{"); ok("a damaged file too",M.load()=={}); f.write_text("[1]"); ok("and another one",M.load()=={}); f.unlink()
L.put_in(w.game,{"place":"hideout","heroes":{"strength":3}},lambda _t:None); D.close(); w.map_light=None; w.open_map_light(); D=w.map_light; D.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); go("hideout"); ok("without them, what is in the game counts",D.now()["heroes"]["strength"]==3 and "with this light" in D.lbl_state.text() and "open the Hideout" in D.lbl_state.text(),D.lbl_state.text())
D.b_out.click(); quiet(); ok("and stays after taking it out",M.load()["hideout"]["heroes"]["strength"]==3,M.load()); D.b_put.click(); quiet(); D.b_game["heroes"].click(); ok("set back, but still in the game: says what to do","Take it out" in D.lbl_state.text() and not D.b_put.isEnabled(),D.lbl_state.text()); D.b_out.click(); quiet()
f.write_text(json.dumps({"sandbox":{"place":"sandbox","sun":{"turn":-90}},"hideout":{"place":"hideout","sky":{"strength":3,"color":[1,0,0]}}})); ok("what a place doesn't show doesn't count",all(L.unchanged(s) for s in M.load().values()) and len(M.load())==2,M.load())
go("sandbox"); drag("walls","strength",2); D.b_put.click(); quiet(); D._set("walls","color",[.5,.5,.5]); ok("grey is the same light","with this light" in D.lbl_state.text(),D.lbl_state.text()); D._mine.discard("sandbox"); f.unlink(missing_ok=True); f.mkdir(); D.b_out.click(); idle(w); ok("the only copy of the settings is not thrown away",dst("sandbox").exists() and len(errors)==1 and "stays in Deadlock" in str(errors[0]) and "could not be kept" in D.lbl_work.text(),(errors,D.lbl_work.text())); errors.clear(); f.rmdir(); D._keep(); D._mine.add("sandbox"); ok("a failure that is over is no longer said",D.lbl_work.text()=="" and f.exists(),D.lbl_work.text()); D.b_out.click(); quiet(); ok("then it goes",not dst("sandbox").exists()); go("hideout")
f.write_text("["*200000); ok("nested without end",M.load()=={}); f.write_text("{}"); f.chmod(0o444); t=time.time(); D._keep(); ok("a write-protected file: said at once",time.time()-t<.3 and "write-protected" in D.lbl_work.text() and not list(T.glob("map_light.json.*")),D.lbl_work.text()); f.chmod(0o666)
(G/"maps/dl_hideout.vpk").unlink(); D._load(); idle(w); ok("a map that can't be read",not S("sun","turn").isEnabled() and S("walls","strength").isEnabled() and D.lbl_sun.isVisible() and "could not be read" in D.lbl_sun.text(),D.lbl_sun.text())
ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
