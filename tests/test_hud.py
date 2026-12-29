"""Menus and HUD: the window, what it writes into the style sheets, and icons that are drawings. "window" or "build" """
from base import *
import hud, drawing, numpy as np
from PIL import Image, ImageDraw
from app import hud_window as hw
from PySide6.QtTest import QTest
part=sys.argv[1]
if part=="build":
    game=modkit.Game(); e={"id":"h","type":"hud","path":"hud","screen":{"health":{"size":1.4,"x":100,"y":-50},"minimap":{"hide":True},"souls":{"size":1.2,"clear":.5}},"health":{"fill":"#ff0000","low":"#00ff00","number":"#0000ff"},"cross":{"size":40,"only":True},"colors":{"friend":"#00ffcc"},"fonts":{"text":"Arial"}}
    p=T/"c.png"; im=Image.new("RGBA",(90,40)); ImageDraw.Draw(im).ellipse((0,0,39,39),fill="red"); im.save(p); e["file"]=str(p)
    out=modkit.build_edit(game,e,lambda *_a:None); ok("style sheets and pictures",{hud.rel(n) for n in ("hud","hud_health","hud_health_container","ability_hud_elements/element_gun","citadel_base_styles","hud_common")}<=set(out) and sum("dms_hud" in k for k in out)==3,sorted(out))
    ok("nothing of the PC inside",all(Path.home().name.encode() not in v and b"Users" not in v for v in out.values()))
    r=hud.rules(e); ok("moves stay as far as they are set",'translate3d( 83.3333px, -41.6667px' in r["hud_health_container"] and "pre-transform-scale2d: 1.4" in r["hud_health_container"] and "visibility: collapse" in r["hud"] and "ui-scale: 120%" in r["hud_gold_and_ap_container"] and "#LowerLeft" in r["hud"])
    r=hud.rules({"screen":{"items":{"size":.5}}}); ok("the game's own size of a panel counts too","ui-scale: 60%" in r["hud"])
    ok("each panel's own size is still what we think",all(hud.re.search(p,hud.re.sub(r"\s+"," ",hud.sheet(game,n))) for n,p in (("hud",r"\.ModsContainer \{[^}]*ui-scale: 120%"),("hud_gold_and_ap_container",r"#gold_and_ap_container \{[^}]*ui-scale: 100%"),("hud",r"#health_and_abilities_container \{[^}]*ui-scale: 120%"))))
    ok("only what changed",set(hud.sheets(game,{"screen":{"top":{"size":1.5}}}))=={"hud"} and not hud.sheets(game,{}))
    icons=[f for f in game.files if f.endswith(drawing.EXT)]; ok("the game's drawings",len(icons)>300,len(icons)); bad=[]
    for f in icons[::25]:
        try:
            q=Image.open(drawing.png(game,f)); q.load(); assert np.asarray(q)[...,3].max()>0
        except Exception as x: bad.append((f,str(x)[:80]))
    ok("they open",not bad,bad); f=next(f for f in icons if f.endswith("icon_soul.vsvg_c")); svg=drawing.text(game,f); red=drawing.recolored(svg,{"tint":"#ff0000","tint_amount":1}); a=np.asarray(drawing.raster(red,64)); ok("white icon turns red",(a[a[...,3]>250][:,:3]==(255,0,0)).all())
    b=drawing.recolored_pixels(np.asarray(drawing.raster(svg,64)),{"tint":"#ff0000","tint_amount":1}); ok("preview the same",np.abs(a.astype(int)-b)[a[...,3]>250].max()<3)
    big=Image.new("RGBA",(300,300)); d=ImageDraw.Draw(big); d.ellipse((20,20,280,280),fill=(230,180,40,255)); d.rectangle((120,120,180,180),fill=(30,30,200,255)); t=drawing.raster(drawing.trace(big,64,64),300); x,y=np.asarray(big).astype(int),np.asarray(t).astype(int); ok("a painted picture as a drawing",(np.abs(x-y).max(axis=2)>60).mean()<.02,(np.abs(x-y).max(axis=2)>60).mean())
    big.save(T/"i.png"); out=modkit.build_edit(game,{"id":"i","type":"image","path":f,"file":str(T/"i.png")},lambda *_a:None); ok("own icon compiles",list(out)==[f] and len(out[f])>300)
    s=T/"own.svg"; s.write_text(red); out=modkit.build_edit(game,{"id":"j","type":"image","path":f,"file":str(s)},lambda *_a:None); ok("own svg compiles",list(out)==[f]); ok("svg as a picture",modkit.open_picture(s).size[0]>100)
    for i in range(3):
        try: drawing.raster(["","<svg","not a drawing"][i]); ok("broken svg",False)
        except modkit.ModError: ok("broken svg is said",True)
    # custom font family, CSS compilation, mock-dir font install/uninstall, zip bundling, project_zip
    wf=hud.windows_fonts(); ok("windows fonts listed",len(wf)>5)
    ttf_src=next(p for _n,p in wf if p.suffix.lower()==".ttf")
    bad_font=T/"bad.ttf"; bad_font.write_bytes(b"not a font")
    try: hud.font_family(bad_font); ok("broken font rejected",False)
    except modkit.ModError: ok("broken font rejected",True)
    fam=hud.font_family(ttf_src); ok("font family read",bool(fam),fam)
    kept_ttf=modkit.keep_import(ttf_src); kept_css=modkit.keep_import((lambda f:(f.write_text("#TopBar { opacity: 0.75; }\n",encoding="utf-8"),f)[1])(T/"custom.css"))
    e_css={"id":"hc","type":"hud","path":"hud","font_files":{fam:kept_ttf},"fonts":{"text":fam},"css":".currentHealthLabel { color: #112233; }","css_file":kept_css}
    out_css=modkit.build_edit(game,e_css,lambda *_a:None)
    ok("custom CSS compiles into hud.vcss_c",hud.rel("hud") in out_css and hud.rel("citadel_base_styles") in out_css)
    # mock game dir font install / trial / uninstall (never touches real Deadlock)
    import zipfile, shutil, project_zip
    from types import SimpleNamespace
    from app.mod_window_build import BuildPart
    mock_dir=T/"mock_game"; (mock_dir/"panorama"/"fonts").mkdir(parents=True,exist_ok=True)
    (mock_dir/"panorama"/"fonts"/"fonts.conf").write_text("<fontconfig>\n\t<fontpattern>Arial</fontpattern>\n</fontconfig>\n",encoding="utf-8")
    (mock_dir/"panorama"/"fonts"/"user_own.ttf").write_bytes(b"keep")
    mock_game=SimpleNamespace(dir=mock_dir)
    proj_f={"id":"pfonts","name":"Font Mod","edits":[e_css]}
    installed=hud.install_fonts(mock_game,proj_f)
    fc_txt=(mock_dir/"panorama"/"fonts"/"fonts.conf").read_text(encoding="utf-8")
    ok("mock font installed and registered",len(installed)==1 and (mock_dir/"panorama"/"fonts"/installed[0]).is_file() and f"<fontpattern>{Path(installed[0]).stem}</fontpattern>" in fc_txt and (mock_dir/"panorama"/"fonts"/"fonts.conf.dms_bak").is_file())
    hud.install_fonts(mock_game,{"id":"ptrial","name":"Trial","edits":[]},trial=True)
    ok("trial keeps installed fonts", (mock_dir/"panorama"/"fonts"/installed[0]).is_file())
    hud.remove_fonts(mock_game,trial_only=True)
    ok("trial_only cleanup keeps installed fonts",(mock_dir/"panorama"/"fonts"/installed[0]).is_file())
    hud.remove_fonts(mock_game,only=proj_f)
    fc_after=(mock_dir/"panorama"/"fonts"/"fonts.conf").read_text(encoding="utf-8")
    ok("uninstall removes dms font & keeps user loose font",not (mock_dir/"panorama"/"fonts"/installed[0]).exists() and (mock_dir/"panorama"/"fonts"/"user_own.ttf").exists() and hud.FONT_MARK_START not in fc_after and "<fontpattern>Arial</fontpattern>" in fc_after)
    dummy_vpk=T/"mod.vpk"; dummy_vpk.write_bytes(b"VPK")
    zip_out=T/"share_mod.zip"; BuildPart._pack(dummy_vpk,zip_out,proj_f,SimpleNamespace(dir=mock_dir))
    with zipfile.ZipFile(zip_out) as z:
        znames=z.namelist(); zreadme=z.read("README.txt").decode("utf-8")
    ok("share zip bundles fonts and README instructions",any(n.startswith("fonts/dms_") for n in znames) and "Custom fonts" in zreadme and "<fontpattern>" in zreadme)
    pz=T/"proj.zip"; gone=project_zip.write(proj_f,pz); loaded_p,_=project_zip.read(pz)
    ok("project_zip preserves font_files and css_file",not gone and loaded_p["edits"][0]["font_files"]=={fam:kept_ttf} and loaded_p["edits"][0]["css_file"]==kept_css)
    print("done"); sys.stdout.flush(); os._exit(0)
w=make((1500,900)); idle(w); st=w.studio
w.open_hud(); H=w.hud; H.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); S_=H.screen_; ok("opens",H.isVisible() and S_.back is not None and set(S_.parts)>=set(hud.PARTS),list(S_.parts)); shot(H,"hud")
ok("nothing changed by looking",not st.edits)
from app import hud_files as hf
def arr(v): im=v[2]; return np.frombuffer(im.constBits(),np.uint8).reshape(im.height(),im.width(),4).astype(int)
before_low=arr(S_.parts["health"]); H.chk_low.setChecked(True); idle(w)
ok("low health preview changes nothing in the mod",not st.edits and np.abs(arr(S_.parts["health"])-before_low).max()>10)
H.health["low"]._final("#00ff00"); idle(w); low_green=arr(S_.parts["health"])
H.health["low"]._final("#ff00ff"); idle(w)
ok("low health colour shows in preview",np.abs(arr(S_.parts["health"])-low_green).max()>10)
H.health["low"]._final(""); H.chk_low.setChecked(False); idle(w); st.edits.clear()
ed=lambda:next((e for e in st.edits if e["type"]=="hud"),None)
def at(k): v,dx,dy=S_._view(); c=S_.box(k).center(); return QPoint(round(c.x()*v+dx),round(c.y()*v+dy))
for k in hud.PARTS:
    QTest.mouseClick(S_,Qt.LeftButton,Qt.NoModifier,at(k)); ok("click "+k,S_.part==k and H.cmb.currentData()==k)
ok("a click changes nothing",not st.edits)
def drag(k,x,y):
    a=at(k); QTest.mousePress(S_,Qt.LeftButton,Qt.NoModifier,a); 
    for i in (.5,1): 
        from PySide6.QtGui import QMouseEvent
        q=QPointF(a)+QPointF(x,y)*i; S_.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove,q,q,Qt.NoButton,Qt.LeftButton,Qt.NoModifier))
    QTest.mouseRelease(S_,Qt.LeftButton,Qt.NoModifier,a+QPoint(x,y))
drag("health",60,-40); s=ed()["screen"]["health"]; v=S_._view()[0]; ok("dragged",abs(s["x"]-60/v)<6 and abs(s["y"]+40/v)<6 and len(st.edits)==1,s)
drag("health",-5000,5000); b=S_.box("health"); ok("stays on the screen",b.left()>-1 and b.bottom()<=1081,b)
w.undo(); ok("undo one step",ed()["screen"]["health"]==s and S_.how("health")["x"]==s["x"]); QTest.keyClick(S_,Qt.Key_Left); ok("arrow keys",ed()["screen"]["health"]["x"]==s["x"]-5)
H._part("souls"); H.s["size"].setValue(1.5); H.s["size"].value_changed.emit(1.5); H.s["size"].edit_finished.emit(); ok("size",ed()["screen"]["souls"]=={"size":1.5}); H.chk_hide.setChecked(True); ok("hidden",ed()["screen"]["souls"]["hide"] and not H.s["size"].isEnabled()); H._put_back(); ok("put back","souls" not in ed()["screen"])
H.health["fill"]._final("#ff3355"); H.colors["friend"]._final("#00ffcc"); H.cross["hit"]._final("#ff00ff"); ok("colours",ed()["health"]=={"fill":"#ff3355"} and ed()["colors"]=={"friend":"#00ffcc"} and ed()["cross"]=={"hit":"#ff00ff"})
idle(w); ok("the picture follows",S_.shown not in ("",None)); c=H.fonts["text"]; c.setCurrentIndex(c.findData("Reaver")); c.activated.emit(c.currentIndex()); ok("font",ed()["fonts"]=={"text":"Reaver"})
p=T/"cross.png"; im=Image.new("RGBA",(64,64)); ImageDraw.Draw(im).ellipse((8,8,56,56),outline="lime",width=6); im.save(p); H.use_cross(str(p)); idle(w); ok("own crosshair",ed()["file"] and S_.cross is not None and H.s_cross.isEnabled()); shot(H,"hud_changed"); H._cross_file(""); ok("removed","file" not in ed() or not ed()["file"]); ok("hit colour stays",ed()["cross"]=={"hit":"#ff00ff"})
from app import hud_files as hf
from PySide6.QtCore import QRectF
from time import perf_counter
import panorama
def arr(v): im=v[2]; return np.frombuffer(im.constBits(),np.uint8).reshape(im.height(),im.width(),4).astype(int)
F=hf.Hud(w.game); A=F.first(); t=perf_counter(); A2=F.first(); ok("kept for the next time",perf_counter()-t<1 and all((arr(A[k])==arr(A2[k])).all() for k in A),round(perf_counter()-t,2))
def changed(k,e): B=F.parts(e); a,b=A[k],B[k]; return a[2].size()!=b[2].size() or np.abs(arr(a)-arr(b)).max()>8
B=F.parts({"health":{"fill":"#ff0000"}}); ok("a health colour reaches only the bar",[k for k in A if A[k][2].size()!=B[k][2].size() or np.abs(arr(A[k])-arr(B[k])).max()>8]==["health"])
ok("colours reach their parts",changed("top",{"colors":{"team1":"#00ff00"}}) and changed("souls",{"colors":{"souls":"#ff0000"}}) and not changed("abilities",{"colors":{"team1":"#00ff00"}}))
t=perf_counter(); ok("fonts",changed("chat",{"fonts":dict.fromkeys(hud.FONTS,"Reaver")}) and perf_counter()-t<5,round(perf_counter()-t,2))
ok("places are not its business",hf.key({"screen":{"top":{"size":2}}})=="" and hf.key({"colors":{"team1":""}})=="" and hf.key({"colors":{"team1":"#00ff00"}})!="")
ok("only the crosshair's lines go with an own one","cross" in F.parts({"file":"x.png"}) and changed("cross",{"file":"x.png"}))
root=F.tree({}); ids={n.id for n in root.walk()}; ok("every part is there",all(p.select[1:] in ids for p in hud.PARTS.values()))
ok("heroes, items and abilities have their pictures",all(n.src and F._rel(n.src) in w.game.files for n in root.walk() if n.id in ("VictimImage","KillerImage") or n.id=="HeroImage" and any(u.id=="TopBar" or "ChatMessage" in u.classes for u in hf._above(n)) or n.id=="ability_image" and any(u.id.startswith("slot_signature") for u in hf._above(n)) or n.id=="ModIconImage" and any("hasAbility" in u.classes for u in hf._above(n))))
for k,p in hud.PARTS.items():
    x,y,im=A[k]; a,b=QRectF(x*hf.K,y*hf.K,im.width()*hf.K,im.height()*hf.K),QRectF(*p.box); c=a.intersected(b); ok("in its frame: "+k,c.width()*c.height()>.6*min(a.width()*a.height(),b.width()*b.height()),(a,b))
# the engine by itself
css="@define c: #102030;"+"".join(f"\n{a}\n{{\n"+"".join(f"\t{x};\n" for x in b.split("; "))+"}" for a,b in ((".a","width: 200px; height: 100px; flow-children: right"),(".b","width: 25%; height: 100%; background-color: c&80"),(".a .b.big","width: fill-parent-flow( 1.0 ); margin-left: 10px")))
N=panorama.Node; r=N("Panel",classes=frozenset({"a"}),layout="x"); r.kids=[N("Panel",classes=frozenset({"b"}),layout="x",up=r),N("Panel",classes=frozenset({"b","big"}),layout="x",up=r)]
panorama.Styles(lambda _n:css,lambda _l:("s",)).apply(r); panorama.place(r,200,100,1,lambda *_a:(0,0)); ok("places and colours",[(k.x,k.w,k.h) for k in r.kids]==[(0,50,100),(60,140,100)] and r.kids[0].style["background-color"]=="#10203080",[(k.x,k.w,k.h) for k in r.kids])
H.close(); w.changes.itemDoubleClicked.emit(w.changes.item(0)); ok("a double click on the change opens it",H.isVisible())
# Verify no "(only on PCs that have it)" option remains
all_items=[H.fonts["text"].itemText(i) for i in range(H.fonts["text"].count())]
ok("no PC-only font option",all("(only on PCs that have it)" not in t for t in all_items),all_items)
# Verify importing a .ttf font, custom CSS, health bar & minimap pictures, and drag-and-drop routing
wf_ttf=next(p for _n,p in hud.windows_fonts() if p.suffix.lower()==".ttf")
ttf_copy=T/"test_import_font.ttf"; ttf_copy.write_bytes(wf_ttf.read_bytes())
H.use_font(str(ttf_copy)); idle(w)
fam=hud.font_family(ttf_copy)
ok("font imported into project and dropdowns",fam in (ed().get("font_files") or {}) and H.fonts["text"].findData(fam)>=0 and H.imported_fonts_box.isVisible())
css_copy=T/"test_hud.css"; css_copy.write_text("#TopBar { opacity: 0.65; }\n",encoding="utf-8")
H.use_css(str(css_copy)); idle(w)
ok("css file imported",bool(ed().get("css_file")) and "No custom CSS" not in H.lbl_css.text())
H.e["css"]=".currentHealthLabel { color: #00ffcc; }"; H._keep(); idle(w)
ok("inline css saved and preview updated",ed().get("css")==".currentHealthLabel { color: #00ffcc; }")
pic_bar=T/"bar_pic.png"; Image.new("RGBA",(128,32),(40,200,255,255)).save(pic_bar)
H._use_hud_picture(hud.GAME_FILL,str(pic_bar),"Health bar picture"); idle(w)
ok("health bar picture imported right in HudWindow",any(e["type"]=="image" and e["path"]==hud.GAME_FILL for e in st.edits) and H.b_bar_reset.isEnabled())
pic_mm=T/"mm_pic.png"; Image.new("RGBA",(256,256),(20,40,90,255)).save(pic_mm)
H._use_hud_picture(hud.GAME_MINIMAP,str(pic_mm),"Minimap picture"); idle(w)
ok("minimap picture imported right in HudWindow",any(e["type"]=="image" and e["path"]==hud.GAME_MINIMAP for e in st.edits) and H.b_minimap_reset.isEnabled())
shot(H,"hud_custom_all")
# Also test dialogs
wfd=hw.WindowsFontDialog(H); ok("WindowsFontDialog populates",wfd.list.count()>5 and bool(wfd.selected_path())); wfd.search.setText("Arial"); ok("WindowsFontDialog search filters",wfd.list.count()>=1); wfd.show(); wfd.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); shot(wfd,"hud_win_fonts"); wfd.close()
csd=hw.CssEditorDialog("#TopBar { opacity: 0.8; }",H); csd.show(); csd.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); shot(csd,"hud_css_dialog"); csd.close()
H._remove_font(fam); ok("imported font removed",fam not in (ed().get("font_files") or {}) and H.fonts["text"].findData(fam)<0)
H._reset_hud_picture(hud.GAME_FILL); H._reset_hud_picture(hud.GAME_MINIMAP); H._clear_css(); idle(w)
ok("pictures and css reset cleanly",not H.b_bar_reset.isEnabled() and not H.b_minimap_reset.isEnabled() and "No custom CSS" in H.lbl_css.text())
H._reset(); ok("everything back",ed() is None,ed()); shot(w,"hud_main")
# Drag-and-drop routing on ModWindow
w.take_file(str(ttf_copy)); idle(w); ok("take_file routes .ttf to HudWindow",H.isVisible() and ed() is not None and fam in (ed().get("font_files") or {}))
w.take_file(str(css_copy)); idle(w); ok("take_file routes .css to HudWindow",bool(ed().get("css_file")))
H._reset(); H.close()
H._pictures("Crosshair"); idle(w); P=w.pages["pictures"]; ok("crosshair pictures",w.page=="pictures" and P.list.count()>20,P.list.count())
from app.mod_pages_more import GROUPS
for k in GROUPS: P.show_group(k); idle(w); ok("  "+k,P.list.count()>5,P.list.count()); shot(w,"pics_"+k.split()[0]) if k in ("Icons on the screen","Posters and signs","Hideout") else None
P.show_group("Health bar"); idle(w); f=next(x for x in w.game.files if x.endswith("healthbar_frame.vsvg_c")); P.select(f); idle(w); ok("a drawing opens",P.path==f); P.colors.set({"tint":"#ff0000","tint_amount":1}); P.colors.done.emit(P.colors.value()); idle(w); shot(w,"pics_svg"); ok("recoloured",any(e["path"]==f for e in st.edits))
P.show_group("Of the hero"); idle(w); ok("the hero's again",0<P.list.count()<60); w.heroes.select(w.game.hero("Haze")["id"]); idle(w); ok("another hero",P.list.count()>0)
ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
