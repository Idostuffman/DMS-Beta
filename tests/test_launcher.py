"""Runs the real launcher file; only the project folder is redirected and the window kept off the screen."""
from base import *
import importlib.machinery, importlib.util
from PySide6.QtCore import QTimer
import PySide6.QtWidgets as qw
for a in (["x"],["x","--editor"]):
    sys.argv=a; l=importlib.machinery.SourceFileLoader("launcher",str(R/"DeadlockTauntStudio.pyw")); m=importlib.util.module_from_spec(importlib.util.spec_from_loader("launcher",l)); l.exec_module(m); m.LOCK=S/"studio.lock"
    m.QApplication=type("A",(),{"__new__":lambda c,*_:app}); 
    from app import main_window as old
    for c in (mw.ModWindow,old.MainWindow):
        c.show=lambda self:(self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True),qw.QWidget.show(self))[1]
    seen=[]; QTimer.singleShot(5000,lambda:(seen.extend(type(x).__name__ for x in app.topLevelWidgets() if x.isVisible()),app.quit()))
    rc=m.launch_desktop_app(); ok("launcher "+" ".join(a[1:]),rc==0 and app.applicationName()=="Deadlock Modding Studio" and ("MainWindow" if len(a)>1 else "ModWindow") in seen,seen)
print("errors",errors); os._exit(0)
