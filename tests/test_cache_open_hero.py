"""A hero that stays open while the working files are cleared: every picture is made again"""
from where import R,S,HAT
import os,time,shutil
from pathlib import Path
import modkit, cache_care as cc
modkit.CACHE=S/"cache"/"modkit"; shutil.rmtree(S/"cache",ignore_errors=True)
from app import mod_core as core
bad=[0]
def ok(n,c,x=""): bad[0]+=not c; print("PASS" if c else "FAIL",n,x,flush=True)
g=core.SafeGame(); m=core.Material(g,next(f for f in g.materials(g.hero("Abrams")["model"]) if "coat" in f)); slots=[s for s in modkit.texture_slots(m.vals) if m.picture_path(s)]; ok("pictures there",len(slots)>3 and m.key in slots,slots)
a=m.picture(m.key,size=256); old=time.time()-900
for f in (S/"cache").rglob("*"):
    if f.is_file(): os.utime(f,(old,old))
left,gone=cc.trim(S/"cache",g.cache,0,in_use=600); ok("cleared",gone>0 and not any((g.cache/"png").glob("*.png")),gone)
b=m.picture(m.key,size=512); ok("main picture again",b is not None and b.shape[1]==512); ok("small one from memory",m.picture(m.key,size=256) is a); ok("and all others",[s for s in slots if m.picture_path(s)]==slots)
# models: made in an empty cache, marked as used, made again after they were cleared or the game was updated
from tools import asset_catalog as ac
ac.ASSETS_CACHE_DIR=S/"cache"/"assets"; v="models/props_gameplay/vase_large/vase_large.vmdl_c"; made=[]; get=lambda:ac.extract_asset_glb(v,deadlock_dir=g.dir,log_cb=made.append)
p=get(); ok("a model that was never opened",p.exists() and p.with_suffix(".hidden.json").exists() and len(made)==2,made); get(); ok("the second time it is there",len(made)==2)
os.utime(p.parent/cc.USED,(1e9,1e9)); get(); ok("marked as in use",len(made)==2 and time.time()-cc._last_used(p.parent)<60)
same=ac._which_game; ac._which_game=lambda pak:"updated1"; p2=get(); ac._which_game=same; ok("made again after an update",len(made)==4 and p2!=p and get()==p,made)
for f in p.parent.iterdir(): os.utime(f,(old,old))
cc.trim(S/"cache",g.cache,0,in_use=600); ok("cleared too",not p.exists()); ok("and made again",get().exists())
print("bad",bad[0]); shutil.rmtree(S/"cache",ignore_errors=True)
