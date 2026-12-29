"""A corrected model keeps its settings"""
from base import *
w=make((1400,860)); idle(w); pv,st,mo=w.preview,w.studio,w.pages["models"]
def go(h): w.heroes.select(w.game.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
from tools import asset_catalog
import json,struct,shutil
glb=Path(asset_catalog.extract_asset_glb(w.game.hero("Haze")["model"],deadlock_dir=w.game.dir,log_cb=lambda s:None)); D=T/"v1"; D.mkdir(); D2=T/"v2"; D2.mkdir()
from app.mod_page_base import embed_glb
embed_glb(glb,D/"my hero.glb")
raw=(D/"my hero.glb").read_bytes(); n=struct.unpack_from("<I",raw,12)[0]; g=json.loads(raw[20:20+n]); names=[m.get("name") for m in g["meshes"]]; print("   meshes",names)
nodes=[x for x in g["nodes"] if "mesh" in x]; new=json.loads(json.dumps(g)); new["meshes"].append({**json.loads(json.dumps(g["meshes"][1])),"name":"extra_hat"}); nn={**nodes[0],"mesh":len(new["meshes"])-1,"name":"extra_hat"}; new["nodes"].append(nn); (new["scenes"][0]["nodes"]).append(len(new["nodes"])-1)
js=json.dumps(new).encode(); js+=b" "*(-len(js)%4); rest=raw[20+n:]; (D2/"my hero.glb").write_bytes(struct.pack("<4sII",b"glTF",2,20+len(js)+len(rest))+struct.pack("<I4s",len(js),b"JSON")+js+rest); shutil.copy2(D2/"my hero.glb",D2/"other.glb")
go("Abrams"); w.show_page("models"); path=pv.look.hero["model"]; ed=lambda:modkit.find_edit(st.project,"model",path)
mo.import_model(str(D/"my hero.glb")); idle(w); ok("first import",bool(ed()) and not asked); e0=ed()
parts=[mo.meshes.item(i) for i in range(mo.meshes.count())]; print("   pieces",[(i.text(),i.checkState().value) for i in parts]); on=[i for i in parts if i.checkState()==Qt.CheckState.Checked]; parts[0].setCheckState(Qt.CheckState.Checked); idle(w); mo._set(scale=1.3,turn=30.0,offset=[1,2,3],cloth=False); 
for k,v in (("scale",1.3),("turn",30.0),("x",1),("y",2),("z",3)): mo.sliders[k].setValue(v)
mo._save({**mo._tuned(),"cloth":False,"own_materials":True}); idle(w); e1=dict(ed()); print("  ",{k:v for k,v in e1.items() if k!="label"})
mo.import_model(str(D2/"my hero.glb")); idle(w); e2=dict(ed()); same=("scale","turn","offset","cloth","own_materials","replace","hide","id"); ok("same name keeps everything",not asked and e2["file"]!=e1["file"] and all(e1.get(k)==e2.get(k) for k in same),{k:(e1.get(k),e2.get(k)) for k in same if e1.get(k)!=e2.get(k)}); ok("piece still off, new piece on",set(e2.get("skip") or [])==set(e1.get("skip") or []) and len(e2.get("skip") or [])>0,e2.get("skip")); ok("says so","same as before" in w._said,w._said); shot(w,"h4_kept")
answers[:]=[""]; mo.import_model(str(D2/"other.glb")); idle(w); ok("cancel keeps the old",len(asked)==1 and ed()["file"]==e2["file"],asked[-1][1]); answers[:]=["keep"]; mo.import_model(str(D2/"other.glb")); idle(w); ok("keep",ed()["scale"]==1.3 and "other" in ed()["file"]); answers[:]=["fresh"]; mo.import_model(str(D/"my hero.glb")); idle(w); ok("fresh",not ed().get("scale") and "cloth" not in ed(),{k:v for k,v in ed().items() if k!="label"})
mo._save({**mo._tuned(),"scale":1.2}); idle(w); modkit.source_path(ed()["file"]).unlink(); pv.look._sources.clear(); pump(.1); errors.clear(); mo.import_model(str(D2/"my hero.glb")); idle(w); ok("old file gone: still keeps",ed()["scale"]==1.2,errors)
e=dict(ed()); e.pop("hide",None); mo._save(e); idle(w); mo.import_model(str(D/"my hero.glb")); idle(w); ok("parts shown again stay shown",not ed().get("hide"),ed().get("hide"))
from app.mod_pages import same_file; answers[:]=[""]; z=T/"キャラ.glb"; shutil.copy2(D/"my hero.glb",z); k=len(asked); mo.import_model(str(z)); ok("a name without letters asks",len(asked)==k+1 and same_file(str(z))=="")
ok("names compared by what is left of them",same_file("\u0434\u0440\u0430\u043a_v2.glb")=="" and same_file("m\u00fcller.glb")!="" and same_file("my hero.glb")=="my_hero")
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
