"""Taunts for any hero: which heroes, the graph that is put around a hero's own, the clips, the game data and the script of the wheel."""
from base import *
import copy, json, re
import numpy as np
import sandbox, project_zip, kit_compile, build_vdata_and_audio as bv
from tools import anim_core, taunt_build, taunt_clips, taunt_game, taunt_graph, taunt_heroes as TH, rig_engine
pipe=p2; part=sys.argv[1] if len(sys.argv)>1 else "model"
G=modkit.Game(); HS=G.heroes(); H={h["name"]:h for h in HS}; ID=lambda n:H[n]["id"]
if part=="model":
    old=[{"id":"a","source_type":"tf2_mdl","tf2_anim":"x"},{"id":"b","source_type":"studio_3d"}]; m={"taunts":copy.deepcopy(old),"equipped":"b"}
    ok("old taunts are Abrams' own",all(TH.made_on(t)==TH.ABRAMS and TH.wanted(t)==[TH.ABRAMS] and [h["name"] for h in TH.heroes_of(t,HS)]==["Abrams"] for t in old) and TH.text(old[0],HS)=="For Abrams")
    ok("the old Cosmetic key",TH.equipped(m)=="b" and TH.equipped(m,ID("Haze"))=="" and m["taunts"]==old)
    every={**old[0],"heroes":"all"}; ok("all but Baba",len(TH.heroes_of(every,G.playable()))==len(HS)-1 and TH.text(every,HS)=="For all heroes except Baba" and "Baba" in TH.why_not(every,ID("Baba")),TH.text(every,HS))
    ok("names in full",TH.text({**old[0],"heroes":[ID("Billy"),ID("Haze"),ID("Abrams"),"hero_gone"]},HS)=="For Abrams, Billy and Haze" and TH.unknown({"heroes":["hero_gone"]},HS)==["hero_gone"])
    ok("one made on Baba is his alone",TH.is_for({"hero":ID("Baba"),"source_type":"studio_3d"},ID("Baba")) and [h["name"] for h in TH.heroes_of({"hero":ID("Baba"),"heroes":"all","source_type":"studio_3d"},HS)]==["Baba"])
    ok("a DMX file fits one hero",[h["name"] for h in TH.heroes_of({"heroes":"all","source_type":"import_file","import_anim_path":"a/b.DMX"},HS)]==["Abrams"])
    m["taunts"][0]["heroes"]="all"; TH.equip(m,ID("Haze"),"a"); ok("each hero has their own on the key",(TH.equipped(m),TH.equipped(m,ID("Haze")),TH.equipped(m,ID("Lash")))==("b","a","a") and m["equipped"]=="b")
    ok("a camera for one hero",(TH.camera({"camera_distance":60,"per_hero":{"hero_haze":{"camera_distance":0}}},"hero_haze"),TH.camera({"camera_distance":60},"hero_haze"),TH.camera({}))==(0,60,75))
    # the file, a zip and the editor keep the new fields
    raw=(T/"manifest.json").read_bytes(); pipe.load_manifest(); ok("loading writes nothing",(T/"manifest.json").read_bytes()==raw)
    ok("the user's own list loads as it is",(lambda b:json.loads(b)["taunts"]==pipe._read_manifest(R/"taunts_manifest.json")["taunts"] and (R/"taunts_manifest.json").read_bytes()==b)((R/"taunts_manifest.json").read_bytes()))
    mm=pipe.load_manifest(); new={"hero":"hero_haze","heroes":["hero_haze","hero_punkgoat"],"per_hero":{"hero_haze":{"camera_distance":90}}}; mm["taunts"][1].update(new); mm["equipped_by_hero"]={"hero_haze":"kazotsky"}; pipe.save_manifest(mm)
    back=pipe.load_manifest(); ok("saved and read",{k:back["taunts"][1][k] for k in new}==new and back["equipped_by_hero"]==mm["equipped_by_hero"] and "heroes" not in back["taunts"][0])
    p=modkit.new_project("Taunts"); p["include_taunts"]=True; z=T/"p.zip"
    project_zip.write(p,z)
    got=project_zip.read(z); ok("in a shared project",{k:got[1][1].get(k) for k in new}==new,got[1][1].get("heroes"))
    from app import taunts as TA; from app.scene_graph import create_default_scene
    e=TA.store(back,create_default_scene(),None,"Kazotsky Kick","kazotsky","hero_haze",new["heroes"]); ok("over a taunt",e["hero"]=="hero_haze" and e["heroes"]==new["heroes"] and e["per_hero"]==new["per_hero"] and e["id"]=="kazotsky")
    ok("as a new one",(lambda n:(n["hero"],n["heroes"]))(TA.store(back,create_default_scene(),None,"Mine",hero="hero_lash"))==("hero_lash",["hero_lash"]))
    lash=H["Lash"]; answers[:]=["too"]; asked.clear(); ok("another hero is asked about",TA.whose(None,back,"kazotsky",lash,lambda:HS)==("kazotsky",[*new["heroes"],"hero_lash"]) and "Haze" in asked[0][1] and "Lash" in asked[0][1],asked)
    answers[:]=["only","new",""]; ok("the other answers",[TA.whose(None,back,"kazotsky",lash,lambda:HS) for _ in range(3)]==[("kazotsky",["hero_lash"]),("",["hero_lash"]),None])
    asked.clear(); ok("the same hero is not",TA.whose(None,back,"kazotsky",H["Haze"],lambda:HS)==("kazotsky",new["heroes"]) and TA.whose(None,back,"",lash,lambda:HS)==("",["hero_lash"]) and not asked)
    TA.whose(None,back,"kazotsky",H["Baba"],lambda:HS); ok("nobody else can have Baba's",[k for k,_l in asked[0][2]]==["only","new"])
    how=taunt_game.how_to_play({"taunts":[every]},HS); ok("how to play",how.startswith("Play as any hero except Baba in Sandbox") and taunt_game.how_to_play({"taunts":old},HS).startswith("Play as Abrams in Sandbox"),how[:80])
    import publish; pipe.save_manifest({**back,"taunts":[{**old[0],"heroes":["hero_haze","hero_atlas"]}]}); d=publish.draft({**p,"edits":[]},{h["id"]:h["name"] for h in G.playable()}); ok("the text for a mod site","Taunts of my own for Abrams and Haze" in d,d)
if part=="graph":
    names=sys.argv[2:] or ["Abrams","Haze","Billy","Lady Geist","Vyper","Viscous","Dynamo","Ivy"]; cc=modkit.Compiler(G,lambda *_:None); cc.reset(); todo=[]; rows=[]
    for n in names:
        h=H[n]; c=taunt_graph.control(G,h); clip=taunt_build.clip_path(h,"x"); own=taunt_clips.idle(G,h); real=G.skeleton(c.skeleton+"_c")
        from tools import extract_tf2_taunts as ex; import generate_placeholder_taunts as gph
        rest=[{b["name"]:(list(b["pos"]),list(b["rot"])) for b in real}]*3; dmx=clip.replace(".vnmclip",".dmx"); (cc.content/dmx).parent.mkdir(parents=True,exist_ok=True); ex.write_direct_dmx(real,rest,cc.content/dmx,"x"); gph.write_vnmclip(cc.content/clip,dmx,c.skeleton)
        piece=taunt_build._graph(G,h,c,[{"id":"x"},{"id":"y","looping":True}]); two=clip.replace("_x.","_y."); gph.write_vnmclip(cc.content/two,dmx,c.skeleton); todo+=[*piece.write(cc),piece.target,clip,two]; rows.append((n,h,c,piece,clip,two))
    cc.run(list(dict.fromkeys(todo)))
    for n,h,c,piece,clip,two in rows:
        r=taunt_graph.read_back(G,(cc.out/piece.made).read_bytes()); kept=taunt_graph.KEPT.format(h["id"])
        ok(f"{n}: the same parameters",r["params"]==c.params and len(c.params)>30 and ("hero_state","ID") in c.params,len(c.params)); ok(f"{n}: plays the kept graph and the clips",r["files"]==[kept,clip,two],r["files"])
        ok(f"{n}: its variation and skeleton",r["variation"]==(taunt_graph.variation(c.path) or "Default") and r["skeleton"]==c.skeleton and piece.name==c.path+"_c" and piece.name in G.files,(r["variation"],c.path)); ok(f"{n}: kept byte for byte",c.data==G.read(c.path+"_c"))
    # a merged mod
    c=taunt_graph.control(G,H["Haze"]); mine=(cc.out/next(r[3].made for r in rows if r[0]=="Haze")).read_bytes(); path=c.path+"_c"; kept=taunt_graph.KEPT.format("hero_haze")+"_c"
    other=G.read(taunt_graph.control(G,H["Billy"]).path+"_c"); ok("a mod's own graph is wrapped",taunt_graph.control(G,H["Haze"],{path:other}).data==other)
    ok("a mod with taunts is unwrapped",taunt_graph.control(G,H["Haze"],{path:mine,kept:other}).data==other); cat=next(f for f in G.forms() if f["of"]==ID("Calico"))
    try: taunt_graph.control(G,cat); ok("Calico as a cat has no place",False)
    except modkit.ModError as x: ok("Calico as a cat has no place","no place for taunts" in str(x),x)
    cc.clear()
if part=="clips":
    names=[n.replace("_"," ") for n in sys.argv[2:]]; m=pipe.load_manifest(); laugh=next(t for t in m["taunts"] if t["id"]=="laugh"); kick=next(t for t in m["taunts"] if t["id"]=="kazotsky")
    keys=lambda *r:[{"frame":f,"r":list(v)} for f,v in r]; hand={"id":"wave","source_type":"studio_3d","fps":30,"duration":1.0,"looping":False,"tracks":{"pelvis_pos":[],"bones":{"arm_upper_R":keys((0,(0,0,0)),(15,(0,40,30)),(30,(0,0,0))),"spine_2":keys((0,(0,0,0)),(15,(0,0,25)),(30,(0,0,0)))}}}
    lengths={}; pieces=[]; made={}
    for n in names:
        for t in (laugh,kick,hand):
            pc=taunt_build._clip(G,m,t,H[n],lengths); pieces.append((n,pc._replace(key=pc.key+f"_test{os.getpid()}"))); made[pc.name]=(n,t,pc.key)
    out=taunt_build._compile(G,lambda *_:None,pieces,lambda p:0)
    for f in (G.cache/"built").glob(f"taunt_*_test{os.getpid()}.pkl"): f.unlink()
    for name,(n,t,key) in made.items():
        h=H[n]; fps,real,frames=taunt_clips.frames_for(G,m,t,h); f=T/name.replace("/","_"); f.write_bytes(out[name][0]); fps2,bones,lp2,lq2=modkit.clip_motion(G,name,f); lp,lq=anim_core.frames_to_arrays(real,frames); rig=anim_core.rig_for(modkit.canonical(real))
        a,_=rig.fk(lp,lq); b,_=rig.fk(lp2,lq2); low=[x.lower() for x in rig.names]; body=[i for i,x in enumerate(low) if re.fullmatch(r"pelvis|spine_\d|head|(hand|ankle)_[lr]",x)]; k=min(len(a),len(b)); err=np.linalg.norm(a[:k,body]-b[:k,body],axis=-1).max()
        ok(f"{n} {t['id']}: all frames, where they were wanted",[x["name"].lower() for x in bones]==[x["name"].lower() for x in real] and len(a)==len(b) and round(fps)==round(fps2) and err<.05,(len(a),len(b),round(float(err),3)))
        ank=[low.index(x) for x in ("ankle_l","ankle_r") if x in low]; rest=rig.rest_wp[ank,2].min(); z=b[:,ank,2].min(); ok(f"{n} {t['id']}: on the floor",abs(z-rest)<(4 if t is not kick else 6)*max(.8,anim_core.girth(rig)),(round(float(z),1),round(float(rest),1)))
        props=[i for i in anim_core.props_of(rig) if not taunt_clips._STAYS.search(rig.names[i]) and (n!="Abrams" or re.search("gun|book",rig.names[i]))]; ok(f"{n} {t['id']}: guns and books are out of sight",not props or b[:,props,2].max()<-300,[rig.names[i] for i in props if b[:,i,2].max()>-300])
        if t is kick: ok(f"{n} {t['id']}: closes",np.linalg.norm(b[0,body]-b[-1,body],axis=-1).max()<.5,round(float(np.linalg.norm(b[0,body]-b[-1,body],axis=-1).max()),2))
        if t is hand: r=low.index("hand_r"); ok(f"{n} {t['id']}: the arm moves",np.linalg.norm(b[15,r]-b[0,r])>6,round(float(np.linalg.norm(b[15,r]-b[0,r])),1))
        if n=="Abrams": f0,fr0=pipe.taunt_frames(m,t,G.skeleton("models/heroes_wip/abrams/abrams.vnmskel_c"),True); ok(f"{n} {t['id']}: as before",f0==fps and fr0==frames)
if part=="data":
    m=pipe.load_manifest(); m["taunts"][0].update(heroes=[ID("Abrams"),ID("Haze"),ID("Billy")],per_hero={ID("Billy"):{"camera_distance":120}}); m["taunts"][1]["heroes"]=[ID("Abrams"),ID("Haze")]; TH.equip(m,ID("Haze"),"kazotsky"); m["equipped"]="laugh"
    who={t["id"]:[h["id"] for h in TH.heroes_of(t,HS)] for t in m["taunts"]}; S1={"laugh":["sounds/taunts/abrams/a.vsnd"],"kazotsky":["sounds/taunts/abrams/b.vsnd"]}; pipe._apply_path_overrides(m)
    texts=taunt_build._data_files(G,m,who,S1,{(ID("Haze"),"kazotsky"):11.5},{},set(),print); made=taunt_build._texts(G,texts,lambda *_:None); ok("four files",sorted(made)==[f"scripts/{x}.vdata_c" for x in sorted(taunt_build.DATA)],sorted(made))
    D={k:bv.dump_data_block(k,v) for k,v in made.items()}; V={k:bv.dump_data_block(k) for k in made}; block=lambda t,n:(lambda a:t[a:t.index("\n\t}",a)])(t.index(f"\n\t{n} ="))
    mod=D["scripts/modifiers.vdata_c"]; ok("a modifier for all, one more for another camera",[x for x in re.findall(r"(?m)^\t(\w+_taunt_\w+) =",mod)]==["modifier_abrams_taunt_laugh",f"modifier_{ID('Billy')}_taunt_laugh","modifier_abrams_taunt_kazotsky"],re.findall(r"(?m)^\t(\w+_taunt_\w+) =",mod))
    ok("both tell the graph the same",block(mod,f"modifier_{ID('Billy')}_taunt_laugh").count('"abrams_taunt_laugh"')==1 and block(mod,"modifier_abrams_taunt_laugh").count('"abrams_taunt_laugh"')==1)
    her=D["scripts/heroes.vdata_c"]; key={n:re.search(r'ESlot_Cosmetic_1 = "(\w+)"',block(her,ID(n))) for n in ("Abrams","Haze","Billy","Lash")}; ok("each has their own key",[k and k[1] for k in key.values()]==["dms_taunt_key_laugh","dms_taunt_key_kazotsky",f"dms_taunt_key_laugh_for_{ID('Billy')}",None],[k and k[1] for k in key.values()])
    ab=D["scripts/abilities.vdata_c"]; ok("as long as the clip is",re.search(r'AbilityDuration =\s*\{.*?m_strValue = "([\d.]+)"',block(ab,"dms_taunt_key_kazotsky"),re.S)[1]=="11.50"); names=re.findall(r'_my_subclass_name = "(dms_\w+)"',ab); ok("names are used once",len(set(names))==3==len(names),names)
    for f,gone in (("heroes",r'\s*ESlot_Cosmetic_1 = "dms[^\n]*'),("modifiers",None),("abilities",None),("ping_wheel_messages",None)):
        a,b=V[f"scripts/{f}.vdata_c"],D[f"scripts/{f}.vdata_c"]; b=re.sub(gone,"",b) if gone else b; top=lambda t:{x[1]:re.sub(r"\s+","",x[2]) for x in re.finditer(r'(?ms)^\t([\w". ]+?) = *\n?(.*?)(?=^\t[\w". ]+ =|\Z)',t) if x[1]!="_include"}; notes=lambda t:re.sub(r"\n\s*_editor =\s*\{[^}]*\}","",t); A,B=top(notes(a)),top(notes(b)); tail=lambda s:s.rstrip("}")
        diff=[k for k in A if tail(A[k])!=tail(B.get(k,""))]; ok(f"{f}: all of the game's own is as it was",len(A)>4 and not diff,(len(A),diff[:4]))
    # sounds with the user's own change to a sound event, in Abrams' script and in the shared one
    log=[]; files,of=taunt_build._sounds(G,m,log.append); ok("a file for each sound",set(files)=={s+"_c" for v in of.values() for s in v} and len(of["laugh"])==3,of)
    ev=taunt_build._events(m,of); sh=modkit.script_text(G,taunt_build.SOUND_SCRIPT); data=modkit._compile_script(G,taunt_build.SOUND_SCRIPT,bv.append_before_final_brace(sh,ev),log.append); text=modkit.script_text(G,taunt_build.SOUND_SCRIPT,data); ok("their events are in the shared script","Abrams.Taunt.Laugh =" in text and "Abrams.Taunt.Kazotsky =" in text and all(n in text for n in re.findall(r"(?m)^\t([\w.]+) =",sh)))
    # the script of the wheel, with a made-up game screen
    from PySide6.QtQml import QJSEngine
    def play(debug=False,hero="hero_haze",where="hud_signature",pick=0,twice=False):
        js=taunt_game.wheel_js(m,HS,who,debug); e=QJSEngine(); labels=taunt_game.wheel_labels(m["taunts"])+["Stop Taunt"]
        out=e.evaluate("""(function(js,labels,hero,where,pick,twice){var said=[],ran=[],later=null,now=1000;
          function P(type,id,cls,kids){this.paneltype=type;this.id=id||'';this.cls=cls||[];this.kids=kids||[];this.text='';this.visible=false;for(var k of this.kids)k.up=this;this.up=null;}
          P.prototype={Children:function(){return this.kids},BHasClass:function(c){return this.cls.indexOf(c)>=0},GetParent:function(){return this.up},FindChildTraverse:function(i){for(var k of this.kids){if(k.id===i)return k;var r=k.FindChildTraverse(i);if(r)return r}return null}};
          var segs=[];for(var i=0;i<8;i++){var l=new P('Label','PingDescription');l.text=i<7?'phrase '+i:'Taunts';segs.push(new P('Panel','',['radialDepth0'],[l]));}
          labels.forEach(function(t){var l=new P('Label','PingDescription');l.text=t;segs.push(new P('Panel','',['radialDepth1'],[l]))});
          var note=new P('Label','DmsTauntNote'),wheel=new P('Panel','',[],[new P('Panel','RadialContentContainer',[],segs),new P('Panel','RadialBackgroundsContainer'),note]);
          var place=new P('CitadelHudAbilities',where,[],[new P('Panel','x',hero?[hero]:[])]),screen=new P('Hud','',[],[new P('Panel','a',[],[place]),new P('Panel','b',[],[wheel])]);
          var $={GetContextPanel:function(){return wheel},Msg:function(s){said.push(s)},DispatchEvent:function(a,c){ran.push(c)},Schedule:function(t,f){later=f}},D=Date;Date={now:function(){return now}};
          eval(js);function step(n){for(var i=0;i<n;i++){now+=50;later()}}
          function once(){wheel.cls=['radial_open'];segs.forEach(function(s,i){s.cls=[i<8?'radialDepth0':'radialDepth1'].concat(i===8+pick?['SegmentHover','bIsOnHoveredBranch']:[])});step(3);var seen=note.visible?note.text:'';wheel.cls=[];segs[8+pick].cls.push('SegmentSelected');step(2);segs[8+pick].cls.pop();step(1);return seen}
          var seen=once();var after=note.visible?note.text:'';step(80);var end=note.visible;if(twice)once();Date=D;return JSON.stringify({said:said,ran:ran.filter(function(c){return c.indexOf('modifier')===0}),seen:seen,after:after,end:end})})""")
        r=out.call([js,e.toScriptValue(labels),hero,where,pick,twice]); 
        if r.isError(): print("JS",r.toString()); return {}
        return json.loads(r.toString())
    r=play(); ok("Haze is found and gets it",r["ran"]==["modifier_create modifier_abrams_taunt_laugh hero_haze"] and not r["seen"],r)
    r=play(hero=ID("Billy")); ok("Billy has his own camera",r["ran"]==[f"modifier_create modifier_{ID('Billy')}_taunt_laugh {ID('Billy')}"],r["ran"])
    r=play(hero=ID("Billy"),pick=1); ok("one that is not for him says so",not r["ran"] and r["seen"]==r["after"]=="This taunt is only for Abrams and Haze." and not r["end"],r)
    r=play(hero=""); ok("not found: all of its heroes",len(r["ran"])==3 and any("was not found" in x for x in r["said"]),r["ran"])
    r=play(twice=True); ok("picked again, it stops",len(r["ran"])==2 and r["ran"][1].endswith("hero_haze { duration 0.05 }"),r["ran"]); r=play(debug=True); ok("for tests it tells what it found",any("hero class hero_haze on" in x and "hud_signature" in x for x in r["said"]) and any("playing: hero_haze" in x for x in r["said"]) and not any("hero class" in x for x in play()["said"]),r["said"][:3])
    cfg=taunt_game.console_cfg(m,HS,who); ok("console commands","alias taunt_laugh \"modifier_create modifier_abrams_taunt_laugh hero_atlas\"" in cfg and f"alias taunt_laugh_billy \"modifier_create modifier_{ID('Billy')}_taunt_laugh {ID('Billy')}\"" in cfg and "alias taunt_kazotsky_haze_stop" in cfg and "kazotsky_billy" not in cfg,cfg)
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0 if not n_ok[1] else 1)
