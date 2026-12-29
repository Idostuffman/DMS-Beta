"""Every hero the game has released is in the list, also those that still carry the old "in development" mark, and Violet and Baba work on every page"""
from base import *
import re
import effects
w=make(); idle(w); g=w.game
t=g._cli("-i",str(g.loose("scripts/heroes.vdata_c")),"-b","DATA"); blocks={m[1]:m[2] for m in re.finditer(r"(?ms)^\t(hero_\w+) = *\n(.*?)(?=^\t\w+ =|\Z)",t)}
out={k for k,x in blocks.items() if '"EHeroDevState_Release"' in x and "m_bDisabled = true" not in x and k!="hero_base"}
have={h["id"] for h in g.heroes()}
ok("all released heroes are listed",out==have,(len(out),out^have)); ok("each has a name and a card",all(h["name"] and any("_card_" in p for p in h["images"]) for h in g.heroes()))
ok("no practice dummy",not any("dummy" in x for x in have))
for n in ("Violet","Baba"):
    ok(n+" opens",w.pick_hero(g.hero(n)["id"]) and idle(w) and w.preview.look is not None); pump(1.5); shot(w,n.lower())
    ok(n+" has skins",len(w.pages["skins"].names)>3,len(w.pages["skins"].names))
    c=g.clips(g.hero(n)); ok(n+" has animations",len(c)>100,len(c))
    w.show_page("animations"); idle(w); pump(.5); shot(w,n.lower()+"_anim"); w.show_page("skins")
    m=next(iter(g.materials(g.hero(n)["model"]))); f=modkit.build_edit(g,{"id":"a","type":"material","path":m,"hero":g.hero(n)["id"],"label":n,"color":{"hue":90}},lambda s:None); ok(n+"'s skin builds",bool(f),list(f)[:3])
ok("no errors",not errors,errors); w.close(); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(n_ok[1]>0)
