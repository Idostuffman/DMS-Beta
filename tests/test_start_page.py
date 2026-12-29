"""The start page leads to each page, and the steps tick themselves off"""
from base import *
from app import start_window as sw
w=make((1500,900)); idle(w); st,g=w.studio,w.game; pump(until=lambda:len(w.pics)>40)
modkit.save_project({**modkit.new_project("Old one"),"edits":[]},modkit.PROJECTS/"Old one.json")
s=sw.StartWindow(w); s.show(); pump(.2); shot(s,"start"); ok("twelve goals and the last mods",len(s.cards)==12 and s.recent.count()==1 and s.recent.item(0).text()=="Old one")
s.choose(sw.GOALS[0]); pump(.2); shot(s,"start_heroes"); ok("heroes",s.heroes.count()==46 and s.b_back.isVisible()); s.ed.setText("war"); ok("search",sum(not s.heroes.item(i).isHidden() for i in range(46))==1)
s.go(g.hero("Warden")["id"]); idle(w); G=w.guide; ok("skins page with Warden",w.page=="skins" and w.hero["name"]=="Warden" and not s.isVisible() and G.isVisible() and not G.b_end.isVisible(),G.steps[0].text()); pump(.3)
sk=w.pages["skins"]; sk._done({**modkit.COLOR_DEFAULTS,"hue":120}); idle(w); ok("ticked",G.steps[0].text().startswith("✓") and G.b_end.isVisible()); shot(w,"start_guide"); w.undo(); ok("unticked by undo",not G.b_end.isVisible()); w.redo(); idle(w)
for goal in sw.GOALS[1:]:
    s=sw.StartWindow(w); s.show(); answers[:]=["here"]; s.choose(goal)
    if goal.hero: s.go(g.hero("Haze")["id"])
    idle(w); ok(goal.key,w.page==goal.page and G.isVisible() and not s.isVisible() and (w.hero["name"]=="Haze" or not goal.hero) and G.goal is goal,(w.page,w.hero["name"]))
    for text in goal.steps:  # what the steps call a button is what it says
        import re
        from PySide6.QtWidgets import QAbstractButton
        for q in re.findall('"([^"]+)"',text): ok(f"  {q}",any(q in b.text() for b in w.findChildren(QAbstractButton)))
for d in (w.accessories,w.hud,w.world): d and d.close()
s=sw.StartWindow(w); s.show(); answers[:]=["new"]; s.choose(sw.GOALS[0]); s.go(g.hero("Ivy")["id"]); idle(w); ok("a mod of its own",st.project["name"].startswith("Ivy skin") and not st.edits,st.project["name"])
s=sw.StartWindow(w); s.show(); s.chk.setChecked(False); ok("not at the start",not sw.wanted()); s.chk.setChecked(True); ok("again",sw.wanted()); s._open(s.recent.item(s.recent.count()-1).data(256)); idle(w); ok("opens a mod",not s.isVisible())
G.close_(); ok("steps hidden",not G.isVisible()); ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
