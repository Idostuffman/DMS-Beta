from base import *
import sandbox, threading
from app.dialogs.build_dialog import BuildDialog
w=make(); idle(w)
G=w.game; b=w.b_test; heroes={h["name"]:h for h in G.heroes()}
ok("nothing to test yet",not b.isEnabled(),b.text())
w.pick_hero(heroes["Haze"]["id"]); idle(w); ok("empty mod stays off",not b.isEnabled() and "Haze" in b.text(),b.text())
st=w.studio
def put(name,**k): st.put({"type":"material","path":f"models/{name}.vmat_c","hero":heroes[name]["id"],"color":{"hue":90},"on":True,**k}) if hasattr(st,"put") else None
put("Billy"); pump(.1); ok("the changed hero is offered",b.isEnabled() and "Billy" in b.text(),b.text())
put("Haze"); ok("the one on screen wins","Haze" in b.text(),b.text())
w.pick_hero(heroes["Abrams"]["id"]); idle(w); ok("else the last changed","Haze" in b.text(),b.text())
w.pick_hero(heroes["Mo & Krill"]["id"]); put("Mo & Krill"); idle(w); ok("& is written out","Mo && Krill" in b.text(),b.text())
for h,s in (("The Doorman",(1100,640)),("Deadman Danny",(1100,640))):
    w.resize(*s); w.pick_hero(heroes[h]["id"]); put(h); idle(w); pump(.2); ok("fits "+h, b.fontMetrics().horizontalAdvance(b.text())+b.iconSize().width()+16<=b.width(),(b.text(),b.width()))
shot(w,"t1_button")
o=G.objects()[0]; ok("an object keeps a hero",(sandbox.hero_for([{"hero":o["id"]}],G.heroes(),o) or {}).get("id")=="hero_atlas"); ok("taunts mean Abrams",sandbox.hero_for([],G.heroes(),heroes["Haze"],[{"id":"old"}])["id"]=="hero_atlas")
ts=[{"id":"a","source_type":"tf2_mdl","heroes":["hero_haze","hero_punkgoat"]}]; who=lambda shown,t=ts,e=():sandbox.hero_for(list(e),G.playable(),shown,t)["id"]
ok("who has a taunt is played",who(heroes["Billy"])=="hero_punkgoat" and who(heroes["Abrams"]) in ("hero_haze","hero_punkgoat") and who(heroes["Lash"],[{**ts[0],"heroes":"all"}])=="hero_lash" and who(heroes["Haze"],ts,[{"hero":"hero_shiv"}])=="hero_shiv")
ok("a taunt for nobody here",who(heroes["Haze"],[{"id":"a","heroes":["hero_gone"]}])=="hero_haze")
ok("changes turned off don't count",sandbox.hero_for([{"hero":"hero_haze","on":False},{"hero":"hero_shiv"}],G.heroes(),heroes["Haze"])["id"]=="hero_shiv")
# the flow, with a stand-in for the game
fake=T/"game"; (fake/"cfg").mkdir(parents=True)
class FG:
    pak=fake/"pak01_dir.vpk"; dir=fake; cache=G.cache
state={"pids":[],"closed":[],"mode":"good","cmd":None,"picked":None}
sandbox.pids=lambda: list(state["pids"]); sandbox.steam_exe=lambda g: Path("steam.exe")
class P:
    def __init__(s,cmd,**k):
        state["cmd"]=cmd; mark=cmd[cmd.index("-dmstest")+1]
        def play():
            log=fake/"console.log"; time.sleep(.2)
            if state["mode"]=="never": return
            state["pids"]=[77]; log.write_bytes(f"a\n[CommandLine] -dmstest {mark}\n".encode()); time.sleep(.4)
            if state["mode"]=="crash": time.sleep(2.3); state["pids"]=[]; return
            with log.open("ab") as f: f.write(b"OnGameStateChanged: GameInProgress (7)\n[Server] Loaded hero 206/hero_targetdummy\n")
            f=fake/"cfg/dms_hero.cfg"; t=time.time()
            while not f.exists() and time.time()-t<5: time.sleep(.02)
            state["picked"]=f.read_text() if f.exists() else None
            if state["mode"]=="nohero": return
            with log.open("ab") as g: g.write(f"[Server] Loaded hero 250/{state['picked'].split()[1]}\r\n".encode())
        threading.Thread(target=play,daemon=True).start()
sandbox.subprocess.Popen=lambda cmd,**k:P(cmd)
R0=sandbox.Run; sandbox.Run=lambda g,h: R0(FG,h)
(fake/"console.log").write_bytes(b"old\nOnGameStateChanged: GameInProgress (7)\n[Server] Loaded hero 1/hero_drifter\n")
builds=[]; modkit.build=lambda p,o,log,g,extra=None:(builds.append(extra),T/"x.vpk")[1]; modkit.install=lambda o,l,g,**k:o; modkit.addons_enabled=lambda g:True
modkit.deadlock_running=lambda:bool(state["pids"]); modkit.conflicts=lambda g,f,*_,**_k:{}; modkit.other_mods_of_ours=lambda g,p:[]; modkit.touched=lambda g,e,on:set()
press=[None]; shown=[]
def run(d):
    d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); done=[]; d.finished.connect(done.append); shown.append(d)
    pump(until=lambda:done or d.btn_close.isEnabled(),limit=20)
    if not done and d.btn_then.text():
        ok("the next step is offered",d.btn_then.isVisible(),d.btn_then.text()); d.grab().save(str(S/"t1_dialog.png")); (d.btn_then if press[0] else d.btn_close).click(); pump(.05)
    return 1
BuildDialog.exec=run
name=w.test_hero()["name"]
b.click(); pump(until=lambda:w.tester.busy(),limit=10); ok("waiting can be stopped","Stop" in b.text(),b.text()); pump(until=lambda:not w.tester.busy(),limit=15)
ok("built with the helper",builds==[sandbox.helper]); ok("window closed itself",len(shown)==1 and shown[0].ok); ok("map on the command line",state["cmd"][-2:]==["+map","new_player_basics"] and state["cmd"][1:3]==["-applaunch","1422450"])
ok("the right hero",state["picked"]==f"selecthero {w.test_hero()['id']}\n",state["picked"]); ok("says so",name in w.lbl_status.text(),w.lbl_status.text()); ok("command file gone",not list((fake/"cfg").iterdir())); ok("no error",not errors,errors)
# again while that game is open
def closer(pid,limit=20): state["closed"].append(pid); state["pids"]=[]; return True
sandbox.close=closer; answers[:]=["close"]; n=len(builds); b.click(); pump(until=lambda:len(builds)>n,limit=10); pump(until=lambda:not w.tester.busy() and w.jobs.idle(),limit=15)
ok("closes our own game",state["closed"]==[77] and asked[-1][2][0][0]=="close",asked[-1][2]); ok("and tests again",len(builds)==n+1 and name in w.lbl_status.text())
state["pids"]=[99]; answers[:]=[]; b.click(); pump(.6); ok("never offers to close another game",all(k!="close" for k,_ in asked[-1][2]),asked[-1][2]); ok("nothing started",not w.tester.busy())
state["pids"]=[]; state["mode"]="crash"; b.click(); pump(until=lambda:errors,limit=15); ok("a crash is told","closed before" in str(errors[-1])); ok("button is back","Try it with" in b.text())
state["mode"]="never"; errors.clear(); b.click(); pump(until=lambda:w.tester.busy(),limit=10); pump(.3); b.click(); pump(.4); ok("stop waiting","Try it with" in b.text() and not w.tester.busy() and not errors,w.lbl_status.text()); ok("tidy after stop",not list((fake/"cfg").iterdir()))
r=R0(FG,"hero_haze"); state["mode"]="never"; state["pids"]=[]; r.start()
try: r.wait(lambda s:0,1,1); ok("gives up",False)
except modkit.ModError as e: ok("gives up","Steam" in str(e),str(e)[:80])
# Steam updates the game instead of starting it
sandbox.UPDATED=.5; (fake/"steam.inf").write_text("1"); r=R0(FG,"hero_haze"); r.start(); (fake/"steam.inf").write_text("22"); heard=[]; t0=time.time()
try: r.wait(heard.append,20,20); ok("an update is noticed",False)
except modkit.ModError as e: ok("an update is noticed","updated Deadlock" in str(e) and time.time()-t0<8 and any("updating" in x for x in heard),(round(time.time()-t0,1),heard))
(fake/"steam.inf").unlink()
# after a normal install
state["mode"]="good"; press[0]=True; n=len(builds); w.build("install"); pump(until=lambda:len(builds)>n+1,limit=15); ok("normal install has no helper",builds[n] is None and builds[n+1] is sandbox.helper); pump(until=lambda:not w.tester.busy(),limit=15); state["pids"]=[]
press[0]=False; n=len(builds); w.build("install"); pump(.8); ok("Close leaves it at that",len(builds)==n+1)
modkit.addons_enabled=lambda g:False; n=len(builds); shown.clear(); b.click(); pump(until=lambda:shown and not shown[-1].isVisible(),limit=10); ok("mods not loaded: does not start",not w.tester.busy() and not shown[-1].btn_then.isVisible())
print(n_ok,errors); sys.stdout.flush(); os._exit(0)
