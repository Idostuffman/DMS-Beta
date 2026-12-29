"""First start with wrong folders, repairing them in Settings, the launcher, and the old window."""
from base import *
import json
from PySide6.QtCore import QTimer
good=json.loads((T/"manifest.json").read_text(encoding="utf-8")); bad=json.loads(json.dumps(good)); print(good["paths"])
for k in bad["paths"]: bad["paths"][k]=str(T/"nowhere")
(T/"manifest.json").write_text(json.dumps(bad))
from tools import setup_check
setup_check.find=lambda *a,**k:""; setup_check.blenders=lambda:[]
w=make(); pump(.5); idle(w); sw=[x for x in app.topLevelWidgets() if isinstance(x,setup_window.SetupWindow) and x.isVisible()]; ok("opens the setup",len(sw)==1 and "Deadlock" in sw[0].lbl.text() and "CSDK" in sw[0].lbl.text() and sw[0].b_go.text()=="Continue without them",asked[:1]); sw[0].b_go.click(); pump(.2)
ok("open without the game",w.isVisible() and w.game is None)
for k in w.pages: w.show_page(k); pump(.1)
w.show_page("skins"); shot(w,"z_nogame")
for name,fn in (("build",lambda:w.build("install")),("uninstall",w.uninstall),("drop",lambda:w.take_file(str(T/"manifest.json"))),("skin",lambda:w.pages["skins"].use_picture("x.png")),("model",lambda:w.pages["models"].import_model("x.glb")),("motion",lambda:w.pages["animations"].import_motion("x.fbx")),("sound",lambda:w.pages["sounds"].import_sound("x.wav")),("picture",lambda:w.pages["pictures"].use_picture("x.png"))):
    try: fn(); idle(w); r=errors[-1] if errors else None
    except Exception as e: r=e
    ok(f"no game: {name} is refused kindly",isinstance(r,RuntimeError),repr(r)[:130])
ok("nothing unexpected so far",all(isinstance(e,RuntimeError) for e in errors),errors)
from app.dialogs.settings_dialog import SettingsDialog
def fix(d):
    d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); pump(.2); d.grab().save(str(S/"z_settings.png")); d.manifest["paths"].update(good["paths"]); (T/"manifest.json").write_text(json.dumps(good),encoding="utf-8"); return 1
SettingsDialog.exec=fix; w.open_settings(); pump(until=lambda:w.preview.look is not None); idle(w); ok("works after Settings",w.game is not None and w.heroes.count()>30 and w.pages["skins"].list.count()>0,f"{w.heroes.count()} heroes")
t=time.time(); w.open_editor(); w.editor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); pump(1.5); w.editor.grab().save(str(S/"z_editor.png")); ok("old window opens beside",w.editor.isVisible() and w.isVisible(),f"{w.editor.windowTitle()} {time.time()-t:.1f} s")
pump(.5); w.grab().save(str(S/"z_after_editor.png"))
w.editor.close(); w.close(); ok("closes",not w.isVisible()); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); shutil.rmtree(modkit.IMPORTS,ignore_errors=True); os._exit(0)
