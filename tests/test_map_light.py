"""The baked light of a map: blocks, settings, the map file, and putting it into a made-up game. "blocks" or "game" """
from base import *
import copy, hashlib, io, json, math, struct, types, zlib
import numpy as np
from PIL import Image
from tools import map_light as L
def stopped(f,*a,**k):
    """What it says when it doesn't work, "" when it does."""
    try: f(*a,**k); return ""
    except modkit.ModError as e: return str(e) or "?"
D=Path("C:/none")
try: D=modkit.Game().dir/"maps"
except Exception: pass
def real(m,rel):
    """One file of the game's own map; it is only read."""
    f=D/f"{m}.vpk"
    if not f.is_file(): return None
    with f.open("rb") as h: head,i=L._index(h); e=i.get(f"maps/{m}/{rel}"); return e and (h.seek(28+head[2]+e.at),h.read(e.size))[1]
def texture(blocks,w,h,deep=1,kind=19,mips=1):
    """A compiled texture as far as it matters here."""
    head=bytearray(struct.pack("<IHHII",0,12,1,8,1)+b"DATA"+struct.pack("<II",8,40)+struct.pack("<HH4fHHHBBI",1,0,0,0,0,0,w,h,deep,kind,mips,0)+bytes(8)); struct.pack_into("<I",head,0,len(head)); return bytes(head)+blocks

if sys.argv[1]=="blocks":
    # a decoder written from the specification, exact where Pillow gives only 8 bits
    P2=np.array([0xCCCC,0x8888,0xEEEE,0xECC8,0xC880,0xFEEC,0xFEC8,0xEC80,0xC800,0xFFEC,0xFE80,0xE800,0xFFE8,0xFF00,0xFFF0,0xF000,0xF710,0x008E,0x7100,0x08CE,0x008C,0x7310,0x3100,0x8CCE,0x088C,0x3110,0x6666,0x366C,0x17E8,0x0FF0,0x718E,0x399C])
    AN=np.array([15]*17+[2,8,2,2,8,8,15,2,8,2,2,8,8,2,2]); W3=np.array([0,9,18,27,37,46,55,64]); W4=np.array([0,4,9,13,17,21,26,30,34,38,43,47,51,55,60,64])
    def kinds(d): k=np.frombuffer(d,"u1").reshape(-1,16)[:,0]; return np.where(k&3<2,k&3,k&31)
    def decode(d):
        """[block, pixel, colour] as light"""
        a=np.frombuffer(d,"<u8").reshape(-1,2); out=np.zeros((len(a),16,3),np.uint16); k=kinds(d)
        for c in L._LAYOUT:
            s=np.flatnonzero(k==c)
            if not len(s): continue
            e=L._whole(L._LAYOUT[c][0])[L._read(c,a[s,0],a[s,1])].reshape(-1,3,len(s)); one=c in L.ONE; hi=a[s,1]; part=(hi>>np.uint64(13)&np.uint64(31)).astype(int)
            left=hi>>np.uint64(1 if one else 18); r=np.arange(len(s))  # the pixels' places are all in the upper half
            for p in range(16):
                reg=np.zeros(len(s),int) if one else P2[part]>>p&1; n=np.full(len(s),4 if p else 3) if one else np.where((p==0)|(AN[part]==p),2,3); n=n.astype(np.uint64)
                w=(W4 if one else W3)[(left&(np.uint64(1)<<n)-np.uint64(1)).astype(int)]; left=left>>n
                for ch in range(3): out[s,p,ch]=(e[reg*2,ch,r]*(64-w)+e[reg*2+1,ch,r]*w+32>>6)*31>>6
        return out.view(np.float16).astype(float)
    def pillow(d):
        n=len(d)//16; h=-(-n//256); head=b"DDS "+struct.pack("<7I44x",124,0x1007,h*4,1024,0,0,0)+struct.pack("<II4s5I",32,4,b"DX10",0,0,0,0,0)+struct.pack("<5I",0x1000,0,0,0,0)+struct.pack("<5I",95,3,0,1,0)
        return np.asarray(Image.open(io.BytesIO(head+d+bytes(16*(h*256-n)))).convert("RGB")).reshape(h,4,256,4,3).transpose(0,2,1,3,4).reshape(-1,16,3)[:n]
    def far(d,g):
        """How many stops the blocks are off from light that is multiplied after unpacking: usual, 99 of 100, most"""
        a,b=np.minimum(decode(d)*g,65504),decode(L.scale_blocks(d,g)); m=np.maximum(a,b)>1e-3; s=np.abs(np.log2(np.maximum(a,1e-3)/np.maximum(b,1e-3)))[m]; return [round(float(x),4) for x in (np.median(s),np.quantile(s,.99),s.max())]
    one=[L._shifted(1)]*3; r=np.random.default_rng(1); alike=same=True; off={}
    for c in L._LAYOUT:
        a=r.integers(0,2**64,(20000,2),dtype=np.uint64); a[:,0]=a[:,0]&~np.uint64(3 if c<2 else 31)|np.uint64(c); d=a.tobytes()
        alike&=bool(np.abs(pillow(d)-np.clip(decode(d),0,1)*255).max()<1.2); same&=L._scale(a,one).tobytes()==d; b=decode(d); bright=b.max((1,2))<60000/3.3; off[c]=far(a[bright].tobytes(),[1.7,.6,3.3])
        x=pillow(L.scale_blocks(d,[.5,.25,0])); ok(f"kind {c:05b}: Pillow sees half, a quarter, none",np.abs(np.clip(b*[.5,.25,0],0,1)*255-x)[b.max((1,2))<1].mean()<(4 if c==0b11110 else 1.6) and not x[...,2].any(),off[c])
    ok("all 14 kinds are read as Pillow reads them",alike and len(off)==14); ok("factor 1 through the whole way gives the same bytes",same); ok("made-up blocks: usual error",max(x[0] for x in off.values())<.25,max(x[0] for x in off.values()))
    odd=np.array([[k,2**63+5] for k in (0b10011,0b10111,0b11011,0b11111)],np.uint64); ok("numbers without a meaning stay",L.scale_blocks(odd.tobytes(),[2,2,2])==odd.tobytes())
    whole=r.integers(0,2**64,(5000,2),dtype=np.uint64).tobytes(); ok("factor 1",L.scale_blocks(whole,[1,1,1])==whole); b=decode(L.scale_blocks(whole,[1e9,1e9,1e9])); a=decode(whole); ok("very bright doesn't wrap",b.max()<=65504 and (b>=a*.99).all() and np.median(b[a>1e-3])==65504,np.median(b))
    b=decode(L.scale_blocks(whole,[1e-6]*3)); ok("very dark doesn't wrap",b.max()<=65504*1.1e-6*1.1,b.max()); ok("nothing is black",not decode(L.scale_blocks(whole,[0,0,0])).any())
    a,b=decode(whole),decode(L.scale_blocks(whole,[1,3,1])); m=a.max((1,2))<1; ok("a colour with factor 1 hardly moves",np.median(np.abs(np.log2((a[m][...,0]+1e-3)/(b[m][...,0]+1e-3))))<.01)
    for m in ("new_player_basics","dl_hideout"):
        for n in ("directional_irradiance_sh2_dc","env_light_probe_volume_atlas","fog_irradiance_volume"):
            t=real(m,f"lightmaps/{n}.vtex_c")
            if t is None: print("   not on this computer:",m,n); continue
            a=np.frombuffer(t,"<u8",offset=struct.unpack_from("<I",t)[0]).reshape(-1,2); d=a[np.sort(r.choice(len(a),min(len(a),40000),replace=False))].tobytes(); e=[far(d,g) for g in ([1.7,.6,3.3],[.5,.5,.5],[4.7,0,0])]
            ok(f"{m} {n}: as good as unpacking",np.abs(pillow(d)-np.clip(decode(d),0,1)*255).max()<1.2 and all(x[0]<.03 and x[1]<.3 for x in e),e)
            q=time.time(); s=L.scale_texture(t,[1.7,.6,3.3]); q=time.time()-q; head=struct.unpack_from("<I",t)[0]; ok("  the whole picture, quickly",len(s)==len(t) and s[:head]==t[:head] and s!=t and q<25,f"{q:.1f} s")
    t=texture(whole[:64*16],32,32); ok("a texture",L.scale_texture(t,[1,1,1])==t and L.scale_texture(t,[2,1,1])[:-1024]==t[:-1024])
    ok("another format, more sizes, packed, cut off",all(stopped(L.scale_texture,x,[2,1,1]) for x in (texture(whole[:1024],32,32,kind=20),texture(whole[:1024],32,32,mips=2),t[:-16],t[:40],b"")))
    print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)

# settings
S=lambda place="sandbox",**k:{"place":place,**k}; W={"strength":1.5,"color":[1,.4,.2]}
ok("defaults",L.check(S())==L.defaults("sandbox") and L.unchanged(S()) and L.unchanged(L.defaults("hideout")) and L.unchanged(S(walls={"color":[.3,.3,.3]},heroes=None)) and L.unchanged(S(sun={"strength":1})) and L.unchanged(S(sun={"turn":None})))
ok("changed",not L.unchanged(S(walls=W)) and not L.unchanged(S(heroes={"strength":0})) and not L.unchanged(S(sun={"height":20})) and not L.unchanged(S(sun={"color":[1,1,1]})))
g=L.preview_gains(S(walls={"color":[1,.4,.2]},heroes={"strength":2,"color":[0,0,1]})); lum=lambda c:.2126*c[0]+.7152*c[1]+.0722*c[2]; ok("a tint keeps the brightness",abs(lum(g["walls"])-1)<1e-9 and abs(lum(g["heroes"])-2)<1e-9 and g["walls"][0]>g["walls"][1]>g["walls"][2]>0,g)
ok("plain",L.preview_gains(S())=={"walls":[1,1,1],"heroes":[1,1,1],"sky":[1,1,1]} and L.preview_gains(S(walls={"strength":0,"color":[1,0,0]}))["walls"]==[0,0,0] and L.preview_gains(S(walls={"color":[0,0,0]}))["walls"]==[1,1,1])
nan=math.nan; bad=[None,[],{},S("match"),S("dl_midtown"),S("dl_hideout"),S(None),S([]),S(wals={}),S(walls=3),S(walls={"strenght":1}),S(walls={"turn":1}),*(S(walls={"strength":x}) for x in (nan,math.inf,-.1,4.1,"1",True,[1])),
     *(S(heroes={"color":x}) for x in ([1,1],[1,1,nan],[1,1,1.1],[-1,0,0],"red",[1,1,"1"],5)),S(sun={"turn":nan}),S(sun={"height":91}),S(sun={"height":"up"}),S(sun={"strength":5}),S(sun={"x":1}),S(sun=[])]
ok("nonsense is refused",all(stopped(L.check,x) for x in bad),[x for x in bad if not stopped(L.check,x)]); ok("and says so in words","real matches" in stopped(L.check,S("match")) and "from 0 to 4" in stopped(L.check,S(walls={"strength":9})))

# a made-up game
G=T/"game"; (G/"maps").mkdir(parents=True); (G/"addons").mkdir(); game=types.SimpleNamespace(dir=G); (G/"gameinfo.gi").write_text("SearchPaths\n{\n\tGame citadel/addons\n}\n"); running=[]; modkit.deadlock_running=lambda:bool(running and running.pop(0))
r=np.random.default_rng(2); rnd=lambda n:r.integers(0,256,n,np.uint8).tobytes(); vents={m:real(m,"entities/default_ents.vents_c") or b"no entities" for _n,m in L.PLACES.values()}
def make(place,seed=b""):
    m=L.PLACES[place][1]; p=f"maps/{m}/lightmaps/"; files={p+"directional_irradiance_sh2_dc.vtex_c":texture(rnd(256*256),256,256*1),p+"env_light_probe_volume_atlas.vtex_c":texture(rnd(8*8*6*16),32,32,6),p+"fog_irradiance_volume.vtex_c":texture(rnd(16),4,4),
        p+"direct_light_shadows.vtex_c":rnd(1500000),f"maps/{m}/entities/default_ents.vents_c":vents[m],f"maps/{m}.nav":b"","readme":b"without an ending"+seed,f"maps/{m}/world.vwrld_c":rnd(77)}
    modkit.build_mod.build_vpk_v2(files,G/f"maps/{m}.vpk"); return files
A={p:make(p) for p in L.PLACES}; src=lambda p:G/f"maps/{L.PLACES[p][1]}.vpk"; dst=lambda p:G/f"addons/maps/{L.PLACES[p][1]}.vpk"; before={p:(src(p).read_bytes(),src(p).stat().st_mtime_ns) for p in A}
def inside(f):
    """Read by the studio's other reader."""
    return modkit.read_vpk(f)

# the map file
f=T/"a.vpk"; m="new_player_basics"; L.write_map(src("sandbox"),f,{}); ok("copied as it is",inside(f)==A["sandbox"] and set(L.verify(f))==set(A["sandbox"]))
long,seen=rnd(3*L.MB+17),[]; new={"readme":b"","new/deep/x.y.z":long,"noending":b"1",f"maps/{m}.nav":lambda old:(seen.append(old),b"longer than before")[1],f"maps/{m}/world.vwrld_c":lambda old:old[:5]}
L.write_map(src("sandbox"),f,new); got=inside(f); ok("shorter, longer, empty and new files",got=={**A["sandbox"],"readme":b"","new/deep/x.y.z":long,"noending":b"1",f"maps/{m}.nav":b"longer than before",f"maps/{m}/world.vwrld_c":A["sandbox"][f"maps/{m}/world.vwrld_c"][:5]} and seen==[b""]); L.verify(f)
b=f.read_bytes(); h=struct.unpack_from("<7I",b); end=28+h[2]+h[3]; t=b[end:end+h[4]]
ok("checksums as the format says",h[6]==0 and len(b)==28+sum(h[2:]) and h[4]//28==-(-h[3]//L.MB) and all(struct.unpack_from("<HH",t,i)==(0x7fff,0) and hashlib.md5(b[28+h[2]+(o:=struct.unpack_from("<I",t,i+4)[0]):][:struct.unpack_from("<I",t,i+8)[0]]).digest()==t[i+12:i+28] for i in range(0,len(t),28))
   and b[-48:-32]==hashlib.md5(b[28:28+h[2]]).digest() and b[-32:-16]==hashlib.md5(t).digest() and b[-16:]==hashlib.md5(b[:-16]).digest())
def wrong(b):
    f.write_bytes(b)
    try: L.verify(f); return ""
    except ValueError as e: return str(e) or "?"
def turned(at): x=bytearray(b); x[at]^=1; return bytes(x)
ok("one wrong bit anywhere is found",all(wrong(turned(at)) for at in (0,5,9,13,17,21,25,29,28+h[2]//2,28+h[2]-1,28+h[2],end-1,end,end+5,end+13,len(b)-40,len(b)-20,len(b)-1,*r.integers(0,len(b),40).tolist()))); ok("so is a wrong length",all(wrong(x) for x in (b"",b[:20],b[:1000],b[:-1],b+b"x")) and not wrong(b))
f.write_bytes(turned(28+h[2]+h[3]//2))
try: L.write_map(f,T/"b.vpk",{}); e=""
except ValueError as x: e=str(x)
ok("a damaged map never gets right checksums","damaged" in e,e); (T/"b.vpk").unlink(missing_ok=True); f.unlink()

# in and out
log=[]; free=lambda:not (G/"addons/maps").exists(); none=lambda:{"sandbox":"none","hideout":"none"}==(st:={k:v["state"] for k,v in L.state(game).items()}) and bool(st)
ok("nothing there",none() and free() and L.take_out(game)==[]); s=S(walls=W,heroes={"strength":.5}); out=L.put_in(game,s,log.append); st=L.state(game); ok("put in",out==dst("sandbox") and st["sandbox"]["state"]=="ours" and st["sandbox"]["settings"]==L.check(s) and st["hideout"]["state"]=="none",log)
L.verify(out); got=inside(out); note=json.loads(got.pop("dms_map.json")); lm=f"maps/{m}/lightmaps/"; diff={k for k in got if got[k]!=A["sandbox"][k]}; ok("only the light is different",set(got)==set(A["sandbox"]) and diff=={lm+x+".vtex_c" for x in ("directional_irradiance_sh2_dc","env_light_probe_volume_atlas","fog_irradiance_volume")},diff)
gains=L.preview_gains(s); ok("with the factors of the preview",all(got[lm+n+".vtex_c"]==L.scale_texture(A["sandbox"][lm+n+".vtex_c"],gains[p]) for p,n in (("walls","directional_irradiance_sh2_dc"),("walls","fog_irradiance_volume"),("heroes","env_light_probe_volume_atlas"))))
ok("the note",note["place"]=="sandbox" and note["map"]==L.identity(src("sandbox")) and note["studio"]=="Deadlock Modding Studio" and Path.home().name.encode() not in json.dumps(note).encode()); ok("one file in the folder",[x.name for x in (G/"addons/maps").iterdir()]==[f"{m}.vpk"])
L.put_in(game,S("hideout",heroes={"color":[0,1,0]}),log.append); L.put_in(game,S(walls={"strength":3}),log.append); st=L.state(game); ok("both, and once more over the old one",st["hideout"]["state"]==st["sandbox"]["state"]=="ours" and st["sandbox"]["settings"]["walls"]["strength"]==3)
ok("the game's light takes one out",L.put_in(game,S(),log.append) is None and not dst("sandbox").exists() and dst("hideout").exists()); ok("the other too",L.take_out(game,"hideout",log.append)==["hideout"] and free() and none())
# after an update of the game
L.put_in(game,s,log.append); os.utime(src("sandbox"),(1,1)); ok("only another date is no update",L.state(game)["sandbox"]["state"]=="ours"); A["sandbox"]=make("sandbox",b" 2"); before["sandbox"]=(src("sandbox").read_bytes(),src("sandbox").stat().st_mtime_ns); st=L.state(game)["sandbox"]; ok("made for an older map",st["state"]=="old" and st["settings"]==L.check(s))
L.put_in(game,st["settings"],log.append); ok("made again",L.state(game)["sandbox"]["state"]=="ours" and inside(dst("sandbox"))["readme"].endswith(b" 2"))
b=dst("sandbox").read_bytes(); dst("sandbox").write_bytes(b[:-3000]); ok("one of ours that is cut off can be made again",L.state(game)["sandbox"]["state"]=="old"); L.put_in(game,s,log.append); ok("and is",L.state(game)["sandbox"]["state"]=="ours")
# somebody else's
modkit.build_mod.build_vpk_v2({"a.txt":b"theirs"},dst("sandbox")); x=dst("sandbox").read_bytes(); e=stopped(L.put_in,game,s,log.append); L.put_in(game,S(),log.append); ok("another mod's map stays",L.state(game)["sandbox"]=={"state":"other","settings":None,"file":str(dst("sandbox"))} and "another mod" in e and L.take_out(game)==[] and dst("sandbox").read_bytes()==x,e[:60])
dst("sandbox").write_bytes(b"rubbish"); ok("so does a file nobody can read",stopped(L.put_in,game,s,log.append) and dst("sandbox").read_bytes()==b"rubbish"); (G/"addons/maps/note.txt").write_text("x"); dst("sandbox").unlink(); L.put_in(game,s,log.append); L.take_out(game); ok("a folder with other things stays",(G/"addons/maps/note.txt").exists()); (G/"addons/maps/note.txt").unlink(); (G/"addons/maps").rmdir()
# what must stop it, and leaves nothing
running[:]=[True]; ok("not while the game runs","running" in stopped(L.put_in,game,s,log.append) and free()); running[:]=[False,True]; ok("not when it was started meanwhile","running" in stopped(L.put_in,game,s,log.append) and free())
L.put_in(game,s,log.append); x=dst("sandbox").read_bytes(); running[:]=[True]; ok("nor out","running" in stopped(L.take_out,game) and dst("sandbox").exists()); du=L.shutil.disk_usage; L.shutil.disk_usage=lambda p:types.SimpleNamespace(free=1000); ok("no room","enough room" in stopped(L.put_in,game,S(walls={"strength":2}),log.append)); L.shutil.disk_usage=du
def after(name,do):
    """Something goes wrong at one step: the old map stays, and no other file."""
    keep=getattr(L,name); setattr(L,name,do(keep))
    try: L.put_in(game,S(walls={"strength":2}),log.append,ev:=__import__("threading").Event()); e=None
    except Exception as q: e=q
    setattr(L,name,keep); ok(f"error in {name}",e is not None and isinstance(e,RuntimeError) and dst("sandbox").read_bytes()==x and len(list((G/"addons/maps").iterdir()))==1,str(e)[:110].replace("\n"," "))
def boom(e):
    def do(_keep):
        def f(*a,**k): raise e
        return f
    return do
def spoil(keep):
    def f(a,b,*k): keep(a,b,*k); q=bytearray(b.read_bytes()); q[len(q)//2]^=1; b.write_bytes(q)
    return f
def update(keep):
    def f(*k): keep(*k); os.utime(src("sandbox"),(5,5))
    return f
x=dst("sandbox").read_bytes(); after("write_map",boom(OSError(28,"No space left on device"))); after("write_map",spoil); after("write_map",update); after("verify",boom(ValueError("the checksum is wrong"))); after("scale_texture",boom(PermissionError(13,"in use")))
os.utime(src("sandbox"),ns=(before["sandbox"][1],)*2)
import threading
from tools import blender_link
for at in ("Copying","Changing the light on walls","Checking"):
    ev=threading.Event(); say=lambda t:ev.set() if t.startswith(at) else None
    try: L.put_in(game,S(walls={"strength":2}),say,ev); e=None
    except blender_link.Stopped as q: e=q
    ok(f"stopped at {at}",e is not None and dst("sandbox").read_bytes()==x and len(list((G/"addons/maps").iterdir()))==1)
(G/"addons/maps/new_player_basics.vpk.1.2.dms_part").write_bytes(b"half"); L.put_in(game,s,log.append); ok("what a power cut left is cleared away",len(list((G/"addons/maps").iterdir()))==1); L.take_out(game); ok("clean",free())
import subprocess
for odd in("x.dms_part",".dms_part","a.\u00b2.1.dms_part","a.99999999999.1.dms_part"): (G/"addons/maps").mkdir(exist_ok=True); (G/"addons/maps"/odd).write_bytes(b""); L.put_in(game,s,log.append); ok("an odd name is no trouble",[q.name for q in (G/"addons/maps").iterdir()]==["new_player_basics.vpk"],odd)
import ctypes; k=ctypes.WinDLL("kernel32"); k.CreateFileW.restype=ctypes.c_void_p; h=k.CreateFileW(str(dst("sandbox")),0x80000000,0,None,3,0,None); how=L.state(game)["sandbox"]["state"]; ok("open in another program: said so",how=="busy" and "has the changed map open" in stopped(L.put_in,game,s,log.append) and "has the changed map open" in stopped(L.take_out,game),how); k.CloseHandle(ctypes.c_void_p(h)); ok("and later it is ours again",L.state(game)["sandbox"]["state"]=="ours"); L.take_out(game)
other=G/f"addons/maps/new_player_basics.vpk.{os.getppid()}.2.dms_part"; other.parent.mkdir(exist_ok=True); other.write_bytes(b"half"); L.put_in(game,s,log.append); ok("what another studio is making stays",other.exists()); os.utime(other,(5,5)); L.take_out(game); ok("unless it is old",free())
p=subprocess.Popen([sys.executable,"-c","pass"]); p.wait(); ok("who runs and who doesn't",L._alive(os.getpid()) and L._alive(4) and not L._alive(p.pid) and not L._alive(1))
far=T/"far"; far.mkdir(); (far/"mine.txt").write_text("x"); subprocess.run(["cmd","/c","mklink","/J",str(G/"addons/maps"),str(far)],capture_output=True); L.put_in(game,s,log.append); a=dst("sandbox").is_file(); L.take_out(game); ok("a link to another drive stays",a and (G/"addons/maps").is_junction() and [q.name for q in far.iterdir()]==["mine.txt"]); (far/"mine.txt").unlink(); L.take_out(game); ok("also when it is empty",(G/"addons/maps").is_junction()); os.rmdir(G/"addons/maps")
ok("a colour as good as black",L.preview_gains(S(walls={"color":[1e-323,0,0]}))["walls"]==[1,1,1])
for bad in (b"",b"{",b"\xff",b"["*200000):
    (G/"addons/maps").mkdir(exist_ok=True); L.write_map(src("sandbox"),dst("sandbox"),{L.MARKER:bad}); ok("an unreadable note is still ours",L.state(game)["sandbox"]["state"]=="old",bad[:5]); L.put_in(game,s,log.append); ok("and it can be made again",L.state(game)["sandbox"]["state"]=="ours"); L.take_out(game)
L.put_in(game,s,log.append); note=json.loads(modkit.read_vpk(dst("sandbox"))[L.MARKER]); how=[]
for v,more in ((1,{}),(1,{"lamps":{"5":{"strength":2}}}),(L.V,{"lamps":{"5":{"strength":2}}}),(L.V+1,{})): L.write_map(src("sandbox"),dst("sandbox"),{L.MARKER:json.dumps({**note,"v":v,"settings":{**note["settings"],**more}}).encode()}); how.append(L.state(game)["sandbox"]["state"])
ok("a map of an older studio is only old when single lamps are changed in it",how==["ours","old","ours","old"],how); L.take_out(game)
(G/"gameinfo.gi").write_text("Game citadel\n"); ok("mods are off","Mod Manager" in stopped(L.put_in,game,s,log.append) and free()); (G/"gameinfo.gi").write_text("Game citadel/addons\n")
(G/"maps/dl_midtown.vpk").write_bytes(before["sandbox"][0]); ok("never the match map",all("real matches" in stopped(f,game,x) for f,x in ((L.put_in,S("match",walls=W)),(L.put_in,S("dl_midtown",walls=W)),(L.put_in,S("../dl_midtown",walls=W)),(L.take_out,"match"))) and "midtown" not in str(L.PLACES) and free())
src("hideout").rename(T/"h"); ok("no map","not found" in stopped(L.put_in,game,S("hideout",walls=W),log.append) and free()); (T/"h").rename(src("hideout"))
# the sun
try: from tools import map_ents
except ImportError: map_ents=None
if map_ents and vents[m]!=b"no entities":
    sun={"strength":2.0,"color":[1.0,.2,.1],"height":30.0}
    for p,(_n,mm) in L.PLACES.items():
        L.put_in(game,S(p,sun=sun),log.append); L.verify(dst(p)); k=f"maps/{mm}/entities/default_ents.vents_c"; got=inside(dst(p)); ok(f"sun of the {p}",got[k]==map_ents.change_sun(vents[mm],sun)!=vents[mm] and {q for q in A[p] if got[q]!=A[p][q]}=={k} and L.state(game)[p]["settings"]["sun"]==sun)
    L.take_out(game)
else: print("   the sun is not tested: no tools/map_ents.py, or no Deadlock")
ok("the game's own maps were never touched",free() and all((src(p).read_bytes(),src(p).stat().st_mtime_ns)==before[p] for p in A))
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
