"""Round trip: game clip -> keys in the editor -> new clip. Compares world positions with the game's own."""
import sys,time; import where; from where import R,S,HAT; R=str(R); sys.path[:0]=[R,R+r"\tools"]
import numpy as np, modkit, anim_core as ac
from app import clip_edit
from app.scene_graph import export_character_to_taunt_entry as exp
g=modkit.Game(); ok=bad=0
def check(n,c,extra=""):
    global ok,bad; ok+=bool(c); bad+=not c; print("ok  " if c else "FAIL",n,extra)
def world(b,lp,lq): return ac.rig_for(b).fk(lp,lq)[0]
def trip(h,c,v=None):
    t=time.time(); sc,a=clip_edit.open_clip(g,h,c,v); t1=time.time()-t; o=sc.get_active_hero(); e={"type":"animation","path":c,"taunt":exp(sc,o,a,"x"),"scene":sc.to_dict()}
    fps,b,lp,lq=modkit.source_motion(g,c,v); f2,fr=modkit.new_motion(g,e); l2,q2=ac.frames_to_arrays(b,fr)
    return sc,a,o,e,b,world(b,lp,lq),world(b,l2,q2),t1
cases=[("Abrams","hideout_stand_idle"),("Abrams","dash_air_back"),("Abrams","melee"),("Yamato","melee_hit"),("Kelvin","dash_air_back"),("Kelvin","icebeam_idle"),("Haze","run"),("Billy","idle")]
for n,w in cases:
    h=g.hero(n); c=next(x for x in g.clips(h) if w in x.rsplit("/",1)[1] and not modkit.clip_info(g,x)["additive"])
    try: sc,a,o,e,b,w0,w1,t1=trip(h,c)
    except Exception as x: check(f"{n} {w}",False,repr(x)); continue
    m=min(len(w0),len(w1)); d=np.linalg.norm(w0[:m]-w1[:m],axis=2); i=np.unravel_index(d.argmax(),d.shape)
    check(f"{n} {c.rsplit('/',1)[1]} round trip",d.max()<1.5,f"frames {len(w0)}->{len(w1)} max {d.max():.2f} at {b[i[1]]['name']} mean {d.mean():.3f}, open {t1:.1f}s keys {sum(map(len,o.tracks['bones'].values()))} loop {sc.looping}")
    ev=sc.evaluate_scene(m//2,{o.asset_vpk_path:a})[o.uid]; at={x["name"].lower():k for k,x in enumerate(b)}
    dd=[(float(np.linalg.norm(ev.rig_world_pos[k]-w0[m//2][at[x.name.lower()]])),x.name) for k,x in enumerate(a.skeleton.bones) if x.name.lower() in at and not x.name.startswith("$") and "TWIST" not in x.name]
    check(f"   shown in the editor the same",max(dd)[0]<1.5,max(dd))
    o.tracks["pelvis_pos"]=[{"frame":0,"v":[0,0,-10]}]; o.tracks["bones"].setdefault("arm_upper_R",[{"frame":0,"r":[0,0,0]}]); 
    for k in o.tracks["bones"]["arm_upper_R"]: k["r"]=[40,30,0]
    e["taunt"]=exp(sc,o,a,"x"); _,fr=modkit.new_motion(g,e); w2=world(b,*ac.frames_to_arrays(b,fr))
    ev2=sc.evaluate_scene(m//2,{o.asset_vpk_path:a})[o.uid]
    dd=[(float(np.linalg.norm(ev2.rig_world_pos[k]-w2[m//2][at[x.name.lower()]])),x.name) for k,x in enumerate(a.skeleton.bones) if x.name.lower() in at and not x.name.startswith("$") and "TWIST" not in x.name]
    p=at["pelvis"]; rest=ac.rig_for(b).rest_wp[p]
    check("   edited: editor and game agree",max(dd)[0]<1.0 and np.allclose(w2[0][p]-rest,[0,0,-10],atol=.1),(max(dd),np.round(w2[0][p]-rest,1)))
where.need_mods(); mods=modkit.mod_animations(g); print([(m["name"],m["active"],len(m["clips"])) for m in mods]); check("mods found",len(mods)>=1)
h=g.hero("Yamato"); 
for c in mods[0]["clips"]:
    f=modkit.mod_clip(g,mods[0]["file"],c); v={"type":"animation","path":c,"clip":str(f)}
    sc,a,o,e,b,w0,w1,_=trip(h,c,v); m=min(len(w0),len(w1)); own=world(b,*modkit.clip_motion(g,c)[2:]); k=min(len(own),len(w0))
    check(f"mod clip {c.rsplit('/',1)[1]}",np.linalg.norm(w0[:m]-w1[:m],axis=2).max()<1.5,f"max {np.linalg.norm(w0[:m]-w1[:m],axis=2).max():.2f}; differs from the game by {np.linalg.norm(own[:k]-w0[:k],axis=2).max():.1f}")
if "build" in sys.argv:
    print("building"); r=modkit.build_edit(g,e); check("edited mod clip compiles",len(r[e["path"]])>500)
    from pathlib import Path; p=S/"built.vnmclip_c"; p.write_bytes(r[e["path"]]); _,_,lp,lq=modkit.clip_motion(g,e["path"],p); wb=world(b,lp,lq); m=min(len(wb),len(w1)); check("compiled clip plays the edit",np.linalg.norm(wb[:m]-w1[:m],axis=2).max()<1.5,f"{np.linalg.norm(wb[:m]-w1[:m],axis=2).max():.2f}")
print(ok,"passed,",bad,"failed")
