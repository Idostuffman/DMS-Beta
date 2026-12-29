"""The help on screen: the button on every window, the right page, the guided way, the report, the buttons that fix, words under the mouse, the build window"""
from base import *
from app import help_window as hw
from tools import doctor, help_book as h
w=make((1400,860)); pump(until=lambda: w.game is not None,limit=60); idle(w)
def go(x,problem=""):
    q=hw.open_help(x,problem); q.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); pump(.1); return q
_show=hw.HelpWindow.show
def _hid(self): self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); _show(self)
hw.HelpWindow.show=_hid
ok("the button is on the main window",w.b_stuck.isVisible() and w.b_stuck.text()=="I'm stuck")
bad=[]
for k in w.pages:
    w.show_page(k); idle(w); q=go(w)
    if q.shown!=("page",k): bad.append((k,q.shown))
ok("it opens at the page that is open",not bad,str(bad)); w.show_page("skins"); w.pages["skins"].b_help.click(); pump(.1); ok("so does the ? of a page",hw._help.shown==("page","skins"))
q=hw._help; q._jump("topic","who_sees"); pump(.1); who_lbls=" ".join(x.text() for x in q.findChildren(hw.QLabel) if x.isVisible()); ok("topic who_sees in help",q.shown==("topic","who_sees") and "Who can see this?" in who_lbls and "only on your own screen" in who_lbls and "Valve's servers" in who_lbls)
q.ed.setText("skirt doesn't move"); pump(.1); ok("the search shows the problem",q.shown==("problem","cloth_still"),str(q.shown))
ok("the checks answer",pump(until=lambda: not q.waiting,limit=30)); steps=h.problems()["cloth_still"]["steps"]
ok("one question at a time",q.at==0 and q.b_yes.isVisible()); q.b_no.click(); pump(.1); ok("No asks the next",q.at==1); q.b_yes.click(); pump(.1); ok("Yes tells what to do",any(x.text()==steps[1]["yes"] for x in q.findChildren(hw.QLabel))); q.b_more.click(); pump(.1)
ok("the end offers the report",any("Still stuck" in x.text() for x in q.findChildren(hw.QLabel) if x.isVisible())); shot(q,"help_problem")
q.report(); pump(.1); t=q.rep.text.toPlainText(); ok("the report is shown first",q.rep.isVisible() and "help report" in t and "What the studio checked" in t and app.clipboard().text()!=t)
import getpass; ok("without the user's name",getpass.getuser().lower() not in t.lower()); shot(q.rep,"help_report"); q.rep.close()
q.ed.setText("qwertz"); pump(.1); ok("nothing found shows all problems",len([1 for i in range(q.list.count()) if q.list.item(i).data(hw.PATH)])==len(h.problems()))
# every problem can be opened and walked to its end
wrong=[]
for p in h.problems():
    q=go(w,p); pump(until=lambda: not q.waiting,limit=40)
    for _ in h.problems()[p]["steps"]: q.b_no.click(); pump(.01)
    if q.waiting or q.at!=len(h.problems()[p]["steps"]): wrong.append(p)
ok("every problem can be walked through",not wrong,str(wrong))
q=go(w,"cloth_still"); pump(until=lambda: not q.waiting,limit=40); hw.ACTIONS["page:models"][1](q); pump(.1); ok("a button leads to the page",w.page=="models" and not q.isVisible())
q=go(w,"wrong_hero"); hw.ACTIONS["name"][1](q); pump(.1); ok("and to the title",w.ed_name.selectedText()==w.ed_name.text() and not q.isVisible())
# the steps on the real buttons
from app import tour
short=[]
for k in w.pages:
    q=go(w) if w.page==k else (w.show_page(k),idle(w),go(w))[2]; b=next(b for b in q.findChildren(hw.QAbstractButton) if b.text()=="Show me"); b.click(); pump(.1)
    if w.tour is None or len(w.tour.points)<(2 if k=="files" else 3): short.append((k,w.tour and len(w.tour.points))); 
    while w.tour:
        r=w.tour._spot(); (r.width()<12 or r.height()<12) and short.append((k,w.tour.at,r)); k in("skins","sounds") and w.tour.at==1 and shot(w,"help_steps_"+k); w.tour.next(); pump(.02)
ok("Show me points at the real buttons of every page",not short,str(short))
# the other windows
from app.dialogs import build_dialog as bd, settings_dialog
s=settings_dialog.SettingsDialog(w.manifest if hasattr(w,"manifest") else p2.load_manifest(),w); s.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); s.setModal(True); s.show(); pump(.1); ok("Settings has the button",s.b_stuck.isVisible()); q=go(s); ok("at its own page, and can be clicked",q.shown==("page","settings") and q.isModal() and q.parent() is s); q.close(); s.close()
def build(job):
    d=bd.BuildDialog("build",{},w,job=job,title="Build"); d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); pump(until=lambda: not d.worker.isRunning(),limit=20); pump(.2); return d
def boom(e):
    def job(log): log("step"); raise e
    return job
d=build(boom(PermissionError(13,"Permission denied","C:/x/y.vpk"))); t=d.console.toPlainText(); ok("a refused file in plain words","doesn't let the studio" in t and "Errno" not in t and d.btn_help.isVisible() and not d.b_stuck.isVisible(),t); d.btn_help.click(); pump(.1); ok("its help",hw._help.shown==("problem","protected"),str(hw._help.shown)); hw._help.close(); shot(d,"help_build"); d.close()
d=build(boom(MemoryError())); t=d.console.toPlainText(); ok("out of memory is not a cancel","ran out of memory" in t and "Cancelled" not in d.lbl_status.text(),t); d.close()
d=build(boom(ValueError("odd"))); t=d.console.toPlainText(); ok("the unknown says so","doesn't know this problem" in t and "odd" in t,t); d.btn_help.click(); pump(.1); ok("its help is the step",hw._help.shown==("page","build")); hw._help.close(); d.close()
d=build(boom(modkit.ModError("Close Deadlock.\nThen again."))); ok("own messages stay as they are","Close Deadlock.\nThen again." in d.console.toPlainText()); d.close()
d=build(lambda log: (log(modkit.LOOK+" The part Skirt has no material."),"ok")[1]); ok("a good build with a point has help too",d.ok and d.btn_help.isVisible()); d.btn_help.click(); pump(.1); ok("about that point",hw._help.shown==("problem","red"),str(hw._help.shown)); hw._help.close(); d.close()
bd.SEEN.clear(); note=modkit.LOOK+" The part Hat has no material."
def quick():
    d=bd.BuildDialog("build",{},w,job=lambda log:(log(note),"ok")[1],title="Build",go_on=True); d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); pump(until=lambda: not d.worker.isRunning(),limit=20); pump(.2); return d
d=quick(); ok("a new point waits to be read",d.isVisible() and d.btn_close.text()=="Go on" and d.btn_help.isVisible()); d.close(); d=quick(); ok("the same one doesn't hold up again",not d.isVisible() and d.ok)
d=build(lambda log:"ok"); ok("a good build needs none",d.ok and not d.btn_help.isVisible()); d.close()
# error boxes
boxes=[]; QMessageBox.exec=lambda self,*a:(boxes.append((self.text(),self.informativeText(),self.detailedText())),0)[1]
hw.error_box(w,"Studio",FileNotFoundError(2,"No such file",str(Path.home()/"x"/"a.png"))); hw.error_box(w,"Studio",ValueError("odd")); hw.error_box(w,"Studio",modkit.ModError("One\nTwo"))
ok("error boxes in plain words","not where it was" in boxes[0][0] and "a.png" in boxes[0][0] and "doesn't know" in boxes[1][1] and boxes[2][:2]==("One","Two"),str(boxes)[:500]); ok("details name nobody",getpass.getuser().lower() not in boxes[0][2].lower())
# the review of 28 December
q=go(w,"not_there"); hw.open_help(q,"red"); pump(.3); ok("help from the help's own error stays",hw._help is not q and hw._help.isVisible() and hw._help.parentWidget() is w and hw._help.shown==("problem","red")); hw._help.close()
class Front(QDialog): pass
f_=Front(w); f_.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); QDialog.open(f_); pump(.1); q=go(w,"cloth_still"); ok("it belongs to the window in front",q.parentWidget() is f_ and q.isModal())
hw.ACTIONS["page:models"][1](q); pump(.2); ok("on the way to the page that window closes",not f_.isVisible() and w.page=="models" and app.activeModalWidget() is None)
f_=Front(w); f_.worker=type("W",(),{"isRunning":lambda s:True})(); f_.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); QDialog.open(f_); q=go(w,"cloth_still"); n0=len(errors); q._do(hw.ACTIONS["page:models"][1]); pump(.1); ok("a running build is never closed",f_.isVisible() and len(errors)==n0+1 and "still making" in str(errors.pop())); q.close(); f_.close()
from app.world_window import WorldWindow
w.open_world(); pump(.3); ok("windows with two columns have the button",w.world.b_stuck.isVisible() and w.world.b_stuck.parentWidget() is w.world); w.world.close()
import inspect; keep=QMessageBox.exec; esc=[]; QMessageBox.exec=lambda self,*a:(esc.append(self.escapeButton() is self.button(QMessageBox.StandardButton.Ok)),0)[1]; hw.error_box(w,"S",modkit.ModError("x")); QMessageBox.exec=keep; ok("Esc closes an error",esc==[True])
lw=bd.LogWindow("D:\\Secret Plans\\x.vmat failed",w); lw._copy(); ok("the copied log is clean",app.clipboard().text()=="<folder>/x.vmat failed",app.clipboard().text())
# words under the mouse
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QToolTip, QLabel
tips=[]; real=QToolTip.showText; hw.QToolTip=type("T",(),{"showText":staticmethod(lambda p,t,o=None:tips.append(t))})
l=QLabel("Save it as VPK",w); ev=lambda: app.sendEvent(l,QHelpEvent(QEvent.Type.ToolTip,QPoint(1,1),QPoint(1,1)))
ev(); ok("Advanced: no explanations",not tips); mode.choose(True,keep=False); ev(); ok("Simple: words are explained",tips and "zip" in tips[-1],str(tips))
ok("no errors",not errors,str(errors)); print(n_ok); os._exit(bool(n_ok[1]))
