"""Taunts for other heroes in the window: the page, choosing heroes, the Cosmetic key, the wheel's settings and the Animation Editor."""
from base import *
import copy
from app import main_window as M, scene_graph as sg, taunts as TA
from app.dialogs import taunt_heroes_dialog as HD, taunt_wheel_dialog as WD
from tools import taunt_heroes as TH
B=QMessageBox.StandardButton; said=[]; QMessageBox.question=lambda *a,**k:(said.append(a[2]),B.Yes)[1]; QMessageBox.information=lambda *a,**k:said.append(a[2]); QMessageBox.warning=lambda *a,**k:said.append(a[2])
w=make((1400,860)); idle(w); pv,st,ta,g=w.preview,w.studio,w.pages["taunts"],w.game; ID=lambda n:g.hero(n)["id"]; T_=lambda tid:next(t for t in p2.load_manifest()["taunts"] if t["id"]==tid)
def go(h): w.heroes.select(ID(h)); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
def click(i): ta.list.setCurrentRow(i); ta._watch()
go("Haze"); w.show_page("taunts"); idle(w); ok("the page tells for whom",[ta.list.item(i).text().split("\n")[1] for i in range(2)]==["For Abrams"]*2 and all(ta.list.item(i).icon().isNull() for i in range(2)),ta.list.item(0).text())
ta.list.setCurrentRow(0); ok("the key waits for a taunt of hers",not ta.b_key.isEnabled() and ta.b_heroes.isEnabled(),ta.b_key.toolTip())
# choosing heroes
seen={}; do=[lambda d:None]; real=HD.TauntHeroesDialog.exec
def run(d): seen.update(all=d.chk_all.isChecked(),baba=(d.boxes[ID("Baba")].isEnabled(),d.boxes[ID("Baba")].toolTip()),n=len(d.boxes),pics=sum(not b.icon().isNull() for b in d.boxes.values())); do[0](d); return d.b_ok.isEnabled() and (d._ok(),1)[1]
HD.TauntHeroesDialog.exec=run; do[0]=lambda d:(d.boxes[ID("Haze")].click(),d.boxes[ID("Billy")].click()); ta._choose_heroes(); idle(w)
ok("three heroes",T_("laugh")["heroes"]==[h["id"] for h in g.heroes() if h["name"] in("Abrams","Haze","Billy")] and "For Abrams, Billy and Haze" in ta.list.item(0).text(),ta.list.item(0).text()); ok("Baba is grey and says why",seen["baba"][0] is False and "another way" in seen["baba"][1] and seen["n"]==len(g.heroes()) and seen["pics"]>30,seen)
ok("the star is hers now",not ta.list.item(0).icon().isNull() and ta.b_key.isEnabled())
do[0]=lambda d:(d.chk_all.click(),d.chk_all.click()) if d.chk_all.isChecked() else d.chk_all.click(); ta.list.setCurrentRow(1); ta._choose_heroes(); ok("all heroes",T_("kazotsky")["heroes"]=="all" and "For all heroes except Baba" in ta.list.item(1).text(),ta.list.item(1).text())
none=[]; do[0]=lambda d:(d.chk_all.click(),none.append(d.b_ok.isEnabled())); ta._choose_heroes(); ok("nobody can't be chosen",none==[False] and T_("kazotsky")["heroes"]=="all")
ta._equip(); m=p2.load_manifest(); ok("her own Cosmetic key",m["equipped_by_hero"]=={ID("Haze"):"kazotsky"} and TH.equipped(m)=="laugh" and not ta.list.item(1).icon().isNull() and ta.list.item(0).icon().isNull())
# watching
click(1); pump(until=lambda:pv.title=="Kazotsky Kick",limit=40); idle(w); ok("stays on Haze when it is for all",pv.look.hero["name"]=="Haze" and pv.motion.count==337,(pv.look.hero["name"],pv.motion and pv.motion.count)); shot(w,"tw_haze")
go("Viscous"); click(1); pump(until=lambda:pv.title=="Kazotsky Kick",limit=40); idle(w); ok("and on Viscous",pv.look.hero["name"]=="Viscous"); shot(w,"tw_viscous")
click(0); pump(until=lambda:pv.look and pv.look.hero["name"]=="Abrams" and pv.title,limit=60); idle(w); ok("one that is not for him goes to the first who has it",pv.look.hero["name"]=="Abrams" and pv.title=="Laughing Taunt")
# who is tested
st.project["include_taunts"]=True; st.touch("taunts"); idle(w); go("Haze"); ok("the test plays who is on screen",w.test_hero()["name"]=="Haze"); do[0]=lambda d:(d.chk_all.click(),d.boxes[ID("Lash")].click()); ta.list.setCurrentRow(1); w.show_page("taunts"); ta.list.setCurrentRow(1); ta._choose_heroes(); go("Mina"); pump(.2); ok("else the first with a taunt","Abrams" in w.b_test.text(),w.b_test.text())
# the wheel's settings for Haze
go("Haze"); d=WD.TauntWheelDialog(p2.load_manifest(),None,None,None,ta,"",ta._me(),None); ok("the wheel's settings are for Haze",any("Haze plays the one with a star" in x.text() for x in d.findChildren(WD.QLabel)) and "Play as one of these heroes: Abrams, Billy, Haze and Lash" in d.lbl_how.text(),d.lbl_how.text()[:120])
d.list_taunts.setCurrentRow(1); said.clear(); d._equip(); ok("a taunt that is not hers",said and "not for Haze" in said[0],said); d.list_taunts.setCurrentRow(0); d._equip(); ok("one that is",TH.equipped(p2.load_manifest(),ID("Haze"))=="laugh")
class Tf2:
    def __init__(s,*a,**k): s.result_taunt={"id":"new","title":"New","source_type":"tf2_mdl","tf2_anim":"x"}
    exec=lambda s:1
WD.TF2BrowserDialog=Tf2; d._add_tf2(); t=T_("new"); ok("an added one is hers",t["hero"]==ID("Haze")==t["heroes"][0] and len(t["heroes"])==1); d.hero=g.hero("Baba"); said.clear(); d._add_tf2(); ok("Baba can't have one from Team Fortress 2",said and T_("new_2")["hero"]=="hero_atlas",said); d.close()
m=p2.load_manifest(); m["taunts"]=m["taunts"][:2]; m["taunts"][0]["heroes"]=[ID("Abrams"),ID("Billy")]; p2.save_manifest(m)
# the Animation Editor
haze=g.hero("Haze"); w._make_editor(); E=w.editor; E.show(); E.resize(1400,860); E.manifest=p2.load_manifest(); idle(w); ta.refresh(); ta.list.setCurrentRow(0); ta._edit(); ok("opens on Abrams",E.taunt_id=="laugh" and E.scene.get_active_hero().name=="Abrams")
def switch(h): E._on_switch_hero_requested(g.hero(h)["model"],h); pump(until=lambda:E.scene.get_active_hero().name==h,limit=60)
switch("Haze"); E._set_frame(0); E._begin_edit("x"); E.scene.get_active_hero().tracks["bones"]["arm_upper_R"]=[{"frame":0,"r":[0.,0.,0.]},{"frame":20,"r":[0.,40.,30.]}]; E._changed(); E._end_edit()
asked.clear(); answers[:]=[""]; ok("stopped at the question",not E._save_taunt() and len(asked)==1 and [k for k,_l in asked[0][2]]==["too","only","new"] and T_("laugh")["source_type"]=="tf2_mdl",asked); answers[:]=["too"]; ok("for Haze too",E._save_taunt() and T_("laugh")["hero"]==ID("Haze") and T_("laugh")["heroes"]==[ID("Abrams"),ID("Billy"),ID("Haze")] and T_("laugh")["source_type"]=="studio_3d",T_("laugh")["heroes"])
asked.clear(); ok("no question the next time",E._save_taunt() and not asked and not [x for x in said if "Abrams Only" in x])
calls=[]; w.test_in_game=lambda h=None:calls.append(h); E._test_in_game(); pump(.3); ok("the test starts with Haze",calls==[ID("Haze")],calls); m=p2.load_manifest(); m["taunts"][0]["heroes"]=[ID("Billy")]; p2.save_manifest(m); calls.clear(); E._test_in_game(); pump(.3); ok("or with who has it",calls==[ID("Billy")],calls)
E._start_scene(sg.create_empty_scene(),None); w.edit_taunt("laugh"); ok("comes back on Haze",E.scene.get_active_hero().name=="Haze" and "arm_upper_R" in E.scene.get_active_hero().tracks["bones"])
m=p2.load_manifest(); m["taunts"][1].update(hero=ID("Lash"),heroes=[ID("Lash")]); p2.save_manifest(m); E.manifest=m; w.edit_taunt("kazotsky"); h=E.scene.get_active_hero(); ok("one from Team Fortress 2 opens on its hero",h.name=="Lash" and len(h.tracks["bones"])>15 and E.scene.total_frames()==336,(h.name,len(h.tracks["bones"]),E.scene.total_frames())); ok("and is saved for him",E._save_taunt() and T_("kazotsky")["heroes"]==[ID("Lash")])
WD.QInputDialog.getText=lambda *a,**k:("Lash dance",True); d=WD.TauntWheelDialog(p2.load_manifest(),E.scene,E.scene.get_active_hero(),E.loaded_assets[h.asset_vpk_path],E,"",E.player(),E.player()); d._add_from_scene(); ok("the scene goes on the wheel for him",T_("lash_dance")["hero"]==ID("Lash")); 
d.scene_hero=None; said.clear(); d._add_from_scene(); ok("somebody who can't be played",said and "heroes you can play" in said[0],said); d.close()
# watched on somebody else than the one it was made on
go("Billy"); w.show_page("taunts"); ta.refresh(); click(0); pump(until=lambda:pv.title=="Laughing Taunt",limit=40); idle(w); ok("Haze's moves on Billy",pv.look.hero["name"]=="Billy" and pv.motion.count>3 and pv.playing); shot(w,"tw_billy")
E.close(); w.close(); ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0 if not n_ok[1] else 1)
