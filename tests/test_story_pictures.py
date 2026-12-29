"""What a long story about a whole theme found in pictures, HUD, map, sounds and the build window. "engine", "window" or "sounds" """
from base import *
import errno, wave, numpy as np
import drawing, hud
from PIL import Image, ImageDraw
from PySide6.QtTest import QTest
from app import hud_files as hf, mod_sounds, full_text
from app.dialogs.build_dialog import BuildDialog
import warnings; warnings.simplefilter("ignore"); part=sys.argv[1]; modkit.ROOT=T; GOLD,GREEN="#d4af37","#146e46"
def quiet(d): d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); return d
def png(name,im): im.save(T/name); return str(T/name)
rays=Image.new("RGB",(800,112),GREEN); d=ImageDraw.Draw(rays)
for i in range(0,800,50): d.line((400,112,i,0),fill=GOLD,width=4)
def is_gold(a): return (np.abs(np.asarray(a.convert("RGB")).astype(int)-(212,175,55)).max(axis=2)<50).mean()
if part=="engine":
    g=modkit.Game(); white=np.full((2,2,4),255,np.uint8); full=lambda a,t,k=1: modkit.recolor(np.asarray(a,np.uint8),{"tint":t,"tint_amount":k})
    ok("white turns into the tint's colour",all(full(white,t)[0,0,:3].tolist()==rgb for t,rgb in ((GOLD,[212,175,55]),("#ff0000",[255,0,0]),("#f5c6d0",[245,198,208]))),full(white,GOLD)[0,0].tolist())
    ok("80% too",np.abs(full(white,GOLD,.8)[0,0,:3].astype(int)-(221,191,95)).max()<2,full(white,GOLD,.8)[0,0].tolist())
    ramp=np.repeat(np.arange(256,dtype=np.uint8)[None,:,None],3,2)
    ok("light and shadow stay in order",all((np.diff(full(ramp,t).astype(int),axis=1)>=0).all() for t in (GOLD,"#ff0000","#660000","#000000","#ffffff","#2040c0","#f5c6d0")))
    ok("dark parts as before",full(ramp,"#ff0000")[0,60].tolist()==[120,0,0] and full(ramp,GOLD)[0,63].tolist()==[107,87,23],(full(ramp,"#ff0000")[0,60],full(ramp,GOLD)[0,63]))
    x=np.random.default_rng(1).integers(0,256,(9,9,4),np.uint8); ok("nothing set, nothing changed",modkit.recolor(x,{"tint":GOLD}) is x and modkit.recolor(x,{}) is x)
    nav=next(f for f in g.files if f.endswith("nav_bg_01.vsvg_c")); f=png("rays.png",rays); svg=drawing.own(g,nav,f); got=is_gold(drawing.raster(svg,800)); ok("thin rays stay in a drawing",abs(got-is_gold(rays))<.03 and got>.05,(got,is_gold(rays)))
    fine=Image.new("RGB",(504,504),GREEN); d=ImageDraw.Draw(fine); [d.line((i,0,504-i,504),fill=GOLD,width=4) for i in range(0,504,60)]; t=drawing.raster(drawing.trace(fine,24,24),504); ok("and in a square icon",abs(is_gold(t)-is_gold(fine))<.04,(is_gold(t),is_gold(fine)))
    seen={}; cc=type("C",(),{"content":T/"cc","run":lambda s,todo:{todo[0]+"_c":(T/"cc"/todo[0]).read_text(encoding="utf-8")}})()
    ok("the mod gets the shown drawing",drawing.build(g,{"path":nav,"file":f},cc)=={nav:svg}); log=[]; out=modkit.build_edit(g,{"id":"n","type":"image","path":nav,"file":f},log.append); ok("it compiles",len(out[nav])>2000,len(out[nav]))
    # a full disk
    real=modkit.save_bytes
    def full_disk(p,*a,**k): raise OSError(errno.ENOSPC,"No space left on device")
    modkit.save_bytes=full_disk
    try: modkit.keep_import(f); ok("a full disk is said",False)
    except modkit.ModError as e: ok("a full disk is said","disk is full" in str(e) and "Errno" not in str(e) and "rays.png" in str(e),str(e))
    def locked(p,*a,**k): raise PermissionError(errno.EACCES,"Permission denied")
    modkit.save_bytes=locked
    try: modkit.keep_import(f); ok("a locked folder is said",False)
    except modkit.ModError as e: ok("a locked folder is said","locked" in str(e) and "disk is full" not in str(e))
    modkit.save_bytes=full_disk; e={"id":"m","type":"image","path":nav,"file":png(f"r{time.time_ns()}.png",rays.rotate(180))}
    try: ok("a build goes on without its working copy",nav in modkit.build_edit(g,e,lambda s:None))
    except OSError as x: ok("a build goes on without its working copy",False,x)
    modkit.save_bytes=real; own=modkit.BUILDERS["image"]; modkit.BUILDERS["image"]=full_disk
    try: modkit.build_edit(g,{**e,"color":{"hue":float(time.time_ns()%170+1)}},lambda s:None); ok("full while compiling",False)
    except modkit.ModError as x: ok("full while compiling","disk is full" in str(x) and "OSError" not in str(x),str(x))
    modkit.BUILDERS["image"]=own
    # how far a build is
    c=g.sounds(); lines=[r for r in c.by_area["hero_haze"] if r.text and not r.event][:1]; ev=[r for r in c.by_area["hero_haze"] if r.event and not r.locked and r.files][:2]; log=[]
    P={**modkit.new_project(),"edits":[{"id":"1","type":"image","path":nav,"file":f},{"id":"2","type":"sound","path":lines[0].files[0],"mute":True,"label":"line"},*({"id":f"e{i}","type":"soundevent","path":r.key,"mute":True,"label":f"event {i}"} for i,r in enumerate(ev))]}
    modkit.build_files(g,P,log.append); steps=[s for s in log if s.startswith("Change ")]; ok("the build counts its changes",steps==[f"Change {i} of 4" for i in range(1,5)],log)
    def job(log):
        for i in range(1,61): log(f"Change {i} of 60"); log(f"Thing {i}: compiling"); time.sleep(.02 if i!=12 else 1.2)
        return "done"
    b=quiet(BuildDialog("",{},None,job=job,title="Building and installing",done_text="Done.")); b.show(); pump(until=lambda:"12 of" in b.lbl_status.text(),limit=9); pump(.4); ok("the window shows it",b.lbl_status.text()=="Building and installing. Change 12 of 60" and b.bar.isVisible() and b.console.toPlainText().splitlines()[-1]=="Thing 12: compiling" and "Change" not in b.console.toPlainText(),b.lbl_status.text())
    shot(b,"build"); one=b.bar.grab().toImage(); pump(.15); two=b.bar.grab().toImage(); ok("the bar keeps moving",one!=two); pump(until=b.worker.isFinished,limit=9); pump(.2); ok("and goes at the end",not b.bar.isVisible() and b.lbl_status.text()=="Done.")
    b=quiet(BuildDialog("",{},None,job=full_disk,title="Building")); b.show(); pump(until=b.worker.isFinished,limit=9); pump(.2); ok("full disk in the build window","disk is full" in b.console.toPlainText() and "Errno" not in b.console.toPlainText() and isinstance(b.worker.error,RuntimeError),b.console.toPlainText())
if part=="window":
    w=make((1024,540)); pump(until=lambda:w.preview.look is not None); idle(w); st=w.studio; P=w.pages["pictures"]
    ok("fits a small laptop",w.minimumWidth()<=1024 and w.minimumHeight()<=540 and w.size().toTuple()==(1024,540) and w.minimumSizeHint().width()<=1024 and w.minimumSizeHint().height()<=540,(w.minimumSizeHint(),w.size()))
    for k,p in w.pages.items(): w.show_page(k); idle(w); a=w.areas[k]; ok("  page fits its column: "+k,p.isVisible() and p.width()<=a.viewport().width() and p.minimumSizeHint().width()<=a.viewport().width(),(p.width(),a.viewport().width()))
    w.show_page("pictures"); idle(w); P.show_group("Of the hero"); idle(w); a=P.path; P.show_group("Of the hero"); idle(w); ok("the same group again",a and P.path==a==P.list.path() and P.b_replace.isEnabled(),(a,P.path))
    P.show_group("Icons on the screen"); idle(w); P.show_group("Icons on the screen"); idle(w); ok("another group twice",P.path and P.path==P.list.path() and P.b_paint.isEnabled())
    nav=next(f for f in w.game.files if f.endswith("nav_bg_01.vsvg_c")); P.select(nav); idle(w); f=png("rays.png",rays); P.use_picture(f); idle(w); e=st.edit("image",nav); im=P._picture(nav,e,400); a=np.frombuffer(im.constBits(),np.uint8).reshape(im.height(),im.bytesPerLine())[:,:im.width()*4].reshape(im.height(),im.width(),4)
    want=np.asarray(core.shrink(drawing.raster(drawing.own(w.game,nav,e["file"]),800),400)); ok("the page shows what the mod gets",np.array_equal(a,want) and .05<is_gold(Image.fromarray(a.copy())),a.shape); shot(w,"pictures")
    n=len(errors); P.use_picture(png("empty.png",Image.new("RGBA",(800,112)))); idle(w); ok("an empty one is told at once",len(errors)>n and "see-through" in str(errors[-1]) and st.edit("image",nav)==e); del errors[n:]
    # the HUD shows the mod's pictures
    w.open_hud(); H=quiet(w.hud); idle(w); S_=H.screen_; pump(until=lambda:S_.parts,limit=60); idle(w)
    def arr(k): im=S_.parts[k][2]; return np.frombuffer(im.constBits(),np.uint8).reshape(im.height(),im.width(),4).astype(int).copy()
    first={k:arr(k) for k in S_.parts}; differs=lambda k,b: arr(k).shape!=b[k].shape or np.abs(arr(k)-b[k]).max()>30
    F=H.files; root=F.tree({}); used={F._rel(x) for n in root.walk() for x in (n.src,hf.hud_paint.url(n.style.get("background-image",""))) if x}
    bar=hud.GAME_FILL; ok("the bar's picture is one of them",bar in used); st.put({"type":"image","path":bar,"file":modkit.keep_import(png("bar.png",Image.new("RGB",(64,64),(255,0,255))))}); idle(w); ok("an own health bar shows",differs("health",first) and not differs("top",first)); shot(H,"hud_bar")
    own={"health":arr("health")}; H.health["fill"]._final("#00ff00"); idle(w); ok("in the colour of the HUD",differs("health",own)); c={"health":arr("health")}; st.put({"type":"image","path":bar}); idle(w); ok("made from the own picture, as the build does",differs("health",c)); H._reset(); idle(w)
    ok("back as in the game",not any(differs(k,first) for k in first),[k for k in first if differs(k,first)])
    for icon in [f for f in sorted(used) if f.endswith(drawing.EXT)]:  # not every one is on this screen
        st.put({"type":"image","path":icon,"color":{"tint":"#ff00ff","tint_amount":1}}); idle(w)
        if any(differs(k,first) for k in first): break
        st.put({"type":"image","path":icon})
    ok("a recoloured drawing shows",any(differs(k,first) for k in first),icon); shot(H,"hud_icon")
    e=st.edits[-1]; before=S_.shown; st.set_on(e,False); idle(w); ok("switched off it is the game's",not any(differs(k,first) for k in first) and S_.shown!=before); w.undo(); idle(w)
    ok("the key tells pictures apart",len({hf.key(hf.with_pictures({},[{"type":"image","path":icon,**x}])) for x in ({},{"file":"a"},{"file":"b"},{"color":{"hue":5}})})==4 and hf.key(hf.with_pictures({},[]))=="")
    n=len(errors); st.put({"type":"image","path":bar,"file":"imports/mods/gone.png"}); H.health["fill"]._final("#00ff00"); idle(w); ok("a missing picture does not stop the HUD",len(errors)==n and not any(differs(k,first) for k in ("top","chat")),errors[n:]); H._reset(); st.put({"type":"image","path":bar}); idle(w)
    H.close(); st.put({"type":"image","path":bar,"file":modkit.keep_import(str(T/"bar.png"))}); idle(w); H.show(); idle(w); ok("changed while it was closed",differs("health",first)); st.put({"type":"image","path":bar}); idle(w)
    H.resize(H.minimumSize()); pump(.2); area=H.findChild(mw.QScrollArea) if hasattr(mw,"QScrollArea") else next(x for x in H.children() if type(x).__name__=="QScrollArea"); ok("a gap beside the view at the smallest size",area.x()-S_.geometry().right()>=10,(area.x(),S_.geometry())); shot(H,"hud_small")
    x,y,im=S_.parts["feed"]; b=S_.box("feed"); ys=np.flatnonzero((arr("feed")[...,3]>40).any(axis=1)); ok("the frame is around all kill messages",b.top()<=(y+ys[0])*hf.K+2 and b.bottom()>=(y+ys[-1])*hf.K-2,(b,(y+ys[0])*hf.K,(y+ys[-1])*hf.K)); H._part("feed"); shot(H,"hud_feed")
    # keys in the windows beside the main one
    w.open_world(); W=quiet(w.world); idle(w)
    for name,D,change,there in (("hud",H,lambda:H.health["fill"]._final("#00ff00"),lambda:st.has("hud","hud")),("world",W,lambda:(W._set_light("contrast",1.3),W._keep()),lambda:st.has("world","world"))):
        change(); idle(w); D.show(); app.setActiveWindow(D); D.setFocus(); pump(.2); key=lambda k,m=Qt.ControlModifier: (QTest.keyClick(D,k,m),pump(.1),idle(w)); a=there()
        key(Qt.Key_Z); b=there(); key(Qt.Key_Y); c=there(); key(Qt.Key_Z); key(Qt.Key_Z,Qt.ControlModifier|Qt.ShiftModifier); d_=there(); ok("undo and redo in the window: "+name,(a,b,c,d_)==(True,False,True,True),(a,b,c,d_)); st.dirty=True; key(Qt.Key_S); ok("and save: "+name,not st.dirty); D.close()
if part=="sounds":
    def tone(n,hz):
        with wave.open(str(T/n),"wb") as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(44100); f.writeframes((np.sin(np.arange(22050)*hz/7000)*9000).astype("<i2").tobytes())
        return str(T/n)
    w=make((1100,640)); pump(until=lambda:w.preview.look is not None); w.show_page("sounds"); so=w.pages["sounds"]; pump(until=lambda:so.cat); idle(w); st=w.studio; so.chk_auto.setChecked(False)
    rows=[r for r in so.cat.by_area["hero_atlas"] if r.text and not r.event and len(r.files)==1][:12]
    def pick(rs): so.tree.clearSelection(); [so._item(r.key).setSelected(True) for r in rs]; pump(.05)
    names=lambda: [core.own_name(st.edit("sound",r.key if r.key in so.cat.of_file else r.files[0]).get("file","")) for r in rows]
    files=[tone(f"line {i}.wav",300+20*i) for i in range(1,13)]; rows.sort(key=lambda r:so._place(r,"")); pick(rows); asked.clear(); answers[:]=["each"]; so.import_sounds(files[::-1]); idle(w)
    ok("it asks",len(asked)==1 and [k for k,_t in asked[0][2]]==["each","all"] and "line 1.wav" in asked[0][1],asked); print("  ",asked[0][1]); ok("one file for each line, 2 before 10",names()==[f"line_{i}" for i in range(1,13)],names()); shot(w,"sounds")
    w.undo(); ok("one undo for all",not st.edits,len(st.edits)); w.redo(); ok("one redo too",len(st.edits)==12); w.undo()
    pick(rows); answers[:]=["all"]; so.import_sounds(files); idle(w); ok("the same for all",set(names())=={"line_1"},names()); w.undo(); pick(rows); so.import_sounds(files); idle(w); ok("cancelled",not st.edits)
    n=len(asked); pick(rows[:3]); so.import_sounds(files[:2]); idle(w); ok("other numbers don't ask",len(asked)==n and len(st.edits)==3); w.undo()
    pick(rows[:3]); so._mute(); ok("muted",len(st.edits)==3); w.undo(); ok("one undo for the mutes",not st.edits); so._mute(); so._undo(); ok("reset",not st.edits); w.undo(); ok("one undo for the reset",len(st.edits)==3); w.undo()
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QDropEvent, QDragEnterEvent, QDragMoveEvent
    m=QMimeData(); m.setUrls([QUrl.fromLocalFile(x) for x in files[:3]]); so._show(rows[1].key,""); pick(rows[:3]); t=so.tree; pump(.2); c=[t.visualItemRect(so._item(r.key)).center() for r in rows[:4]]; a=(Qt.CopyAction,m,Qt.LeftButton,Qt.NoModifier); answers[:]=["each"]
    t.dragEnterEvent(QDragEnterEvent(c[3],*a)); [t.dragMoveEvent(QDragMoveEvent(q,*a)) for q in (c[3],c[1])]; t.dropEvent(QDropEvent(QPointF(c[1]),*a)); pump(.2); idle(w); ok("dropped on several picked lines",names()[:3]==["line_1","line_2","line_3"] and len(st.edits)==3,names()); w.undo()
    pick(rows[:3]); t.dragEnterEvent(QDragEnterEvent(c[3],*a)); t.dragMoveEvent(QDragMoveEvent(c[3],*a)); t.dropEvent(QDropEvent(QPointF(c[3]),*a)); pump(.2); idle(w); ok("dropped beside them: only that line",len(st.edits)==1 and names()[3]=="line_1",names()); w.undo()
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
