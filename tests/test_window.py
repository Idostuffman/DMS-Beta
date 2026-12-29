"""Drives the real window. Usage: ui_test.py [part ...]; parts: skins models anims sounds pics taunts files project build errors"""
from base import *
import sample
import json, wave, struct, zipfile, numpy as np
from PIL import Image
from PySide6.QtTest import QTest
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QDropEvent
from tools import asset_catalog as ac
parts=sys.argv[1:] or "skins models anims sounds pics taunts files project errors build".split()
size=(1920,1080) if "big" in parts else (1280,720)
F=T/"in"; F.mkdir()
Image.fromarray((np.indices((512,512)).sum(0)[...,None]//32%2*np.array([230,40,200])+20).astype(np.uint8)).save(F/"checks.png")
(F/"bad.png").write_text("no picture"); (F/"bad.mp3").write_text("x"*50); (F/"notes.txt").write_text("hi"); (F/"bad.glb").write_bytes(b"glTF"+b"\1"*40); (F/"bad.vpk").write_bytes(b"123")
with wave.open(str(F/"beep.wav"),"wb") as o: o.setnchannels(1); o.setsampwidth(2); o.setframerate(44100); o.writeframes((np.sin(np.arange(22050)*.06)*9000).astype("<i2").tobytes())
w=make(size); idle(w); pv,st,pg=w.preview,w.studio,w.pages
st.project["include_taunts"]=False; st.touch("taunts")
def go(hero): w.heroes.select(w.game.hero(hero)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==hero); idle(w); pump(1.0,None); pump(until=lambda:pv.idle is not None,limit=15)
def ed(k,p): return modkit.find_edit(st.project,k,p)
def fails(name,fn,word=""):
    n=len(errors)
    try: fn()
    except Exception as e: errors.append(e); print("   [raised]",str(e)[:150].replace("\n"," / "))
    idle(w); ok(name,len(errors)==n+1 and isinstance(errors[-1],RuntimeError) and word in str(errors[-1]))
def lum(asset,path): 
    p=next(p for p,o in zip(asset.primitives,pv.owners) if o==path); t=p.texture_rgba; return np.frombuffer(bytes(t[2]) if isinstance(t[2],bytes) else t[2].tobytes(),np.uint8).reshape(-1,4)[:,:3].mean(0),t[:2]
def drag(sl,a,b,n=25):
    y=sl.height()//2; W=sl.width(); QTest.mousePress(sl,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,QPoint(int(a*W),y))
    ts=[]
    for i in range(1,n+1):
        t=time.time(); QTest.mouseMove(sl,QPoint(int((a+(b-a)*i/n)*W),y)); app.processEvents(); ts.append(time.time()-t); pump(0.015)
    QTest.mouseRelease(sl,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,QPoint(int(b*W),y)); return max(ts)
for hero in ("Abrams","Haze"):
    go(hero); sk=pg["skins"]; tag=hero.lower(); H=w.hero
    ok(f"{hero} loaded",pv.edited is not None and sk.list.count()==len(pv.look.materials),f"{sk.list.count()} skins")
    if "skins" in parts:
        w.show_page("skins")
        mat=next(m for m in pv.look.used if ("coat" if hero=="Abrams" else "hazev2.") in m); sk.select(mat); idle(w)
        before,_=lum(pv.edited,mat); stall[0]=0
        worst=drag(sk.colors.sliders["hue"],.5,.9); mid,dsz=lum(pv.edited,mat); idle(w); after,sz=lum(pv.edited,mat)
        ok("hue drag",ed("material",mat) and abs(ed("material",mat)["color"]["hue"]-144)<6,f"worst move {worst*1000:.0f} ms, loop {stall[0]*1000:.0f} ms, size while dragging {dsz}, after {sz}")
        sm=pv.look.texture(mat,ed("material",mat),512); sm=np.asarray(sm[2]).reshape(-1,4)[:,:3].mean(0); ok("drag size has the same colours",np.abs(sm-after).max()<3,f"{sm.round(1)} {after.round(1)}"); ok("texture changed live",np.abs(before-mid).max()>5 and np.abs(before-after).max()>5,f"{before.round()} -> {after.round()}")
        m=pv.look.material(mat); want=modkit.recolor(np.asarray(modkit.open_picture(m.picture_path(m.key))),ed("material",mat)["color"])[...,:3].reshape(-1,3).mean(0)
        ok("same colours as the build",np.abs(want-after).max()<.6)
        pump(0.8); shot(w,f"s_{tag}_skin{size[0]}")
        pv.compare.setCurrent("original",True); shot(w,f"s_{tag}_orig"); pv.compare.setCurrent("edited",True)
        sk.colors._reset(); idle(w); ok("defaults remove the edit",ed("material",mat) is None); ok("original texture back",np.abs(lum(pv.edited,mat)[0]-before).max()<.6)
        sk.use_picture(str(F/"checks.png")); idle(w); ok("own picture",bool(ed("material",mat)["textures"])); pump(.8); shot(w,f"s_{tag}_picture")
        k=m.key; core.save_file=lambda *a:str(F/"out.png"); sk._export(k); idle(w); ok("export slot",Image.open(F/"out.png").size==Image.open(m.picture_path(k)).size if m.picture_path(k) else (F/"out.png").exists())
        sk._undo(k); idle(w); ok("undo slot",ed("material",mat) is None)
        sk.adv.setExpanded(True); it=next(sk.table.item(i,1) for i in range(sk.table.rowCount()) if sk.table.item(i,1).text() not in("","1")); key=sk.table.item(it.row(),0).text(); it.setText("0.123"); idle(w)
        ok("advanced value",ed("material",mat)["settings"]=={key:"0.123"},key); shot(w,f"s_{tag}_adv")
        next(sk.table.item(i,1) for i in range(sk.table.rowCount()) if sk.table.item(i,0).text()==key).setText(""); idle(w); ok("advanced cleared",ed("material",mat) is None); sk.adv.setExpanded(False)
        if hero=="Haze":   # flat colours: no picture in the material
            g=next(m for m in pv.look.used if "gun" in m); sk.select(g); idle(w); b0=lum(pv.edited,g)[0]; sk.colors.sliders["tint_amount"].setValue(1); sk.colors.tint="#ff2020"; sk.colors.done.emit(sk.colors.value()); idle(w)
            ok("flat colour material","settings" not in ed("material",g) and lum(pv.edited,g)[0][0]>b0[0]+5,f"{b0} -> {lum(pv.edited,g)[0]}"); pump(.8); shot(w,"s_haze_flat"); st.remove(ed("material",g)); idle(w)
        c=QPoint(pv.vp.width()//2,pv.vp.height()//2); QTest.mouseClick(pv.vp,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,c); idle(w); ok("click on the model picks a skin",bool(sk.path),sk.names[sk.path])
        y=pv.vp.yaw_deg; QTest.mousePress(pv.vp,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,c); QTest.mouseMove(pv.vp,c+QPoint(60,0)); QTest.mouseRelease(pv.vp,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,c+QPoint(60,0)); ok("left drag turns",pv.vp.yaw_deg!=y); pv.reset_view()
    if "models" in parts:
        w.show_page("models"); mo=pg["models"]; path=H["model"]; it=mo.parts.item(mo.parts.count()-1); part=it.data(mw.PATH); it.setCheckState(Qt.CheckState.Unchecked); idle(w)
        ok("hide part",ed("model",path)["hide"]==[part] and not any(part in p.mesh_name for p in pv.edited.primitives),part)
        mw.blender_window.embed_glb(mw.blender_window.asset_catalog.extract_asset_glb(w.hero["model"],deadlock_dir=w.game.dir,log_cb=lambda s:None),F/f"{tag}.glb")
        g=(F/f"{tag}.glb").read_bytes(); j=json.loads(g[20:20+struct.unpack_from("<I",g,12)[0]]); ok("export GLB with its pictures inside",(F/f"{tag}.glb").exists() and all("uri" not in i for i in j["images"]),f"{len(g)/1e6:.1f} MB")
        mo.import_model(str(F/f"{tag}.glb")); idle(w); e=ed("model",path); ok("re-import is native",e and mo.lbl_fit.text().startswith("This model already"),(e or {}).get("skip")); pump(.8); shot(w,f"m_{tag}_native")
        other="Haze" if hero=="Abrams" else "Abrams"; from app.mod_page_base import embed_glb; src=F/f"other_{other}.glb"; embed_glb(ac.extract_asset_glb(w.game.hero(other)["model"],deadlock_dir=w.game.dir),src)
        answers.append("fresh"); mo.import_model(str(src)); answers.clear(); idle(w); e=ed("model",path); print("  ",{k:v for k,v in e.items() if k!="label"}); ok(f"{other} on {hero}",mo.lbl_fit.text().startswith("Its skeleton")); pump(.8); shot(w,f"m_{tag}_rigged{size[0]}")
        mo.chk_loose.click(); idle(w); ok("import brings its own pictures",any(len(set(bytes(np.asarray(p.texture_rgba[2] if not isinstance(p.texture_rgba[2],bytes) else np.frombuffer(p.texture_rgba[2],np.uint8)).ravel()[:4000])))>8 for p,o in zip(pv.edited.primitives,pv.owners) if not o)); ok("loose fit",mo.lbl_fit.text().startswith("It has no"),repr(mo.lbl_fit.text())+str(ed("model",path).get("fit"))); stall[0]=0; drag(mo.sliders["scale"],.28,.35,8); idle(w); ok("size stored",ed("model",path).get("scale",1)>1,f"{ed('model',path).get('scale')} loop {stall[0]*1000:.0f} ms")
        mo.meshes.item(0).setCheckState(Qt.CheckState.Unchecked) if mo.meshes.count()>1 else None; idle(w); print("   skip",ed("model",path).get("skip"))
        pv.toggle_play(); pump(until=lambda:pv.motion is not None); stall[0]=0; n=[0]; pv._posed.connect(lambda *_:n.__setitem__(0,n[0]+1)); pump(2.0); ok("import animates",pv.playing and n[0]>15,f"{n[0]/2:.0f} poses/s, loop {stall[0]*1000:.0f} ms"); shot(w,f"m_{tag}_loose"); pv.still()
        mo._remove(); idle(w); ok("remove model keeps the hidden part",ed("model",path)["hide"]==[part] and not ed("model",path).get("file")); mo.parts.item(mo.parts.count()-1).setCheckState(Qt.CheckState.Checked); idle(w); ok("ticked again: edit gone",ed("model",path) is None)
    if "anims" in parts:
        w.show_page("animations"); an=pg["animations"]; pump(until=lambda:an.clips); clip=next(c for c in an.clips if c.endswith("hideout_stand_idle.vnmclip_c")); an.select(clip); pump(until=lambda:pv.clip==clip); idle(w); pump(1); ok("plays original",pv.playing and pv.clip==clip); shot(w,f"n_{tag}_orig")
        man=p1.load_manifest(); an._use_taunt(man["taunts"][1]); pump(until=lambda:ed("animation",clip)); idle(w); pump(1.2); ok("taunt on clip",bool(ed("animation",clip)) and pv.motion.count>100); shot(w,f"n_{tag}_taunt{size[0]}")
        an.chk_loop.click(); idle(w); ok("loop tick",not ed("animation",clip)["taunt"].get("looping")); an._undo(); idle(w); ok("undo animation",ed("animation",clip) is None)
        pump(until=lambda:an.owners); shared=next((c for c in an.clips if len(an.owners[c])>1 and not w.game.additive(c)),None)
        if shared: an.select(shared); idle(w); ok("shared clip says so","this same animation" in an.lbl_note.text(),an.lbl_note.text())
        else: print("   no replaceable shared clip on",hero)
        an.select(clip); idle(w)
        if hero=="Abrams":
            fbx=sample.fbx(T); an.import_motion(str(fbx)); idle(w); ok("FBX motion",bool(ed("animation",clip)),ed("animation",clip) and core.edit_detail(ed("animation",clip))); an._undo(); idle(w)
            add=next(c for c in an.clips if "aim_item_idle.v" in c); an.select(add); idle(w); ok("additive explained",not an.b_replace.isEnabled() and "on top" in an.lbl_note.text()); shot(w,"n_abrams_additive")
            fails("additive refuses a file",lambda:an.import_motion(str(fbx)),"First pick")
            an.search.setText("melee"); pump(.4); ok("search",0<an.list.count()<60,an.list.count()); an.search.setText("")
    if "sounds" in parts:
        w.show_page("sounds"); so=pg["sounds"]; pump(until=lambda:so.cat,limit=60); idle(w); r=next(r for r in so.cat.by_area[w.hero["id"]] if r.event and len(r.files)==1 and not r.locked); so.select(r.key); idle(w); so._play_original(); idle(w); ok("sound list and original",len(so._items())>500 and so.player and so.player.source().toLocalFile().endswith((".mp3",".wav")),r.key)
        so.import_sound(str(F/"beep.wav")); idle(w); so.chk_loop.setChecked(False); so._change(loop=False); so.chk_loop.click(); idle(w); ok("sound replaced, loops",ed("soundevent",r.key)["sounds"][0].get("loop") is True); so._play_new(); pump(.3); shot(w,f"o_{tag}"); so.stop()
        fails("bad mp3",lambda:so.import_sound(str(F/"bad.mp3")),"could not be read"); fails("missing sound",lambda:so.import_sound(str(F/"none.wav")),"does not exist")
    if "pics" in parts:
        w.show_page("pictures"); pi=pg["pictures"]; idle(w); pump(1); f=pi.path; ok("hero card chosen","_card_psd" in f); pi.use_picture(str(F/"checks.png")); idle(w); pi.colors.sliders["hue"].setValue(90); pi.colors.done.emit(pi.colors.value()); idle(w); ok("picture replaced and recoloured",ed("image",f)["file"] and ed("image",f)["color"]=={"hue":90.0}); pump(.5); shot(w,f"p_{tag}{size[0]}")
        pi.search.setText("logo"); pump(.4); idle(w); pump(1.5); ok("picture search",pi.list.count()>3,pi.list.count()); shot(w,f"p_{tag}_search"); core.save_file=lambda *a:str(F/"pic.png"); pi._export(); idle(w); ok("export picture",(F/"pic.png").exists()); fails("bad picture",lambda:pi.use_picture(str(F/"bad.png")),"not a picture"); pi.search.setText(""); pump(.4)
if "taunts" in parts:
    w.show_page("taunts"); ta=pg["taunts"]; ta.chk.click(); ok("taunts on",st.project["include_taunts"] and w.changes.item(0).text()=="My taunts"); ta.chk.click(); ok("taunts off",not st.project["include_taunts"])
    seen=[]
    def run(d): d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); pump(.2); d.grab().save(str(S/f"t_dialog{len(seen)}.png")); seen.append(d); return 0
    import app.mod_page_taunts as mm, app.mod_page_animations as ma
    old=mm.TauntWheelDialog.exec; mm.TauntWheelDialog.exec=run; ta._wheel(); ok("wheel dialog",len(seen)==1)
    w.show_page("animations"); an=pg["animations"]; an._from_tf2(); pump(until=lambda:w.games.things); ok("movements of other games",w.games.kind=="animations",w.games.kind); w.games.close(); ma.QDialog.exec=run; an._from_taunts(); ok("my taunts dialog",len(seen)==2)
    t=time.time(); w.open_editor(); w.editor.hide(); ok("animation editor opens",w.editor.isVisible() is False,f"{time.time()-t:.1f} s"); an._from_taunts(); lst=seen[-1].findChild(ma.QListWidget); ok("open scene offered",lst.count()==3); t0=lst.item(2).data(mw.PATH)
    scene=F/"s.dts"; w.editor.scene.save_to_file(scene); ok("scene file",an.scene_taunt(str(scene))["source_type"]=="studio_3d"); w.editor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True)
    go("Abrams"); w.show_page("animations"); clip=next(c for c in an.clips if c.endswith("hideout_stand_idle.vnmclip_c")); an.select(clip); idle(w); an._use_taunt(t0); idle(w); ok("editor scene as animation",bool(ed("animation",clip))); pump(1); shot(w,"n_scene"); an._undo()
if "files" in parts:
    w.show_page("files"); fi=pg["files"]; modkit.build_mod.build_vpk_v2({"models/x.vmdl_c":b"abc"},F/"mini.vpk"); fi.add(str(F/"mini.vpk")); idle(w); ok("vpk added",[e["type"] for e in st.edits][-1]=="vpk")
    mt=pv.look.materials[0]; (F/Path(mt).name).write_bytes(w.game.read(mt)); fi.add(str(F/Path(mt).name)); idle(w); ok("compiled file finds its place",bool(ed("file",mt)),mt); shot(w,"f_files")
    fails("bad vpk",lambda:fi.add(str(F/"bad.vpk")),"not a mod VPK"); fails("text file",lambda:fi.add(str(F/"notes.txt")),"not a finished"); 
    fi.list.item(0).setCheckState(Qt.CheckState.Unchecked); pump(.1); ok("switch off",st.edits[-2]["on"] is False)
if "errors" in parts:
    go("Abrams"); w.show_page("skins"); idle(w)
    fails("drop text",lambda:w.take_file(str(F/"notes.txt")),"can't use"); fails("drop folder",lambda:w.take_file(str(F)),"not a file"); fails("broken glb",lambda:w.take_file(str(F/"bad.glb")),"")
    fails("picture that is none",lambda:pg["skins"].use_picture(str(F/"bad.png")),"not a picture"); fails("missing model",lambda:pg["models"].import_model(str(F/"no.glb")),"does not exist"); fails("wrong model type",lambda:pg["models"].import_model(str(F/"notes.txt")),"not supported")
    answers.append("skins"); n=len(asked); md=QMimeData(); md.setUrls([QUrl.fromLocalFile(str(F/"checks.png"))]); ev=QDropEvent(QPointF(400,300),Qt.DropAction.CopyAction,md,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier); w.dropEvent(ev); pump(.2); idle(w); ok("dropped picture asks and lands",len(asked)==n+1 and bool(ed("material",pg["skins"].path)),asked[-1][2] if len(asked)>n else ""); st.remove(ed("material",pg["skins"].path))
    so=pg["sounds"]; w.show_page("sounds"); pump(until=lambda:so.cat); idle(w); k=next(r.key for r in so.cat.by_area[w.hero["id"]] if r.event); so.select(k); w.show_page("skins"); w.take_file(str(F/"beep.wav")); idle(w); ok("dropped sound",bool(ed("soundevent",k)) and w.page=="sounds"); st.remove(ed("soundevent",k))
    answers.append("animations"); w.show_page("animations"); an=pg["animations"]; pump(until=lambda:an.clips); an.select(an.clips[0]); idle(w); w.take_file(str(sample.fbx(T))); idle(w); ok("dropped FBX as animation",bool(ed("animation",an.path)),asked[-1][0]); st.remove(ed("animation",an.path))
    n=len(errors); QTimer=mw.QTimer; QTimer.singleShot(0,lambda:1/0); pump(.2); ok("a crash in a button is caught",len(errors)==n+1 and isinstance(errors[-1],ZeroDivisionError))
    e={"type":"material","path":pg["skins"].path,"textures":{"TextureColor1":"imports/mods/gone.png"}}; st.put(e); idle(w); ok("missing import doesn't crash",isinstance(errors[-1],RuntimeError) and "missing" in str(errors[-1])); st.remove(ed("material",pg["skins"].path)); idle(w)
if "project" in parts:
    go("Haze"); sk=pg["skins"]; w.show_page("skins"); idle(w); sk.colors.sliders["saturation"].setValue(.2); sk.colors.done.emit(sk.colors.value()); idle(w); p=sk.path
    pump(1.0); ok("autosaved",st.path.exists() and not st.dirty,st.path.name); w.ed_name.setText("Test: Mod/1"); w._rename(); pump(1.0); ok("renamed with its file",st.path.name=="Test Mod1.json" and st.path.exists() and len(list(modkit.PROJECTS.glob("*.json")))==1)
    data=json.loads(st.path.read_text()); old=st.path; w._start_new("Other"); ok("new is empty",not st.edits); w.load(old); idle(w); ok("round trip",st.project==data and st.path==old); n=len(st.edits)
    w.jump(ed("material",p)["id"]); idle(w); ok("jump",w.page=="skins" and sk.path==p); go("Abrams"); w.jump(ed("material",p)["id"]); idle(w); ok("jump to another hero",w.hero["name"]=="Haze" and pump(until=lambda:sk.mat and sk.mat.path==p))
    w.changes.setCurrentRow(w.changes.count()-1); w._remove_change(); ok("remove",len(st.edits)==n-1); w.undo(); ok("undo remove",len(st.edits)==n)
    it=next(w.changes.item(i) for i in range(w.changes.count()) if w.changes.item(i).data(mw.PATH)==ed("material",p)["id"]); it.setCheckState(Qt.CheckState.Unchecked); idle(w); ok("switched off: preview is the original",np.allclose(lum(pv.edited,p)[0],np.frombuffer(pv.look.base[p][2],np.uint8).reshape(-1,4)[:,:3].mean(0))); st.set_on(ed("material",p),True)
    (F/"broken.json").write_text("{}"); fails("not a project",lambda:w.load(F/"broken.json"),"not a mod project"); w._open_last(); ok("opens the last project",st.path==old)
if "build" in parts: modkit.other_mods_of_ours=lambda g,p:[]
if "build" in parts:
    keep=[e for e in st.edits]; st.project["edits"]=[]; go("Abrams"); w.show_page("skins"); idle(w); fails("empty mod",lambda:w.build("build"),"empty")
    sk=pg["skins"]; sk.colors.sliders["hue"].setValue(60); sk.colors.done.emit(sk.colors.value()); so=pg["sounds"]; so.on_show(); pump(until=lambda:so.cat); idle(w); r=next(r for r in so.cat.by_area[w.hero["id"]] if r.name=="Charge cast"); so.select(r.key); so.import_sound(str(F/"beep.wav")); idle(w); m,s=sk.path,r.files[0]
    from app.dialogs.build_dialog import BuildDialog
    dl=[]
    def runb(d):
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); dl.append(d); hook(d) if (hook:=cancel[0]) else None; pump(until=lambda:not d.worker.isRunning(),limit=100); pump(.2); d.grab().save(str(S/f"b_{len(dl)}.png")); return 1
    cancel=[None]; BuildDialog.exec=runb; ok("no taunts in the project",not st.project["include_taunts"])
    cancel[0]=lambda d:d._cancel(); w.build("build"); ok("cancel",not dl[-1].ok and dl[-1].lbl_status.text().startswith("Cancelled")); cancel[0]=None
    t=time.time(); stall[0]=0; w.build("build"); out=next(iter((T/"dist").glob("*.vpk")),None); ok("real build",dl[-1].ok and out and {modkit.colour_texture(w.game,m),s}<=set(modkit.read_vpk(out)),f"{time.time()-t:.0f} s, loop {stall[0]*1000:.0f} ms, {out and sorted(modkit.read_vpk(out))}")
    tex=modkit.colour_texture(w.game,m); (F/"x.vtex_c").write_bytes(modkit.read_vpk(out)[tex]); w.game._cli("-i",str(F/"x.vtex_c"),"-o",str(F/"x"),"-d"); png=next(F.glob("x*.png"),None) or next((F/"x").rglob("*.png"),None)
    built=np.asarray(modkit.open_picture(png))[...,:3].reshape(-1,3).mean(0); seen=lum(pv.edited,m)[0]; ok("built texture looks like the preview",np.abs(built-seen).max()<3,f"built {built.round(1)} preview {seen.round(1)}")
    core.save_file=lambda *a:str(F/"share.zip"); w.build("share"); ok("share zip",dl[-1].ok and "README.txt" in zipfile.ZipFile(F/"share.zip").namelist(),zipfile.ZipFile(F/"share.zip").namelist())
    calls=[]; modkit.install=lambda v,log,g,**k:(calls.append(v),log("Installed as test"))[0] or v; modkit.uninstall=lambda log,g,only=None:calls.append("un") or True
    modkit.deadlock_running=lambda:False; w.build("install"); pump(until=lambda:calls); idle(w); ok("install (stand-in)",len(calls)==1 and dl[-1].ok)
    modkit.deadlock_running=lambda:True; n=len(asked); w.build("install"); pump(until=lambda:len(asked)>n); ok("asks to close Deadlock",asked[-1][0]=="Deadlock is open" and len(calls)==1)
    modkit.deadlock_running=lambda:False; modkit.conflicts=lambda g,f,*_,**_k:(ok("conflict check knows the texture",tex in f),0)[1] or {"pak02_dir.vpk":[m],"pak77_dir.vpk":[m]}; n=len(asked); w.build("install"); pump(until=lambda:len(asked)>n); ok("conflict in plain words","not this one" in asked[-1][1] and "This one will be used" in asked[-1][1] and len(calls)==1); print("  ",asked[-1][1].replace("\n"," | "))
    w.uninstall(); ok("nothing to take out: said, nothing done",calls[-1]!="un" and "is not in Deadlock" in asked[-1][1],asked[-1]); real_i=modkit.installed_info; modkit.installed_info=lambda g:[{"file":"pak50_dir.vpk","name":w.studio.project["name"],"project":w.studio.project["id"],"old":False,"state":"","code":"","mine":True}]; answers.append("go"); w.uninstall(); modkit.installed_info=real_i; ok("uninstall (stand-in)",calls[-1]=="un")
unexpected=[e for e in errors if not isinstance(e,(RuntimeError,ZeroDivisionError))]; ok("no unexpected exceptions",not unexpected,unexpected[:3])
w.close(); ok("closed and saved",not w.isVisible() and not st.dirty)
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush()
shutil.rmtree(modkit.IMPORTS,ignore_errors=True); os._exit(0)
