from base import *
from app.dialogs.taunt_wheel_dialog import TauntWheelDialog
w=make(); pump(until=lambda:w.game and w.hero); idle(w); st=w.studio
ok("new mods start without taunts", not modkit.new_project("x")["include_taunts"])
hero=w.pages["skins"]; calls=[]; w._run_build=lambda a,p,z,*r: calls.append((a,p.get("include_taunts")))
modkit.taunts_installed=lambda g,*_:True; modkit.deadlock_running=lambda:False; modkit.conflicts=lambda g,f,*_,**_k:{}; modkit.other_mods_of_ours=lambda g,p:[]
st.project["edits"]=[{"id":"a","type":"image","path":"panorama/images/heroes/bull_sm_psd.vtex_c","color":{"hue":40}}]; st.project["include_taunts"]=False
for ans,want in (("keep",("install",True)),("drop",("install",False)),("",None)):
    calls.clear(); asked.clear(); st.project["include_taunts"]=False; answers[:]=[ans]; w.build("install"); idle(w); pump(.3)
    ok(f"answer '{ans}'",(calls[0] if calls else None)==want and len(asked)==1 and "taunts" in asked[0][0],(calls,[a[0] for a in asked]))
asked.clear(); calls.clear(); st.project["include_taunts"]=True; w.build("install"); idle(w); pump(.3); ok("no question when included",not asked and calls==[("install",True)])
ok("no errors",not errors,errors); print(n_ok[0],"passed,",n_ok[1],"failed")
