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
W,H=int(sys.argv[1]),int(sys.argv[2]); w=make((W,H)); pump(until=lambda:w.preview.look is not None); idle(w); from pathlib import Path
from app.widgets import CollapsibleSection
hero=sys.argv[3]; w.pick_hero(next(h["id"] for h in w.game.heroes()+w.game.objects() if h["name"]==hero)); pump(until=lambda:w.preview.look and w.preview.look.hero["name"]==hero); idle(w); w.show_page("models"); pump(.3); pn=w.pages["models"].panel; vp=w.preview.vp
s=pn.pieces.all_parts()[0]; k=next(iter(s)); import numpy as np; pn.at=(k,int(np.nonzero(s[k])[0][0])); pn._take(s); idle(w); audit(w,"picked")
from PIL import Image; Image.new("RGB",(64,64),(200,0,0)).save(T/"a very long picture name for a logo.png"); pn.add_picture(str(T/"a very long picture name for a logo.png")); idle(w)
pn.add_model(HAT,True); idle(w)
for c in w.pages["models"].findChildren(CollapsibleSection): c.setExpanded(True)
pn._fill_all(); idle(w); pump(.3); audit(w,"all open"); sb=[x for x in w.pages["models"].findChildren(QScrollArea)]; print("scroll",[(x.verticalScrollBar().maximum(),x.horizontalScrollBar().maximum()) for x in sb]); shot(w,f"cut5_{W}_a")
sb[0].verticalScrollBar().setValue(int(sb[0].verticalScrollBar().maximum()*.45)); shot(w,f"cut5_{W}_b"); sb[0].verticalScrollBar().setValue(int(sb[0].verticalScrollBar().maximum()*.8)); shot(w,f"cut5_{W}_c")
w.show_page("effects"); ef=w.pages["effects"]; pump(until=lambda:ef.cat is not None or w.hero.get("object"),limit=20); idle(w); ef.tree.expandAll(); pump(.3); audit(w,"effects"); shot(w,f"cut5_{W}_fx")
for t in modkit.OBJECT_GROUPS: w.cmb_kind.setCurrentText(t); pump(.1); audit(w.heroes.parentWidget(),t)
ok("all text fits",rows[0]>0 and not seen,rows); ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
