import sys,os,time,re; from where import R,S,HAT; R=str(R); os.chdir(R); sys.path[:0]=[R,R+r"\tools"]; sys.dont_write_bytecode=True
import modkit, effects, numpy as np; g=modkit.Game(); n=[0,0]
def ok(a,c,x=""): n[0 if c else 1]+=1; print("PASS" if c else "FAIL",a,x,flush=True)
F={**modkit.COLOR_DEFAULTS}; tint={**F,"tint":"#802010","tint_amount":1.0}; dark={**F,"brightness":.5}; hue={**F,"hue":120.0}
E=lambda p,c:{"type":"effect","path":p,"color":c,"label":"Seven: x","id":p,"hero":p.split("/")[0]}
c=effects.catalog(g,"hero_gigawatt"); sh=list(c["shared"]); tr=next(f for f in sh if "electric_bullets_tracer" in f)
ok("shared left alone by its ability",tr not in effects.plan(c,effects.merged([E("hero_gigawatt/*",hue)])[0])); ok("shared when picked",tr in effects.plan(c,effects.merged([E(f"hero_gigawatt/{next(x['key'] for x in c['groups'] if tr in x['files'])}/{tr}",hue)])[0]))
bad=[]; t0=time.time(); k=0; both=0
for h in ("hero_gigawatt","hero_atlas","hero_nurse","hero_wraith","hero_necro","hero_punkgoat"):
    cat=effects.catalog(g,h); fs=sorted({f for x in cat["groups"] for f in x["files"]}); tx=effects.texts(g,fs)
    for f,s in tx.items():
        if time.time()-t0>38: break
        k+=1
        for col in (hue,tint,dark):
            o=effects.recolored(s,col)
            if o.count("{")!=s.count("{") or len(o.split("\n"))-len(s.split("\n"))>40: bad.append((f,"shape"))
            if o.count("m_ConstantColor =")>1: bad.append((f,"constant twice"))
        if effects.recolored(s,F)!=s and "[ 1" not in s: bad.append((f,"neutral changes"))
        if effects.colors(s) and effects.recolored(s,tint)==s: both+=1
ok("texts keep their shape",not bad,(k,bad[:4])); print("   untouched although it has colours:",both)
log=[]; P=modkit.new_project("t")
P["edits"]=[E("hero_gigawatt/citadel_old",hue),E("hero_gigawatt/gun",hue),{"type":"file","path":"particles/abilities/abrams/abrams_charge_edge.vpcf_c","file":"","id":"f"}]
order=[]; real=modkit.build_edit; modkit.build_edit=lambda g_,e,l=print:(order.append(e["type"]+":"+e["path"]),{"x":b"1"})[1]
modkit.build_files(g,P,log.append); ok("order kept",order[0]=="effect:hero_gigawatt" and order[1].startswith("file"),order); ok("gone one is told",any("no longer has" in l and "citadel_old" in l for l in log),log[:2])
order.clear(); P["edits"]=[E("hero_gigawatt/citadel_old",hue),{"type":"file","path":"a","file":"","id":"f"}]; modkit.build_edit=real
import tempfile
r=real(g,effects.merged([E("hero_gigawatt/citadel_old",hue)])[0],log.append); ok("a gone one alone doesn't stop the build",r=={}); 
t=time.time(); a=real(g,effects.merged([E("hero_atlas/*",tint)])[0],log.append); ok("Abrams compiles",len(a)>50 and not any("charge_wall_impact.vpcf" in f and "/dms/" not in f for f in a),(len(a),round(time.time()-t,1)))
print(f"{n[0]} passed, {n[1]} failed"); sys.stdout.flush(); os._exit(0)
