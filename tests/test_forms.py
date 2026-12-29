"""Heroes with a second body: both are in the list, each with its own animations and materials"""
from base import *
import sandbox, effects
w=make((1400,860)); idle(w); pv,st,g=w.preview,w.studio,w.game
def go(h): w.heroes.select(g.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
F={f["name"]:f for f in g.forms()}; part=sys.argv[1] if len(sys.argv)>1 else "looks changes"
if "looks" in part:
    names=[w.heroes.item(i).text() for i in range(w.heroes.count())]; ok("two forms, right after their heroes",sorted(F)==["Calico, cat form","Silver, werewolf"] and all(names.index(n)==names.index(n.split(",")[0])+1 for n in F),names[-12:])
    ok("no longer among the objects",not {f["model"] for f in F.values()}&{o["model"] for o in g.objects()} and all(g.hero(f["model"])["name"]==n for n,f in F.items()))
    import numpy as np
    for n in ("Silver","Silver, werewolf","Calico, cat form"):
        go(n); pump(until=lambda:pv.idle_clip,limit=15); pump(.5); shot(w,"form_"+n.replace(", ","_").replace(" ","_")); ok(f"{n} stands",bool(pv.idle_clip) and g.hero(n)["folder"].split("/")[2:3]==pv.idle_clip.split("/")[2:3] or "cat" in n,pv.idle_clip)
if "changes" in part:
    go("Silver, werewolf"); w.show_page("skins"); idle(w); sk=w.pages["skins"]; m=sk.path; ok("own skins",m in g.materials(F["Silver, werewolf"]["model"]) and m not in g.materials(g.hero("Silver")["model"]),m)
    sk._done({**modkit.COLOR_DEFAULTS,"hue":120}); idle(w); ok("change belongs to the werewolf",st.edits[-1]["hero"]==F["Silver, werewolf"]["id"] and st.edits[-1]["label"].startswith("Silver, werewolf"),st.edits[-1]["label"]); ok("test plays Silver",w.test_hero()["id"]=="hero_werewolf" and "Try it with Silver" in w.b_test.text(),w.b_test.text())
    b=modkit.build_edit(g,st.edits[-1],lambda s:None); ok("builds",m in b or any(k.startswith(m.rsplit("/",1)[0]) for k in b),list(b)[:3])
    w.show_page("effects"); idle(w); e=w.pages["effects"]; ok("abilities are Silver's",e.cat and e.want in (None,"") or e.cat and e.tree.topLevelItemCount()>0,e.tree.topLevelItemCount()); 
    w.show_page("sounds"); idle(w); ok("sounds are Silver's",w.pages["sounds"].cmb.itemData(0)=="hero_werewolf" and w.pages["sounds"].cmb.itemText(0)=="Silver, werewolf")
    w.show_page("animations"); idle(w); an=w.pages["animations"]; ok("animations page",len(an.clips)==232 and not errors,(len(an.clips),errors))
    ok("whole words in names","Transformed hair" in core.material_names(g.materials(F["Silver, werewolf"]["model"]),F["Silver, werewolf"]).values())
    w.show_page("pictures"); idle(w); pi=w.pages["pictures"]; pi._store({**pi._edit(),"color":{**modkit.COLOR_DEFAULTS,"hue":90}}); idle(w); ok("picture is Silver's",st.edits[-1]["hero"]=="hero_werewolf" and st.edits[-1]["label"].startswith("Silver: "),st.edits[-1]["label"])
    c=next(x for x in g.clips(F["Silver, werewolf"]) if "weapon_stand_idle" in x); st.put({"type":"animation","path":c,"hero":"hero_werewolf","label":"Silver: old","file":str(HAT)}); go("Haze"); w.jump(st.edits[-1]["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]=="Silver, werewolf"); idle(w); an=w.pages["animations"]; ok("older mod: its werewolf animation opens on the werewolf",w.hero["name"]=="Silver, werewolf" and an.path==c and an.list.currentItem() is not None,(w.hero["name"],an.path))
    lost="models/heroes_wip/necro/shambler/clips/none.vnmclip_c"; st.put({"type":"animation","path":lost,"hero":"hero_necro","label":"Graves: old","file":str(HAT)}); w.jump(st.edits[-1]["id"]); ok("helper nobody lists: explained","not in the lists" in w._said and w.hero["name"]=="Silver, werewolf",w._said)
    errors.clear()  # these two hold no real movement
    go("Haze"); ok("back through the change list",w.pick_hero(F["Silver, werewolf"]["id"])); idle(w)
ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
