"""Moving and hiding single things of the Sandbox and the Hideout: what belongs together, what is refused and why, and that nothing else in the two files changes. Reads the game, writes only to the test's own folder."""
from base import *
import json, math, re, subprocess, time, numpy as np
from tools import map_ents as me, map_light as ml, map_things as mt
g=core.SafeGame(); g.cache=S/"cache"; g.cache.mkdir(exist_ok=True); ONE=np.eye(4)

def no(name,want,f):
    try: f(); ok(name,False,"nothing was said")
    except modkit.ModError as x: ok(name,want in str(x) and "..." not in str(x) and "…" not in str(x),str(x))
def move(x=0,y=0,z=0,turn=0,size=1,about=(0,0,0)):
    """A change: larger and turned around a place, then moved."""
    c,s=math.cos(math.radians(turn)),math.sin(math.radians(turn)); m=np.eye(4); m[:3,:3]=np.array([[c,-s,0],[s,c,0],[0,0,1]])@np.diag(np.ones(3)*size); m[:3,3]=np.array(about)-m[:3,:3]@np.array(about)+[x,y,z]; return [float(v) for v in m.ravel()]
def mid(t): return ((np.array(t["lo"])+t["hi"])/2).tolist()
def flat(v,at=""):
    out={}
    for k,x in(v.items() if isinstance(v,dict) else enumerate(v) if isinstance(v,list) else ()): out.update(flat(x,f"{at}/{k}") if isinstance(x,(dict,list)) else {f"{at}/{k}":x})
    return out
def differs(a,b,node):
    """{place of a value: (before, after)}, read from both files anew."""
    a,b=(flat(mt._open(x,node).root.plain()) for x in(a,b)); return {k:(a.get(k),b.get(k)) for k in {**a,**b} if repr(a.get(k))!=repr(b.get(k))}
def stand(place,files):
    """{id: matrix} of everything in both files."""
    n,e=(next(v for k,v in files.items() if k.endswith(x)) for x in("vwnod_c","vents_c")); out={k:x["matrix"] for k,x in mt._still(place,mt._open(n,True)).items()}
    out.update({k:mt._stands(x) for k,x in mt._loose(place,mt._open(e)).items() if x["angles"] is not None}); return out

# --- without the map ---
M=move(x=5)
ok("nothing to do",mt.check("sandbox",None)==mt.check("sandbox",{})==mt.check("hideout",{"s1":ONE.ravel().tolist()})=={})
ok("in order, as plain numbers",list(mt.check("sandbox",{"a2.1":M,"s3":"hide","e7":tuple(M),"a1.10":M}))==["e7","s3","a1.10","a2.1"] and mt.check("sandbox",{"e7":tuple(M)})["e7"]==M and json.loads(json.dumps(mt.check("sandbox",{"e7":M})))=={"e7":M})
for p in("match","midtown","dl_midtown","new_player_basics","",None,3,["sandbox"]):
    for what,f in(("check",lambda:mt.check(p,{})),("change",lambda:mt.change(g,p,{})),("things",lambda:mt.things(g,p)),("stamp",lambda:mt.stamp(g,p))): no(f"{what}: not {p!r}","not in the map of real matches",f)
for name,c in(("a word","show"),("nothing",None),("too short",M[:15]),("too long",M+[0]),("words in it",M[:-1]+["1"]),("yes and no",M[:-1]+[True]),("not a number",[math.nan]+M[1:]),("endless",[math.inf]+M[1:]),("far too large",[1e9]+M[1:]),("a number",4),("a list of lists",[M[:4],M[4:8],M[8:12],M[12:]]),("no last row",M[:12]+[0,0,1,1]),("a dictionary",{"a":1})): no(f"a place that is {name}","can't be read",lambda:mt.check("sandbox",{"s1":c}))
for name,c,want in(("mirrored",np.diag([-1,1,1,1]),"mirrored"),("flat",np.diag([1,1,0,1]),"flat"),("huge",np.diag([10.1,1,1,1]),"too large"),("tiny",np.diag([.09,1,1,1]),"too small")): no(name,want,lambda:mt.check("sandbox",{"s1":c.astype(float).ravel().tolist()}))
ok("ten times and a tenth are fine",len(mt.check("sandbox",{"s1":np.diag([10,.1,1,1.]).ravel().tolist()}))==1)
for uid in("","s","a1","a1.","a1.2.3","x4","s-1","s1 ","S1","e1\n","s1234567",4,None): no(f"no such name {uid!r}","can't be read",lambda:mt.check("sandbox",{uid:M}))
no("too many","too many things",lambda:mt.check("sandbox",{f"s{i}":"hide" for i in range(mt.MOST+1)})); no("not a list of changes","can't be read",lambda:mt.check("sandbox",["s1"]))
for a in((0,0,0),(10,-200,35),(-89,20,170),(90,30,0),(-90,45,0)): ok(f"angles {a}",np.allclose(mt.turned(mt.angles_of(mt.turned(a))),mt.turned(a),atol=1e-6))
v=np.array([[0,0,0],[1,0,0],[0,1,0],[0,0,1]],float)*10; isl=mt._islands(np.concatenate([v,v+[15,0,0],v+[200,0,0]]),np.array([[0,1,2],[0,1,3],[4,5,6],[8,9,10],[8,10,11]])); ok("what lies apart",[(i[2],i[0].tolist()) for i in isl]==[(3,[0,0,0]),(2,[200,0,0])],isl)

# --- Blender's axes ---
at=np.array([1192.,-1408,49]); old=np.eye(4); old[:3,3]=[-1408*.0254,-1192*.0254,49*.0254]; new=old.copy(); new[0,3]+=.0254*10; new[2,3]+=.0254*3
c=np.array(mt.from_blender(old,new)).reshape(4,4); ok("Blender's x is the game's y, and its -y the game's x",np.allclose(c@[*at,1],[1192,-1398,52,1],atol=1e-6)); new[1,3]-=.0254; ok("and x",np.allclose(np.array(mt.from_blender(old,new)).reshape(4,4)@[*at,1],[1193,-1398,52,1],atol=1e-6))
d=move(3,-4,5,turn=33,size=1.5,about=at); ok("there and back",np.allclose(mt.from_blender(old,mt.to_blender(d,old)),d,atol=1e-6) and np.allclose(mt.to_blender(d,old)[2][3],(49+5)*.0254)); ok("left where it is",mt.check("sandbox",{"s1":mt.from_blender(old,old)})=={}); no("no place in Blender","can't be read",lambda:mt.from_blender(old,np.zeros((3,3)))); no("a flat one","can't be read",lambda:mt.from_blender(np.zeros((4,4)),old)); ok("hidden is far below",mt.to_blender("hide",old)[2][3]<-100)
if Path(g.blender).is_file():
    s=T/"axes.py"; s.write_text(f'''import sys,json,math; sys.path.insert(0,{str(R/"blender_addon")!r}); import bpy; from mathutils import Matrix,Vector; from deadlock_studio import maps
def seen(p): return maps._axes(Vector(p))*maps.INCH
o=bpy.data.objects.new("thing",None); bpy.context.scene.collection.objects.link(o); at=(1192.0,-1408.0,49.0); o.location=seen(at); o.rotation_euler=(0,0,.5); bpy.context.view_layer.update(); old=o.matrix_world.copy()
o.location=seen((1200.0,-1400.0,60.0)); o.rotation_euler=(0,0,.5+math.pi/2); o.scale=(2,2,2); bpy.context.view_layer.update(); new=o.matrix_world.copy()
p=(1202.0,-1408.0,49.0); q=new@old.inverted()@seen(p); print("SEEN",json.dumps([[list(r) for r in old],[list(r) for r in new],p,[-q.y/maps.INCH,q.x/maps.INCH,q.z/maps.INCH],[seen((1,0,0)).y,seen((0,1,0)).x]]))''',encoding="utf-8")
    r=subprocess.run([g.blender,"-b","--factory-startup","--python-exit-code","1","--python",str(s)],capture_output=True,text=True,errors="replace",env={**os.environ,"BLENDER_USER_RESOURCES":str(T/"bu")},timeout=120); got=re.search(r"SEEN (.*)",r.stdout); ok("Blender ran",bool(got),(r.stdout+r.stderr)[-800:])
    if got:
        old,new,p,q,a=json.loads(got[1]); c=mt.from_blender(old,new); w=np.array(c).reshape(4,4)@[*p,1]; ok("moved, turned and larger in Blender is the same in the game",np.allclose(w[:3],[1200,-1380,60],atol=.01) and np.allclose(w[:3],q,atol=.01),(w,q)); ok("the add-on has the same axes",np.allclose(a,[-.0254,.0254])); ok("and it can be checked",list(mt.check("sandbox",{"s1":c}))==["s1"])
else: print("SKIP no Blender",flush=True)

# --- the real maps ---
WANT={"sandbox":{"dumpster":("a69.2","a69.3"),"chairs":("a28.0",),"lamp":("a176.14","a193.50"),"shop":("e212","a14.0","a75.0","a91.0","a93.0","a94.0","a125.0")},"hideout":{"boiler":("a13.0",),"ghost":("e18",),"sofa":("a56.0",)}}
SOLID={"a69.2":"stays","a28.0":"stays","e212":"part","a13.0":"stays","e18":"none","a176.14":"none"}
for place,sets in WANT.items():
    if not ml._source(g,place).is_file(): print("SKIP no map",place,flush=True); continue
    own={k:ml.read_file(g,place,k) for k in(mt.NODE,mt.ENTITIES)}; m=f"maps/{mt._map(place)}/"; own={m+k:v for k,v in own.items()}; N,E=m+mt.NODE,m+mt.ENTITIES; t0=time.time(); L=mt.things(g,place); of={n:x for x in L.values() for n in x["ids"]}; may=[x for x in L.values() if x["may"]]; before=stand(place,own)
    print("  ",place,len(L),"things,",len(may),"may be changed,",round(time.time()-t0,1),"s",flush=True)
    f=mt._open(own[N],True); ok(f"{place}: written anew it is the game's own",mt._same(f) and f.put([])==own[N])
    ok("every piece belongs to one thing",len(of)==sum(len(x["ids"]) for x in L.values()) and set(of)==set(mt._still(place,f))|set(mt._loose(place,mt._open(own[E]))) and all(k==x["id"]==x["ids"][0] for k,x in L.items()))
    ok("each has all that is needed",all(set(x)=={"id","ids","kind","model","own","lo","hi","also","matrix","may","why","solid"} and x["may"]==(not x["why"]) and x["solid"] in("none","stays","goes","part") for x in L.values())); json.dumps(L)
    ok("small things, plants and lamps only",60<len(may)<700 and {x["kind"] for x in may}<={"small","plant","lamp"} and all(max(np.subtract(x["hi"],x["lo"]))<=(330 if x["ids"][0]=="e212" else 500) for x in may),len(may))
    texts=[*mt.WHY.values(),*(s for x in L.values() for c in("hide",M) for s in mt.told(x,c))]; ok("whole sentences",all(re.fullmatch(r"[A-Z].*\.",s) and "..." not in s and "…" not in s and s in str(texts) for s in texts) and all(mt.told(x) for x in L.values() if not x["may"]))
    for name,ids in sets.items(): x=of[ids[0]]; ok(f"{place}: the {name} is one thing",x["may"] and set(ids)==set(x["ids"]),x); ok(f"what one is told of the {name}",ids[0] not in SOLID or x["solid"]==SOLID[ids[0]],x["solid"])
    # nothing of the building, whatever it is called
    names={n:x for n,x in {**mt._still(place,f),**mt._loose(place,mt._open(own[E]))}.items()}; bad=re.compile(r"door|_gate|grate(?!d)|elevator|curtain|blocker|fence|railing|window|roof|brick|sidewalk|asphalt|button|teleport|bounce_pad|gift|reward|_rank|badge"); ok("nothing that is called so",not[n for x in may for n in x["ids"] if bad.search(names[n]["model"].rsplit("/",1)[-1])],[n for x in may for n in x["ids"] if bad.search(names[n]["model"].rsplit("/",1)[-1])])
    ok("nothing the map steers",not[n for x in may for n in x["ids"] if n[0]=="e" and names[n]["class"]!=mt.SHOP and(names[n]["name"] or names[n]["up"] or names[n]["class"] not in("prop_dynamic","citadel_prop_dynamic"))])
    if place=="hideout": ok("the buttons stay",all(not of[n]["may"] and of[n]["kind"]=="game" for n,x in names.items() if n[0]=="e" and x["class"]=="citadel_hideout_button")); ok("vents and window frames stay",not any(of[n]["may"] for n in("a95.0","a95.1","a95.2","a98.1","a90.3","a48.0")))
    else: ok("cornices, window frames and trucks stay",not any(of[n]["may"] for n in("a1.17","a1.18","a140.3","a73.2","a66.1","a30.0","a31.0"))); ok("a lamp whose glass would stay in the air stays","would stay behind" in of["s170"]["why"])
    # refused
    wall=next(x for x in L.values() if x["kind"]=="build" and x["lo"]); no("a wall can't be hidden",wall["why"],lambda:mt.change(g,place,{wall["id"]:"hide"})); ok("a wall that stays is no mistake",mt.check(place,{wall["id"]:ONE.ravel().tolist()},g)=={})
    if x:=next((x for x in L.values() if x["kind"]=="game" and x["lo"]),None): no("nor what the game needs","The game needs this",lambda:mt.change(g,place,{x["id"]:move(z=10)}))
    no("a thing that isn't there","has no thing called s99999",lambda:mt.check(place,{"s99999":"hide"},g)); no("after an update","Deadlock was updated",lambda:mt.change(g,place,{may[0]["id"]:"hide"},of="00000000"))
    still=next(x for x in may if x["ids"][0][0]=="a" and x["own"] and len(x["ids"])>1); baked=of[next(iter(sets.values()))[0]]; loose=next(x for x in may if x["id"][0]=="e"); a=np.array(mid(baked))
    no("outside of the map","outside of the map",lambda:mt.check(place,{baked["id"]:move(x=9000)},g)); no("under the map","outside of the map",lambda:mt.check(place,{baked["id"]:move(z=-9000)},g)); skew=np.eye(4); skew[0,1]=.5; skew[:3,3]=a-skew[:3,:3]@a; no("slanted","slanted",lambda:mt.check(place,{baked["id"]:skew.ravel().tolist()},g))
    two=next(x for x in may if len(x["ids"])>1); ok("any of its ids will do",mt.check(place,{two["ids"][-1]:M},g)=={two["id"]:M}); no("not in two ways","stay together",lambda:mt.check(place,{two["ids"][0]:M,two["ids"][-1]:"hide"},g)); ok("both alike is fine",len(mt.check(place,{two["ids"][0]:M,two["ids"][-1]:M},g))==1)
    # no change, one of each kind, all of it
    ok("no change, the game's own bytes",mt.change(g,place,{})==mt.change(g,place,None)==mt.change(g,place,{baked["id"]:ONE.ravel().tolist()})==own)
    for name,c in(("its own matrix, moved and larger",{still["id"]:move(z=-20,size=2,about=mid(still))}),("its own matrix, hidden",{still["id"]:"hide"}),("baked in place, moved and turned",{baked["id"]:move(x=30,y=20,turn=70,size=1.25,about=a)}),("baked in place, hidden",{baked["id"]:"hide"}),("loose, moved and turned",{loose["id"]:move(z=40,turn=20,size=1.1,about=mid(loose))}),("loose, hidden",{loose["id"]:"hide"}),
                  ("all at once",{still["id"]:"hide",baked["id"]:move(x=30,turn=70,about=a),loose["id"]:move(z=40)})):
        out=mt.change(g,place,c,of=mt.stamp(g,place)); now=stand(place,out); ids={n:c[k] for k in c for n in L[k]["ids"]}; good=list(now)==list(before)
        for n,was in before.items():
            d=ids.get(n); want=was if d is None else was+[[0]*4,[0]*4,[0,0,0,-mt.AWAY],[0]*4] if d=="hide" else np.array(d).reshape(4,4)@was; good&=np.abs(now[n]-want).max()<(.02 if d else 1e-6)
        ok(f"{place}: {name}",good and set(out)=={N,E}); dn,de=differs(own[N],out[N],True) if out[N]!=own[N] else {},differs(own[E],out[E],False) if out[E]!=own[E] else {}
        words=r"m_vTransform|m_fragmentTransforms|m_vLODOrigin|m_vLightingOrigin|m_nObjectTypeFlags|m_bHasTransform|m_objectFlags|m_allFlags|m_anyFlags"; ok("and only what belongs to it",bool(dn)==any(n[0]!="e" for n in ids) and bool(de)==any(n[0]=="e" for n in ids) and all(re.search(words,k) for k in dn) and all(x[1]==x[0]&~mt.BAKED for k,x in dn.items() if k.endswith("Flags")) and len(de)<=9*sum(n[0]=="e" for n in ids),(list(dn)[:4],list(de)[:4]))
    big=out[N]; p=T/"n0.vwnod_c"; p.write_bytes(big); raw=g._cli("-i",str(p),"-b","DATA"); q=T/"own.vwnod_c"; q.write_bytes(own[N]); raw0=g._cli("-i",str(q),"-b","DATA"); ok("the unpacker reads it too",raw.count("m_nDrawCallIndex")==raw0.count("m_nDrawCallIndex")>500 and raw.count("m_bHasTransform = true")>raw0.count("m_bHasTransform = true"),len(raw))
    # together with the light
    sun=lambda b:me.change_sky(me.change_sun(b,{"strength":2,"color":[1,.4,.2],"turn":70}),[.5,.7,1]); lamp=me.read_lamps(own[E])[0]; light=lambda b:me.change_lamps(sun(b),{lamp["id"]:[c*.5 for c in lamp["color"]]}); c={loose["id"]:move(z=40),baked["id"]:"hide"}
    one,two_=mt.change(g,place,c,ents=light(own[E])),mt.change(g,place,c); ok("light first or things first, the same file",light(two_[E])==one[E] and one[N]==two_[N] and one[E]!=two_[E]); ok("the sun stays changed",me.read_sun(one[E])==me.read_sun(light(own[E]))!=me.read_sun(own[E])); ok("only the light",mt.change(g,place,{},ents=light(own[E]))=={N:own[N],E:light(own[E])}); no("not twice","moved already",lambda:mt.change(g,place,c,ents=two_[E]))
    other=ml.read_file(g,"hideout" if place=="sandbox" else "sandbox",mt.ENTITIES); no("not the file of the other map","not in the map of real matches",lambda:mt.change(g,place,c,ents=other)); no("a broken file","can't be changed",lambda:mt.change(g,place,c,ents=own[E][:5000]))
ok("a lamp's light stays",any("Its light stays" in s for s in mt.told({"may":True,"solid":"none","ids":["a1.1"],"own":True,"kind":"lamp","also":[]},M)))
S1={"may":True,"ids":["e1"],"own":True,"kind":"small","also":[]}; ok("what one bumps into",[mt.told({**S1,"solid":s},c)[:1] for s in("stays","goes","none") for c in("hide",M)]==[["You still bump into its old place."],["You still bump into its old place, and at the new one you can walk through it."],["You can walk through its old place."],["You bump into it at its new place."],[],["You can walk through it."]])
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
