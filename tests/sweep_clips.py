"""Every hero: open, edit, build motion; build and editor must equal the original / each other. clip_all.py part of parts"""
import sys,time; from where import R,S,HAT; R=str(R); sys.path[:0]=[R,R+r"\tools"]; sys.dont_write_bytecode=True
import numpy as np, modkit, anim_core as ac
from app import clip_edit; from app.scene_graph import export_character_to_taunt_entry as exp
g=modkit.Game(); k,n=int(sys.argv[1]),int(sys.argv[2]); bad=tot=0; t0=time.time()
for h in g.playable()[k::n]:
    cl=[c for c in g.clips(h)]; pick=[]
    for w in ("primary_stand_idle","stand_idle","dash_air_back","run_n.","reload_idle","icebeam_idle","melee_dash","ability"):
        for c in cl:
            if w in c and c not in pick:
                if not modkit.clip_info(g,c)["additive"]: pick.append(c); break
    for c in pick[:5 if time.time()-t0<60 else 2]:
        tot+=1
        try:
            sc,a=clip_edit.open_clip(g,h,c,None); o=sc.get_active_hero(); e={"type":"animation","path":c,"taunt":exp(sc,o,a,"x")}
            f,b,lp,lq=modkit.clip_motion(g,c); r=ac.rig_for(b); u=np.linspace(0,1,sc.total_frames()+1); L=ac.BaseMotion(r,lp,lq,[]); w0=r.fk(*L.at(u))[0]
            w1=r.fk(*ac.frames_to_arrays(b,modkit.new_motion(g,e)[1]))[0]; d1=np.linalg.norm(w0-w1,axis=2).max(0)
            for q in ("arm_upper_R","spine_2","ball_L"):
                if q in a.skeleton.by_name: 
                    for key in o.tracks["bones"].setdefault(q,[{"frame":0,"r":[0,0,0]}]): key["r"]=[35,-20,15]
            for key in o.tracks["pelvis_pos"]: key["v"][2]-=8
            e["taunt"]=exp(sc,o,a,"x"); w2=r.fk(*ac.frames_to_arrays(b,modkit.new_motion(g,e)[1]))[0]; m=sc.total_frames()//2; ev=sc.evaluate_scene(m,{o.asset_vpk_path:a})[o.uid]
            at={x["name"].lower():i for i,x in enumerate(b)}; d2=max((float(np.linalg.norm(ev.rig_local_w_pos[i]-w2[m][at[x.name.lower()]])),x.name) for i,x in enumerate(a.skeleton.bones) if x.name.lower() in at and "TWIST" not in x.name and not x.name.startswith("$"))
            ok=d1.max()<1.7 and d2[0]<.5
            if not ok: bad+=1; print("FAIL",h["name"],c.rsplit("/",1)[1],"unchanged",round(d1.max(),2),b[int(d1.argmax())]["name"],"edited",d2)
        except Exception as x: bad+=1; print("FAIL",h["name"],c.rsplit("/",1)[1],repr(x)[:200])
print(tot,"clips,",bad,"failed",round(time.time()-t0),"s")
