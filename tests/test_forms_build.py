"""An animation of each second form: opened, edited, compiled and read back"""
import sys; from where import R,S,HAT; R=str(R); sys.path[:0]=[R,R+r"\tools"]; sys.dont_write_bytecode=True
import numpy as np, modkit, anim_core as ac
from app import clip_edit; from app.scene_graph import export_character_to_taunt_entry as exp
g=modkit.Game(); bad=0
for n,w in (("Silver, werewolf","weapon_stand_idle"),("Silver","weapon_stand_idle"),("Calico, cat form","sit_idle")):
    h=g.hero(n); c=next(x for x in g.clips(h) if w in x); sc,a=clip_edit.open_clip(g,h,c,None); o=sc.get_active_hero(); o.tracks["pelvis_pos"]=[{"frame":0,"v":[0,0,-10]}]
    if "cat" in n:
        for k in o.tracks["bones"]["cat_neck_0"]: k["r"]=[30,20,0]  # its hips have another name
    e={"type":"animation","path":c,"taunt":exp(sc,o,a,"x"),"scene":sc.to_dict()}; b=modkit.source_motion(g,c,None)[1]; want=ac.rig_for(b).fk(*ac.frames_to_arrays(b,modkit.new_motion(g,e)[1]))[0]
    r=modkit.build_edit(g,e); p=S/"built.vnmclip_c"; p.write_bytes(r[c]); _,_,lp,lq=modkit.clip_motion(g,c,p); got=ac.rig_for(b).fk(lp,lq)[0]; m=min(len(got),len(want)); d=float(np.linalg.norm(got[:m]-want[:m],axis=2).max()); own=ac.rig_for(b).fk(*modkit.clip_motion(g,c)[2:])[0]; moved=float(np.linalg.norm(own[0]-got[0],axis=1).max())
    good=d<1.5 and moved>1; bad+=not good; print("PASS" if good else "FAIL",n,"compiled animation plays the edit",(round(d,2),round(moved,1)),flush=True)
print("bad",bad)
