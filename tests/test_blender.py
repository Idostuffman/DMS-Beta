"""A hero out to Blender and back: every bone, changed animations, changed shapes, the window, and noticing a save."""
from base import *
import json, subprocess, re; import numpy as np; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
from app import blender_window as bw
from app.mod_preview import Look, Motion
from tools import blender_link as bl, anim_core as ac
part=sys.argv[1] if len(sys.argv)>1 else "bones"; opened=[]; bw.launch=lambda b,f: opened.append(f)
START='''import bpy,sys
bpy.ops.wm.open_mainfile(filepath=sys.argv[sys.argv.index("--")+1])
arm=next(o for o in bpy.data.objects if "dms" in o); A=bpy.data.actions; ob=lambda n: bpy.data.objects[n]
def curves(a): return [c for l in a.layers for s in l.strips for b in s.channelbags for c in b.fcurves]
def plain(): bpy.ops.object.mode_set(mode="OBJECT") if bpy.context.mode!="OBJECT" else None
'''
def blender(file,code):
    """Changes the file as a person would, and saves it."""
    s=T/f"edit_{file.stem.replace(' ','_')}.py"; s.write_text(START+code+"\nbpy.context.preferences.filepaths.save_version=0\nbpy.ops.wm.save_mainfile()\nprint('EDIT DONE')",encoding="utf-8")
    r=subprocess.run([g.blender,"-b","--factory-startup","--python-exit-code","1","--python",str(s),"--",str(file)],capture_output=True,text=True,errors="replace"); assert "EDIT DONE" in r.stdout,(r.stdout+r.stderr)[-1500:]
HAND='''
for c in curves(A["%s"]):
    if c.data_path=='pose.bones["Handle hand_R"].location' and c.array_index==0:
        for k in c.keyframe_points: k.co.y+=0.0254*4
        c.update()
'''
def clip(h,n): return next(c for c in g.clips(h) if c.endswith(f"/{n}.vnmclip_c"))
def make_file(name,clips,few=False,mine=None,out=None):
    h=g.hero(name); L=Look(g,h); src=bw.asset_catalog.extract_asset_glb(h["model"],deadlock_dir=g.dir,log_cb=lambda s:None); glb=T/f"{name}.glb"; bw.embed_glb(src,glb)
    if (x:=src.with_suffix(".hidden.json")).exists(): shutil.copy2(x,glb.with_suffix(".hidden.json"))
    f=out or T/f"{name}.blend"; off=bl.make(g.blender,h,L.asset,glb,[(c,bw.stem(c),lambda c=c:L.motion(c,None)) for c in clips],f,few=few); return h,L,f,off
def compare(L,c,moved,bones,f,action):
    cb,lp,lq=bl.motion_of(g,L.asset,c,moved,bones,f,action); _f,_b,op,oq=modkit.clip_motion(g,c); op,oq=bl.at_rate(op,oq,_f); R=ac.rig_for(cb); a,b=R.fk(lp,lq),R.fk(op,oq)
    return np.linalg.norm(a[0]-b[0],axis=2),ac.qangle(a[1],b[1]),[x["name"] for x in cb]
if part=="window":
    w=make(); w.open_start() if False else None; pump(until=lambda:w.game and w.hero and w.preview.look,limit=90); idle(w); g=w.game
else: g=core.SafeGame()
if not setup_window.check.is_it(setup_window.check.BY_KEY["blender"],g.blender): print("SKIP no Blender on this PC",flush=True); os._exit(0)

if part=="bones":
    name=sys.argv[2]; names={"Haze":["reload_idle","weapon_run_n","weapon_stand_idle"],"Abrams":["reload_idle_start","weapon_stand_idle","weapon_run_n"]}[name]; H=g.hero(name); C=[clip(H,n) for n in names]
    H,L,f,_=make_file(name,C); r=bl.read(g.blender,f); ok("untouched: nothing comes back",not r["changed"] and not r["gone"] and not r["moves"],(r["changed"],list(r["moves"])))
    r=bl.read(g.blender,f,True)
    for c,n in zip(C,names):
        d,a,_n=compare(L,c,r["moves"][n],r["bones"],f,n); ok(f"{n}: every bone within 0.1 inch and 1 degree",d.max()<.1 and a.max()<1,(round(d.max(),4),round(a.max(),3)))
    n=names[0]; blender(f,HAND%n+'\nA["%s"].copy().name="My wave"; A["My wave"].use_fake_user=True\n'%names[1]); r=bl.read(g.blender,f); ok("only what was changed is read",set(r["moves"])=={n,"My wave"} and not r["changed"],(list(r["moves"]),r["changed"]))
    d,a,b=compare(L,C[0],r["moves"][n],r["bones"],f,n); d=dict(zip(b,d.max(0))); ok("the hand moved, the other hand and the feet did not",d["hand_R"]>1 and max(d["hand_L"],d["ankle_L"],d["head"])<.01,{k:round(float(d[k]),2) for k in ("hand_R","hand_L","ankle_L","head")})
    R=L.asset.skeleton.rig; tops=ac.props_of(R); grip=[R.names[k] for k in tops if (h:=ac.holding_hand(R,k,*R.fk(L.motion(C[0],None).pos,L.motion(C[0],None).rot))) is not None and R.names[h]=="hand_R"]; grip=[x for x in grip if x in d] or [x for x in d if "weapon" in x.lower() and x.endswith("_R")]; ok("and what it holds moved along",grip and all(d[x]>1 for x in grip),{x:round(float(d[x]),2) for x in grip})
    P=modkit.new_project(); new=bl.changes(g,L,f,r,P,g.clips(H)); ok("one change, and the wave belongs nowhere",new["clips"]==[C[0]] and new["lost"]==["My wave"],(new["clips"],new["lost"]))
    e=new["edits"][0]; m=L.motion(C[0],e); o=L.motion(C[0],None); ok("the studio plays it",m.count==o.count and np.abs(m.rot-o.rot).max()>.01,(m.count,o.count))
    bl.remember(f,r["marks"]); ok("used: nothing new",not bl.read(g.blender,f)["moves"])
    H,L,f2,off=make_file(name,C,True,out=T/"few.blend"); r=bl.read(g.blender,f2,True)
    for c,n in zip(C,names): d,_a,b=compare(L,c,r["moves"][n],r["bones"],f2,n); ok(f"{n} with fewer keys",d.max()<=off[n]+.05,(r["count"][n],"keys of",len(d),"off",round(d.max(),3),"said",round(off[n],3)))
    cc=modkit.build(g,{**P,"edits":[{**e,"id":"1","on":True}]},log=lambda s:None) if False else None
elif part=="shape":
    H,L,f,_=make_file("Abrams",[]); half=sys.argv[2]; P=modkit.new_project()
    def back(code,mine=P):
        t=T/f"s{len(list(T.glob('s*.blend')))}.blend"; shutil.copy2(f,t); shutil.copy2(bl.side_file(f),bl.side_file(t)); blender(t,code); r=bl.read(g.blender,t); return bl.changes(g,L,t,r,mine,g.clips(H))
    if half=="new":
        new=back('plain()\nfor v in ob("abrams.gun_model").data.vertices: v.co.z+=0.0254'); e=new["edits"][0]; ok("only the gun is replaced",e["replace"]==["gun_model"] and new["parts"]==["gun_model"],(e["replace"],e["skip"]))
        a,own,kind=L.compose(e); v=lambda x,n:np.concatenate([p.v_rest for p in x.primitives if p.mesh_name.endswith(n)]); d=v(a,"gun_model").max(0)-v(L.visible,"gun_model").max(0); ok("moved by one inch, at the right place",abs(np.linalg.norm(d)-1)<.02,d.round(3)); ok("with the game's pictures",kind=="native" and own[-1].endswith("abrams_gun.vmat_c"),own[-1])
        new=back('''plain()
bpy.ops.mesh.primitive_cube_add(size=.2,location=(0,0,2.2)); c=bpy.context.object; c.name="Hat"; m=bpy.data.materials.new("Red"); m.use_nodes=True; next(n for n in m.node_tree.nodes if n.type=="BSDF_PRINCIPLED").inputs["Base Color"].default_value=(1,0,0,1); c.data.materials.append(m)
c.vertex_groups.new(name="head").add(range(8),1,"REPLACE"); c.parent=arm; c.modifiers.new("a","ARMATURE").object=arm'''); e=new["edits"][0]; a,own,kind=L.compose(e); hat=[p for p in a.primitives if p.mesh_name=="Cube"]; ok("a new piece comes along",new["parts"]==["Hat"] and len(hat)==1,(new["parts"],e["replace"],e["skip"]))
        j=a.skeleton.bones[int(hat[0].joint_indices[0][hat[0].joint_weights[0].argmax()])].name; ok("and hangs on the head",j=="head" and 7<np.ptp(hat[0].v_rest,axis=0).max()<9,(j,np.ptp(hat[0].v_rest,axis=0)))
        new=back('plain()\nbpy.data.objects.remove(ob("abrams.book_model"))'); e=new["edits"][0]; ok("a deleted part is hidden",e["hide"]==["book_model"] and not e.get("file"),e)
    else:  # a coloured part goes along to the changed body
        k=next(k for k,r in L.pieces.regions.items() if "coat" in r.prim.material_name.lower()); from tools import model_parts; sel={k:np.ones(len(L.pieces.regions[k].tri),bool)}; Q={**P,"edits":[{"id":"m","type":"model","path":H["model"],"on":True,"all_points":True,"parts":[{"id":"c","name":"Coat","sel":model_parts.pack(sel),"color":{"hue":120}}]}]}
        new=back('plain()\nob("abrams.abrams_model").data.vertices[0].co.z+=0.01',Q); e=new["edits"][0]; s=e["parts"][0]["sel"] if e.get("parts") else {}; ok("what was coloured stays coloured",len(s)==1 and next(iter(s)).startswith("own:") and not new["lost_parts"],(list(s),new.get("lost_parts"))); ok("and the switch for heavy models stays as it was",e.get("all_points") is True)
        a,own,_k=L.compose(e); ok("on the coat alone",sum(o.startswith("part:c") for o in own)==1 and "coat" in next(p.material_name for p,o in zip(a.primitives,own) if o.startswith("part:c")).lower(),own)
        proj={**P,"edits":[{"id":"m1","type":"model","path":H["model"],"hero":H["id"],"on":True,"hide":["book_model"],"parts":[{"id":"p1","name":"Coat","sel":model_parts.pack(sel),"move":[0.0,0.0,4.0],"color":{"hue":90}}]}]}
        comp=T/"composed.blend"; bw.make_file(g,L,proj,[],to=comp); cr=bl.read(g.blender,comp)
        ok("composed hero with hidden & moved parts exports cleanly",not cr["changed"] and not cr["gone"] and len(cr["info"]["bones"])>50 and not any("book" in s.lower() for s in cr["marks"]["shape"]),(cr["changed"],cr["gone"],list(cr["marks"]["shape"])))
        o=next(x for x in g.objects() if x["model"].endswith("ammo_stand.vmdl_c")); L2=Look(g,o); src=bw.asset_catalog.extract_asset_glb(o["model"],deadlock_dir=g.dir,log_cb=lambda s:None); bw.embed_glb(src,T/"o.glb"); f3=T/"stand.blend"; bl.make(g.blender,o,L2.asset,T/"o.glb",[],f3)
        r=bl.read(g.blender,f3); ok("an object without bones: untouched",not r["changed"] and not r["moves"],r["changed"]); blender(f3,'plain()\nfor o in bpy.data.objects:\n    if o.type=="MESH":\n        for v in o.data.vertices: v.co*=2'); new=bl.changes(g,L2,f3,bl.read(g.blender,f3),P,[])
        a=L2.compose(new["edits"][0])[0]; h=lambda x:np.ptp(np.concatenate([p.v_rest for p in x.primitives]),axis=0).max(); ok("twice the size comes back",abs(h(a)/h(L2.visible)-2)<.02,h(a)/h(L2.visible))
elif part=="many":
    w=make(); pump(until=lambda:w.game and w.hero and w.preview.look,limit=90); idle(w); g=w.game; H=w.hero; w.show_page("animations"); an=w.pages["animations"]; pump(until=lambda:an.clips); idle(w); names=["weapon_run_n","weapon_stand_idle","reload_idle_start"]; C=[clip(H,n) for n in names]
    H,L,f,_=make_file(H["name"],C); out=T/"many.glb"; blender(f,(HAND%names[0]+HAND%names[1]).replace("0.0254*4","0.0254*.5")+f'A["reload_idle_start"].name="nothing of his"\nplain()\nbpy.ops.export_scene.gltf(filepath={str(out)!r},export_format="GLB",export_animation_mode="ACTIONS",export_force_sampling=True,export_optimize_animation_size=False)')
    an._open(C[0]); idle(w); answers[:]=["all"]; an.import_motion(str(out)); idle(w); got=[c for c in an.clips if w.studio.has("animation",c)]; ok("asked, and both are in their places",set(got)==set(C[:2]) and "2 of the 3" in asked[-1][1],(got,asked[-1:]))
    for c in got:
        m,o=w.preview.look.motion(c,w.studio.edit("animation",c)),L.motion(c,None); R=L.asset.skeleton.rig; k=[i for i,n in enumerate(R.names) if n in ("pelvis","head","hand_L","hand_R","ankle_L","ankle_R","arm_lower_L","leg_lower_R")]; n=min(m.count,o.count); d=np.linalg.norm(R.fk(m.pos,m.rot)[0][:n][:,k]-R.fk(o.pos,o.rot)[0][:n][:,k],axis=2).max(); ok(f"{bw.stem(c)} has the hand half an inch further and nothing else",abs(m.count-o.count)<=1 and .3<d<1,(m.count,o.count,round(d,3)))
    w.studio.undo(); ok("one step to undo",not any(w.studio.has("animation",c) for c in C)); ok("no errors",not errors,errors)
else:
    H=w.hero; print("hero",H["name"]); from app.blender_window import BlenderWindow
    BlenderWindow.open=lambda self:(self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True),QDialog.open(self)); win=lambda:next((x for x in app.topLevelWidgets() if isinstance(x,BlenderWindow) and x.isVisible()),None)
    w.show_page("animations"); an=w.pages["animations"]; pump(until=lambda:an.clips); idle(w); c=next(c for c in an.clips if bw.stem(c).startswith("reload_") and not g.additive(c)); an._open(c); idle(w); an.b_blender.click(); pump(until=win); s=win()
    ok("this animation is ticked",s.chosen()==[c] and s.list.item(0).checkState()==Qt.CheckState.Checked,s.chosen()); ok("time and size are said",re.search(r"about \d+ (seconds|minutes?) and \d+ MB",s.lbl.text()),s.lbl.text())
    s.r_fewer.click(); pump(until=lambda:"too quick" in s.lbl_keys.text(),limit=20); ok("too quick for fewer keys: says so","too quick" in s.lbl_keys.text(),s.lbl_keys.text()); q=next(c for c in s.clips if bw.stem(c)=="weapon_stand_idle"); s._ticked={q}; s._filter(); s._count(); pump(until=lambda:"instead of" in s.lbl_keys.text(),limit=20); ok("the difference is shown","inches" in s.lbl_keys.text(),s.lbl_keys.text()); s._ticked={c}; s._filter(); shot(s,"window"); s.r_all.click(); pump(.1); ok("all: says it takes longer","minute" in s.lbl.text(),s.lbl.text())
    s.make(); pump(until=lambda:"Reading animation 3" in s.lbl.text(),limit=30); shot(s,"working"); t=time.time(); s.b_no.click(); pump(until=lambda:not s.working,limit=15); ok("it can be stopped",time.time()-t<5 and not list(bw.FOLDER.glob("*.blend")) and not opened,round(time.time()-t,1)); idle(w)
    s.r_some.click(); s.r_every.click(); s.make(); pump(until=lambda:opened,limit=60); idle(w); f=opened[0]; ok("made and opened",f.exists() and f.name==f"{H['name']}.blend" and win() is None,f.name); print("  ",f.stat().st_size>>20,"MB")
    L=w.preview.look; n=bw.stem(c); pump(3); ok("nothing is offered for the new file",w.blender.bar.isHidden())
    blender(f,HAND%n); t=time.time(); pump(until=lambda:not w.blender.bar.isHidden(),limit=30); ok("a save is noticed soon (alone it takes 5 seconds)",not w.blender.bar.isHidden() and time.time()-t<20,round(time.time()-t,1)); ok("and says what changed",core.clip_name(c) in w.blender.bar.lbl.text(),w.blender.bar.lbl.text()); w.show_page("animations"); shot(w,"offer")
    ok("not in the mod yet",not w.studio.has("animation",c)); w.blender.bar.b_no.click(); pump(3); ok("not now: quiet",w.blender.bar.isHidden() and not w.studio.has("animation",c)); blender(f,"arm['x']=1"); pump(until=lambda:not w.blender.bar.isHidden(),limit=30); ok("the next save offers it again",not w.blender.bar.isHidden())
    w.blender.bar.b_all.click(); idle(w); e=w.studio.edit("animation",c); ok("used",e.get("file","").endswith(".dmsm") and w.preview.clip==c,e); ok("the page shows it",not an.chk_time.isHidden() and "your mod plays" in an.lbl.text() and e["hero"]==H["id"] and e["label"].startswith(H["name"]),(an.lbl.text(),e["hero"],e["label"])); shot(w,"used")
    blender(f,'plain()\nm=max((o for o in bpy.data.objects if o.type=="MESH"),key=lambda o:len(o.data.vertices))\nfor v in m.data.vertices: v.co*=1.0001\n'+(HAND%n)+f"\nfor c in curves(A['{n}']):\n    for k in c.keyframe_points: k.co.x*=2\n    c.update()"); t=time.time(); pump(until=lambda:w.studio.has("model",H["model"]),limit=30); ok("from now on by itself",w.studio.has("model",H["model"]) and w.blender.bar.isHidden(),round(time.time()-t,1)); idle(w); shape='plain()\nfor v in max((o for o in bpy.data.objects if o.type=="MESH"),key=lambda o:len(o.data.vertices)).data.vertices: v.co*=1.0001'
    said=w._said; old=w.studio.edit("model",H["model"])["file"]; blender(f,shape); t=time.time(); pump(until=lambda:w.studio.edit("model",H["model"]).get("file")!=old,limit=30); ok("a changed body soon (alone it takes 9 seconds)",time.time()-t<25,round(time.time()-t,1)); idle(w); w.studio.undo(); idle(w); w._said=said
    ok("says that it is longer","seconds long" in w._said,w._said); game_n=len(modkit.clip_motion(g,c)[2]); k=lambda:L.motion(c,w.studio.edit("animation",c)).count; a=k(); an.chk_time.click(); idle(w); ok("as long as the game's",a>1.8*game_n and abs(k()-game_n)<=1,(a,k(),game_n))
    w.studio.undo(); w.studio.undo(); ok("undo takes both back together",not w.studio.has("model",H["model"]) and w.studio.has("animation",c)); idle(w)
    blender(f,HAND%n); w2=bw.BlenderLink(w); w.blender.timer.stop(); w2.notes[f.name]["always"]=False; pump(until=lambda:not w2.bar.isHidden(),limit=30); ok("saved while the studio was closed: offered at the next start",not w2.bar.isHidden()); w2.timer.stop()
    other=T/"from a friend.blend"; shutil.copy2(f,other); shutil.copy2(bl.side_file(f),bl.side_file(other)); w.blender.timer.start(); n0=len(list(bw.FOLDER.glob("*.blend"))); w.take_file(str(other)); ok("a file from somewhere else is taken in",len(list(bw.FOLDER.glob("*.blend")))==n0+1)
    pump(3); idle(w); bw.open_hero(w); pump(until=win); s=win(); ok("goes on with the file from before",not s.b_old.isHidden() and s.b_old.text().startswith("Go on with"),s.b_old.text()); s.reject(); ok("no errors",not errors,errors)
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
