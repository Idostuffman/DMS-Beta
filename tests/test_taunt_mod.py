"""Whole mods with taunts: together with a merged mod and the user's own changes, and old projects. Nothing is installed."""
import sys, os, re, json, copy, io, zipfile; from pathlib import Path
part=sys.argv[1] if len(sys.argv)>1 else "mixed"
from where import R,S,HAT
import wave, numpy as np, modkit as k, sound_catalog as sc, project_zip
from tools import taunt_graph as tg, taunt_heroes as TH, taunt_build as tb, taunt_studio_pipeline as pipe
import build_vdata_and_audio as bv
n_ok=[0,0]
def ok(n,c,x=""): n_ok[0 if c else 1]+=1; print("PASS" if c else "FAIL",n,x,flush=True)
g=k.Game(); H={h["name"]:h for h in g.heroes()}; ID=lambda n:H[n]["id"]
user=(R/"taunts_manifest.json").read_bytes(); m=pipe.default_manifest(); m["paths"]=pipe.load_manifest()["paths"]
pipe.MANIFEST_PATH=S/"manifest.json"; pipe.DIST_DIR=k.build_mod.DIST_DIR=S/"dist"; laugh,kick=m["taunts"][:2]
if part=="mixed":
    keys=lambda *r:[{"frame":f,"r":list(v)} for f,v in r]
    wave_={"id":"wave","title":"Wave","source_type":"studio_3d","fps":30,"duration":1.0,"looping":False,"hero":ID("Haze"),"heroes":[ID("Haze"),ID("Billy"),"hero_gone",ID("Baba")],"tracks":{"pelvis_pos":[],"bones":{"arm_upper_R":keys((0,(0,0,0)),(15,(0,40,30)),(30,(0,0,0)))}}}
    laugh["heroes"]=[ID("Abrams"),ID("Haze"),ID("Billy")]; kick["heroes"]=[ID("Haze")]; m["taunts"].append(wave_); TH.equip(m,ID("Haze"),"wave"); pipe.save_manifest(m)
    # a merged mod: Haze's control graph, her entry in the list of heroes, a skin
    path=tg.control(g,H["Haze"]).path+"_c"; theirs=g.read(path)+b"\0"*16; heroes=g.read("scripts/heroes.vdata_c"); skin=next(x for x in g.files if x.startswith("models/") and "haze" in x and x.endswith(".vmat_c"))
    mod=S/"other.vpk"; k.build_mod.build_vpk_v2({path:theirs,"scripts/heroes.vdata_c":heroes,skin:g.read(skin)},mod)
    c=g.sounds(); clip=__import__("tools.taunt_clips",fromlist=["x"]).idle(g,H["Haze"])
    with wave.open(str(S/"t.wav"),"wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100); w.writeframes((np.sin(np.arange(44100)/9)*9000).astype("<i2").tobytes())
    his=next(r for r in c.by_area["hero_atlas"] if r.name=="Charge hit enemy"); shared=next(r for r in c.rows if r.script=="soundevents/hero/_shared.vsndevts_c" and r.event and not r.event in c.locked_events)
    edits=[{"type":"vpk","file":str(mod)},{"type":"animation","path":clip,"taunt":{k_:v for k_,v in wave_.items() if k_ not in ("hero","heroes")}},*({"type":"soundevent","path":r.key,"sounds":[{"file":str(S/"t.wav")}],"keep":True} for r in (his,shared))]
    p=k.new_project("Mixed"); p["include_taunts"]=True; p["edits"]=[{"id":str(i),"on":True,**e} for i,e in enumerate(edits)]; log=[]; f=k.build_files(g,p,log.append)
    ok("every hero's clips",{x for x in f if "taunt_" in x and x.endswith("vnmclip_c")}=={"models/heroes_wip/abrams/clips/taunt_laugh.vnmclip_c",*(f"models/dms_taunts/{ID(h)}/taunt_{t}.vnmclip_c" for h,t in (("Haze","laugh"),("Haze","kazotsky"),("Haze","wave"),("Billy","laugh"),("Billy","wave")))},sorted(x for x in f if "taunt_" in x))
    ok("the mod's graph is kept and played",f[tg.KEPT.format(ID("Haze"))+"_c"]==theirs and f[path]!=theirs and tg.read_back(g,f[path])["files"][0]==tg.KEPT.format(ID("Haze")))
    ok("its list of heroes too","ESlot_Cosmetic_1" in bv.dump_data_block("scripts/heroes.vdata_c",f["scripts/heroes.vdata_c"]) and not any("replaces" in x for x in log),[x for x in log if "replaces" in x]); ok("and its skin",f[skin]==g.read(skin))
    ok("the user's animation is in",clip in f and f[clip]!=g.read(clip)); kinds=set(re.findall(r'(?ms)^\tAbrams\.Taunt\.\w+ = ?\r?\n\t\{.*?type = "(\w+)"',k.script_text(g,"soundevents/hero/_shared.vsndevts_c",f["soundevents/hero/_shared.vsndevts_c"]))); ok("the taunts' sounds are of a kind the game has",kinds and all(any(n.endswith(x+".vsndstck_c") for n in g.files if n.startswith("soundstacks/")) for x in kinds),kinds); ok("no skeleton is shipped",not any(x.endswith(".vnmskel_c") for x in f))
    t=k.script_text(g,his.script,f[his.script]); t2=k.script_text(g,shared.script,f[shared.script]); slot=lambda t,r:sc.slots(t[slice(*sc.events(t)[r.event])])[r.slot]
    ok("both changed sounds and the taunts' own",slot(t,his)[-1].startswith("sounds/dms/") and slot(t2,shared)[-1].startswith("sounds/dms/") and "Abrams.Taunt.Laugh =" in t2 and "Abrams.Taunt.Wave" not in t2,(slot(t,his)[-1],slot(t2,shared)[-1]))
    ok("the log names what is left out",any("hero_gone" in x and "Left out" in x for x in log) and any("Baba is built" in x for x in log),[x for x in log if "Left" in x]); ok("and who gets what",any(x=="[Taunt] Wave: Billy and Haze" for x in log),[x for x in log if "Taunt" in x][:9])
    note=json.loads(f[k.MARKER]); ok("the mod says that it has taunts",note.get("taunts") is True and note["state"]==k.state_of(p))
    a=k.state_of(p); m["taunts"][0]["heroes"]=[ID("Abrams")]; pipe.save_manifest(m); b=k.state_of(p); m["equipped_by_hero"]={}; pipe.save_manifest(m); ok("other heroes make another mod",len({a,b,k.state_of(p)})==3)
    # what the installed mod is taken for, and what a clash is called
    ok("a clash in words",k.shared_names(g,sorted([path,tg.control(g,H["Billy"]).path+"_c","scripts/heroes.vdata_c","panorama/layout/citadel_ui_radial_commswheel.vxml_c"]))[0]=="the moves of Billy and Haze",k.shared_names(g,sorted([path,tb.LAYOUT.replace(".xml",".vxml_c"),"scripts/heroes.vdata_c"])))
    # merged with itself: the taunts are put around the same graph once more, not around each other
    whole=S/"whole.vpk"; k.build_mod.build_vpk_v2(f,whole); p2=k.new_project("Again"); p2["include_taunts"]=True; p2["edits"]=[{"id":"1","on":True,"type":"vpk","file":str(whole)}]; f2=k.build_files(g,p2,log.append)
    ok("an own mod merged again",f2[tg.KEPT.format(ID("Haze"))+"_c"]==theirs and tg.read_back(g,f2[path])["files"][0]==tg.KEPT.format(ID("Haze")),tg.read_back(g,f2[path])["files"]); mm=bv.dump_data_block("scripts/modifiers.vdata_c",f2["scripts/modifiers.vdata_c"]); ok("each modifier once",len(re.findall(r"(?m)^\tmodifier_abrams_taunt_laugh =",mm))==1)
    # merged into a mod whose taunts are other ones: one changed, one new, one gone, and one hero without any
    snd=k.script_text(g,shared.script,f2[shared.script]); ok("its other sounds stay",slot(snd,shared)==slot(t2,shared) and len(re.findall(r"(?m)^\tAbrams\.Taunt\.Laugh =",snd))==1,slot(snd,shared))
    two={**wave_,"id":"two","title":"Two","heroes":[ID("Haze")]}; other=copy.deepcopy(wave_); other["heroes"]=[ID("Haze")]; other["tracks"]["bones"]["arm_upper_R"]=keys((0,(0,0,0)),(15,(0,-60,10)),(30,(0,0,0))); m["taunts"]=[other,two]; pipe.save_manifest(m); log=[]; f3=k.build_files(g,p2,log.append)
    c="models/dms_taunts/"+ID("Haze")+"/taunt_{}.vnmclip_c"; dump=lambda x:bv.dump_data_block(f"scripts/{x}.vdata_c",f3[f"scripts/{x}.vdata_c"])
    ok("the changed taunt has its new clip",f3[c.format("wave")]!=f[c.format("wave")] and c.format("two") in f3); ok("no clip of the merged mod's taunts is left",sorted(x for x in f3 if "taunt_" in x and x.endswith("vnmclip_c"))==sorted([c.format("wave"),c.format("two")]),sorted(x for x in f3 if "taunt_" in x))
    ok("data, wheel and graph all know the same taunts",all("two" in dump(x) and "wave" in dump(x) and "laugh" not in dump(x).lower().replace("_vo_laugh","") or x=="heroes" for x in ("modifiers","ping_wheel_messages")) and b"two" in f3[k.compiled_name(tb.LAYOUT)] and f3[k.compiled_name(tb.LAYOUT)]!=f[k.compiled_name(tb.LAYOUT)] and sorted(x.split("taunt_")[1] for x in tg.read_back(g,f3[path])["files"] if "taunt_" in x)==["two.vnmclip","wave.vnmclip"],tg.read_back(g,f3[path])["files"])
    b=tg.control(g,H["Billy"]).path+"_c"; ok("who has no taunt any more moves as in the game",b in f and b not in f3 and tg.KEPT.format(ID("Billy"))+"_c" not in f3); ok("the sounds of the old ones are gone, the others stay","Abrams.Taunt." not in k.script_text(g,shared.script,f3[shared.script]) and slot(k.script_text(g,shared.script,f3[shared.script]),shared)==slot(t2,shared) and not any(x.startswith("sounds/taunts/") for x in f3)); ok("its skin is still there",f3[skin]==g.read(skin)); ok("the log says so",any("take their place" in x for x in log) and not any("replaces" in x for x in log),[x for x in log if "Note" in x])
    m["taunts"]=[{**laugh,"heroes":["hero_gone"]}]; pipe.save_manifest(m)
    try: k.build_files(g,{**p,"edits":[]},log.append); ok("a mod whose taunts are for nobody says so",False)
    except k.ModError as x: ok("a mod whose taunts are for nobody says so","Choose the heroes" in str(x),x)
if part=="old":
    old=copy.deepcopy(m); pipe.save_manifest(old); was=pipe.MANIFEST_PATH.read_bytes(); p=k.new_project("Old"); p["include_taunts"]=True; log=[]; f=k.build_files(g,p,log.append)
    ok("old taunts are for Abrams alone",sorted(x for x in f if x.endswith("vnmclip_c"))==["models/heroes_wip/abrams/clips/taunt_kazotsky.vnmclip_c","models/heroes_wip/abrams/clips/taunt_laugh.vnmclip_c"] and [x for x in f if x.startswith("animgraphs/dms")]==[tg.KEPT.format("hero_atlas")+"_c"],sorted(f)); ok("the list is not touched",pipe.MANIFEST_PATH.read_bytes()==was)
    path="animgraphs/animgraph2/hero/abrams/abrams_playercontrol_abilities.vnmgraph_c"; r=tg.read_back(g,f[path]); ok("his own graph is whole",f[tg.KEPT.format("hero_atlas")+"_c"]==g.read(path) and r["params"]==tg.control(g,H["Abrams"]).params)
    dump={x:bv.dump_data_block(f"scripts/{x}.vdata_c",f[f"scripts/{x}.vdata_c"]) for x in tb.DATA}; ok("the same names as before",all(x in dump["modifiers"] for x in ("modifier_abrams_taunt_laugh =","modifier_abrams_taunt_kazotsky =","abrams_taunt_laugh")) and dump["heroes"].count("ESlot_Cosmetic_1 =")==1); cfg=(S/"dist/abrams_taunts.cfg").read_text(); ok("the same commands",'alias taunt_laugh "modifier_create modifier_abrams_taunt_laugh hero_atlas"' in cfg)
    z=S/"shared.zip"; project_zip.write(p,z); q,ts=project_zip.read(z); ok("an old shared project",[t["id"] for t in ts]==[t["id"] for t in old["taunts"]] and all("heroes" not in t and TH.wanted(t)==["hero_atlas"] for t in ts))
    # the taunts-only zip
    old["taunts"][0]["heroes"]="all"; old["taunts"]=old["taunts"][:1]; old["taunts"][0]["heroes"]=["hero_atlas","hero_haze"]; pipe.save_manifest(old); z=pipe.export_share_zip(None,log.append); text=zipfile.ZipFile(z).read("INSTALL.txt").decode(); ok("the text says for whom","3. Play as one of these heroes: Abrams and Haze, in Sandbox" in text,text)
if part=="two":
    pipe._apply_path_overrides(m)
    # two merged mods, of which one has taunts and something else in the same files
    path=lambda n:tg.control(g,H[n]).path+"_c"; dump=lambda f,x:bv.dump_data_block(f"scripts/{x}.vdata_c",f.get(f"scripts/{x}.vdata_c")); pack=lambda n,f:(k.build_mod.build_vpk_v2(f,S/n),str(S/n))[1]; T=lambda n,h:{**laugh,"id":n,"title":n.title(),"heroes":[ID(x) for x in h]}
    proj=lambda *files:{**k.new_project("P"),"include_taunts":True,"edits":[{"id":str(i),"on":True,"type":"vpk","file":f} for i,f in enumerate(files)]}
    def changed(name,extra): t=tb._plain(dump({},name)); i=t.rfind("}"); return tb._texts(g,{f"scripts/{name}.vdata":bv.KV3_HEADER+t[:i]+extra+"}\n"},print)
    copy_of=lambda n,name:re.sub(r"^\t\w+",f"\t{name}",re.search(r"(?ms)^\t(?!_|generic|hero_base)\w+ = *\r?\n\t\{.*?^\t\}\r?\n",dump({},n))[0])
    inner=pack("inner.vpk",{**changed("abilities",copy_of("abilities","dms_test_a")),**changed("modifiers",copy_of("modifiers","dms_test_m"))}); m["taunts"]=[T("theirs",("Haze","Billy"))]; pipe.save_manifest(m); fa=k.build_files(g,proj(inner),lambda s:0)
    a=pack("a.vpk",fa); old=pack("a_old.vpk",{**fa,k.MARKER:json.dumps({**json.loads(fa[k.MARKER]),"game":"1"}).encode()}); graph=g.read(path("Billy"))+b"\0"*16; b=pack("b.vpk",{path("Billy"):graph,**changed("heroes",copy_of("heroes","dms_test_h"))})
    m["taunts"]=[T("mine",("Haze",))]; pipe.save_manifest(m)
    for name,files in (("the one with taunts last",(b,a)),("the one with taunts first",(a,b))):
        log=[]; f=k.build_files(g,proj(*files),log.append); D={x:dump(f,x) for x in tb.DATA}
        ok(f"{name}: what else it changes stays","dms_test_a =" in D["abilities"] and "dms_test_m =" in D["modifiers"]); ok(f"{name}: none of its taunts is left","theirs" not in D["abilities"]+D["modifiers"]+D["ping_wheel_messages"]+D["heroes"] and not any("theirs" in x for x in f),[x for x in f if "theirs" in x]); ok(f"{name}: mine are in",'"dms_taunt_key_mine"' in D["heroes"] and "DMS Taunt mine" in D["ping_wheel_messages"])
        ok(f"{name}: the other mod's graph and list of heroes",f.get(path("Billy"))==graph and "dms_test_h =" in D["heroes"]); ok(f"{name}: the log says it once",sum("taunts of its own" in x for x in log)==1 and not any("another version" in x for x in log),[x for x in log if "Note" in x])
    log=[]; f=k.build_files(g,proj(old),log.append); ok("made for an earlier Deadlock: the game's own data, and a note","dms_test_a =" not in dump(f,"abilities") and "theirs" not in dump(f,"abilities") and sum("another version" in x for x in log)==2,[x for x in log if "Note" in x])
    log=[]; b2=pack("b2.vpk",{**changed("abilities",copy_of("abilities","dms_test_z"))}); f=k.build_files(g,proj(b2,a),log.append); ok("two that change the same file: a note",any("another merged mod replaces scripts/abilities" in x for x in log),[x for x in log if "Note" in x])
ok("the user's own list is as it was",(R/"taunts_manifest.json").read_bytes()==user); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0 if not n_ok[1] else 1)
