"""Animation Editor: heroes with variants spawn, show and draw correctly"""
import sys,os; sys.argv=[sys.argv[0]]
from pathlib import Path
from where import R,S,HAT; sys.path[:0]=[str(R),str(R/"tools")]; os.chdir(R)
from PySide6.QtWidgets import QApplication; from PySide6.QtCore import Qt; import time
app=QApplication([]); import modkit; from app.main_window import *; from app import main_window as mw
from tools import asset_catalog as ac
from app import recovery; recovery.FOLDER=S/"recovery"
w=mw.MainWindow(); w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen); w.resize(1500,900); w.show()
g=modkit.Game(); vp=next(v for v in vars(w).values() if type(v).__name__.startswith("Viewport")); vp=vp if hasattr(vp,"grabFramebuffer") else next(c for c in vp.children() if hasattr(c,"grabFramebuffer")); out=S/"editor"; out.mkdir(exist_ok=True)
for n in ("Billy","Paradox","Viscous","Rem","Abrams"):
    m=g.hero(n)["model"]; w._on_asset_ready(m,str(ac.extract_asset_glb(m,deadlock_dir=g.dir,log_cb=lambda s:0)),n,"Heroes","","switch_hero")
    t=time.time()
    while time.time()-t<1: app.processEvents()
    a=w.loaded_assets[m]; h=w.scene.get_active_hero(); bad=[p.submesh_key for p in a.primitives if not p.shown and h.submesh_visibility.get(p.submesh_key)]
    vp.grabFramebuffer().save(str(out/f"{n}.png")); print("ok  " if not bad else "FAIL",n,"hidden parts off",sum(not p.shown for p in a.primitives),"GL error",vp.context().functions().glGetError() if vp.context() else None,flush=True)
os._exit(0)
