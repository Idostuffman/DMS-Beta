"""Finds text that does not fit: every page, every hero name, the editor and its panels. cut.py W H"""
from base import *
from app import full_text
from PySide6.QtWidgets import *; from PySide6.QtGui import QFontMetrics
seen=set(); rows=[0,0]
def rep(where,kind,t,need,have):
    k=(where,kind,t)
    if k not in seen: seen.add(k); print("CUT",where,"|",kind,"|",repr(t[:90]),need,">",have)
def audit(root,where):
    pump(.15)
    for x in root.findChildren(QWidget):
        if not x.isVisibleTo(root) or x.width()<2: continue
        q=x; scr=False
        while q is not root and q.parentWidget():
            scr=scr or isinstance(q.parentWidget(),QAbstractScrollArea); q=q.parentWidget()
        if not scr and isinstance(x,(QPushButton,QToolButton,QLabel,QComboBox,QCheckBox,QLineEdit)):
            r=x.mapTo(root,QPoint(x.width(),0)).x()
            if r>root.width()+1: rep(where,'outside window',type(x).__name__+x.toolTip()[:30],r,root.width())
        if isinstance(x,(QPushButton,QCheckBox,QToolButton)) and x.text():
            n=x.minimumSizeHint().width() if isinstance(x,QToolButton) else x.sizeHint().width()
            if n>x.width()+1: rep(where,type(x).__name__,x.text(),n,x.width())
        elif isinstance(x,QLabel) and x.text():
            if x.wordWrap():
                n=x.heightForWidth(x.width())
                if n>x.height()+2: rep(where,"QLabel wrap height",x.text(),n,x.height())
            elif x.sizeHint().width()>x.width()+1: rep(where,"QLabel",x.text(),x.sizeHint().width(),x.width())
        elif isinstance(x,QComboBox):
            n=x.fontMetrics().horizontalAdvance(x.currentText()); o=QStyleOptionComboBox(); x.initStyleOption(o); h=x.style().subControlRect(QStyle.CC_ComboBox,o,QStyle.SC_ComboBoxEditField,x).width()
            if isinstance(x,full_text.FitCombo): n=QFontMetrics(full_text.squeezed(x.font(),x.currentText(),h-6)).horizontalAdvance(x.currentText())  # it writes smaller when needed
            if n>h: rep(where,"QComboBox",x.currentText(),n,h)
        elif isinstance(x,QLineEdit) and not x.text() and x.placeholderText():
            n=x.fontMetrics().horizontalAdvance(x.placeholderText()); 
            if n>x.width()-10: rep(where,"placeholder",x.placeholderText(),n,x.width()-10)
        elif isinstance(x,QTabBar):
            for i in range(x.count()):
                if x.tabSizeHint(i).width()>x.tabRect(i).width()+1 or x.tabRect(i).right()>x.width(): rep(where,"tab",x.tabText(i),x.tabSizeHint(i).width(),x.tabRect(i).width())
        elif isinstance(x,QAbstractItemView) and x.model():
            m=x.model(); todo=[x.rootIndex()]; c=0
            while todo and c<4000:
                p=todo.pop()
                for r in range(min(m.rowCount(p),1500)):
                    for col in range(m.columnCount(p) if isinstance(x,(QTreeView,QTableView)) else 1):
                        i=m.index(r,col,p); c+=1
                        t=i.data(); rc=x.visualRect(i)
                        if t and rc.width()>0:
                            fm=QFontMetrics(i.data(Qt.FontRole) or x.font()); ic=(x.iconSize().width()+8 if i.data(Qt.DecorationRole) else 0)+(22 if i.data(Qt.CheckStateRole) is not None else 0); wd=rc.width()-ic-8
                            b=fm.boundingRect(0,0,wd,9999,int(Qt.TextWordWrap),str(t).replace("_","_\u200b").replace("/","/\u200b").replace(".",".\u200b").replace("-","-\u200b"))
                            rows[0]+=1; rows[1]+=b.height()>fm.height()*1.5
                            if b.height()>rc.height()+1 or b.width()>wd+3: rep(where,type(x).__name__+f" col{col}",str(t),(b.width(),b.height()),(wd,rc.height()))
                    if isinstance(x,QTreeView) and x.isExpanded(m.index(r,0,p)): todo.append(m.index(r,0,p))
W,H=int(sys.argv[1]),int(sys.argv[2]); w=make((W,H)); pump(until=lambda:w.preview.look is not None); idle(w)
print("minimum",w.minimumSizeHint().toTuple(),"font",app.font().family(),app.font().pointSizeF())
part=sys.argv[3]
mm=p2.load_manifest(); HS=[h["id"] for h in w.game.heroes()]; mm["taunts"][0]["heroes"]=HS; mm["taunts"][1]["heroes"]="all"; p2.save_manifest(mm)  # the longest text there is
if part=="pages":
  for k,pg in w.pages.items():
      w.show_page(k); idle(w); audit(w,k)
      for v in pg.findChildren(QAbstractItemView):
          if v.model() and v.model().rowCount() and v.isVisibleTo(w):
              i=v.model().index(min(2,v.model().rowCount()-1),0)
              if v.model().rowCount(i): i=v.model().index(0,0,i)
              v.setCurrentIndex(i); idle(w); audit(w,k+" picked")
      shot(w,f"cut_{k}_{W}")

if part=="sounds":
    w.show_page("sounds"); sp=w.pages["sounds"]; pump(until=lambda:sp.cat); idle(w)
    for hero in ("Abrams","Mina","The Doorman"):
        w.heroes.select(w.game.hero(hero)["id"]); idle(w); t=sp.tree
        for g in range(t.topLevelItemCount()):
            it=t.topLevelItem(g); it.setExpanded(True)
            for j in range(min(3,it.childCount())): it.child(j).setExpanded(True)
        a0=time.time(); pump(.1); print(hero,"layout s",round(time.time()-a0,2)); audit(w,"sounds "+hero)
        g=next(t.topLevelItem(i) for i in range(t.topLevelItemCount()) if "allies" in t.topLevelItem(i).text(0)); t.scrollToItem(g.child(4),QAbstractItemView.ScrollHint.PositionAtTop); shot(w,"cut_voice_"+hero.replace(" ",""))
if part=="heroes":
    for i,h in enumerate(w.game.heroes()[::5]):
        w.heroes.select(h["id"]); idle(w)
        for k in ("skins","models","animations"): w.show_page(k); idle(w); audit(w,h["name"]+" "+k)
    w.heroes.select(w.game.hero("Yamato")["id"]); idle(w); w.show_page("animations"); an=w.pages["animations"]; idle(w); pump(1); idle(w)
    c=next(x for x in an.clips if x.endswith("melee_dash.vnmclip_c")); an.select(c); idle(w)
    for i in range(an.cmb_version.count()): an.cmb_version.setCurrentIndex(i); idle(w); audit(w,"Yamato version")
    print("versions",[an.cmb_version.itemText(i) for i in range(an.cmb_version.count())]); shot(w,"cut_yamato")
    for x in an.clips[:3]: w.studio.put({"type":"animation","path":x,"file":"C:/some_very_long_animation_file_name_from_a_friend_with_many_words_in_it_final_version_2.fbx"})
    pump(.3); audit(w,"changes"); shot(w,"cut_changes")
if part=="windows":
    for fn,name in((w.open_hud,"hud"),(w.open_world,"world"),(w.open_map_light,"map_light")):
        fn(); d=getattr(w,name); d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.resize(d.minimumSize()); idle(w); audit(d,name)
        for a in d.findChildren(QScrollArea): a.horizontalScrollBar().maximum() and rep(name,"wider than its column","",a.widget().width(),a.viewport().width())
        if name=="map_light":  # the longest it can say
            for how in ("none","ours","old","other","busy"):
                for place in ("sandbox","hideout"): d.state[place]={"state":how,"settings":d.settings[place],"file":r"D:\Games\SteamLibrary\steamapps\common\Deadlock\game\citadel\addons\maps\new_player_basics.vpk"}
                d.why={"hideout":"The sun of the Hideout could not be read. If Steam is updating Deadlock, wait until it is done and try again."}; d._say("The Sandbox is open. Close Deadlock before you change the light again.")
                for place in ("hideout","sandbox"): d.place.setCurrent(place); d._show(); audit(d,name+" "+how+" "+place)
                shot(d,f"cut_map_light_{how}")
            d.stop=object(); d._show(); audit(d,name+" at work"); shot(d,"cut_map_light_work"); d.stop=None
        d.close()
    from app.dialogs.taunt_heroes_dialog import TauntHeroesDialog; from app.dialogs.taunt_wheel_dialog import TauntWheelDialog
    for name,d in (("heroes of a taunt",TauntHeroesDialog(mm["taunts"][0],w.game.heroes(),w.pics,w)),("taunt wheel",TauntWheelDialog(mm,None,None,None,w.pages["taunts"],"",w.game.hero("The Doorman")))):
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show()
        for size in (d.size(),d.minimumSizeHint().expandedTo(d.minimumSize())): d.resize(size); audit(d,name); pump(.1); d.grab().save(str(S/f"cut_{name.replace(' ','_')}_{size.width()}.png"))
        d.close()
    P=w.pages["pictures"]; w.show_page("pictures")
    for i in range(P.cmb.count()): P.show_group(P.cmb.itemText(i)); idle(w); audit(w,"pictures "+P.cmb.itemText(i))
if part!="editor": ok("all text fits",rows[0]>0 and not seen,rows); ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
from app.main_window import MainWindow
w._make_editor(); e=w.editor; e.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); e.resize(W,H); e.show(); pump(.5); audit(e,"editor")
for tw in e.findChildren(QTabWidget):
    for i in range(tw.count()): tw.setCurrentIndex(i); audit(e,"editor/"+tw.tabText(i))
shot(e,f"cut_editor_{W}")
from app.dialogs.settings_dialog import SettingsDialog
from app import help_window as hw
from tools import help_book
q=hw.HelpWindow(w); q.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); q.resize(min(W-40,900),min(H-60,640)); q.begin("skins")
for kind,ids in (("page",list(help_book.pages())),("problem",list(help_book.problems())),("word",[x["word"] for x in help_book.words()][:3])):
    for i in ids: q._jump(kind,i); kind=="problem" and pump(until=lambda: not q.waiting,limit=30); audit(q,f"help/{kind}/{i}")
q.close()
d=SettingsDialog(p1.load_manifest(),w); d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); audit(d,"settings")
from app.dialogs.taunt_wheel_dialog import TauntWheelDialog
try: d=TauntWheelDialog(p1.load_manifest(),e.scene,None,None,w); d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); audit(d,"wheel")
except Exception as x: print("wheel:",repr(x))
ok("all text fits",rows[0]>0 and not seen,rows); ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
