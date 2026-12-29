"""The animation review's findings"""
from base import *
import numpy as np
from app import posing, clip_edit; from app.scene_graph import export_character_to_taunt_entry as exp; from tools import anim_core as ac
w=make((1280,720)); pump(until=lambda:w.preview.look is not None); idle(w); st,an,pv=w.studio,w.pages["animations"],w.preview
w._make_editor(); w.editor.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); e=w.editor
def go(h): w.heroes.select(w.game.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w); w.show_page("animations"); pump(until=lambda:an.clips); idle(w)
def edit(c): an.select(c); idle(w); an._open(c); idle(w); an._edit(); idle(w); return e.scene.get_active_hero()
ed=lambda c:modkit.find_edit(st.project,"animation",c)
# real drag through the viewport's own signal path, far from rest
go("Rat King"); c=next(x for x in an.clips if "/dash_air_back." in x); o=edit(c); e.autokey=True; e._set_frame(e.scene.total_frames()//2)
eo=e.eval_objects[o.uid]; sk=e.loaded_assets[o.asset_vpk_path].skeleton; r=sk.rig
for b in ("hand_L","ankle_R"):
    p=eo.rig_local_w_pos[r.idx[b]].astype(float)+[0,0,2]; e._begin_edit("t"); e._apply_values(o.uid,posing.drag_limb(sk,eo.pelvis_offset,eo.bone_deltas,b,p,eo.base)); eo=e.eval_objects[o.uid]
    d=float(np.linalg.norm(eo.rig_local_w_pos[r.idx[b]]-p)); ok("drag lands at the mouse "+b,d<.6,d)
pl,bd=sk.mirror_pose(eo.pelvis_offset,eo.bone_deltas,base=eo.base); p2,b2=sk.mirror_pose(pl,bd,base=eo.base)
ok("mirroring twice gives the pose back",max(float(ac.qangle(ac.euler_to_q(np.array(b2.get(n,[0,0,0.]))),ac.euler_to_q(np.array(v)))) for n,v in eo.bone_deltas.items() if n.startswith(("arm_","leg_","spine")))<2.5)
e._saved_rev=e.rev
# trimming and extending
go("Mirage"); c=next(x for x in an.clips if "/reload_crouch_idle." in x); o=edit(c); a=e.loaded_assets[o.asset_vpk_path]; n=e.scene.total_frames()
W=lambda f:e.scene.evaluate_scene(float(f),{o.asset_vpk_path:a})[o.uid].rig_local_w_pos.copy(); w0=[W(f) for f in range(0,n//2,5)]
def built():
    b=w.game.skeleton(modkit.clip_info(w.game,c)["skeleton"]+"_c"); return ac.rig_for(b).fk(*ac.frames_to_arrays(b,modkit.new_motion(w.game,{"type":"animation","path":c,"taunt":exp(e.scene,o,a,"x")})[1]))[0]
b0=built()
for f2 in (n//2,n+20):
    e._set_scene_value("duration",f2/e.scene.fps); d=max(float(np.abs(W(f)-x).max()) for f,x in zip(range(0,n//2,5),w0)); b1=built(); m=min(len(b0),len(b1)); ok(f"length {n}->{f2}: same speed in editor and build",d<.01 and float(np.abs(b1[:m]-b0[:m]).max())<.6,(d,float(np.abs(b1[:m]-b0[:m]).max())))
e._saved_rev=e.rev
# hidden weapon and loop
go("Abrams"); c=next(x for x in an.clips if x.endswith("hideout_stand_idle.vnmclip_c")); an.select(c); an._open(c); idle(w); an._use_taunt(p1.load_manifest()["taunts"][1]); idle(w)
def gun(): m=pv.look.motion(c,ed(c)); i=m.names.index("weaponPivot"); return float(r2.fk(m.pos[0],m.rot[0])[0][i,2])
r2=pv.look.asset.skeleton.rig; ok("taunt hides the weapon",ed(c).get("hide_weapon") and an.chk_hide.isChecked() and gun()<-400)
o=edit(c); e._apply_values(o.uid,{"bone:head":[0,30,0]}); e._save_scene(); idle(w); ok("still hidden and ticked after editing",an.chk_hide.isChecked() and gun()<-400,gun())
an.chk_hide.setChecked(False); an._options(); idle(w); ok("unticking brings it back",gun()>-100 and not ed(c).get("hide_weapon"),gun())
c=next(x for x in an.clips if "/dash_air_back." in x); o=edit(c); e._apply_values(o.uid,{"bone:head":[0,30,0]}); e._save_scene(); idle(w)
gap=lambda:(lambda m:float(ac.qangle(m.rot[0],m.rot[-1]).max()))(pv.look.motion(c,ed(c))); g0=gap(); an.chk_loop.setChecked(True); an._options(); idle(w); g1=gap(); ok("Loop smoothly closes the seam",g0>20 and g1<1,(g0,g1))
an.chk_loop.setChecked(False); an._options(); idle(w); ok("and off again",abs(gap()-g0)<1)
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
