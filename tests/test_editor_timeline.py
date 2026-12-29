"""Animation Editor, group 2: graph drag, kinds, trims, plant, sound lane"""
from base import *
import copy, wave, numpy as np
from app import main_window as M, scene_graph as sg, channels as chn, plant, retime, clip_sound
from app.dialogs.length_dialog import LengthDialog
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu
B=QMessageBox.StandardButton; QMessageBox.question=lambda *a,**k:B.Discard; warn=[]; QMessageBox.warning=lambda *a,**k:(warn.append(a[2]),B.Cancel)[1]; info=[]; QMessageBox.information=lambda *a,**k:info.append(a[2])
e=M.MainWindow(); e.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); e.resize(1500,900); e._offer_recovery=lambda:None; e.show(); pump(until=lambda:e.loaded_assets); pump(.3)
h=e.scene.get_active_hero(); u=h.uid; tl=e.timeline; e.scene.fps=30; e.scene.duration=2.0
A,Bn="bone:spine_1","bone:arm_upper_L"
def key(ch,f,v): e._set_frame(f); e._begin_edit("t"); chn.set_value(e.scene,u,ch,f,v) if False else None
def put(ch,rows): 
    k="r" if ch.startswith("bone:") else "v"
    (h.tracks["bones"].__setitem__(ch[5:],[{"frame":f,"r":list(map(float,v))} for f,v in rows]) if k=="r" else h.tracks.__setitem__(ch,[{"frame":f,**{kk:v for kk,v in x.items()}} for f,x in rows]))
put(A,[(0,(0,0,0)),(20,(10,20,30)),(40,(5,5,5)),(60,(0,0,0))]); put(Bn,[(0,(0,0,0)),(20,(1,2,3)),(40,(3,2,1)),(60,(0,0,0))]); e.rev+=1; e.refresh()
tl.set_mode("graph"); g=tl.graph; pump(.2)
# graph: X of one bone and Y of the other
r1,r2=(u,A,20),(u,Bn,20); g.sel={r1,r2}; g.sel_comp={(r1,0),(r2,1)}
g._drag=None
import inspect
src=inspect.getsource(M.MainWindow); 
g._drag=chn.KeyDrag(e.scene,{r1,r2}); g._drag_comps=None
g.move(0.0,0.0) if False else None
a0=copy.deepcopy(h.tracks["bones"]); g._drag.apply(0,{r1:{0:7.0},r2:{1:7.0}}); a1=h.tracks["bones"]
v=lambda t,b:next(k["r"] for k in t[b] if k["frame"]==20)
ok("only the picked curves move",v(a1,"spine_1")==[17,20,30] and v(a1,"arm_upper_L")==[1,9,3],(v(a1,"spine_1"),v(a1,"arm_upper_L")))
# the same with the mouse
h.tracks["bones"]=a0; g._drag=None; e.rev+=1; e.refresh(); tl.set_mode("dope"); d=tl.dope; pump(.1); tl.set_mode("graph"); e._on_controls_selected(u,[A]); pump(.2); g.fit(); pump(.2); g.grab()
pts=[(r,c,val) for r,c,val in g._points if r[2]==20]; print("   points",[(r[1],c) for r,c,_ in pts][:8])
if len(pts)>=3:
    r,c,val=max(pts,key=lambda x:x[2]); p0=QPoint(int(g.fx(20)),int(g.vy(val))); before=copy.deepcopy(h.tracks["bones"])
    QTest.mousePress(g,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,p0); 
    for i in range(1,9): QTest.mouseMove(g,p0+QPoint(0,-5*i)); pump(.02)
    QTest.mouseRelease(g,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,p0+QPoint(0,-40)); pump(.1)
    bn=r[1][5:]; w0,w1=v(before,bn),v(h.tracks["bones"],bn); ok("mouse drag moves one curve only",w1[c]!=w0[c] and all(w1[i]==w0[i] for i in range(3) if i!=c),(w0,w1)); e._undo() if hasattr(e,"_undo") else None
else: ok("graph shows points",False,len(pts))
h=e.scene.get_active_hero()
# select all and kinds
e._on_controls_selected(u,[A,Bn]); tl.set_mode("dope"); e.current_frame=0; pump(.1); tl.select_all(); n=len(tl.selected_keys); ok("select all keys",n==8,n)
m=QMenu(); tl.fill_kinds(m); m.aboutToShow.emit(); ok("menu ticks the clip's own",[a.isChecked() for a in m.actions()]==[False]*4+[True],[a.text() for a in m.actions()])
m.actions()[0].trigger(); pump(.05); h=e.scene.get_active_hero(); ok("hold on all",all(k.get("i")=="step" for ks in (h.tracks["bones"]["spine_1"],h.tracks["bones"]["arm_upper_L"]) for k in ks)); d=tl.dope; pump(.1); tl.grab().save(str(S/"h2_dope_hold.png"))
m.aboutToShow.emit(); ok("tick moved",m.actions()[0].isChecked()); m.actions()[4].trigger(); pump(.05); h=e.scene.get_active_hero(); ok("back to the clip",not any("i" in k for ks in (h.tracks["bones"]["spine_1"],h.tracks["bones"]["arm_upper_L"]) for k in ks))
e._undo() if hasattr(e,"_undo") else print("   no _undo"); h=e.scene.get_active_hero(); ok("undo",any("i" in k for ks in (h.tracks["bones"]["spine_1"],h.tracks["bones"]["arm_upper_L"]) for k in ks))
for i,kd in enumerate(("linear","smooth","ease","step")):
    sel={x for x in d.every_key() if x[2]==[0,20,40,60][i]}; d.sel=sel; e._set_kind(kd)
d.sel=set(); e.refresh(); pump(.15); tl.grab().save(str(S/"h2_dope_mixed.png")); tl.set_mode("graph"); pump(.15); tl.grab().save(str(S/"h2_graph_mixed.png")); tl.set_mode("dope")
# tools
LengthDialog.ask=classmethod(lambda c,p,k,f,t,fps:want[k])
h=e.scene.get_active_hero(); want={"length":120,"pause":15,"cut":10}
e._set_frame(30); e._clip_tool("length"); ok("double length keeps the pose",e.scene.total_frames()==120 and e.current_frame==60)
e._undo(); ok("undo length",e.scene.total_frames()==60)
e._set_frame(20); e._clip_tool("pause"); ok("pause",e.scene.total_frames()==75,e.scene.total_frames()); e._undo()
e._set_frame(20); e._clip_tool("cut"); ok("cut",e.scene.total_frames()==50,e.scene.total_frames()); e._undo()
e._set_frame(20); e._clip_tool("start"); ok("start here",e.scene.total_frames()==40 and e.current_frame==0); e._undo()
e._set_frame(45); e._clip_tool("end"); ok("end here",e.scene.total_frames()==45 and e.current_frame==45); e._undo()
e._set_frame(0); e._clip_tool("start"); e._clip_tool("end"); ok("edges refused",e.scene.total_frames()==60,e.statusBar().currentMessage()); e._set_frame(60); e._clip_tool("cut"); ok("nothing to cut",e.scene.total_frames()==60,e.statusBar().currentMessage())
del LengthDialog.ask
for k in ("length","pause","cut"):
    dl=LengthDialog(e,k,20,60,30); dl.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); dl.show(); pump(.05); dl.grab().save(str(S/f"h2_len_{k}.png")); print("  ",k,dl.spin.minimum(),dl.spin.maximum(),dl.lbl.text()); dl.close()
# plant
b=e.vp_container.btn_plant; ok("plant off at first",not b.isChecked()); b.click(); pump(.05); ok("plant on",e.scene.get_active_hero().planted==list(plant.FEET) and b.isChecked()); e._undo(); pump(.05); ok("undo plant",not e.scene.get_active_hero().planted and not b.isChecked()); b.click()
# sound
wv=T/"beat.wav"
with wave.open(str(wv),"wb") as f:
    f.setnchannels(1); f.setsampwidth(2); f.setframerate(44100); t=np.arange(44100*3)/44100; f.writeframes((np.sin(t*2764)*np.exp(-(t%.5)*8)*15000).astype("<i2").tobytes())
ok("no lane without a sound",tl.lane.isHidden()); e.use_sound(str(wv)); pump(.2); a=e.scene.audio; ok("sound in",a and a["start"]==0 and tl.lane.isVisible(),a)
ln=tl.lane; x=int(tl.dope.fx(15)); QTest.mousePress(ln,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,QPoint(x,18))
for i in range(1,11): QTest.mouseMove(ln,QPoint(x+int(i*tl.dope.ppf),18)); pump(.01)
QTest.mouseRelease(ln,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,QPoint(x+int(10*tl.dope.ppf),18)); pump(.1); s=e.scene.audio["start"]; ok("drag moves the start",8<=s<=10,s); e.grab().save(str(S/"h2_editor.png")); tl.grab().save(str(S/"h2_lane.png")); e._undo(); ok("undo drag in one step",e.scene.audio["start"]==0,e.scene.audio); 
e._set_frame(12); e._clip_tool("sound_here"); ok("begin at the playhead",e.scene.audio["start"]==12); e._set_sound("v",volume=.4); ok("volume",e.scene.audio["volume"]==.4)
e._set_frame(0); e.scene.looping=True; e._toggle_play(); pump(2.4); P=e.sound; pl=P.playing(); pos=P._player.position()/1000 if P._player else -1; want_=e._play_seconds()%P._seconds if P._seconds else 0; off=min(abs(pos-want_),P._seconds-abs(pos-want_)); ok("sound runs with the picture",pl and off<.15,(pl,round(pos,2),round(want_,2))); pump(1.6); pos=P._player.position()/1000; want_=e._play_seconds()%P._seconds; off=min(abs(pos-want_),P._seconds-abs(pos-want_)); ok("and in the second round",off<.15,round(off,3)); e._toggle_play(); ok("stops on pause",not P.playing())
e._clip_tool("sound_off"); ok("removed",e.scene.audio is None and ln.isHidden()); e._undo(); ok("undo remove",bool(e.scene.audio))
f=T/"x.dts"; e.scene_file_path=f; e._save_scene(); s2=sg.SceneDocument.from_dict(__import__("json").loads(f.read_text())); ok("saved with everything",s2.audio==e.scene.audio and s2.get_active_hero().planted==list(plant.FEET) and any("i" in k for ks in s2.get_active_hero().tracks["bones"].values() for k in ks))
e.close(); pump(.1); ok("closes",not e.isVisible()); ok("no messages",not warn and not errors,(warn,errors)); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
