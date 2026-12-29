"""The animator's story: which hand holds the gun, files with several animations, loops, the way forward, and the Animation Editor beside it"""
from base import *
import json, subprocess
import numpy as np
from types import SimpleNamespace as NS
from tools import anim_core as ac
import where
from PySide6.QtWidgets import QFileDialog
from app import clip_edit, main_window as M, motion_file
from tools import asset_catalog
part=sys.argv[1] if len(sys.argv)>1 else "engine"
_CODE="""
import bpy, sys, math, json
from mathutils import Matrix, Vector
src,out,kind=sys.argv[sys.argv.index("--")+1:]
bpy.ops.wm.read_factory_settings(use_empty=True); sc=bpy.context.scene; sc.render.fps=30
bpy.ops.import_scene.gltf(filepath=src); rig=next(o for o in sc.objects if o.type=="ARMATURE"); low={b.name.lower():b for b in rig.pose.bones}; ad=rig.animation_data_create()
start={b.name:b.matrix_basis.copy() for b in rig.pose.bones}; W=rig.matrix_world
def action(name):
    act=bpy.data.actions.new(name); act.use_fake_user=True; ad.action=act
    for b in rig.pose.bones: b.matrix_basis=start[b.name]
def turn(n,axis,deg,f):
    b=low[n]; b.rotation_mode="QUATERNION"; r=(W@b.bone.matrix_local).to_3x3(); b.rotation_quaternion=(r.inverted()@Matrix.Rotation(math.radians(deg),3,axis)@r).to_quaternion(); b.keyframe_insert("rotation_quaternion",frame=f)
def move(v,f): b=low["pelvis"]; b.location=(W@b.bone.matrix_local).to_3x3().inverted()@Vector(v); b.keyframe_insert("location",frame=f)
action("Idle")
for f,k in ((1,0),(61,1),(121,0)): turn("spine_2","X",8*k,f); turn("arm_upper_l","Y",30+5*k,f); turn("finger_index_1_l","X",-40,f)
if kind!="lazy":
    action("Run")
    for f in range(25): s=math.sin(2*math.pi*f/24); move((0,-3.2*f/24,0),1+f); turn("leg_upper_l","X",-45*s,1+f); turn("leg_upper_r","X",45*s,1+f); turn("spine_1","X",18*abs(s),1+f)
if kind=="many":
    action("Reload")
    g=low["weapon"]; h=low["hand_r"]; gap=[]
    for f,k in ((1,0),(16,1),(31,1),(46,0)): turn("arm_upper_r","X",-45*k,f)
    g.rotation_mode="QUATERNION"
    for f in range(46):
        sc.frame_set(1+f); g.matrix=Matrix.Translation(h.matrix.translation+h.matrix.to_3x3()@Vector((0,.08+.004*f,0)))@h.matrix.to_3x3().to_4x4(); bpy.context.view_layer.update()
        g.keyframe_insert("location",frame=1+f); g.keyframe_insert("rotation_quaternion",frame=1+f); gap.append((W@g.matrix).translation.__sub__((W@h.matrix).translation).length/.0254)
    json.dump(gap,open(out+".json","w"))
    action("Dash")
    for f,y,k in ((1,0,0),(9,-1.8,1),(19,-4.2,1),(31,-5,0)): move((0,y,0),f); turn("spine_1","X",45*k,f); turn("leg_upper_l","X",-70*k,f)
sc.frame_start,sc.frame_end=1,31; sc.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=out,check_existing=False)
"""
g=modkit.Game(); where.need("Blender",g.blender); clip=lambda h,n:next(c for c in g.clips(g.hero(h)) if c.endswith(f"/{n}.vnmclip_c"))
def hero_glb(h,held=False):
    from app.mod_page_base import embed_glb
    f=T/f"{h[:6]}_{held}.glb"; embed_glb(asset_catalog.extract_asset_glb(g.hero(h)["model"],deadlock_dir=g.dir,log_cb=lambda _s:None),f)
    if held: clip_edit.put_in_hands(g,f,clip(h,"weapon_stand_idle"))
    return f
def blend(h,kind,held=False):
    code,out=T/"make.py",T/f"{h[:6]} {kind}.blend"; code.write_text(_CODE)
    if not out.exists():
        log=p1.run_blender(g.blender,code,hero_glb(h,held),out,kind); assert out.exists(),log[-900:]
    return out
def world(e,found=None):
    fps,fr=modkit.new_motion(g,e,found); b=modkit.canonical(g.skeleton(modkit.clip_info(g,e["path"])["skeleton"]+"_c")); r=ac.rig_for(b); lp,lq=ac.frames_to_arrays(b,fr); wp,wq=r.fk(lp,lq); return r.idx,wp,wq,lq
def imported(h,n,file,action="",**kw): c=clip(h,n); return core.tidy({"type":"animation","path":c,"file":str(file),"action":action,**modkit.import_options(g,c),**kw})
far=lambda I,wp,a,b:np.linalg.norm(wp[:,I[a]]-wp[:,I[b]],axis=1)
if part=="engine":
    # the gun's hand: the one it goes along with
    wrong=[]; n=0
    for h in ("Abrams","Billy"):
        for c in g.clips(g.hero(h)):
            k=c.rsplit("/",1)[1]
            if not any(w in k for w in ("weapon_run_","in_air_loop","dash_","parry","slide","reload_idle")) or "aim" in k: continue
            _f,b,lp,lq=modkit.clip_motion(g,c); r=ac.rig_for(modkit.canonical(b)); wp,wq=r.fk(lp,lq)
            for i in ac.props_off_root(r):
                near=ac.holding_hand(r,i,wp,wq)
                if near is None: continue
                q=ac.carrier(r,i); d=[(lambda a:float(np.linalg.norm(a-a[0],axis=1).mean()))(ac.qrot(ac.qconj(wq[:,x]),wp[:,q]-wp[:,x])) for x in (r.idx["hand_R"],r.idx["hand_L"])]
                if min(d)<1 and max(d)>3: n+=1; wrong+=[(h,k)] if near!=r.idx[("hand_R","hand_L")[int(np.argmin(d))]] else []
    ok("the gun is in the right hand",n>30 and not wrong,(n,wrong[:4]))
    f=blend("Abrams","many"); inside,first=p1.animations_in(f,g.blender); ok("all animations of a file are listed",{a:round(s,1) for a,s in inside}=={"Idle":4.0,"Run":.8,"Reload":1.5,"Dash":1.0} and first=="Dash",(inside,first))
    names=[a for a,_s in inside]; ok("the fitting one is suggested",[motion_file.fitting(names,clip("Abrams",c)) for c in ("weapon_run_n","reload_idle_round","weapon_stand_idle","parry")]==["Run","Reload","Idle",""],[motion_file.fitting(names,clip("Abrams",c)) for c in ("weapon_run_n","reload_idle_round","weapon_stand_idle","parry")])
    ok("plain names",motion_file.shown("Armature|Run|BaseLayer")=="Run" and motion_file.shown("Run")=="Run")
    F={}; I,wp,wq,lq=world(imported("Abrams","weapon_run_n",f,"Run"),F); ok("the chosen one is used",len(wp)==25 and F["own"] and F["way"]>100,(len(wp),F)); ok("a run stays on the spot",np.ptp(wp[:,I["pelvis"],0])<2)
    F={}; I,wp,wq,lq=world(imported("Abrams","weapon_stand_idle",f,"Idle"),F); ok("nothing taken out of an idle",F["way"]<1,F); ok("gun stays in the hand",far(I,wp,"weapon","hand_R").max()<12,far(I,wp,"weapon","hand_R").max())
    _f,b,op,oq=modkit.clip_motion(g,clip("Abrams","weapon_stand_idle")); grip=ac.qangle(lq[:,I["finger_index_1_R"]],oq[0,I["finger_index_1_R"]]).max(); free=ac.qangle(lq[:,I["finger_middle_1_L"]],oq[0,I["finger_middle_1_L"]]).max()
    rest=ac.rig_for(modkit.canonical(b)).rot[I["finger_middle_1_L"]]; ok("a hand without posed fingers keeps the game's grip",grip<.5,grip); ok("a posed hand is all the file's",ac.qangle(lq[:,I["finger_middle_1_L"]],rest).max()<.5 and free>1,free)
    F={}; I,wp,wq,lq=world(imported("Abrams","reload_idle_round",f,"Reload"),F); want=np.array(json.loads(Path(str(f)+".json").read_text())); d=far(I,wp,"weapon","hand_R"); ok("an animated gun moves as in Blender",F["props"]==["weaponPivot"] and np.abs(d-want)[:36].max()<.5,np.abs(d-want).max())
    try: world(imported("Abrams","parry",f,"Gone")); ok("an animation that is gone",False)
    except modkit.ModError as x: ok("an animation that is gone","no animation called \"Gone\"" in str(x),x)
    a=imported("Abrams","parry",f,"Idle"); ok("the choice reaches the working files",modkit._key(g,a)!=modkit._key(g,{**a,"action":"Dash"}))
    o={n:modkit.import_options(g,clip(h,n)) for h,n in (("Silver, werewolf","weapon_run_n"),("Abrams","dash_ground"),("Seven","in_air_loop"))}; ok("the game's runs and loops count as loops",o["weapon_run_n"]=={"loop":True,"on_spot":True} and o["in_air_loop"]["loop"] and not o["dash_ground"]["loop"],o)
    ok("loops by name",[bool(modkit._REPEATS.fullmatch(n)) for n in ("primary_run_355_nw","weapon_crouch_idle","in_air_loop_down","aim_run_n","primary_run_center","reload_crouch_idle","weapon_to_ooc_stand_idle","death_run_n")]==[True]*3+[False]*5)
    rig=ac.rig_for(modkit.canonical(b)); lp=np.repeat(rig.pos[None],9,0); lp[:,I["pelvis"],0]+=np.linspace(0,30,9); ok("a lunge stays, a long way goes",np.ptp(ac.on_the_spot(rig,lp,p1.FAR)[:,I["pelvis"],0])>29 and np.ptp(ac.on_the_spot(rig,lp)[:,I["pelvis"],0])<16)
if part=="guns":
    # an SMD with the gun of the hero's own clip: it has to move as it does there
    def smd(f,b,lp,lq,drop=()):
        E_=np.radians(ac.q_to_euler(lq))
        L=["version 1","nodes",*(f'{i} "{x["name"]}" {x["parent"]}' for i,x in enumerate(b)),"end","skeleton"]
        for t in range(len(lp)):
            L.append(f"time {t}"); eu=E_[t]; L+=[f"{i} "+" ".join(f"{v:.6f}" for v in (*lp[t,i],*eu[i])) for i in range(len(b)) if i not in drop]
        f.write_text("\n".join(L)+"\nend\n"); return f
    for h,n,t in (("Abrams","reload_idle_round","weapon"),("Haze","reload_idle","weapon_hand_R")):
        _f,b,lp,lq=modkit.clip_motion(g,clip(h,n)); b=modkit.canonical(b); r=ac.rig_for(b); gp,gq=r.fk(lp,lq); I=r.idx; rel=lambda P,Q:(ac.qrot(ac.qconj(Q[:,I["hand_R"]]),P[:,I[t]]-P[:,I["hand_R"]]),ac.qmul(ac.qconj(Q[:,I["hand_R"]]),Q[:,I[t]]))
        idle_=clip(h,"weapon_stand_idle") if h=="Abrams" else next(c for c in g.clips(g.hero(h)) if "stand_idle" in c and "reload" not in c); F={}; _i,wp,wq,_l=world({"type":"animation","path":idle_,"file":str(smd(T/f"{h}.smd",b,lp,lq))},F)
        a,q=rel(gp,gq); c,d=rel(wp,wq); m=min(len(a),len(c)); ok(f"{h}: the gun of an SMD moves in the hand as in the file",np.abs(a[:m]-c[:m]).max()<.3 and ac.qangle(q[:m],d[:m]).max()<2,(float(np.abs(a[:m]-c[:m]).max()),float(ac.qangle(q[:m],d[:m]).max()),F))
        # left at rest: the game's own grip
        L2,Q2=lp.copy(),lq.copy(); tops=[k for k in range(r.n) if any(ac.under(r,k,x) for x in ac.props_of(r))]; L2[:,tops],Q2[:,tops]=r.pos[tops],r.rot[tops]; F={}; _i,wp,wq,_l=world({"type":"animation","path":idle_,"file":str(smd(T/f"{h}2.smd",b,L2,Q2))},F); _f,b3,p3,q3=modkit.clip_motion(g,idle_); P,Q=ac.rig_for(modkit.canonical(b3)).fk(p3,q3)
        a,_q=rel(P,Q); c,_d=rel(wp,wq); ok(f"{h}: one that was not touched has the game's grip",np.abs(a[0]-c).max()<.3 and not F.get("props"),(float(np.abs(a[0]-c).max()),F.get("props")))
    # Haze's guns, turned and moved in Blender
    code=_CODE.replace('if kind=="many":','if kind=="spin":\n    action("Spin"); g=low["weapon_hand_r"]; g.rotation_mode="QUATERNION"; g0,q0=g.location.copy(),g.rotation_quaternion.copy()\n    for f,k in ((1,0),(16,1),(31,0)): turn("arm_upper_r","X",-45*k,f); g.rotation_quaternion=q0@Matrix.Rotation(math.radians(70*k),3,"Y").to_quaternion(); g.location=g0+Vector((0,.1*k,0)); g.keyframe_insert("rotation_quaternion",frame=f); g.keyframe_insert("location",frame=f)\nif kind=="many":')
    (T/"make2.py").write_text(code); f=T/"haze spin.blend"; log=p1.run_blender(g.blender,T/"make2.py",hero_glb("Haze"),f,"spin"); assert f.exists(),log[-900:]
    c=next(c for c in g.clips(g.hero("Haze")) if "stand_idle" in c and "reload" not in c); F={}; I,wp,wq,lq=world({"type":"animation","path":c,"file":str(f),"action":"Spin"},F); R=ac.qmul(ac.qconj(wq[:,I["hand_R"]]),wq[:,I["weapon_hand_R"]]); D=ac.qrot(ac.qconj(wq[:,I["hand_R"]]),wp[:,I["weapon_hand_R"]]-wp[:,I["hand_R"]])
    ok("Haze's gun turns in the hand as in Blender",abs(float(ac.qangle(R[15],R[0]))-70)<2 and abs(float(np.linalg.norm(D[15]-D[0]))-.1/.0254)<.3,(float(ac.qangle(R[15],R[0])),float(np.linalg.norm(D[15]-D[0])),F))
if part=="bodies":
    f=blend("Silver, werewolf","lazy"); F={}; I,wp,wq,lq=world(imported("Silver, werewolf","weapon_stand_idle",f),F); ok("the werewolf's own export is taken",F["own"] and len(wp)==121,F)
    F={}; world(imported("Abrams","weapon_stand_idle",f),F); ok("another skeleton is noticed",F["own"] is False,F)
    f=blend("Silver, werewolf","runs"); I,wp,wq,lq=world(imported("Silver, werewolf","weapon_run_n",f,"Run")); ok("the werewolf's run stays on the spot",np.ptp(wp[:,I["pelvis"],0])<2 and np.linalg.norm(wp[0]-wp[-1],axis=1).max()<1,np.ptp(wp[:,I["pelvis"],0]))
    f=blend("Abrams","lazy",True); code=T/"look.py"; code.write_text("""
import bpy, sys
bpy.ops.wm.open_mainfile(filepath=sys.argv[-1]); rig=next(o for o in bpy.context.scene.objects if o.type=="ARMATURE"); low={b.name.lower():b for b in rig.pose.bones}
print("GAPS",*(max(((rig.matrix_world@low["weapon"].matrix).translation-(rig.matrix_world@low["hand_r"].matrix).translation).length/.0254 for f in (1,61,121) if not bpy.context.scene.frame_set(f)) for _ in [0]))
""")
    log=p1.run_blender(g.blender,code,f); gap=float(log.split("GAPS")[1].split()[0]) if "GAPS" in log else 999; ok("saved for Blender with the gun in the hand",gap<12,gap)
    F={}; I,wp,wq,lq=world(imported("Abrams","weapon_run_n",f),F); _f,b,op,oq=modkit.clip_motion(g,clip("Abrams","weapon_run_n")); gp,gq=ac.rig_for(modkit.canonical(b)).fk(op,oq); ok("and an untouched gun has the game's grip",F["props"]==[] and abs(far(I,wp,"weapon","hand_R").max()-far(I,gp,"weapon","hand_R")[0])<.5,(far(I,wp,"weapon","hand_R").max(),far(I,gp,"weapon","hand_R")[0]))
    f=blend("Abrams","many"); e=imported("Abrams","dash_ground",f,"Dash"); I,wp,wq,lq=world(e); sc,asset=clip_edit.open_clip(g,g.hero("Abrams"),e["path"],e); src=sc.get_active_hero().base["src"]
    ok("the editor opens the same dash",src["on_spot"] and src["action"]=="Dash" and not sc.looping,(src,sc.looping)); from app.scene_graph import export_character_to_taunt_entry as exp
    J,wq2,_q,_l=world({"type":"animation","path":e["path"],"taunt":exp(sc,sc.get_active_hero(),asset,"x")}); ok("and gives it back unchanged",np.abs(wq2[:,J["pelvis"]]-wp[:,I["pelvis"]]).max()<1.5,np.abs(wq2[:,J["pelvis"]]-wp[:,I["pelvis"]]).max())
if part=="page":
    f=blend("Abrams","many"); w=make((1500,900)); idle(w); st,an=w.studio,w.pages["animations"]; w.heroes.select(g.hero("Abrams")["id"]); pump(until=lambda:w.preview.look and w.preview.look.hero["name"]=="Abrams"); w.show_page("animations"); pump(until=lambda:an.clips); idle(w)
    ed=lambda c:modkit.find_edit(st.project,"animation",c) or {}; seen=[]; picks=[]; real=motion_file.QDialog.exec
    def run(d):
        from PySide6.QtWidgets import QListWidget
        l=d.findChild(QListWidget); seen.append((l.currentItem().text(),[l.item(i).text() for i in range(l.count())])); d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); pump(.1); d.grab().save(str(S/"choose.png")); d.hide(); k=picks.pop(0) if picks else None
        if k is None: return 1
        if k=="": return 0
        l.setCurrentRow([i for i in range(l.count()) if l.item(i).text().startswith(k)][0]); return 1
    motion_file.QDialog.exec=run; c=clip("Abrams","weapon_run_n"); an.select(c); idle(w); an.import_motion(str(f)); idle(w); ok("asks which one, the run is selected",seen and seen[0][0].startswith("Run") and len(seen[0][1])==4,seen); ok("stored",ed(c).get("action")=="Run",ed(c)); ok("shown on the page","\"Run\"" in an.lbl.text() and an.b_action.isVisible(),an.lbl.text())
    ok("said what happened","plays \"Run\"" in w._said and "stays on the spot" in w._said and "stays on the spot" in an.lbl_note.text(),w._said); shot(w,"page")
    an._edit(); idle(w); e=w.editor; ok("a clip opens without waiting for Abrams' default",e is not None and e.scene.get_active_hero().base["src"]["action"]=="Run"); e._apply_values(e.scene.get_active_hero().uid,{"bone:head":[0,20,0]}); e._send_clip(); idle(w); ok("hand-made version",bool(ed(c).get("scene")))
    an.import_motion(str(f)); idle(w); ok("the same file again: same animation, no question",len(seen)==1 and ed(c).get("action")=="Run" and not ed(c).get("scene"),(len(seen),ed(c).get("action"))); ok("says that the hand-made one is replaced","hand-made version was replaced" in w._said,w._said); w.undo(); ok("undo brings it back",bool(ed(c).get("scene"))); w.redo(); idle(w)
    picks.append("Dash"); an._other_action(); idle(w); ok("another one from the same file",ed(c).get("action")=="Dash" and seen[-1][0].startswith("Run"),ed(c)); picks.append(""); an._other_action(); idle(w); ok("cancel changes nothing",ed(c).get("action")=="Dash")
    c=clip("Abrams","weapon_stand_idle"); an.select(c); idle(w); an.import_motion(str(f)); idle(w); ok("an idle says nothing about walking",ed(c).get("action")=="Idle" and "spot" not in w._said,w._said)
    motion_file.QDialog.exec=real; ok("no errors",not errors,errors)
if part=="editor":
    boxes=[]; QMessageBox.warning=lambda *a,**k:boxes.append(a[2]); e=M.MainWindow(); e.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); e.resize(1500,900); e._offer_recovery=lambda:None
    ok("Abrams isn't read before the window is there",not e.loaded_assets); stall[0]=0; e.show(); pump(until=lambda:e.loaded_assets,limit=20); pump(.3); ok("then he comes",M.ABRAMS_VPK in e.loaded_assets and e.eval_objects["abrams_main"] is not None,round(stall[0],2)); e.grab().save(str(S/"editor.png"))
    e.right_tabs.setCurrentWidget(e.asset_browser); pump(until=lambda:e.asset_browser._all_entries,limit=30); ok("the asset list comes when it is looked at",e.asset_browser.asset_list.count()>20,e.asset_browser.lbl_count.text())
    e._new_scene(); h=lambda:e.scene.get_active_hero(); e._apply_values(h().uid,{"pelvis_pos":[0,0,0]}); pose=lambda f:(e._set_frame(f),{k:list(v) for k,v in e.eval_objects[h().uid].bone_deltas.items()})[1]
    def same(a,b): return max((abs(x-y) for k in {*a,*b} for x,y in zip(a.get(k,[0,0,0]),b.get(k,[0,0,0]))),default=0)
    e._set_frame(0); e._apply_pose_stamp("Rest Pose"); a=pose(0); e._set_frame(20); e._apply_pose_stamp("Victory Cheer"); cheer=pose(20); ok("the first pose stays as it was",same(a,pose(0))<.01,same(a,pose(0))); ok("the new pose is there",same(a,cheer)>20)
    e._set_frame(40); e._apply_pose_stamp("Rest Pose"); e._set_frame(60); e._apply_pose_stamp("Fist Pump"); ok("poses in between stay too",same(cheer,pose(20))<.01 and same(a,pose(40))<.01,(same(cheer,pose(20)),same(a,pose(40))))
    e._undo(); ok("one step back takes one pose",same(a,pose(60))<.01 and same(cheer,pose(20))<.01,same(a,pose(60)))
    note=lambda:e.statusBar().currentMessage(); ok("nothing to say about the lights that are always there",e._left_out()==""); e._add_camera(); ok("a camera: only the hero goes into the game","Only the hero's moves" in note(),note()); e._add_light(); ok("a light too","Only the hero's moves" in note()); ok("told again with the taunt","stay in the editor" in e._left_out()); ok("no warnings",not boxes,boxes)
    f=blend("Abrams","many"); QFileDialog.getOpenFileName=lambda *a,**k:(str(f),""); asked=[]; real=motion_file.choose; motion_file.choose=lambda _p,name,found,first,goal="":(asked.append((name,len(found),first)),"Idle")[1]; e._import_file_to_scene(); ok("Import Animation File asks as well",asked==[(f.name,4,"Dash")] and e.scene.total_frames()==120 and not boxes,(asked,e.scene.total_frames(),boxes))
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
