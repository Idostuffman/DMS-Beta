"""What went wrong when a model, an animation, a picture and a shared mod were taken into the game for the first time, from Blender to the finished file"""
from base import *
import math, zipfile, numpy as np, anim_core, part_edit, accessories as acc, model_swap as ms, rig_engine
from PIL import Image
from things import thing
part=sys.argv[1] if len(sys.argv)>1 else "engine window"
if "engine" in part:
    g=modkit.Game(); haze=g.hero("Haze"); a=ms.hero_asset(g,haze["model"]); hn=set(ms._names(a))
    # skeletons as people name them
    lr=lambda *c:[x.replace("#",s) for s in "LR" for x in c]; LR=lambda *c:[x.replace("#",s) for s in("Left","Right") for x in c]
    S={"upper_/lower_":["root","hips","spine","chest","neck","head",*lr("shoulder.#","upper_arm.#","lower_arm.#","hand.#","upper_leg.#","lower_leg.#","foot.#","toe.#")],
     "arm.upper.L":["hips","spine","chest","neck","head",*lr("arm.upper.#","arm.lower.#","hand.#","leg.upper.#","leg.lower.#","foot.#")],
     "torso, no hips":["Torso","Head",*lr("Arm.#","ForeArm.#","Hand.#","Thigh.#","Calf.#","Foot.#")],
     "Left Upper Arm":["Hips","Torso","Neck","Head",*LR("# Shoulder","# Upper Arm","# Lower Arm","# Hand","# Upper Leg","# Lower Leg","# Foot")],
     "Bicep":["hips","spine","chest","neck","head",*lr("shoulder.#","bicep.#","forearm.#","hand.#","thigh.#","shin.#","foot.#")],
     "Auto-Rig Pro":["root.x","spine_01.x","spine_02.x","neck.x","head.x",*[n.replace("#",s) for s in "lr" for n in("shoulder.#","arm_stretch.#","forearm_stretch.#","hand.#","thigh_stretch.#","leg_stretch.#","foot.#","toes_01.#")]],
     "extruded":["Hips","Spine","Chest","Neck","Head",*lr("Shoulder.#","Arm.#","Arm.#.001","Arm.#.002","Leg.#","Leg.#.001","Leg.#.002","Leg.#.003")],
     "metarig":["spine","spine.001","spine.002","spine.003","spine.004","spine.005","spine.006",*lr("shoulder.#","upper_arm.#","forearm.#","hand.#"),*lr("pelvis.#","thigh.#","shin.#","foot.#","toe.#","heel.02.#")],
     "IK bones first":["hips","spine","chest","neck","head",*lr("hand.IK.#","foot.IK.#","elbow_pole.#","shoulder.#","upper_arm.#","forearm.#","hand.#","thigh.#","shin.#","foot.#")]}
    for k,n in S.items(): m=p1._resolve_bone_map(n,hn); ok(f"skeleton: {k}",all(c in m for c in p1._CORE),[c for c in p1._CORE if c not in m])
    # an animation: wrists, walking, the hero's own skeleton
    b=rig_engine.load_abrams_skeleton(); r=anim_core.rig_for(b); names=[x["name"] for x in b]; nofing=[i for i,n in enumerate(names) if "finger" not in n and "thumb" not in n]
    ok("own skeleton is known",p1._own_rig(r.rest_wp,names,r)); ok("another body is not",not p1._own_rig(r.rest_wp*[1,1.4,1],names,r)); ok("too few bones are not",not p1._own_rig(r.rest_wp[:5],names[:5],r))
    sub=[names[i] for i in nofing]; fr=np.repeat(r.rest_wp[None,nofing],3,0); fq=np.repeat(r.rest_wq[None,nofing],3,0); lp,lq=p1._retarget_import(r.rest_wp[nofing],r.rest_wq[nofing],fr,fq,sub,b); wp,wq=r.fk(lp,lq)
    def bend(p,s): e,h=(r.idx[f"{n}_{s}"] for n in("arm_lower","hand")); return p[h]-p[e]
    off=[float(anim_core.qangle(wq[1][[r.idx[f"hand_{s}"]]],r.rest_wq[[r.idx[f"hand_{s}"]]])[0]) for s in "LR"]; ok("wrists stay as they are without fingers in the file",max(off)<15,off)
    walk=np.repeat(r.pos[None],31,0); pel=r.idx["pelvis"]; walk[:,pel,0]+=np.linspace(0,90,31); walk[:,pel,2]+=np.sin(np.linspace(0,6.28,31)); on=anim_core.on_the_spot(r,walk)
    ok("a walk stays on the spot",abs(np.ptp(on[:,pel,0]))<.01 and np.ptp(on[:,pel,2])>1.5); sway=walk.copy(); sway[:,pel]=r.pos[pel]; sway[-1,pel,0]+=5; ok("a small step is kept",anim_core.on_the_spot(r,sway) is sway)
    clips={c for c in g.files if c.endswith(".vnmclip_c") and "/haze/" in c}; got={k:modkit.moves_or_repeats(g,next(c for c in sorted(clips) if c.endswith(f"/{k}.vnmclip_c"))) for k in("weapon_run_n","dash_ground","hideout_stand_idle")}
    ok("the game says what moves and what repeats",got=={"weapon_run_n":(True,True),"dash_ground":(True,False),"hideout_stand_idle":(False,True)},got)
    # a model that is exported again
    hat=thing("Top hat","hat"); src=ms.load_source(hat.file,g.blender); how=hat.take(); ok("remembers where it was measured",how.get("from"),how); again=part_edit.again({**how,"size":[1.6]*3},src,src); ok("a new version keeps size and place",again.get("size")==[1.6]*3 and again.get("from")==how["from"] and again.get("spot")=="hat",again)
    for deg in ([25,0,0],[0,40,-30],[10,-20,130]): ok(f"turn {deg} survives",np.abs(part_edit.turned(part_edit.angles(part_edit.turned(deg)))-part_edit.turned(deg)).max()<.01)
    # folders, a zip, a mod's name
    top=g.dir.parents[1]; ok("the folder above is understood",Path(p1.right_folder("deadlock_citadel_dir",str(top)))==g.dir,p1.right_folder("deadlock_citadel_dir",str(top))); ok("a wrong one stays as typed",p1.right_folder("deadlock_citadel_dir",str(T))==str(T))
    z=T/"mod.zip"
    with zipfile.ZipFile(z,"w") as f: f.writestr("read me.txt","x"); f.writestr("a/pak50_dir.vpk",b"123")
    ok("mod in a zip",modkit.mods_in_zip(z)==["a/pak50_dir.vpk"] and modkit.out_of_zip(z,"a/pak50_dir.vpk").read_bytes()==b"123")
    ok("a mod is called by its name",modkit.mod_name(Path("pak50_dir.vpk"),{modkit.MARKER:b'{"name":"Red Haze","author":"Kim"}'})=="Red Haze (by Kim)")
    ok("a HUD on a merged mod can be stored",isinstance(modkit._key(g,{"type":"hud","path":"hud","under":{"hud":"some.vcss_c"}}),str))
    # taunts without Team Fortress 2
    import importlib.util; sp=importlib.util.spec_from_file_location("own_copy",R/"tools/taunt_studio_pipeline.py"); q=importlib.util.module_from_spec(sp); sys.modules["own_copy"]=q; sp.loader.exec_module(q); seen=[]
    from tools import taunt_build; q._apply_path_overrides=lambda m:None
    def stop(m,*_): seen.append([t["id"] for t in m["taunts"]]); raise InterruptedError
    taunt_build.build=stop; log=[]; m={"paths":{"tf2_dir":str(T/"none")},"taunts":[{"id":"a","title":"Kick","source_type":"tf2_mdl"},{"id":"b","source_type":"studio_3d"}]}
    try: q.build_mod_from_manifest(m,log.append)
    except InterruptedError: pass
    ok("own taunts are built without TF2",seen==[["b"]] and any("Kick" in x for x in log),(seen,log)); m["taunts"]=m["taunts"][:1]
    try: q.build_mod_from_manifest(m,log.append); ok("says what is missing",False)
    except RuntimeError as e: ok("says what is missing","Kick" in str(e) and "Settings" in str(e),e)
if "window" in part:
    w=make((1500,900)); idle(w); st,pv,mo=w.studio,w.preview,w.pages["models"]; pan=mo.panel; w.pick_hero(w.game.hero("Haze")["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]=="Haze"); idle(w); parts=lambda:(mo._edit().get("parts") or [])
    # a hat from Blender is dropped onto the window
    f=T/"my hat.glb"; shutil.copy2(thing("Top hat","hat").file,f); [acc.forget(t.key) for t in acc.mine()]; answers[:]=["wear","hat"]; w.take_file(str(f)); idle(w)
    ok("asks what it is for",asked and [k for k,_l in asked[0][2]][:3]==["wear","part","models"],asked[:1]); ok("it is worn",len(parts())==1 and parts()[0]["model"].get("spot")=="hat",(parts(),errors))
    pan.open(parts()[0]["id"]); idle(w); pan.place["size",3].setValue(1.6); pan._placed(("size",3)); pan._commit(); idle(w)
    asked.clear(); answers[:]=["again"]; w.accessories.add_file(str(f)); idle(w); ok("a new version keeps its size",len(parts())==1 and parts()[0]["model"].get("size")==[1.6]*3 and len(acc.mine())==1,(parts(),len(acc.mine()),asked))
    n=len(parts()); asked.clear(); answers[:]=["show"]; w.accessories.wear(acc.mine()[0].key); idle(w); ok("not on twice by mistake",len(parts())==n and len(asked)==1,asked)
    # a second model while the page for a whole new one is open: it asks, except for a corrected version of the same body
    w.show_page("models"); mo.whole.setExpanded(True); body=T/"my body.glb"; shutil.copy2(HAT,body); asked.clear(); answers[:]=["models"]; w.take_file(str(body)); idle(w)
    ok("asks also with the whole model's section open",len(asked)==1 and bool(mo._edit().get("file")),(asked,errors)); asked.clear(); w.take_file(str(body)); idle(w); ok("the same body again is a new version of it",not asked,asked)
    answers[:]=[""]; w.take_file(str(f)); idle(w); ok("another model never replaces the body unasked",len(asked)==1,asked); st.put({**mo._edit(),"file":None}) ; idle(w)
    # a logo on the chest sits where one looks, and at once
    Image.new("RGBA",(200,200),(255,0,255,255)).save(T/"logo.png"); w.show_page("models"); pv.reset_view(); idle(w); pump(.3)
    pan._take(max(pan.pieces.all_parts(),key=lambda s:sum(int(m.sum()) for m in s.values()))); idle(w); t=time.time(); at,nn=pan._middle(); took=time.time()-t; seen=pan._in_view(); near=min(np.linalg.norm(pan._rest_point(h)[0]-at) for h in seen) if seen else 99
    ok("the place for a picture is found quickly",took<3,round(took,2)); ok("and can be seen",near<.5,near)
    # a new scene is empty
    from app.scene_graph import create_empty_scene; s=create_empty_scene(); o=s.get_active_hero(); ok("a new scene is empty",s.name=="My Taunt" and not any(o.tracks["bones"].values()) and not o.tracks["pelvis_pos"],o.tracks)
    ok("no errors",not errors,errors)
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
