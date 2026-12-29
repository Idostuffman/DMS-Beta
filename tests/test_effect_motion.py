"""Size, speed and amount: the numbers in the files, and that they compile and come out of the compiled file again"""
import sys,os,time,re; from where import R,S,HAT; R=str(R); os.chdir(R); sys.path[:0]=[R,R+r"\tools"]; sys.dont_write_bytecode=True
import modkit, effects, effect_motion as em; g=modkit.Game(); n=[0,0]
def ok(a,c,x=""): n[0 if c else 1]+=1; print("PASS" if c else "FAIL",a,x,flush=True)
V=lambda t,name:[float(x) for x in re.findall(name+r" = (-?[\d.]+)",t)]
box=lambda cls,body,kind="m_Operators":f"\t{kind} = \n\t[\n\t\t{{\n\t\t\t_class = \"{cls}\"\n{body}\t\t}},\n\t]\n"
def num(name,**k): return f"\t\t\t{name} = \n\t\t\t{{\n"+"".join(f"\t\t\t\t{a} = {b}\n" for a,b in k.items())+"\t\t\t}\n"
SY=lambda *b:"{\n\t_class = \"CParticleSystemDefinition\"\n\tm_nMaxParticles = 100\n"+"".join(b)+"}"
life=box("C_INIT_InitFloat",num("m_InputValue",m_nType='"PF_TYPE_RANDOM_UNIFORM"',m_flRandomMin=1.0,m_flRandomMax=2.0)+"\t\t\tm_nOutputField = 1\n","m_Initializers")
em_=box("C_OP_InstantaneousEmitter",num("m_nParticlesToEmit",m_nType='"PF_TYPE_LITERAL"',m_flLiteralValue=10.0),"m_Emitters"); dr=box("C_OP_RenderSprites","","m_Renderers")
t=SY(em_,life,dr); a=em.changed(t,{"size":2,"speed":2,"amount":3}); ok("life halves",V(a,"m_flRandomMin")==[.5] and V(a,"m_flRandomMax")==[1.0],a); ok("three times as many",30.0 in V(a,"m_flLiteralValue") and V(a,"m_nMaxParticles")==[300]); ok("twice as big",re.search(r"m_flRadiusScale = \s*\{[^}]*2\.0",a)); ok("1 changes nothing",em.changed(t,{"size":1.0})==t and em.changed(t,None)==t); ok("all three possible",em.can(t)=={"size","speed","amount"})
cp=life.replace("PF_TYPE_RANDOM_UNIFORM","PF_TYPE_CONTROL_POINT_COMPONENT"); ok("a time the game sets stays",em.changed(SY(em_,cp,dr),{"speed":2})==SY(em_,cp,dr)); rg=box("C_INIT_InitFloat",num("m_InputValue",m_nType='"PF_TYPE_CONTROL_POINT_COMPONENT"'),"m_Initializers"); ok("a range the game sets stays",em.changed(SY(em_,rg,dr),{"size":2})==SY(em_,rg,dr) and "size" not in em.can(SY(em_,rg,dr)))
one=em_.replace("10.0","1.0"); b=em.changed(SY(one,dr),{"amount":4}); ok("a single flash stays one",V(b,"m_flLiteralValue")==[1.0]); ok("never none",V(em.changed(SY(em_,dr),{"amount":.01}),"m_flLiteralValue")==[2.5] and V(em.changed(SY(em_.replace("10.0","2.0"),dr),{"amount":.25}),"m_flLiteralValue")==[1.0])
bad=[]; k=0; can={x:0 for x in em.DEFAULTS}; t0=time.time()
for h in ("hero_haze","hero_inferno","hero_gigawatt","hero_wraith"):
    c=effects.catalog(g,h)
    for f,s in effects.texts(g,sorted({f for x in c["groups"] for f in x["files"]})).items():
        k+=1; o=em.changed(s,{"size":1.7,"speed":.6,"amount":1.9}); w=em.can(s); [can.__setitem__(x,can[x]+1) for x in w]
        if o.count("{")!=o.count("}") or o.count("[")!=o.count("]"): bad.append((f,"shape"))
        for x in em.DEFAULTS:
            if x in ("size","amount") and (em.changed(s,{x:2.0})!=s)<(x in w): bad.append((f,x))
ok("real effects",not bad and min(can.values())>k*.2,(k,can,bad[:4],round(time.time()-t0,1)))
E=lambda p,m:{"type":"effect","path":p,"motion":m,"label":"Haze: x","id":p,"hero":"hero_haze"}
c=effects.catalog(g,"hero_haze"); e=effects.merged([E("hero_haze/*",{"size":2.0,"speed":.5,"amount":2.0})])[0]; want=effects.moves(c,e); t0=time.time(); out=modkit.build_edit(g,e,lambda s:None); miss=[f for f in want if f+"_c" not in out]; ok("compiles",want and not miss,(len(want),miss[:3],round(time.time()-t0,1)))
# back out of the compiled files
import tempfile,pathlib
src=effects.texts(g,list(want)); pick=[f for f in want if em.can(src[f])=={"size","speed","amount"} and "m_flRadiusScale" not in src[f]][:3]
for f in pick:
    d=pathlib.Path(tempfile.mkdtemp()); (d/"a.vpcf_c").write_bytes(out[f+"_c"]); g._cli("-i",str(d/"a.vpcf_c"),"-o",str(d/"o.vpcf"),"-d"); q=next(x for x in d.rglob("*") if x.is_file() and x.suffix==".vpcf").read_text(encoding="utf-8"); m=re.search(r"m_flRadiusScale = \s*\{[^}]*m_flLiteralValue = ([\d.]+)",q); ok("in the compiled file: "+f.rsplit("/",1)[1],m and float(m[1])==2.0,m and m[1])
ok("some were looked at",len(pick)>0)
print(f"{n[0]} passed, {n[1]} failed"); sys.stdout.flush(); os._exit(0)
