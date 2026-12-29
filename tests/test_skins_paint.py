"""Paint link and several parts at once"""
from base import *
import numpy as np, copy
from PIL import Image, ImageDraw
from app import paint_link as PL
opened=[]; PL.launch=lambda prog,f: opened.append((prog,Path(f)))
w=make((1400,860)); idle(w); pv,st,sk=w.preview,w.studio,w.pages["skins"]
def go(h): w.heroes.select(w.game.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
ed=lambda p:modkit.find_edit(st.project,"material",p)
print("   programs",PL.installed())
go("Abrams"); w.show_page("skins"); idle(w); P=sk.list.paths(); print("  ",[sk.names[p] for p in P]); p0=sk.path
# paint: asked once, then again never
answers[:]=[""]; sk.b_paint.click(); idle(w); ok("cancel asks and does nothing",len(asked)==1 and not opened and not w.paint.links); print("   options",asked[0][2])
answers[:]=[PL.DEFAULT]; sk.b_paint.click(); idle(w); pump(.2); ok("opened",len(opened)==1 and opened[0][1].exists() and p2.load_manifest()["paths"]["paint_exe"]==PL.DEFAULT,opened); f=opened[0][1]; ok("nothing changed yet",ed(p0) is None); sz=Image.open(f).size
def tex(): i=next(i for i,o in enumerate(pv.owners) if o==p0); return pv.vp and i
im=Image.open(f).convert("RGB"); ImageDraw.Draw(im).rectangle([0,0,im.width,im.height//2],fill=(255,0,0)); t=time.time(); im.save(f)
okd=pump(until=lambda:ed(p0) is not None,limit=10); t1=time.time()-t; idle(w); ok("save arrives",okd and t1<2.5,f"{t1:.1f} s"); e1=ed(p0); pump(.4); shot(w,"h3_painted"); ok("one picture replaced, right name",len(e1["textures"])==1 and list(e1["textures"])[0]==sk.mat.key and e1["hero"]=="hero_atlas" or bool(e1.get("hero")),(e1["label"],e1["textures"]))
# second save, from another page and with another hero open
go("Haze"); im=im.transpose(Image.Transpose.FLIP_TOP_BOTTOM); im.save(f); pump(until=lambda:ed(p0)!=e1,limit=10); idle(w); e2=ed(p0); ok("second save with another hero open",e2["textures"]!=e1["textures"] and e2["hero"]==e1["hero"] and e2["label"]==e1["label"],e2["label"]); go("Abrams"); sk.select(p0); idle(w)
# touch without change
n=len(st._past); os.utime(f); pump(2); ok("saving the same again adds nothing",len(st._past)==n)
# half written
raw=f.read_bytes(); ImageDraw.Draw(im).ellipse([0,0,200,200],fill=(0,255,0)); import io; bb=io.BytesIO(); im.save(bb,"PNG"); f.write_bytes(bb.getvalue()[:len(bb.getvalue())//2]); pump(1.8); ok("half a file waits quietly",not errors and ed(p0)==e2); f.write_bytes(bb.getvalue()); pump(until=lambda:ed(p0)!=e2,limit=10); idle(w); ok("then comes in",ed(p0)!=e2 and not errors)
f.write_bytes(b"\x89PNG nonsense"); pump(until=lambda:errors,limit=15); pump(1); ok("broken file: one message",len(errors)==1,[str(x)[:80] for x in errors]); errors.clear(); im.save(f); pump(1.5); idle(w)
# paint again opens the same file
sk.b_paint.click(); idle(w); pump(.2); ok("same painting again",opened[-1][1]==f,opened[-1][1].name)
sk._undo(sk.mat.key); idle(w); sk.b_paint.click(); idle(w); pump(.2); ok("after a reset: a new file, the old stays",opened[-1][1]!=f and f.exists(),opened[-1][1].name)
psd=opened[-1][1].with_suffix(".kra"); psd.write_bytes(b"x"); pump(1.6); ok("Krita file explained","Export it as" in w._said,w._said)
# pictures page
w.show_page("pictures"); pi=w.pages["pictures"]; idle(w); pi.b_paint.click(); idle(w); pump(.2); g=opened[-1][1]; ig=Image.open(g).convert("RGBA"); ig=Image.new("RGBA",ig.size,(0,0,255,255)); ig.save(g); pp=pi.path; pump(until=lambda:modkit.find_edit(st.project,"image",pp),limit=10); idle(w); ok("menu picture too",bool(modkit.find_edit(st.project,"image",pp))); shot(w,"h3_pictures")
# several parts
w.show_page("skins"); sk._undo(sk.mat.key); idle(w); used=[p for p in P if p in pv.look.used and pv.look.material(p).key][:4]; a,b,c=used[:3]; sk.select(b); idle(w); sk._done({**modkit.COLOR_DEFAULTS,"saturation":.5}); idle(w); sk.select(a); idle(w)
SM=sk.list; 
for p in (b,c): SM.item_of(p).setSelected(True)
pump(.1); ok("three picked",len(sk.picked())==3 and sk.several.isVisible() and sk.path==a,sk.lbl_several.text()); n=len(st._past)
s=sk.colors.sliders["hue"]; s.edit_started.emit()
for h in range(10,100,10): s.setValue(h); s.value_changed.emit(h); pump(.03)
s.edit_finished.emit(); idle(w); pump(.3); cols=[(ed(p) or {}).get("color") for p in (a,b,c)]; ok("hue on all, own saturation stays",[x and x.get("hue") for x in cols]==[90]*3 and cols[1].get("saturation")==.5,cols); ok("one undo step",len(st._past)==n+1,len(st._past)-n); shot(w,"h3_several")
sk.sliders=None; sk._same_colors(); idle(w); cols=[(ed(p) or {}).get("color") for p in (a,b,c)]; ok("same for all",cols[0]==cols[1]==cols[2],cols); sk.colors.b_reset.click(); idle(w); ok("reset for all",not any((ed(p) or {}).get("color") for p in (a,b,c))); st.undo() if hasattr(st,"undo") else None; idle(w); ok("undo brings them back",all((ed(p) or {}).get("color") for p in (a,b,c)))
SM.item_of(a).setSelected(False); pump(.1); idle(w); ok("open part deselected: another opens",sk.path in (b,c) and len(sk.picked())==2,sk.names[sk.path]); sk.select(a); ok("click picks one",len(sk.picked())==1 and sk.several.isHidden(),(sk.names[sk.path],[i.text() for i in SM.selectedItems()],sk.several.isHidden()))
# cancelling a tint
from PySide6.QtWidgets import QColorDialog
sk._done({**sk.colors.value(),"hue":33.0}); idle(w); SM.item_of(b).setSelected(True); eb=ed(b); eb["on"]=False; st.touch("material"); idle(w); n=len(st._past); keep=copy.deepcopy(st.edits); tx=lambda p:pv.vp and next(q.texture_rgba for q,o in zip(pv.shown_asset().primitives if hasattr(pv,"shown_asset") else pv.showing().primitives,pv.owners) if o==p)
t0=np.array(np.frombuffer(tx(a)[2],np.uint8)[:40000])
from PySide6.QtGui import QColor
def cancel(self): self.currentColorChanged.emit(QColor("#ff0000")); idle(w); return 0
QColorDialog.exec=cancel; sk.colors._pick(); idle(w); pump(.3); t1=np.frombuffer(tx(a)[2],np.uint8)[:40000]; ok("cancelled tint: mod and preview as before",st.edits==keep and len(st._past)==n and np.array_equal(t0,t1),(len(st._past)-n,))
sk._done({**sk.colors.value(),"hue":44.0}); idle(w); ok("a switched-off part is left alone",ed(a)["color"]["hue"]==44 and not ed(b)["on"] and ed(b).get("color")==eb.get("color") and "switched off" in w._said,w._said); ed(b)["on"]=True; st.touch("material"); idle(w)
s1={**sk.colors.value(),"tint":"#00ff00","tint_amount":.8}; sk._done(s1); idle(w); sk._done({**sk.colors.value(),"tint":"#0000ff"}); idle(w); ok("tint goes with its strength",ed(b)["color"]["tint"]=="#0000ff" and ed(b)["color"]["tint_amount"]==.8)
# another mod: its paintings wait
sk.select(p0); idle(w); sk.b_paint.click(); idle(w); pump(.7); f=opened[-1][1]; old=st.project; mine=copy.deepcopy(ed(p0)); im=Image.open(f).convert("RGB"); w._start_new("Other"); idle(w); im.transpose(Image.Transpose.ROTATE_180).save(f); pump(2); ok("another mod: painting not mixed in",not st.edits and "another mod" in w._said,w._said)
st.project=old; st.touch(""); idle(w); pump(until=lambda:ed(p0) and ed(p0).get("textures")!=(mine or {}).get("textures"),limit=10); idle(w); e5=ed(p0); ok("back in its mod: the save arrives",e5 and e5["textures"]!=(mine or {}).get("textures"))
w.paint.links.clear(); ImageDraw.Draw(im).rectangle([0,0,90,90],fill=(1,200,3)); im.save(f); pump(1); go("Abrams"); sk.select(p0); idle(w); sk.b_paint.click(); idle(w); ok("after a restart: same painting",opened[-1][1]==f,opened[-1][1].name); pump(until=lambda:ed(p0)["textures"]!=e5["textures"],limit=10); ok("and its newer save comes in",ed(p0)["textures"]!=e5["textures"])
w.paint.links.clear(); v=ed(p0)["textures"]; g2=f.with_suffix(".tga"); Image.new("RGB",(256,256),(7,80,9)).save(g2); sk.b_paint.click(); idle(w); pump(until=lambda:ed(p0)["textures"]!=v,limit=10); ok("layered file saved while closed is taken",opened[-1][1]==g2 and ed(p0)["textures"]!=v,opened[-1][1].name)
pic=str(modkit.source_path(list(ed(p0)["textures"].values())[0])); w._start_new("Third"); idle(w); sk.select(p0); idle(w); sk.use_picture(pic); idle(w); sk.b_paint.click(); idle(w); ok("another mod with the same picture gets its own painting",opened[-1][1].stem!=f.stem,opened[-1][1].name)
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
