"""Animation window: list, click to play, versions from other mods, edit in the editor and back"""
from base import *
import numpy as np
from where import need_mods; need_mods(3)
w=make((1500,900)); idle(w); pv,st,an=w.preview,w.studio,w.pages["animations"]
def go(h): w.heroes.select(w.game.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
def ed(p): return modkit.find_edit(st.project,"animation",p)
go("Yamato"); w.show_page("animations"); pump(until=lambda:an.clips and an.mods,limit=60); idle(w)
names=[an.list.item(i).text() for i in range(an.list.count())]; heads=[n for n,p in zip(names,an.list.paths()) if not p]; print("   ",heads)
ok("grouped list with every animation",len(heads)>6 and len([p for p in an.list.paths() if p])==len(an.clips),len(an.clips))
ok("mods' animations on top",heads[0].startswith("Changed by other mods") and heads[0].endswith("(3)"),names[1])
c=next(p for p in an.list.paths() if p.endswith("melee_hit.vnmclip_c")); an.select(c); idle(w); pump(until=lambda:pv.clip==c,limit=30); pump(.4)
ok("plays the installed mod's version",pv.playing and "pak02" in an.cmb_version.currentText(),an.cmb_version.currentText()); mod=pv.motion; ok("three mods and the game",an.cmb_version.count()==4,[an.cmb_version.itemText(i) for i in range(an.cmb_version.count())]); shot(w,"c_mod")
an.cmb_version.setCurrentIndex(3); an._version_picked(); idle(w); pump(.4); ok("game's own differs",pv.motion is not mod and np.abs(pv.motion.pos[5]-mod.pos[5]).max()>1); shot(w,"c_game"); ok("no take button for the game's own",an.b_take.isHidden())
an.cmb_version.setCurrentIndex(0); an._version_picked(); idle(w); an.b_take.click(); idle(w); pump(.3)
ok("mod version into my mod",bool(ed(c)) and ed(c)["clip"].endswith(".vnmclip_c") and an.version()=="mine" and "pak02" in core.edit_detail(ed(c)),an.lbl.text()); ok("warns that pak02 goes first","Turn that mod off" in an.lbl_note.text(),an.lbl_note.text())
ok("list moved it to my changes",an.list.item(0).text().startswith("Changed in your mod") and an.list.path()==c); shot(w,"c_taken")
b=modkit.build_edit(w.game,ed(c),lambda s:None); ok("built byte for byte",b[c]==modkit.read_vpk(__import__("pathlib").Path(an.mods[0]["file"]))[c])
an._undo(); idle(w); ok("reset",ed(c) is None and an.version()!="mine")
# edit the mod's version
E=lambda:w.editor
t=time.time(); an.b_edit.click(); pump(until=lambda:w.editor is not None and w.editor.scene.get_active_hero().base,limit=60); idle(w); e=E(); e.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); print(f"    opened in {time.time()-t:.1f} s")
h=e.scene.get_active_hero(); ok("mod version opened as keys",h.base["src"]["clip"] and len(h.tracks["bones"])>30 and e.scene.name=="Yamato: Melee hit",e.scene.name)
e.resize(1500,900); e.refresh(); pump(.6); e.grab().save(str(S/"c_editor.png")); ok("button for the mod",e.act_clip.isVisible() and not e.act_wheel.isVisible()); ok("nothing unsaved yet",e.rev==e._saved_rev)
fr=[]
for i in range(0,e.scene.total_frames()+1,3): a=time.time(); e._set_frame(i); fr.append(time.time()-a)
print("    refresh",round(max(fr)*1000),"ms")
e._set_frame(4); e._apply_values(h.uid,{"bone:head":[0.0,40.0,0.0]}); ok("editing works",e.rev!=e._saved_rev)
r=e._save_scene(); idle(w); ok("Ctrl+S puts it into the mod",r and ed(c)["taunt"]["base"] and ed(c)["scene"] and e.rev==e._saved_rev); pump(.5); ok("window plays the edit",pv.clip==c and an.version()=="mine",an.lbl.text()); shot(w,"c_mine")
k=len(ed(c)["scene"]["objects"]); e._new_scene(); ok("taunt button is back",(e.refresh(),e.act_wheel.isVisible())[1]); an._edit(); idle(w); h=e.scene.get_active_hero(); ok("goes on with the same keys",any(abs(x["r"][1]-40)<.01 and x["frame"]==4 for x in h.tracks["bones"]["head"]))
# scene file with a clip, undo, hero switch
f=T/"clip.dts"; e.scene.save_to_file(f); from app.scene_graph import SceneDocument
for a in e.loaded_assets.values(): a.bases.clear()
e._start_scene(SceneDocument.load_from_file(f),f); o=e.scene.get_active_hero(); ok("scene file finds its animation",o.base_key() in e.loaded_assets[o.asset_vpk_path].bases)
st.save(); p2_=modkit.load_project(st.path); ok("project keeps it",modkit.find_edit(p2_,"animation",c)["taunt"]["base"]["src"]["clip"])
w.undo(); ok("undo",ed(c) is None); w.redo(); ok("redo",bool(ed(c)))
# TF2/own taunt then edit that one too
go("Abrams"); w.show_page("animations"); pump(until=lambda:an.clips); idle(w); c2=next(x for x in an.clips if x.endswith("hideout_stand_idle.vnmclip_c")); an.select(c2); idle(w); an._use_taunt(p1.load_manifest()["taunts"][1]); idle(w); ok("replaced by a taunt",bool(ed(c2))); an.chk_hide.setChecked(True)
an._edit(); idle(w); h=e.scene.get_active_hero(); ok("a replaced one opens too",h.name=="Abrams" and h.base["src"]["taunt"],e.scene.name); e.refresh(); pump(.4); e.grab().save(str(S/"c_editor2.png")); e._apply_values(h.uid,{"pelvis_pos":[0,0,-6]}); e._send_clip(); idle(w); ok("and goes back",ed(c2)["taunt"].get("base") and not errors)
pg=w.page; w._part_clicked(pv.look.used[0]); ok("clicking the hero stays here",w.page==pg)
an.cmb_group.setCurrentText("Running"); pump(.1); ok("filter",0<len(an.list.paths())<90 and all(core.clip_group(p)=="Running" for p in an.list.paths() if p),an.list.count()); an.cmb_group.setCurrentIndex(0); an.search.setText("melee"); pump(.4); ok("search",len(an.list.paths())>5); an.search.setText("")
pv.compare.setCurrent("original",True); pump(.2); an.select(c2); idle(w); pump(.3); print("   ",an.version()); pv.compare.setCurrent("edited",True); pump(.3); idle(w); ok("Original / Edited switch",an.version()=="mine"); shot(w,"c_abrams")
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
