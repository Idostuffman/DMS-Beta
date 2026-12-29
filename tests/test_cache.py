"""The working files: what is cleared, in which order, and what never is"""
from where import R,S,HAT
import os,time,shutil
from tools import cache_care as cc
bad=[0]
def ok(n,c,x=""): bad[0]+=not c; print("PASS" if c else "FAIL",n,x,flush=True)
C=S/"cache"; shutil.rmtree(C,ignore_errors=True); now=C/"modkit"/"aa_11"; old=C/"modkit"/"bb_22"
def put(p,kb,age,mark=None):
    p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(b"x"*kb*1024); t=time.time()-age*3600; os.utime(p,(t,t))
    if mark: (p.parent/mark).touch(); os.utime(p.parent/mark,(t if mark!=".fresh" else time.time(),)*2)
    return p
a=put(now/"src/model_a/x.dmx",300,50,".done"); b=put(now/"src/model_b/x.dmx",300,30,".done"); c=put(now/"src/model_c/x.dmx",300,1,".done")
r1=put(now/"raw/m/t1.vtex_c",200,40); r2=put(now/"raw/m/t2.vtex_c",200,5); g=put(C/"assets/hero/model.glb",100,60); g2=put(C/"assets/hero2/model.glb",100,60); (g2.parent/cc.USED).touch()
keep=[put(now/"index.pkl",50,90),put(now/"effects/src/a.vpcf",50,90),put(C/"modkit/last_project.txt",1,900),put(C/"mine/thing.bin",50,900)]
half=put(now/"src/model_d.123.456/x.dmx",10,30); young=put(now/"src/model_e.123.457/x.dmx",10,1); ancient=put(old/"index.pkl",10,9*24); os.utime(old,(time.time()-9*86400,)*2)
total=cc.size(C); ok("size counts everything",total==1681*1024,total)
left,gone=cc.trim(C,now,10*cc.GB); ok("nothing to do below the limit",a.exists() and g.exists() and r1.exists()); ok("half made folders go, new ones stay",not half.exists() and young.exists()); ok("files of an old game version go after a week",not old.exists())
left,gone=cc.trim(C,now,left-150*1024); ok("longest unused first",not g.exists() and not a.exists() and r1.exists() and b.exists(),(left,gone))
ok("a folder counts from its last use",g2.exists())
left,_=cc.trim(C,now,0); ok("in use is kept",c.exists() and g2.exists() and young.exists()); ok("the rest is gone",not any(p.exists() for p in (b,r1,r2))); ok("lists and strangers stay",all(p.exists() for p in keep)); ok("tells what is left",left==cc.size(C),(left,cc.size(C)))
f=open(c,"rb"); left,_=cc.trim(C,now,0,in_use=0); ok("an open file does no harm",c.exists()); f.close(); cc.trim(C,now,0,in_use=0); ok("and goes next time",not c.exists() and not list(now.glob("src/.gone*")))
p=put(now/"png/a.png",1,9); cc.touch(p); ok("use is remembered",time.time()-p.stat().st_mtime<5); cc.touch(now/"none"); cc.touch_folder(now/"none")
n=[0]; put(now/"png/b.png",1,9); put(now/"png/c.png",1,9); cc.trim(C,now,0,in_use=3600,stop=lambda:(n.__setitem__(0,n[0]+1),n[0]>1)[1]); ok("can be stopped",len(list((now/"png").iterdir()))==2)
ok("limits",[cc.limit_gb({"cache_gb":x}) for x in (1,5,9999,"x",None)]==[2,5,200,8,8] and cc.limit_gb({})==8,cc.in_words(5<<30))
m=put(C/"modkit/models/a.glb",1,99); cc.trim(C,now,0); ok("converted models go too",not m.exists())
import modkit; g=modkit.Game(); f=g.loose("scripts/heroes.vdata_c"); os.utime(f,(1e9,1e9)); g.loose("scripts/heroes.vdata_c"); ok("the engine marks what it reads",time.time()-f.stat().st_mtime<9)
print("bad",bad[0]); shutil.rmtree(C,ignore_errors=True)
