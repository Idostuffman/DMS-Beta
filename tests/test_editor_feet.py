"""Fixes after the review of group 2"""
from base import *
import copy, wave, numpy as np, faulthandler
from app import main_window as M, scene_graph as sg, channels as chn, plant, retime
import tools.anim_core as ac
B=QMessageBox.StandardButton; QMessageBox.question=lambda *a,**k:B.Discard; warn=[]; QMessageBox.warning=lambda *a,**k:(warn.append(a[2]),B.Cancel)[1]; QMessageBox.information=lambda *a,**k:warn.append(a[2])
e=M.MainWindow(); e.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); e.resize(1500,900); e._offer_recovery=lambda:None; e.show(); pump(until=lambda:e.loaded_assets); pump(.3); h=lambda:e.scene.get_active_hero()
def crouch(loop=False):
    s=sg.create_default_scene(); s.fps=30; s.duration=2; s.looping=loop; e.timeline.set_mode("dope"); o=s.get_active_hero(); o.tracks["pelvis_pos"]=[{"frame":0,"v":[0.,0.,0.]},{"frame":60,"v":[0.,0.,0.]}]; o.tracks["bones"]={"pelvis":[{"frame":0,"r":[0.,0.,0.]},{"frame":60,"r":[0.,0.,0.]}]}; e._start_scene(s,None); pump(.1)
    e.viewport.pins={"ankle_L","ankle_R"}; e._set_frame(60); e._one_shot("crouch",h().uid,{"pelvis_pos":[0.,0.,-18.]}); e.viewport.pins=set()
    for b in ac.LIMBS["ankle_L"]+ac.LIMBS["ankle_R"]:
        if not any(k["frame"]==0 for k in h().tracks["bones"].get(b,[])): chn.set_value(h().tracks,f"bone:{b}",0,[0.,0.,0.])
    e.rev+=1; e.refresh(); e._plant_feet(True)
rig=lambda:e.loaded_assets[h().asset_vpk_path].skeleton.rig
def feet(): return np.array([[e.scene.evaluate_scene(float(f),e.loaded_assets)[h().uid].rig_local_w_pos[rig().idx[x]] for x in plant.FEET] for f in range(e.scene.total_frames()+1)])
def leg(b,f): return np.array(e.scene.evaluate_scene(float(f),e.loaded_assets)[h().uid].bone_deltas.get(b,[0.,0.,0.]))
drift=lambda F:float(np.linalg.norm(F-F[0],axis=2).max())
crouch(); ok("crouch holds",drift(feet())<.02,drift(feet()))
t=time.time(); feet(); a_=time.time()-t; h().planted=[]; t=time.time(); feet(); b_=time.time()-t; e._plant_feet(True); print(f'   per frame: planted {a_/61*1000:.1f} ms, plain {b_/61*1000:.1f} ms')
PART=sys.argv[1] if len(sys.argv)>1 else ''
# body over a range
e.timeline.set_mode("motion"); e.timeline.motion.ts=chn.TimeSelection(10,20,40,50); e._set_frame(30); eo=e.eval_objects[h().uid]; p=[eo.pelvis_offset[0],eo.pelvis_offset[1]+5,eo.pelvis_offset[2]]; e._one_shot("sway",h().uid,{"pelvis_pos":p}); d=drift(feet()); ok("body moved over a range: feet stay",d<.05,round(d,3)); y=e.eval_objects[h().uid].pelvis_offset[1]; ok("and it did move",abs(y-5)<.05,y)
e._set_frame(33); e._one_shot("turn",h().uid,{"bone:pelvis":[0.,0.,15.]}); d=drift(feet()); ok("and turned",d<.1,round(d,3))
# posing the planted leg itself
crouch(); b=ac.LIMBS["ankle_L"][1]; e.timeline.set_mode("motion"); e.timeline.motion.ts=chn.TimeSelection(0,0,60,60); e._set_frame(30); was=np.array([leg(b,f) for f in range(61)]); e._one_shot("none",h().uid,{f"bone:{b}":leg(b,30).tolist()}); now=np.array([leg(b,f) for f in range(61)]); ok("planted leg: no change changes nothing",np.abs(now-was).max()<.3,round(float(np.abs(now-was).max()),3)); d=drift(feet()); ok("and the foot stays",d<.1,round(d,3))
e._undo(); v=leg(b,30); e._one_shot("bend",h().uid,{f"bone:{b}":(v+[0,0,10]).tolist()}); d=np.abs(leg(b,30)-v-[0,0,10]).max(); ok("bent as asked",d<.3,d)
e._begin_edit("drag"); 
for i in range(1,6): e._apply_values(h().uid,{f"bone:{b}":(leg(b,30)*0+v+[0,0,2*i]).tolist()})
e._end_edit(); ok("dragging adds up right",np.abs(leg(b,30)-v-[0,0,10]).max()<.3,leg(b,30)-v)
if PART=='b':
    crouch(); e.timeline.set_mode("motion"); e.timeline.motion.ts=chn.TimeSelection(10,20,40,50); e._set_frame(30); eo=e.eval_objects[h().uid]; p=list(eo.pelvis_offset); e._begin_edit("drag"); ts=[]
    for i in range(1,9): t=time.time(); e._apply_values(h().uid,{"pelvis_pos":[p[0],p[1]+i*.6,p[2]],"bone:pelvis":[0.,0.,2.*i]}); ts.append(time.time()-t)
    e._end_edit(); print("   drag step ms",[round(x*1000) for x in ts]); ok("dragging the body is quick enough",sorted(ts)[4]<.15); ok("feet stay after the drag",drift(feet())<.2,drift(feet()))
    # unkeyed pose and undo
    crouch(); e._set_autokey(False); e._set_frame(20); uid=h().uid; e._one_shot("x",uid,{"bone:head":[0.,30.,0.]}); f0=e.scene.fps; e._on_fps_changed(24); e._set_scene_value("looping",True); e._plant_feet(False); ok("fps, loop, plant keep the pose",len(e.pending)==1)
    e._undo(); a=bool(h().planted); e._undo(); b_=e.scene.looping; e._undo(); ok("undone one by one, pose stays",a and not b_ and e.scene.fps==f0 and len(e.pending)==1,(a,b_,e.scene.fps,len(e.pending))); e._redo(); ok("redo keeps it too",e.scene.fps==24 and len(e.pending)==1); e._undo(); e._undo(); ok("then the pose goes",not e.pending); e._set_autokey(True)
    e._toggle_play(); e._plant_feet(False); ok("Plant Feet while playing plays on",e.playing); e._toggle_play()
# trims of a planted crouch from the menu
from app.dialogs.length_dialog import LengthDialog
LengthDialog.ask=classmethod(lambda c,p,k,f,t,fps:{"length":90,"pause":15,"cut":10}[k])
for key,fr in (("start",20),("end",40),("pause",30),("cut",25),("length",0)) if PART!="b" else ():
    crouch(); home=feet()[0]; e._set_frame(fr); e._clip_tool(key); d=float(np.linalg.norm(feet()-home,axis=2).max()); ok(f"{key}: feet stay",d<.1,(round(d,3),e.scene.total_frames()))
    e._undo(); ok("  undo",e.scene.total_frames()==60 and drift(feet())<.02)
if PART=='a': print(f'{n_ok[0]} passed, {n_ok[1]} failed'); sys.stdout.flush(); os._exit(0)
# a clip tool with an unkeyed pose asks
crouch(); e._set_autokey(False); e._set_frame(20); e._one_shot("x",h().uid,{"bone:head":[0.,30.,0.]}); said=[]; old=e._settle_pending; e._settle_pending=lambda:(said.append(1),False)[1]; e._clip_tool("start"); ok("unkeyed pose asked about, nothing lost",said==[1] and e.pending and e.scene.total_frames()==60); e._settle_pending=old; e.pending.clear(); e._set_autokey(True)
# kinds of new keys
s=e.scene; o=h(); o.tracks["bones"]["head"]=[{"frame":0,"r":[0.,0.,0.],"i":"step"},{"frame":40,"r":[0.,40.,0.],"i":"ease"},{"frame":60,"r":[0.,0.,0.]}]; chn.set_value(o.tracks,"bone:head",20,[0,10,0]); chn.set_value(o.tracks,"bone:head",50,[0,20,0]); ok("new keys go on like the one before",[k.get("i") for k in o.tracks["bones"]["head"]]==["step","step","ease","smooth",None],[k.get("i") for k in o.tracks["bones"]["head"]])
# trimmed looping hero clip: shown closed
from app import clip_edit
g=modkit.Game(); hero=g.hero("Abrams"); c=next(x for x in g.clips(hero) if x.endswith("hideout_stand_idle.vnmclip_c")); sc,a=clip_edit.open_clip(g,hero,c,None); la={sc.get_active_hero().asset_vpk_path:a}; retime.end_here(sc,37,la); T=sc.total_frames(); u=sc.get_active_hero().uid; P=lambda f:sc.evaluate_scene(float(f),la)[u].rig_world_pos; ok("trimmed loop ends where it starts",np.abs(P(0)-P(T)).max()<.05,np.abs(P(0)-P(T)).max())
fr=modkit.new_motion(g,{"type":"animation","path":c,"taunt":sg.export_character_to_taunt_entry(sc,sc.get_active_hero(),a,"x")})[1]; bones=g.skeleton(modkit.clip_info(g,c)["skeleton"]+"_c"); w=ac.rig_for(bones).fk(*ac.frames_to_arrays(bones,fr))[0]; at={x["name"].lower():k for k,x in enumerate(bones)}; ks=[(i,at[x.name.lower()]) for i,x in enumerate(a.skeleton.bones) if x.name.lower() in at and not x.name.startswith("$") and "TWIST" not in x.name.upper()]; d=max(float(np.linalg.norm(P(f)[[i for i,_ in ks]]-w[f][[j for _,j in ks]],axis=1).max()) for f in range(T-9,T+1)); ok("shown as built",d<.15,round(d,3))
step=max(float(np.abs(P(f+.5)-P(f)).max()) for f in range(T-10,T)); ok("no jump where it begins",step<1.5,round(step,2))
from app.mod_audio import decode
for ch in (1,2):
    x=np.random.default_rng(0).integers(-2**23,2**23,(500,ch)).astype("<i4"); f=T_=S/"w24.wav"; q=wave.open(str(f),"wb"); q.setnchannels(ch); q.setsampwidth(3); q.setframerate(48000); q.writeframes(x.view(np.uint8).reshape(-1,4)[:,:3].tobytes()); q.close(); y,rt=decode(f); ok(f"24 bit, {ch} channels",rt==48000 and y.shape==x.shape and np.array_equal(y,x>>8)); f.unlink()
ok("no errors",not errors and not warn,(errors,warn)); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
