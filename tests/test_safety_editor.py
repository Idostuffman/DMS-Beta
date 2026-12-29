"""Animation Editor: failed saves, recovery after a kill, install button"""
from base import *
import subprocess, json
from PySide6.QtWidgets import QFileDialog
from app import main_window as M, scene_graph as sg
from app.dialogs import taunt_wheel_dialog as TW
B=QMessageBox.StandardButton
def ed():
    e=M.MainWindow(); e.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); e.resize(1300,800); return e
if len(sys.argv)>1 and sys.argv[1]=="child":
    recovery.FOLDER=Path(os.environ["REC2"]); e=ed(); e._offer_recovery=lambda:None; e.show(); pump(until=lambda:e.loaded_assets); e.scene.name="Lost dance"; e._key_all(); e._keep_recovery(); print("written",[p.name for p in recovery.FOLDER.glob("*")],flush=True); time.sleep(60); os._exit(0)
e=ed(); e.show(); pump(until=lambda:e.loaded_assets); pump(.2); shown=[]
said=[B.Save]; QMessageBox.question=lambda *a,**k:said.pop(0)
warn=[]; QMessageBox.warning=lambda *a,**k:(warn.append(a[2]),B.Cancel)[1]
e._key_all(); e.scene_file_path=T/"gone"/"x"/"a.dts"; (T/"gone").write_text("a file, so no folder can be made here"); e.close(); pump(.1)
ok("failed save keeps the window",e.isVisible() and e.rev!=e._saved_rev and warn and "could not be saved" in warn[0],warn)
QFileDialog.getSaveFileName=lambda *a,**k:(str(T/"good.dts"),""); QMessageBox.warning=lambda *a,**k:B.Save
ok("save somewhere else",e._save_scene() and (T/"good.dts").exists() and e.scene_file_path==T/"good.dts" and e.rev==e._saved_rev)
size=(T/"good.dts").stat().st_size; e._key_all(); keep=sg.pipe.write_safely
e._keep_recovery(); ok("recovery copy written",len(list(recovery.FOLDER.glob("*.json")))==1); ok("own copy is not offered",recovery.lost()==[])
t=time.time(); e._recovery_rev=0; e._keep_recovery(); ok("copy is quick",time.time()-t<.25,f"{(time.time()-t)*1000:.0f} ms")
e._save_scene(); ok("gone after saving",not list(recovery.FOLDER.glob("*")),list(recovery.FOLDER.glob("*")))
# a second editor process is killed
F2=T/"rec2"; c=subprocess.Popen([sys.executable,__file__,"child"],env={**os.environ,"REC2":str(F2)},stdout=subprocess.PIPE,text=True,stderr=subprocess.DEVNULL)
for line in c.stdout:
    if line.startswith("written"): break
ok("second editor kept a copy",len(list(F2.glob("*.json")))==1); recovery.FOLDER=F2; ok("still running: not offered",recovery.lost()==[]); c.kill(); c.wait(); time.sleep(.3)
L=recovery.lost(); ok("after the kill: offered",len(L)==1 and L[0][1]["scene"]["name"]=="Lost dance",len(L))
e._recovery=recovery.Copy(); e._recover(*L[0]); ok("opened, marked unsaved",e.scene.name=="Lost dance" and e.rev!=e._saved_rev and not L[0][0].exists() and len(list(F2.glob("*.json")))==1 and recovery.lost()==[])
said=[B.Discard]; e.close(); ok("closed, nothing left",not e.isVisible() and not list(F2.glob("*.json")))
# install button
calls=[]; e.studio_window=type("S",(),{"install_with_taunts":lambda s:calls.append(1)})(); hero=e.scene.get_active_hero(); d=TW.TauntWheelDialog(p1.load_manifest(),e.scene,hero,None,e); d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); pump(.3); d.grab().save(str(S/"g1_wheel.png"))
from PySide6.QtWidgets import QPushButton
b=[x.text() for x in d.findChildren(QPushButton) if x.isVisible()]; ok("one install button","Put it in my game" in b and "Build taunts only" not in b,b); d._run("install"); pump(.1); ok("goes to the studio",calls==[1])
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
