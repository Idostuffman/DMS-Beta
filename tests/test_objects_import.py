from parts_base import *
g=w.game
def pickid(o): w.pick_hero(o["id"]); pump(until=lambda:pv.look and pv.look.hero["id"]==o["id"],limit=25); idle(w); pump(.3); idle(w)
from app.mod_page_base import embed_glb; from tools import asset_catalog
O={o["name"]:o for o in g.objects()}
def box(a): v=np.concatenate([p.v_rest for p in a.primitives]); return sum(len(p.indices)//3 for p in a.primitives), v.min(0).round(1).tolist(), v.max(0).round(1).tolist()
for n in ():
    pickid(O[n]); w.show_page("models"); f=T/(n.replace(" ","_")+".glb"); embed_glb(asset_catalog.extract_asset_glb(O[n]["model"],deadlock_dir=g.dir,log_cb=lambda _s:None),f)
    a=box(pv.look.visible); mo.import_model(str(f)); pump(.2); idle(w); pump(.3); b=box(pv.edited); ok(n+" comes back as it was",a==b,(a,b,mo.lbl_fit.text()[:60]))
print([n for n in O if n.startswith("Patron")]); pickid(O[next(n for n in O if n.startswith("Patron"))]); ok("Patron: far enough away",vp.distance>1500 and vp.farthest>vp.distance,(vp.distance,vp.farthest)); shot(w,"o6_patron")
for _ in range(40): wheel(400,400,-1,Qt.KeyboardModifier.NoModifier)
ok("the wheel goes on",vp.distance==vp.farthest,vp.distance)
pickid(g.hero("Billy")); ok("back to a hero",vp.farthest==550 and vp.distance<540,(vp.distance,vp.farthest))
pickid(O["Trooper (Amber)"]); w.show_page("animations"); pg=w.pages["animations"]; pump(until=lambda:bool(pg.owners),limit=30); idle(w); c=next(c for c,o in pg.owners.items() if "out_of_combat_run_w" in c and "Trooper (Sapphire)" in o and "Trooper (Amber)" in o); pg.select(c) if hasattr(pg,"select") else None; pump(.3); idle(w); ok("shared trooper animation is told","Sapphire" in pg.lbl_note.text(),pg.lbl_note.text()); shot(w,"o6_note")
end()
