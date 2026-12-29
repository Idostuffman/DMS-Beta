"""Installing, the taunt list and versions, against a fake game folder"""
from base import *
import json, types, inspect, importlib
importlib.reload  # noqa
real=modkit
for k,v in GENUINE.items(): setattr(modkit,k,v)
G=T/"game"; (G/"addons").mkdir(parents=True); (G/"steam.inf").write_text("ClientVersion=100\n"); (G/"pak01_dir.vpk").write_bytes(b"x"); (G/"gameinfo.gi").write_text("Game citadel/addons\n")
class Fake(real.Game):
    def __init__(s,*a): s.dir=G; s.pak=G/"pak01_dir.vpk"; st=s.pak.stat(); s.stamp=f"{st.st_size:x}_{int(st.st_mtime):x}"
real.Game=Fake; g=Fake(); real.deadlock_running=lambda:False; real.PROJECTS=modkit.PROJECTS; real.to_bin=binned; known("aaa","ddd"); sys.modules["mod_library"]=types.SimpleNamespace(forget=lambda *a:None)
def pack(name,pid,ver="100",extra=()):
    f=T/f"{name}.vpk"; files={real.MARKER:json.dumps({"name":name,"project":pid,"game":ver}).encode(),**{e:b"1" for e in extra}} if name else {"animgraphs/animgraph2/hero/abrams/abrams_playercontrol_abilities.vnmgraph_c":b"1","models/heroes_wip/abrams/clips/taunt_x.vnmclip_c":b"2"}
    real.build_mod.build_vpk_v2(files,f); return f
real.install(pack("Sounds mod","aaa"),lambda s:0,g); i=real.installed_info(g); ok("reads the note",i==[{"file":"pak50_dir.vpk","name":"Sounds mod","project":"aaa","version_of":"","old":False,"state":"","code":"","author":"","mine":True}],i)
P=lambda n,i:{"name":n,"id":i}
ok("other project is named",real.other_mods_of_ours(g,P("Abrams skin","bbb"))==["Sounds mod"]); ok("same project is silent",real.other_mods_of_ours(g,P("Sounds mod","aaa"))==[]); ok("same name, other project",real.other_mods_of_ours(g,P("Sounds mod","ccc"))==["Sounds mod"])
(G/"steam.inf").write_text("ClientVersion=101\n"); ok("update noticed",real.installed_info(g)[0]["old"])
ok("game unchanged",not g.changed()); (G/"pak01_dir.vpk").write_bytes(b"xy"); ok("game changed under the window",g.changed())
real.install(pack("","") ,lambda s:0,g); i=real.installed_info(g); ok("old taunt maker mod",i[0]["name"]=="" and real.other_mods_of_ours(g,P("a","b"))==["Taunt pack pak50_dir.vpk"],i)
ok("its taunts are seen",real.taunts_installed(g,"any"))
new=T/"new.vpk"; real.build_mod.build_vpk_v2({"animgraphs/dms/taunts/hero_haze_control.vnmgraph_c":b"1","models/dms_taunts/hero_haze/taunt_x.vnmclip_c":b"2"},new); real.install(new,lambda s:0,g); i=real.installed_info(g); ok("a taunt pack for other heroes",i[0]["name"]=="" and real.other_mods_of_ours(g,P("a","b"))==["Taunt pack pak50_dir.vpk"] and real.taunts_installed(g,"any"),i)
real.install(pack("With taunts","aaa",extra=["animgraphs/dms/taunts/hero_haze_control.vnmgraph_c"]),lambda s:0,g); ok("a mod with taunts",real.taunts_installed(g)); real.install(pack("Without","aaa"),lambda s:0,g); ok("a mod without",not real.taunts_installed(g)); real.install(pack("",""),lambda s:0,g)
os.utime(G/"addons/pak50_dir.vpk",(1,1)); ok("old one without a number",real.installed_info(g)[0]["old"])
# the old taunts-only installer
fn=types.FunctionType  # its original source, since base.py forbids the call
txt=(R/"tools/taunt_studio_pipeline.py").read_text(encoding="utf-8"); a=txt.index("def install_to_deadlock"); b=txt.index("def export_share_zip"); ns=dict(p1.__dict__); built=[]
ns["build_mod_from_manifest"]=lambda *a,**k:(built.append(1),pack("",""))[1]; ns["modkit"]=real; exec(txt[a:b].replace("    import modkit  # it imports this module\n",""),ns); inst=ns["install_to_deadlock"]; m=p1.load_manifest()
inst(m,lambda s:0); ok("taunts replace taunts",len(built)==1)
real.install(pack("My skins","ddd"),lambda s:0,g); before=(G/"addons/pak50_dir.vpk").read_bytes()
try: inst(m,lambda s:0); r=None
except RuntimeError as e: r=e
ok("taunts never replace a whole mod",r and "My skins" in str(r) and (G/"addons/pak50_dir.vpk").read_bytes()==before and len(built)==1,str(r)[:80])
real.build_mod.build_vpk_v2({"a/b.txt":b"1"},G/"addons/pak50_dir.vpk")
try: inst(m,lambda s:0); r=None
except RuntimeError as e: r=e
ok("nor somebody else's",r and "another mod" in str(r),str(r)[:80])
# the taunt list
M=p1.MANIFEST_PATH; m=p1.load_manifest(); m["note"]=1; p1.save_manifest(m); m["note"]=2; p1.save_manifest(m); good=M.read_bytes(); M.write_bytes(good[:900])
x=p1.load_manifest(); ok("cut-off list falls back",x["note"]==1 and len(x["taunts"])==len(m["taunts"])); x["note"]=3; p1.save_manifest(x); ok("backup kept, damaged one kept",json.loads(M.read_text())["note"]==3 and json.loads(M.with_name(M.name+".bak").read_text())["note"]==1 and M.with_name(M.name+".damaged").exists())
M.write_text("{"); M.with_name(M.name+".bak").write_text("{")
try: p1.load_manifest(); r=None
except RuntimeError as e: r=e
ok("both damaged says so",r and "damaged" in str(r))
f=T/"old.json"; f.write_text('{"name":"x","edits":[]}'); ok("old project keeps one id",modkit.load_project(f)["id"]==modkit.load_project(f)["id"]!=modkit.new_project()["id"])
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
