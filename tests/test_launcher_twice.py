"""The launcher: second start asks; a killed one leaves no lock"""
import sys,subprocess,time,os
from where import R,S,HAT; R=str(R); os.chdir(R)
code=r'''
import sys; sys.argv=["x"]; sys.path[:0]=[".","tools"]
from PySide6.QtWidgets import QApplication,QMessageBox
import app.mod_window as mw, time
class W:
    def show(s): print("started",flush=True)
    def open_start(s): pass
mw.ModWindow=W; QApplication.exec=staticmethod(lambda:(time.sleep(HOLD),0)[1])
QMessageBox.question=staticmethod(lambda *a:(print("asked",flush=True),QMessageBox.StandardButton.No)[1])
from importlib.machinery import SourceFileLoader
from pathlib import Path
m=SourceFileLoader("d","DeadlockTauntStudio.pyw").load_module(); m.LOCK=Path(LOCKFILE); m.launch_desktop_app()
'''
go=lambda h:subprocess.Popen([sys.executable,"-c",code.replace("HOLD",str(h)).replace("LOCKFILE",repr(str(S/"studio.lock")))],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
a=go(40); l=a.stdout.readline().strip(); b=go(0).communicate()[0].strip(); a.kill(); a.wait(); c=go(0).communicate(); print("PASS" if (l,b,c[0].strip())==("started","asked","started") else "FAIL",l,b,c)
