"""The file people double-click: which Python it takes, and what it says when there is none. Uses stand-ins for Python, so nothing is installed or opened."""
import os,shutil,subprocess,sys
from where import R,S; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
T=S/"start file"; shutil.rmtree(T,ignore_errors=True); n=[0,0]
def ok(name,c,x=""): n[0 if c else 1]+=1; print("PASS" if c else "FAIL",name,x,flush=True)
def run(have):
    """have: {command: "all", "bare" or "old"}; returns what was called and what was said"""
    shutil.rmtree(T,ignore_errors=True); (T/"bin").mkdir(parents=True); shutil.copy2(R/"Start Deadlock Modding Studio.bat",T/"go.bat"); log=T/"log.txt"
    for c in ("python","py"):
        k=have.get(c,""); L=["@echo off",f'echo {c} %*>>"{log}"','echo %* | findstr /c:"-m pip" >nul && exit /b 0','echo %* | findstr /c:"subprocess" >nul && exit /b 0']
        L+=['echo %* | findstr /c:"import sys, PySide6" >nul && exit /b '+("0" if k=="all" else "1"),"exit /b "+("0" if k in ("all","bare") else "1")]; (T/"bin"/f"{c}.cmd").write_text("\r\n".join(L))
    s=(T/"go.bat").read_text().replace('start "" "https','echo WOULD OPEN "https'); s="\r\n".join(l.replace("%%~P -c","call %%~P -c") if "%%~P -c" in l else "call "+l if l.startswith("%PY%") else l for l in s.splitlines()); (T/"go.bat").write_text(s)
    r=subprocess.run(["cmd","/c",str(T/"go.bat")],cwd=T,input="\n",capture_output=True,text=True,errors="replace",timeout=40,env={**os.environ,"PATH":f"{T/'bin'};{os.environ['SystemRoot']}\\System32"}); return log.read_text().splitlines() if log.exists() else [],r.stdout,r.returncode
if os.name=="nt":
    c,o,rc=run({"python":"all","py":"bare"}); ok("the one that has everything is used, nothing is installed",rc==0 and not any("pip" in x for x in c) and c[-1].startswith("python ") and "subprocess" in c[-1],c)
    c,o,rc=run({"python":"","py":"all"}); ok("also through the launcher",rc==0 and not any("pip" in x for x in c) and c[-1].startswith("py -3 "),c)
    c,o,rc=run({"python":"bare","py":"bare"}); ok("none has it: installed once",rc==0 and sum("-m pip" in x for x in c)==1 and "first start" in o and "subprocess" in c[-1],(c,o))
    c,o,rc=run({}); ok("no Python: says what to do",rc==1 and "It is free" in o and "WOULD OPEN" in o and not any("pip" in x for x in c),(c,o))
print(f"{n[0]} passed, {n[1]} failed"); sys.exit(n[1]>0)
