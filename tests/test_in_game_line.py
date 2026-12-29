"""The line that says whether Deadlock has this mod; the working files in Settings"""
from base import *
import copy, json
from app.dialogs.settings_dialog import SettingsDialog
infos=[]; modkit.installed_info=lambda g:copy.deepcopy(infos); modkit.addons_enabled=lambda g:loads[0]; loads=[True]
w=make((1100,640)); idle(w); st=w.studio; line=w.lbl_in_game
def now(): w._check_installed(); pump(.5); idle(w); pump(.1); return line.text()
ok("empty game",now()=="Not in Deadlock yet",line.text())
h=w.game.hero("Billy"); m=next(iter(w.game.materials(h["model"]))); st.put({"type":"material","path":m,"hero":h["id"],"color":{"hue":90}}); s0=modkit.state_of(st.project)
me={"file":"pak50_dir.vpk","name":st.project["name"],"project":st.project["id"],"old":False,"state":s0,"mine":True}
infos[:]=[me]; ok("same","up to date" in now(),line.text()); shot(w,"line_same")
st.put({"type":"material","path":m,"hero":h["id"],"color":{"hue":91}}); ok("a change shows by itself",pump(until=lambda:"without" in line.text(),limit=5),line.text())
w.undo(); ok("undo brings it back",pump(until=lambda:"up to date" in line.text(),limit=5),line.text())
e=st.edits[0]; st.set_on(e,False); ok("switched off counts",pump(until=lambda:"without" in line.text(),limit=5)); st.set_on(e,True); pump(until=lambda:"up to date" in line.text(),limit=5)
st.rename("Another name"); pump(.5); ok("a new name is no change","up to date" in now(),line.text())
infos[:]=[{**me,"state":""}]; ok("made by an earlier studio",now()=="In Deadlock" and "earlier version of the studio" in line.toolTip())
loads[0]=False; infos[:]=[me]; ok("mods are not loaded","does not load mods" in now(),line.text()); loads[0]=True
infos[:]=[{**me,"code":"old"}]; ok("a newer studio","made with an earlier version" in now(),line.text())
real=modkit.state_of; modkit.state_of=lambda p:1/0; infos[:]=[me]; w._find_state(); idle(w); ok("cannot tell",now()=="In Deadlock" and "could not be read" in line.toolTip(),line.text()); modkit.state_of=real; w._find_state(); idle(w)
infos[:]=[{**me,"old":True}]; ok("game updated","earlier version of the game" in now() and w.lbl_old.isVisible(),line.text())
infos[:]=[{**me,"project":"x","name":"Pirate Haze"}]; ok("another mod",now()=='Not in Deadlock. "Pirate Haze" is there now',line.text()); shot(w,"line_other")
infos[:]=[{**me,"project":"","name":""}]; ok("taunt pack","taunt pack" in now(),line.text())
infos[:]=[me]; now(); w._start_new("Fresh"); st.touch("-"); ok("another project",pump(until=lambda:line.text().startswith("Not in"),limit=5),line.text())
# the state follows the files behind the edits
f=T/"pic.png"; f.write_bytes(b"1"); p={"edits":[{"id":"a","type":"image","path":"x","file":str(f)}]}; a=modkit.state_of(p); f.write_bytes(b"22"); b=modkit.state_of(p); ok("a changed file counts",a!=b); f.unlink(); ok("a missing file does no harm",modkit.state_of(p) not in (a,b))
p["include_taunts"]=True; a=modkit.state_of(p); k=p2.load_manifest(); k["taunts"][0]["title"]+="!"; p2.save_manifest(k); b=modkit.state_of(p); k["cache_gb"]=9; p2.save_manifest(k); ok("taunts count, settings don't",a!=b and b==modkit.state_of(p))
k.pop("cache_gb"); p2.save_manifest(k)
q={"edits":[{"id":"a","type":"soundevent","path":"x","sounds":[{"file":str(f)}]}]}; f.write_bytes(b"1"); a=modkit.state_of(q); f.write_bytes(b"22"); ok("a changed sound counts",a!=modkit.state_of(q))
# built mods carry it
out=modkit.build({**modkit.new_project("t"),"edits":[{"id":"a","type":"file","path":"cfg/x.txt","file":str(R/"requirements.txt")}]},T/"t.vpk",lambda s:None,w.game)
info=json.loads(modkit.read_vpk(out)[modkit.MARKER]); ok("the mod file says what it was made from",len(info["state"])==20,info)
# Settings
from tools import cache_care; cleared=[]; cache_care.trim=lambda *a,**k:(cleared.append((a[2],k)),(3<<30,1))[1]
k=p2.load_manifest(); d=SettingsDialog(k,w,w.game); d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); ok("measures",pump(until=lambda:d.lbl_cache.text().endswith(" now"),limit=30),d.lbl_cache.text()); d.grab().save(str(S/"settings.png"))
d.b_clear.click(); ok("clears",pump(until=lambda:d.lbl_cache.text()=="3.0 GB now",limit=5) and cleared==[(0,{"in_use":600})],cleared)
d._save(); ok("default is not written","cache_gb" not in p2.load_manifest()); d=SettingsDialog(k,w,w.game); d.sp_cache.setValue(5); d._save(); ok("choice is",p2.load_manifest()["cache_gb"]==5)
d=SettingsDialog(k,w,w.game); d.deleteLater(); pump(3); d=SettingsDialog(k,None); ok("without the game",d.b_clear.isHidden())
ok("no errors",not errors,errors); w.close(); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(n_ok[1]>0)
