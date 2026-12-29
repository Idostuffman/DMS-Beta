from base import *
from PySide6.QtWidgets import QPushButton
w=make((1400,860)); idle(w); hz=w.game.hero("Haze"); w.pick_hero(hz["id"]); idle(w)
calls=[]; w.test_in_game=lambda h=None:calls.append(h)
real=w._make_editor
def quiet(*a,**k):
    e=real(*a,**k); (w.editor or e).setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); return e
w._make_editor=quiet
c=next(c for c in w.game.clips(hz) if "melee" in c and w.game and c.endswith(".vnmclip_c")); print(c)
w.edit_clip(hz,c,None); pump(until=lambda:w.editor and w.editor._is_clip(),limit=40); pump(.5); e=w.editor
ok("clip open, button on",e._is_clip() and e.act_test.isEnabled(),[b.text() for b in e.findChildren(QPushButton) if "Test" in b.text()])
e._test_in_game(); pump(.5); idle(w); ok("leads to Haze",calls==["hero_haze"],calls); ok("the clip is in the mod",bool(modkit.find_edit(w.studio.project,"animation",c)))
b=[b for b in e.findChildren(QPushButton) if "Test" in b.text() and b.isVisibleTo(e)]; ok("button text fits",all(x.fontMetrics().horizontalAdvance(x.text())<=x.width() for x in b),[(x.text(),x.width()) for x in b])
tid=next(iter(p2.load_manifest()["taunts"]),None); tid=tid if isinstance(tid,str) else tid.get("id"); w.edit_taunt(tid); pump(1.0); idle(w); print("taunt",e.taunt_id,e._is_clip())
calls.clear(); e._test_in_game(); pump(.5); idle(w); ok("a taunt leads to Abrams with the taunts on",calls==["hero_atlas"] and w.studio.project.get("include_taunts"),(calls,w.studio.project.get("include_taunts")))
shot(e,"t3_editor"); ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
