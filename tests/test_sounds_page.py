from base import *
import wave,numpy as np,tempfile
from PySide6.QtCore import QMimeData,QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
F=T/"in"; F.mkdir()
def tone(n,sec=.6,hz=700,amp=3000,ch=1,sw=2):
    a=(np.sin(np.arange(int(sec*44100))*2*np.pi*hz/44100)*amp).astype("<i2")
    with wave.open(str(F/n),"wb") as o:
        o.setnchannels(ch); o.setsampwidth(sw); o.setframerate(44100); o.writeframes(np.repeat(a,ch).tobytes() if sw==2 else (np.repeat(a,ch).astype("<i4")<<8).astype("<i4").view(np.uint8).reshape(-1,4)[:,:3].tobytes())
    return str(F/n)
A,B=tone("my beep.wav"),tone("low.wav",1.2,200,9000,2); B24=tone("b24.wav",sw=3)
import struct
raw=np.sin(np.arange(22050)*.08).astype("<f4").tobytes(); (F/"float.wav").write_bytes(b"RIFF"+struct.pack("<I",36+len(raw))+b"WAVEfmt "+struct.pack("<IHHIIHH",16,3,1,44100,176400,4,32)+b"data"+struct.pack("<I",len(raw))+raw)
big="big" in sys.argv
w=make((1920,1080) if big else (1280,720)); w.show_page('sounds'); early=w.game is None; pump(until=lambda:w.pages['sounds'].cat,limit=60); ok('opened before the game was read',early and w.pages['sounds'].tree.topLevelItemCount()>5); idle(w); st,so=w.studio,w.pages["sounds"]; st.project["include_taunts"]=False; st.touch("taunts")
ed=lambda k,p:modkit.find_edit(st.project,k,p)
w.heroes.select("hero_atlas"); idle(w); w.show_page("sounds"); t=time.time(); stall[0]=0; pump(until=lambda:so.cat,limit=60); idle(w); ok("opens",so.cat,f"{time.time()-t:.1f}s loop {stall[0]*1000:.0f} ms"); shot(w,"q_open"+"_big"*big)
c=so.cat; by=lambda n,a="hero_atlas":next(r for r in c.by_area[a] if r.name==n)
stall[0]=0
ts=[]
for h in w.game.heroes(): so.cmb.setItemData(0,h["id"]); t=time.time(); so._fill(); pump(0); ts.append(time.time()-t)
ok("all heroes fill",max(ts)<.4,f"{max(ts)*1000:.0f} ms"); so.cmb.setItemData(0,"hero_atlas"); so._fill()
for i in range(so.cmb.count()):
    so.cmb.setCurrentIndex(i); pump(0)
    if so.cmb.currentData() not in ("*","+",None): ok("area "+so.cmb.currentText(),len(so._items())==len(c.by_area[so.cmb.currentData()]),so.lbl_count.text())
so.cmb.setCurrentIndex(so.cmb.findData("*")); so.search.setText("holliday impressive"); pump(.4); ok("search spoken line",any("Impressive" in it.text(0) for it in so._items()),so.lbl_count.text()); shot(w,"q_search"+"_big"*big)
so.search.setText("a"); stall[0]=0; pump(.6); ok("huge search stays quick",stall[0]<1.2,f"{stall[0]*1000:.0f} ms {so.lbl_count.text()}"); so.search.setText("")
hit=by("Charge hit enemy"); so.select(hit.key); idle(w); pump(.4); ok("selected",so._targets()==[(hit,"")] and so._item(hit.key).parent().isExpanded()); shot(w,"q_sel"+"_big"*big)
so.import_sounds([A,B]); idle(w); e=ed("soundevent",hit.key); ok("two files",e and len(e["sounds"])==2 and e.get("hero")=="hero_atlas",e); ok("volume matched",e and e["sounds"][0]["volume"]!=1); shot(w,"q_two"+"_big"*big)
ok("change row text",any("Charge hit enemy" in w.changes.item(i).text() for i in range(w.changes.count())),w.changes.item(0).text())
so.import_sounds([A],add=True); idle(w); e=ed("soundevent",hit.key); ok("add to mine",len(e["sounds"])==3 and not e.get("keep"))
so._pick_own(1); idle(w); so._change(volume=0); idle(w); ok("volume 0 of one",ed("soundevent",hit.key)["sounds"][1]["volume"]==0 and so.own==1); so._remove_own(); idle(w); ok("removed",len(ed("soundevent",hit.key)["sounds"])==2)
W=so.wave; pump(until=lambda:W.seconds,limit=5); QTest.mousePress(W,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,QPoint(W.width()-4,20)); QTest.mouseMove(W,QPoint(W.width()//2,20)); QTest.mouseRelease(W,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,QPoint(W.width()//2,20)); idle(w); s=ed("soundevent",hit.key)["sounds"][so.own]; ok("trim by dragging",.2<s.get("end",0)<.4,s); so._play_new(); idle(w); pump(.2); ok("plays mine",so.player.source().toLocalFile().endswith(".wav") and str(w.game.cache) not in so.player.source().toLocalFile())
so._mute(); ok("mute",ed("soundevent",hit.key).get("mute") and "sounds" not in ed("soundevent",hit.key)); so._undo(); ok("undo",not st.edits)
so.import_sounds([A],add=True); idle(w); ok("add extra keeps",ed("soundevent",hit.key)["keep"] is True); shot(w,"q_add"+"_big"*big); so._undo()
so._show(hit.key,hit.files[1]); so.import_sounds([B24,A]); idle(w); ok("one variation",ed("sound",hit.files[1]) and not ed("soundevent",hit.key) and "1 of" in so._item(hit.key).text(1),so._item(hit.key).text(1)); so._show(hit.key,""); so._mute(); ok("whole replaces variation",[e["type"] for e in st.edits]==["soundevent"]); so._undo()
v=next(r for r in c.by_area["hero_atlas"] if r.text and not r.event); so.select(v.key); so.import_sounds([str(F/"float.wav")]); idle(w); ok("voice line, float wav",ed("sound",v.key)); so._change(volume=0.0); ok("volume 0 kept",ed("sound",v.key).get("volume")==0); so._undo()
mp3=w.game.sound_file(v.key); 
if mp3.suffix==".mp3": so.import_sounds([str(mp3)]); idle(w); ok("mp3 import becomes wav",ed("sound",v.key)["file"].endswith(".wav")); so._undo()
f=next(r for r in c.by_area["hero_atlas"] if r.locked); so.select(f.key); idle(w); ok("footstep locked in menu",not so.b_replace.isEnabled() and not so.b_mute.isEnabled() and not so.b_add.isEnabled() and so.b_old.isEnabled()); shot(w,"q_lock"+"_big"*big)
n=len(errors)
try: so.import_sounds([A])
except modkit.ModError as x: errors.append(x)
ok("footstep refuses file",len(errors)==n+1 and "ootstep" in str(errors[-1]) and not st.edits)
so.tree.clearSelection(); so._item(f.key).setSelected(True); so._item(hit.key).setSelected(True); so._mute(); ok("mixed pick skips footstep",[e["path"] for e in st.edits]==[hit.key]); so._undo()
gun=[r for r in c.by_area["hero_atlas"] if r.group=="Gun"][:4]; so.tree.clearSelection(); [so._item(r.key).setSelected(True) for r in gun]; so.import_sounds([A]); idle(w); ok("several at once",len(st.edits)==4); so._undo(); ok("undo several",not st.edits)
so._show(hit.key,""); it=so._item(hit.key); so.tree.scrollToItem(it); r=so.tree.visualItemRect(it); md=QMimeData(); md.setUrls([QUrl.fromLocalFile(A),QUrl.fromLocalFile(B)]); so.tree.dropEvent(QDropEvent(QPointF(r.center()),Qt.DropAction.CopyAction,md,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)); pump(.2); idle(w); ok("drop on a line",len(ed("soundevent",hit.key)["sounds"])==2)
so.cmb.setCurrentIndex(so.cmb.findData("+")); ok("only my changes",[i.data(0,mw.PATH) for i in so._items()]==[hit.key]); eid=ed("soundevent",hit.key)["id"]; w.show_page("skins"); w.jump(eid); idle(w); ok("jump",w.page=="sounds" and so._targets()==[(hit,"")])
st.remove(ed("soundevent",hit.key)); idle(w)
st.put({"type":"sound","path":by("Charge cast").files[0],"file":modkit.keep_import(A),"label":"old"}); so.select(by("Charge cast").files[0]); idle(w); ok("old project's change is shown",so._state(by("Charge cast"),"")["sounds"] and so.box.isVisibleTo(w)); so._change(volume=.5); ok("and moves over",[e["type"] for e in st.edits]==["soundevent"]); so._undo(); ok("clean",not st.edits)
item=next(r for r in c.by_area["items"]); so.select(item.key); idle(w); so.import_sounds([A]); idle(w); ok("item sound",ed("soundevent",item.key) and "hero" not in ed("soundevent",item.key),ed("soundevent",item.key)["label"]); shot(w,"q_item"+"_big"*big)
st.project["edits"].clear(); st.touch("sound")
so.select(hit.key); so.import_sounds([A]); idle(w); so._show(hit.key,hit.files[1]); so.import_sounds([B]); idle(w); fs=[(e["type"],e["path"],e["file"][-14:]) for e in st.edits]; ok("variation after whole",len(fs)==3 and all(x[0]=="sound" for x in fs) and "low" in ed("sound",hit.files[1])["file"] and "beep" in ed("sound",hit.files[0])["file"],fs); so._show(hit.key,""); so._undo(); ok("undo all",not st.edits,st.edits)
sh=next(r for r in c.rows if r.event=="Abrams.Wpn.Whizby"); oth=next(r for r in c.rows if r.event=="Base.Bullet.Whizby.Shotgun"); f=next(x for x in sh.files if x in oth.files); so.select(sh.key); so._show(sh.key,f); so.import_sounds([A]); idle(w); so.select(oth.key); so._mute(); ok("other sound's change is kept",bool(ed("sound",f)) and bool(ed("soundevent",oth.key))); so._undo(); ok("undo keeps it too",bool(ed("sound",f)) and not ed("soundevent",oth.key)); st.project["edits"].clear(); st.touch("sound")
L=tone("long.wav",60); so.select(hit.key); so.import_sounds([L],add=True); so.import_sounds([B],add=True); idle(w); ok("two adds both land",len((ed("soundevent",hit.key) or {}).get("sounds",[]))==2); so._undo(); so.import_sounds([L]); so._mute(); idle(w); pump(1); ok("mute wins over a running import",bool(ed("soundevent",hit.key).get("mute"))); so._undo(); so.import_sounds([L]); so._undo(); idle(w); pump(1); ok("undo wins too",not st.edits)
so.import_sounds([L]); w._start_new("Other"); pump(1.5); idle(w); ok("import doesn't land in another mod",not st.edits)
with wave.open(str(F/"six.wav"),"wb") as o: o.setnchannels(6); o.setsampwidth(2); o.setframerate(48000); o.writeframes(np.full((9600,6),3000,"<i2").tobytes())
so.select(hit.key); so.import_sounds([str(F/"six.wav")]); idle(w); ok("surround sound",bool(ed("soundevent",hit.key))); so._undo()
d=next(r for r in c.rows if r.event=="Hero.Default.Melee.Swing" and r.slot=="vsnd_files"); so.select(d.key); ok("heirs are named","based on this one" in so.lbl.text(),(len(d.heirs),d.shared[:2]))
g=next(so.tree.topLevelItem(i) for i in range(so.tree.topLevelItemCount()) ) ; so.cmb.setCurrentIndex(0); so.tree.clearSelection(); vs=[it for it in so._items() if so.cat.index[it.data(0,mw.PATH)].group.startswith("Voice: pings")]; [it.setSelected(True) for it in vs]; t=time.time(); stall[0]=0; so.import_sounds([A]); idle(w); ok("a whole group at once",len(st.edits)==len(vs),(len(vs),f"{time.time()-t:.1f}s stall {stall[0]*1000:.0f} ms"))
t=time.time(); so._undo(); ok("undo a group",not st.edits,f"{time.time()-t:.1f}s"); w.close(); pump(.3); ok("no crash errors",all(isinstance(x,RuntimeError) for x in errors),errors)
print(n_ok)
