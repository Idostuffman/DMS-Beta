import sys,os,re; from pathlib import Path
part=sys.argv[1]; sys.dont_write_bytecode=True
from where import R,S,HAT; os.chdir(R); sys.path[:0]=[str(R),str(R/"tools")]
import wave,math,struct,numpy as np, modkit as k, sound_catalog as sc
bad=0
def ok(n,c,x=""):
    global bad; bad+=not c; print("PASS" if c else "FAIL",n,x,flush=True)
def tone(name,sec=1.0,hz=880,rate=44100,ch=1):
    p=S/name; w=wave.open(str(p),"wb"); w.setnchannels(ch); w.setsampwidth(2); w.setframerate(rate); a=(np.sin(np.arange(int(sec*rate))*2*math.pi*hz/rate)*16000).astype(np.int16); w.writeframes(np.repeat(a,ch).tobytes()); w.close(); return str(p)
g=k.Game(); c=g.sounds(); T=tone(f"t_{part}.wav"); T2=tone(f"t2_{part}.wav",2.5,440)
log=[]
def build(edits,**kw):
    p=k.new_project(); p.update(kw); p["edits"]=[{"id":str(i),"on":True,**e} for i,e in enumerate(edits)]; log.clear()
    return k.build_files(g,p,log.append)
def info(b,name="x.vsnd_c"):
    import tempfile; d=Path(tempfile.mkdtemp()); (d/name).write_bytes(b); return g._cli("-i",str(d/name),"-b","DATA")
row=lambda ev,slot="vsnd_files":c.index[next(r.key for r in c.by_event[ev] if r.slot==slot)]
def first(x): return x[0] if isinstance(x,tuple) else x
if part=="a":
    r=row("Ability.Abrams.Charge.Cast") if "Ability.Abrams.Charge.Cast" in c.by_event else next(r for r in c.by_area["hero_atlas"] if r.name=="Charge cast")
    e={"type":"soundevent","path":r.key,"sounds":[{"file":T,"volume":.5,"start":.2,"end":.7}]}
    ok("own files",k.own_files(g,e,[e]),r.files); f=first(build([e])); ok("replaces exactly its files",set(f)>=set(r.files) and not any(x.endswith("vsndevts_c") for x in f),list(f))
    i=info(f[r.files[0]]); d=re.search(r"Duration:.*\(([\d.,]+)\)",i); ok("trimmed length",d and abs(float(d[1].replace(",","."))-.5)<.05,i[-1200:].replace("\n"," | "))
    e={"type":"soundevent","path":r.key,"mute":True}; f=first(build([e])); i=info(f[r.files[0]]); ok("muted",len(f)>=len(r.files),i[:200].replace("\n"," | "))
    m=next(x for x in c.by_area["hero_atlas"] if x.name=="Siphon life loop"); ok("game loop seen",g.sound_loops(m.files[0]))
    f=first(build([{"type":"soundevent","path":m.key,"sounds":[{"file":T,"loop":True}]}])); i=info(f[m.files[0]]); ok("loops",re.search(r"LoopStart: *0",i),i[:250].replace("\n"," | "))
    f=first(build([{"type":"soundevent","path":m.key,"mute":True}])); ok("muted loop loops",re.search(r"LoopStart: *0",info(f[m.files[0]])))
    st=next(r for r in c.rows if r.event=="Abrams.Footstep"); 
    try: f=first(build([{"type":"soundevent","path":st.key,"sounds":[{"file":T}]}])); ok("footstep event refused",not f,list(f))
    except k.ModError as x: ok("footstep event refused",any("ootstep" in l for l in log),str(x)[:80])
    try: f=first(build([{"type":"sound","path":st.files[0],"file":T}])); ok("footstep file refused",not f)
    except k.ModError as x: ok("footstep file refused",any("ootstep" in l for l in log),log[-1][:120])
    # static invariant: a footstep event must not lean on a base that can be changed
    texts={}; lean=[]
    import collections
    B={}
    for s in {x for x in g.files if x.endswith("vsndevts_c")}:
        t=k.script_text(g,s) if any(n in c.locked_events for n in (x.event for x in ())) else None
    print("bad",bad)
if part=="f":
    s="soundevents/hero/abrams.vsndevts_c"; text=k.script_text(g,s); ef=S/"other.vsndevts_c"; fire=next(r for r in c.rows if r.event=="Abrams.Wpn.Fire.Main" and r.slot=="vsnd_files"); hit=next(r for r in c.by_area["hero_atlas"] if r.name=="Charge hit enemy"); cast=next(r for r in c.by_area["hero_atlas"] if r.name=="Charge cast")
    h=sc.set_slot(text,"Abrams.Footstep","vsnd_files",["sounds/common/null.vsnd"]); h=sc.set_slot(h,hit.event,"vsnd_files",["sounds/othermod/x.vsnd"]); a,b=sc.events(h)["Abrams.JumpLand"]; hd=h.rfind("\n",0,h.rfind("=",0,a))+1; h=h[:hd]+h[h.index("}",b)+1:].lstrip("\n")
    ef.write_bytes(k._compile_script(g,s,h,print)); f=first(build([{"type":"file","path":s,"file":str(ef)},{"type":"soundevent","path":fire.key,"sounds":[{"file":T}],"keep":True},{"type":"soundevent","path":hit.key,"sounds":[{"file":T}]},{"type":"soundevent","path":cast.key,"sounds":[{"file":T}]}]))
    t=k.script_text(g,s,f[s]); q=lambda r:sc.slots(t[slice(*sc.events(t)[r.event])])[r.slot]; ok("footsteps back, missing one too",sc.same_steps(text,t,c.guarded),log[-3:]); ok("own edit kept",len(q(fire))==len(fire.files)+1); ok("merged script's event replaced",q(hit)[0].startswith("sounds/dms/"),q(hit)); ok("untouched event uses files",cast.files[0] in f)
    s2="soundevents/base/citadel_volume_falloff.vsndevts_c"; t0=k.script_text(g,s2); a,b=sc.events(t0)["Volume.Falloff.Hero.Movement"]; h=t0[:a]+t0[a:b].replace("2200","9999")+t0[b:]; assert h!=t0
    ef.write_bytes(k._compile_script(g,s2,h,print)); f=first(build([{"type":"file","path":s2,"file":str(ef)}])); ok("footstep distance set back",sc.same_steps(t0,k.script_text(g,s2,f[s2]),c.guarded) and not sc.same_steps(t0,h,c.guarded),log[-1])
    s3="soundevents/extra.vsndevts_c"; a,b=sc.events(text)["Abrams.Footstep"]; h=text[:text.index("\n\t")+1]; ev=lambda n,x:f'\t"{n}" = \n\t{{\n{x}\t}}\n'; new=h+ev("Abrams.Footstep",text[a:b])+ev("My.New",text[a:b])+"}\n"; r=sc.restore("",new,c.guarded); ok("footstep in a new script removed",list(sc.events(r))==["My.New"] and r.rstrip().endswith("}"),r[:120])
    ok("no track names offered",not [r for r in c.rows if "track_name" in r.key])
    x=np.full(44100,10000,np.int16).tobytes(); y=np.frombuffer(k.cut_and_scale(x,2,1,44100,1,.1,.6,True),np.int16); z=np.frombuffer(k.cut_and_scale(x,2,1,44100,1,.1,.6),np.int16); ok("loop keeps its level at the cut",y.min()>=9999 and z[0]==0)
    w=(np.sin(np.arange(44100)*.05)*9000).astype(np.int16); y=np.frombuffer(k.cut_and_scale(w.tobytes(),2,1,44100,1,.1,.6,True),np.int16).astype(int); ok("loop seam is smooth",abs(y[0]-y[-1])<500,(y[-1],y[0]))
    b3=np.array([[0,0,64],[0,0,192]]*500,np.uint8).tobytes(); y=np.frombuffer(k.cut_and_scale(b3,3,1,44100,.5),np.uint8).reshape(-1,3); ok("24 bit",y[0].tolist()==[0,0,32] and y[1].tolist()==[0,0,224],y[:2].tolist()); print("bad",bad)
if part=="e":
    r=next(r for r in c.by_area["hero_atlas"] if r.name=="Charge cast"); L=tone("long.wav",9.0)
    for loop in (0,1):
        e={"type":"soundevent","path":r.key,"sounds":[{"file":L,"loop":bool(loop)}]}; f=first(build([e])); 
        if loop: ok("long loop uses files",r.files[0] in f)
        else: t=k.script_text(g,r.script,f[r.script]); a,b=sc.events(t)[r.event]; ok("longer sound raises the length","vsnd_duration = 9.0" in t[a:b],(r.seconds,re.search("vsnd_dur.*",t[a:b])))
    print("with length",sum(x.seconds>0 for x in c.rows if x.event),"of",sum(bool(x.event) for x in c.rows))
if part=="b":
    r=next(r for r in c.by_area["hero_atlas"] if r.name=="Charge hit enemy")
    e={"type":"soundevent","path":r.key,"sounds":[{"file":T2}],"keep":True}
    f=first(build([e])); s=r.script; ok("script in build",s in f and any(x.startswith("sounds/dms/") for x in f),list(f))
    t=k.script_text(g,s,f[s]); a,b=sc.events(t)[r.event]; sl=sc.slots(t[a:b])[r.slot]; ok("extra after originals",[x+"_c" for x in sl[:-1]]==list(r.files) and sl[-1].startswith("sounds/dms/"),sl)
    old=k.script_text(g,s); oe,ne=sc.events(old),sc.events(t); fl=lambda x,q:re.sub(r"\s+"," ",x[q[0]:q[1]]); ok("nothing else changed",oe.keys()==ne.keys() and [n for n in oe if fl(old,oe[n])!=fl(t,ne[n])]==[r.event],re.search("vsnd_duration.*",t[a:b]))
    # a stand-in for the taunts: their real build writes into content/ and dist/
    a,b=oe["Abrams.JumpLand"]; hd=old.rfind("\n",0,old.rfind("=",0,a))+1; end=old.index("}",b)+1; taunts=old[:hd]+old[hd:end].replace("Abrams.JumpLand","Abrams.Taunt.Test")+"\n"+old[hd:]; n=1
    k.build_mod.build_vpk_v2({s:k._compile_script(g,s,taunts,print)},S/"taunts.vpk"); k.pipe.build_mod_from_manifest=lambda *a,**q:S/"taunts.vpk"
    f=first(build([e],include_taunts=True)); t2=k.script_text(g,s,f[s]); x=sc.events(t2); a,b=x[r.event]; ok("merged with taunts",len(sc.slots(t2[a:b])[r.slot])==len(r.files)+1 and x.keys()-oe.keys()=={"Abrams.Taunt.Test"},(n,sorted(x.keys()-oe.keys())[:4]))
    print("bad",bad)
if part=="c":
    inh=next(r for r in c.by_area["hero_atlas"] if r.name.startswith("Melee swing charged")); e={"type":"soundevent","path":inh.key,"sounds":[{"file":T}]}
    f=first(build([e])); t=k.script_text(g,inh.script,f[inh.script]); a,b=sc.events(t)[inh.event]; ok("shared sound goes through script",sc.slots(t[a:b])[inh.slot][0].startswith("sounds/dms/") and not set(inh.files)&set(f),list(f))
    sil=[r for r in c.rows if r.event and not r.files]; print("silent",len(sil),[r.event for r in sil[:5]])
    if sil:
        r=sil[0]; f=first(build([{"type":"soundevent","path":r.key,"sounds":[{"file":T}]}])); t=k.script_text(g,r.script,f[r.script]); a,b=sc.events(t)[r.event]; ok("silent event gets a sound",sc.slots(t[a:b])[r.slot],r.key)
    v=next(r for r in c.by_area["hero_atlas"] if r.text and not r.event); f=first(build([{"type":"sound","path":v.key,"file":T,"volume":0}])); ok("voice line",set(f)-{'dms/mod_info.json'}=={v.key},v.text)
    # a merged mod that brings footsteps and a changed footstep event
    s="soundevents/hero/abrams.vsndevts_c"; text=k.script_text(g,s); st=next(r for r in c.rows if r.event=="Abrams.Footstep"); hacked=sc.set_slot(text,"Abrams.Footstep","vsnd_files",["sounds/common/null.vsnd"]); data=k._compile_script(g,s,hacked,print)
    ef=S/"evil.vsndevts_c"; ef.write_bytes(data); sf=S/"evil.vsnd_c"; sf.write_bytes(g.read(v.key))
    f=first(build([{"type":"file","path":s,"file":str(ef)},{"type":"file","path":st.files[0],"file":str(sf)},{"type":"sound","path":v.key,"file":T}])); ok("foreign footsteps set back",st.files[0] not in f and sc.same_steps(text,k.script_text(g,s,f[s]),c.guarded),log[-2:])
    print("bad",bad)
if part=="d":
    # every script: footstep events only lean on locked bases; every row of every script can be edited in the text
    lean=[]; body={}; fails=[]
    for s in [x for x in g.files if x.endswith("vsndevts_c")]:
        t=k.script_text(g,s); ev=sc.events(t)
        for n,(a,b) in ev.items(): body[n]=(t[a:b],s)
    for n in c.locked_events:
        todo=sc.bases(body[n][0]); have=set(sc.slots(body[n][0]))
        while todo:
            m=todo.pop(0)
            if m not in body: continue
            new=set(sc.slots(body[m][0]))-have; have|=new
            if new and m not in c.locked_events: lean.append((n,m))
            todo+=sc.bases(body[m][0])
    ok("footsteps lean on locked only",not lean,lean[:5])
    arr=[n for n,(b,_) in body.items() if re.search(r"(?m)^\t\tbase = ?\r?\n",b)]; print("array bases",len(arr),[(n,n in c.locked_events) for n in arr if n in c.locked_events][:5])
    import random; random.seed(1); rs=[r for r in c.rows if r.event]; 
    for r in random.sample(rs,400):
        t="\t"+f'"{r.event}" = \n\t{{\n{body[r.event][0]}\t}}\n'
        n=sc.set_slot(t,r.event,r.slot,["sounds/a.vsnd","sounds/b.vsnd"],99); a,b=sc.events(n)[r.event]; q=sc.slots(n[a:b]); o=sc.slots(body[r.event][0]); o[r.slot]=["sounds/a.vsnd","sounds/b.vsnd"]
        if q!=o: fails.append((r.key,q,o))
    ok("set_slot on 400 events",not fails,fails[:2]); print("bad",bad)
