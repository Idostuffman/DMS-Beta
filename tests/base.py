"""Starts the window with everything it writes redirected away from the user's files."""
import os, sys, time, shutil, traceback
sys.dont_write_bytecode=True
from pathlib import Path
from where import R,S,HAT; T=S/("run"+"_".join(["",*sys.argv[1:3]]))
os.chdir(R); sys.path[:0]=[str(R),str(R/"tools")]
shutil.rmtree(T,ignore_errors=True); T.mkdir()
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QWidget
from PySide6.QtCore import Qt, QPoint, QPointF, QEvent
f=QSurfaceFormat();f.setDepthBufferSize(24);f.setSamples(4);f.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile);QSurfaceFormat.setDefaultFormat(f)
app=QApplication([])
import modkit, taunt_studio_pipeline as p1
from tools import taunt_studio_pipeline as p2
shutil.copy2(R/"taunts_manifest.json",T/"manifest.json")
for p in(p1,p2): p.MANIFEST_PATH=T/"manifest.json"
_m=p2.load_manifest(); _m.get("paths",{}).pop("paint_exe",None); _m["taunts"]=p2.default_manifest()["taunts"]; _m.pop("equipped",None); p2.save_manifest(_m)  # the tests choose their own
modkit.PROJECTS=T/"projects"; modkit.IMPORTS=T/"imports"; modkit.build_mod.DIST_DIR=T/"dist"
def forbidden(*a,**k): raise AssertionError("forbidden call")
def binned(files):  # never the user's recycle bin
    for f in files: shutil.rmtree(f) if f.is_dir() else f.unlink(missing_ok=True)
modkit.to_bin=binned
import dmm
DMM=dmm.installed; dmm.installed=lambda:None  # as on a computer without Deadlock Mod Manager; test_dmm.py has the other one
def known(*ids):
    """Projects with these ids are on this computer, so mods made from them are the user's own."""
    modkit.PROJECTS.mkdir(parents=True,exist_ok=True)
    for i in ids: (modkit.PROJECTS/f"known {i}.json").write_text('{"id":"%s","name":"%s","edits":[]}'%(i,i))
GENUINE={k:getattr(modkit,k) for k in("install","uninstall","taunts_installed","tidy_cache")}  # for the tests with a made-up game folder
modkit.tidy_cache=lambda *a,**k:(0,0)  # the tests leave the working files alone
modkit.taunts_installed=lambda g,*_:False; modkit.install=modkit.uninstall=forbidden; p1.build_mod_from_manifest=p2.build_mod_from_manifest=p1.install_to_deadlock=p2.install_to_deadlock=forbidden
from app.theme import APP_QSS
app.setStyleSheet(APP_QSS)
from app import mod_core as core, mod_window as mw, recovery
_make_editor=mw.ModWindow._make_editor
def _hidden_editor(self): _make_editor(self); self.editor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True)
mw.ModWindow._make_editor=_hidden_editor
recovery.FOLDER=T/"recovery"
core.LAST_PROJECT=T/"last.txt"
from app import mode, tour
mode._FILE=T/"mode.txt"; tour._FILE=T/"tour_seen.txt"; tour._remember(); mode.choose(False,keep=False)  # with everything shown; test_simple.py has Simple
from app import setup_window
setup_window.remember([])  # the setup is through; test_setup.py has its own
from app import help_window
help_window.start(app)  # its button is on every window, as in the studio
from app import games_window
games_window.remember(asked=True)  # test_games.py has its own
def _open_setup(self): self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); QDialog.open(self)
setup_window.SetupWindow.open=_open_setup
real_exec=QMessageBox.exec
QMessageBox.exec=lambda self,*a:(print('   [dialog, answered with Cancel]',self.text()[:120]),0)[1]  # never on the user's screen
errors=[]; asked=[]; answers=[]; told=[]
core.show_error=lambda _p,e:(errors.append(e),print("   [error shown]",str(e)[:160].replace("\n"," / ")), None if isinstance(e,RuntimeError) else traceback.print_exception(e))
def ask(_p,title,text,options): asked.append((title,text,options)); return answers.pop(0) if answers else ""
core.ask=ask; core.tell=lambda _p,t,x: told.append((t,x))
stall=[0.0]
def pump(sec=0.0,until=None,limit=60.0):
    """Runs the event loop; remembers the longest time one round took."""
    t0=time.time()
    while True:
        a=time.time(); app.processEvents(); stall[0]=max(stall[0],time.time()-a)
        if until is not None and until(): return True
        if until is None and time.time()-t0>sec: return True
        if time.time()-t0>limit: print("   TIMEOUT waiting"); return False
        time.sleep(0.003)
def idle(w,limit=90):
    pump(0.05); return pump(until=lambda: not w.jobs._busy and not any(not(isinstance(k,tuple) and k[0]!="tex") and k not in("scan","save kinds","clip owners","tf2 rest") for k in w.jobs._current),limit=limit)
def make(size=(1280,720)):
    w=mw.ModWindow(); w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); w.resize(*size); w.show(); w.pages["animations"].chk_all.setChecked(True); return w
def shot(w,n): pump(0.15); w.grab().save(str(S/f"{n}.png"))
_stop=os._exit
def _end(code):
    """Work that still runs in the background is let go first: Windows sometimes takes a hard stop in the middle of it for a crash."""
    t0=time.time()
    for w in app.topLevelWidgets():
        for n in ("_pool","_light","_idle") if isinstance(getattr(w,"jobs",None),core.Jobs) else ():
            p=getattr(w.jobs,n); p.shutdown(wait=False,cancel_futures=True)
            for t in list(p._threads): t.join(max(0,3-(time.time()-t0)))
    sys.stdout.flush(); _stop(code)
os._exit=_end
n_ok=[0,0]
def ok(name,c,extra=""): n_ok[0 if c else 1]+=1; print("PASS" if c else "FAIL",name,extra,flush=True)
