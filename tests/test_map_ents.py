"""The live sun in the entity file of the Sandbox and the Hideout: only what was asked for changes, as the unpacker sees it too. Reads the game, writes only to the test's own folder."""
from base import *
import difflib, math, random, re, struct, numpy as np
from tools import map_ents as me, stage as st, world
g=core.SafeGame(); g.cache=S/"cache"; g.cache.mkdir(exist_ok=True)
MAPS={"sandbox":world.SANDBOX,"hideout":world.PLACES["hideout"][1]}

def texts(f):
    """What the unpacker makes of a file: all of its data, and the list of entities."""
    out=T/f"{f.stem}_out"; shutil.rmtree(out,ignore_errors=True); out.mkdir(); raw=g._cli("-i",str(f),"-b","DATA"); log=g._cli("-i",str(f),"-o",str(out)+"/","-d","-q")
    got=[x for x in out.rglob("*") if x.is_file()]; ents=got[0].read_text(encoding="utf-8") if got else ""
    return raw[raw.index("<!-- kv3"):].splitlines() if "<!-- kv3" in raw else [log],ents.splitlines()
def changed(a,b): return [(x[0],re.sub(r"\s+"," ",x[1:].replace("="," ")).strip()) for x in difflib.unified_diff(a,b,lineterm="",n=0) if x[0] in "+-" and x[:3] not in("+++","---")]
def no(name,want,f):
    try: f(); ok(name,False,"nothing was said")
    except modkit.ModError as x: ok(name,want in str(x) and "..." not in str(x),str(x))

ran=random.Random(4)
for n in(0,1,5,13,40,3000):  # packing alone
    d=bytes(ran.choice(b"abc") for _ in range(n)); back=np.array([ran.choice((0,1,2,7)) for _ in range(n)],np.int64); back=np.repeat(back,9)[:n]
    ok(f"{n} bytes packed and unpacked",me.unpack(me.pack(d,back),n)[0]==d)
d=bytes(4000)+b"the end is near"; back=np.ones(len(d),np.int64); p=me.pack(d,back); ok("long ones are short",len(p)<60 and me.unpack(p,len(d))[0]==d,len(p))

for key,m in MAPS.items():
    pak=g.dir/"maps"/f"{m}.vpk"
    if not pak.exists(): print("SKIP no map",m,flush=True); continue
    g._cli("-i",str(pak),"-f",f"maps/{m}/entities/default_ents.vents_c","-o",str(T/key)+"/"); own=T/key/f"maps/{m}/entities/default_ents.vents_c"; b=own.read_bytes(); raw,ents=texts(own); now=me.read_sun(b); stage=st._sun(next(e for e in st._entities(g,key) if e["classname"]=="light_environment"))
    print("  ",key,now); ok(f"{key}: read as for Blender",abs(now["turn"]-stage["turn"])<1e-3 and abs(now["height"]-stage["height"])<1e-3 and np.allclose(st.linear(now["color"]),stage["color"]) and now["strength"]==1,stage)
    f=T/f"{key}_sky.vents_c"; f.write_bytes(me.change_sky(b,[2.0,1.0,.5])); r2,e2=texts(f); d=changed(ents,e2); n=sum("env_sky" in x and "classname" in x for x in ents)
    ok("the sky: strength and colour, nothing else",n>0 and len(d)==4*n and all(x.split()[0] in("brightnessscale","tint_color") for _s,x in d) and sum(s=="+" and x=="brightnessscale 2.0" for s,x in d)==n and sum(s=="+" and "[ 255, 188, 137 ]" in x for s,x in d)==n,d[:8])
    ok("a sky as it is",me.change_sky(b,[1.0]*3)==b); ok("a black sky",me.change_sky(b,[0.0]*3)!=b and me.read_sun(me.change_sky(b,[0.0]*3))==now); ok("sky and sun together",me.read_sun(me.change_sky(me.change_sun(b,{"height":40.0}),[.5,.5,.5]))["height"]-40<1e-3); no("no such sky","can't be read",lambda:me.change_sky(b,[1,math.nan,1]))
    ok("no change, same bytes",me.change_sun(b,{})==b and me.change_sun(b,now)==b and me.change_sun(b,{"strength":1,"color":None})==b)
    f=me._open(b); at=f.start+120; ok("packed again it is the game's own",me.pack(*f.parts[0])+me.pack(*f.parts[1])==b[at:-4]); ok("all entities are seen",len(f.entities())==sum(x.startswith("====") for x in ents) or len(f.entities())==raw.count("\t\t\tkeyValues3Data = "),len(f.entities()))
    block=next(x for x in re.split(r"^====\d+====$","\n".join(ents),flags=re.M) if re.search(r'^classname\s+"light_environment"',x,re.M)); line=lambda k:re.sub(r"\s+"," ",re.search(rf"^{k}\s.*$",block,re.M)[0])
    stops=float(re.search(r"\S+$",line("brightness"))[0]); roll=line("angles").rsplit(",",1)[1]
    for name,sun,want in(("twice as strong",{"strength":2},{"brightness":stops+1}),("dark",{"strength":0},{"brightness":-20.0}),("red",{"color":[1,0,0]},{"color":"[ 255, 0, 0 ]"}),("from the side",{"turn":90},{"angles":(now["height"],270.0)}),("low",{"height":12.5},{"angles":(12.5,(now["turn"]+180)%360)}),
                          ("all of it",{"strength":4,"color":[1,.4,.2],"turn":-30,"height":0},{"brightness":stops+2,"color":"[ 255, 102, 51 ]","angles":(0.0,150.0)})):
        n=me.change_sun(b,sun); p=T/f"{key}_{name.replace(' ','_')}.vents_c"; p.write_bytes(n); r2,e2=texts(p); good=True
        for a,c in((raw,r2),(ents,e2)):
            diff=changed(a,c); plus=dict(x.split(" ",1) for s,x in diff if s=="+"); minus=dict(x.split(" ",1) for s,x in diff if s=="-"); good&=len(a)==len(c)>5000 and len(diff)==2*len(want) and set(plus)==set(minus)==set(want)
            for k,v in want.items():
                x=plus.get(k,""); z=[float(q) for q in re.findall(r"-?\d+(?:\.\d+)?",x)]; good&=x==v if k=="color" else abs(z[0]-v)<1e-5 if k=="brightness" else len(z)==3 and np.allclose(z[:2],v,atol=1e-4) and x.rsplit(",",1)[1]==roll
        ok(f"{name}: the unpacker sees this and nothing else",good,changed(ents,e2)); at=f.entry
        ok("the rest of the file is the same, and the sizes are right",n[4:at+4]==b[4:at+4] and n[at+8:f.start]==b[at+8:f.start] and struct.unpack_from("<I",n)[0]==len(n) and struct.unpack_from("<I",n,at+4)[0]==len(n)-f.start and 0<=len(n)-len(b)<40,len(n)-len(b))
        back=me.read_sun(n); ok("read back",all(np.allclose(back[k],sun.get(k,now[k]),atol=.002) for k in("color","turn","height")),back)
    twice=me.change_sun(me.change_sun(b,{"strength":2}),{"strength":.5}); ok("there and back",abs(me._sun(me._open(twice))["brightness"].value-stops)<1e-6)
    z=me._open(b); zeros=[(v,(x["classname"].value,k)) for x in z.entities() if x.get("classname") for k,v in x.items() if v.kind==17 and v.part==1]; near=next((p,q) for p,q in zip(zeros,zeros[1:]) if p[0].at==q[0].at); far=zeros[0][0]
    far.value,near[0][0].value,near[1][0].value=x3=(1.25,-3.0,7.5); n=z.put(list(zip((far,near[0][0],near[1][0]),x3))); ok("three written out where only a zero was",repr(me._open(n).root.plain())==repr(z.root.plain()) and me._open(n).head["b8"]==z.head["b8"]+3,near)
    for name,bad in(("a cut one",b[:-9]),("an empty one",b""),("another kind",b"\0"*500),("another way of packing",b[:f.start+20]+b"\2"+b[f.start+21:]),("another version",b[:f.start]+b"\4"+b[f.start+1:])): no(f"{name} is refused","updated",lambda:me.change_sun(bad,{"strength":2}))
    wrong=0
    for i in range(40):  # damage anywhere is either refused or still a file that can be read
        z=bytearray(b); z[ran.randrange(len(z))]^=1<<ran.randrange(8)
        try: me.read_sun(bytes(z))
        except modkit.ModError: pass
        except Exception as x: wrong+=1; print("   ",type(x),x)
    ok("damage never ends in another error",not wrong)
    me._sun(f)["enabled"].value=False; no("a sun that is off","switched off",lambda:me._sun(f))
no("too strong","from 0 to 4",lambda:me.change_sun(b,{"strength":5})); no("not a number","from 0 to 4",lambda:me.change_sun(b,{"strength":math.nan})); no("below the ground","from 0 to 90",lambda:me.change_sun(b,{"height":-5})); no("two colours","three numbers",lambda:me.change_sun(b,{"color":[1,1]})); no("a colour too far","from 0 to 1",lambda:me.change_sun(b,{"color":[1,1,255]})); no("another word","no setting",lambda:me.change_sun(b,{"size":1}))
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
