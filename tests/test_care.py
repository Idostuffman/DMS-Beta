"""Nothing gets lost or lands in the wrong place: versions, slots, repair, missing files, drawings. "engine" or "window" """
from base import *
import json, copy, hud, world, drawing, repair, publish, sound_catalog
from PIL import Image
if sys.argv[1]=="engine":
    g=modkit.Game(); fails=lambda fn,word: (lambda r: r is not None and word in r)(_try(fn))
    def _try(fn):
        try: fn()
        except modkit.ModError as e: return str(e)
    # drawings
    ink='''<?xml version="1.0" encoding="UTF-8"?><!-- C:\\Users\\me --><svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" width="64" height="64" viewBox="0 0 64 64" sodipodi:docname="me.svg" inkscape:export-filename="C:\\Users\\me\\x.png"><sodipodi:namedview id="n"/><metadata>me</metadata><defs><linearGradient id="q"><stop stop-color="#ff0000"/></linearGradient></defs><image xlink:href="file:///C:/Users/me/a.png" sodipodi:absref="C:\\Users\\me\\a.png"/><rect width="64" height="64" style="fill:url(#q);-inkscape-font-specification:me"/><use xlink:href="#q"/></svg>'''
    c=drawing.cleaned(ink.encode()); ok("only what is drawn","me" not in c.replace("xmlns","") and "Users" not in c and "url(#q)" in c and 'xlink:href="#q"' in c and "ns0" not in c,c); drawing.raster(c); ok("not a drawing",fails(lambda:drawing.cleaned(b"<html/>"),"not an SVG") and fails(lambda:drawing.cleaned(b"<svg"),"damaged"))
    icon=next(f for f in g.files if f.endswith("icon_soul.vsvg_c")); (T/"i.svg").write_text(ink); out=modkit.build_edit(g,{"id":"1","type":"image","path":icon,"file":str(T/"i.svg")},lambda *_a:None); ok("clean in the mod",b"Users" not in out[icon] and b"rect" in out[icon])
    # which files a change touches
    P=world.places(g); own=T/"p.png"; Image.new("RGB",(64,32),"red").save(own)
    ok("touches of the screen",modkit.touched(g,{"type":"hud","path":"hud","screen":{"minimap":{"hide":True}}},[])=={hud.rel("hud")}); ok("touches of the map",modkit.touched(g,{"type":"world","path":"world","light":{"warm":.5},"textures":{"hideout":str(own)}},[])=={P["match"]["post"],P["hideout"]["post"],P["hideout"]["sky"]})
    E={"id":"h","type":"hud","path":"hud","screen":{"top":{"size":1.3}},"health":{"fill":"#ff0000"},"colors":{"friend":"#00ffcc"},"fonts":{"text":"Arial"}}; ok("the match sky is the Sandbox's too",modkit.touched(g,{"type":"world","path":"world","sky":{"match":{"bright":1}}},[])=={P["match"]["sky"],P["sandbox"]["sky"]} and P["sandbox"]["sky"]); ok("the build changes just those",set(modkit.build_edit(g,E,lambda *_a:None))==modkit.touched(g,E,[]))
    # the maps can't be read
    kept=next(g.cache.glob("places_*.pkl")); was=kept.read_bytes(); kept.unlink(); real=g._cli; g._cli=lambda *a:""
    try: q=world.places(g); ok("incomplete is not kept",not kept.exists() and not q["match"]["sky"]); ok("and said",fails(lambda:world.build(g,{"light":{"warm":1}},None),"Steam") and fails(lambda:world.build(g,{"sky":{"match":{"bright":1}}},None),"Steam"))
    finally: del g._cli; kept.write_bytes(was)
    ok("a lost sky is said",fails(lambda:world.build(g,{"sky":{"match":{"from":"materials/skybox/none.vmat_c"}}},None),"no longer has the sky"))
    # own bar picture under the colour
    f=T/"bar.png"; Image.new("RGBA",(64,64),(255,255,255,255)).save(f); seen=[]; bp=modkit.compile_picture; modkit.compile_picture=lambda cc,rel,im,info:(seen.append(im),{rel+"_c":b"x"})[1]
    hud.build(g,{"health":{"fill":"#ff0000"},"bar":{"path":hud.GAME_FILL,"file":str(f)}},type("C",(),{"content":T/"cc","run":lambda s,t:{}})()); ok("the own bar is coloured",seen[0].getpixel((9,9))[:3]==(255,0,0) and len(set(seen[0].getdata()))==1); modkit.compile_picture=bp
    # repair
    h=g.hero("Haze"); clip=next(x for x in g.clips(h) if "/" in x); old="models/old_place/"+clip.rsplit("/",1)[-1]
    p={"id":"x","name":"x","edits":[{"id":"1","type":"world","path":"world","light":{"warm":.4},"sky":{"match":{"from":"materials/skybox/none.vmat_c"}}},
      {"id":"2","type":"model","path":h["model"],"label":"Haze","parts":[{"id":"a","name":"Hat","model":{"file":"imports/mods/none.glb","add":True,"spot":"hat"}},{"id":"b","name":"Shirt","sel":{},"prints":[{"file":"imports/mods/none.png"},{"file":str(f)}]}]},
      {"id":"3","type":"animation","path":old,"label":"Run","scene":{"objects":[{"base":{"path":old}}]},"taunt":{"base":{"path":old,"src":{"path":old}}}},{"id":"4","type":"hud","path":"hud","screen":{"top":{"size":2}}}]}
    B=repair.check(g,p); ok("finds them",[b.only[:1] for b in B][:3]==[("sky",),("part",),("print",)] and [b.edit for b in B]==["1","2","2","3"],[(b.edit,b.name,b.why,b.then) for b in B]); print([(b.name,b.then) for b in B])
    repair.mend(p,B); e=p["edits"]; ok("the light and the shirt stay",all(x.get("on",True) for x in e) and e[0]["sky"]=={} and e[0]["light"] and e[1]["parts"][0]["on"] is False and e[1]["parts"][1].get("on",True) and [q.get("on",True) for q in e[1]["parts"][1]["prints"]]==[False,True])
    ok("the animation follows inside",B[3].moved!=old and old not in json.dumps(p) and e[2]["taunt"]["base"]["src"]["path"]==B[3].moved); ok("nothing left",repair.check(g,p)==[],repair.check(g,p))
    # what is said, when Steam changes the texts
    a=sound_catalog.list_name(g); fake=type("G",(),{"dir":T/"g"})(); d=fake.dir/"resource/localization/citadel_generated_vo"; d.mkdir(parents=True); n0=sound_catalog.list_name(fake); (d/"x_english.txt").write_text("a"); ok("new texts, new list",sound_catalog.list_name(fake)!=n0 and a==sound_catalog.list_name(g)); ok("lines have their words",sum(bool(r.text) for r in g.sounds().rows)>20000)
    # slots, in a made-up folder
    G=T/"game"; A=G/"addons"; A.mkdir(parents=True); shutil.copy2(g.dir/"steam.inf",G/"steam.inf"); (G/"gameinfo.gi").write_text("Game citadel/addons\n"); g.dir=G; modkit.deadlock_running=lambda:False
    pack=lambda f,x: modkit.build_mod.build_vpk_v2(x,A/f); note=lambda n,i,v="":{modkit.MARKER:json.dumps({"name":n,"project":i,"version_of":v,"game":"1"}).encode()}
    pack("pak10_dir.vpk",{**note("Mine - Blue","p1","b1"),"a.txt":b"1"}); pack("pak50_dir.vpk",{"a.txt":b"2"}); mine={"id":"p1","name":"Mine - Blue","edits":[]}
    ns=GENUINE; known("p1"); v=T/"v.vpk"; modkit.build_mod.build_vpk_v2({**note("Mine - Blue","p1"),"a.txt":b"3"},v)
    ok("after trading places: where it is",modkit.target(g,mine).name=="pak10_dir.vpk" and ns["install"](v,lambda s:0,g,project=mine).name=="pak10_dir.vpk" and (A/"pak50_dir.vpk").stat().st_size>0 and len(modkit.installed(g))==1)
    ok("the other one is a clash",list(modkit.conflicts(g,{"a.txt"},project=mine))==["pak50_dir.vpk"]); ok("a new one: next free",modkit.target(g,{"id":"p2","name":"New"}).name=="pak51_dir.vpk"); ok("without a project: refused",fails(lambda:modkit.check_install(g),"belongs to another mod")); (A/"pak50_dir.vpk").unlink(); ok("a free slot is used",ns["install"](v,lambda s:0,g,project=mine).name=="pak50_dir.vpk" and not (A/"pak10_dir.vpk").exists())
    pr={**modkit.new_project("M"),"versions":[{"id":"b","name":"Blue","edits":[]},{"id":"r","name":"Red","edits":[]}],"version_id":"r"}; ok("a version knows itself",modkit.open_version(pr)["version_of"]=="r" and modkit.installed_info(g)[0]["version_of"]=="")
    print("done"); sys.stdout.flush(); os._exit(0)
w=make((1500,900)); idle(w); st,g=w.studio,w.game; H,Wd=g.hero("Haze"),g.hero("Warden"); mh=g.materials(H["model"]); paint=lambda p,hue,h=H:st.put({"type":"material","path":p,"hero":h["id"],"label":"x","color":{**modkit.COLOR_DEFAULTS,"hue":hue}})
hues=lambda:[e["color"]["hue"] for e in st.edits]
# versions and undo
paint(mh[0],10); paint(mh[1],20); st.add_version("Red"); first,red=[v["id"] for v in st.versions]; paint(mh[2],30); st.to_all_versions([st.edit("material",mh[2])]); st.open_version(first); idle(w); ok("copied",hues()==[10,20,30]); st.undo(); ok("undo takes only that",hues()==[10,20],hues()); st.undo(); ok("then the one before",hues()==[10]); st.redo(); st.redo(); ok("and again",hues()==[10,20,30])
p=T/"m.vpk"; modkit.build_mod.build_vpk_v2({"a.txt":b"1"},p); st.put({"type":"vpk","path":"","file":str(p),"label":"m"}); e=next(x for x in st.edits if x["type"]=="vpk"); st.to_all_versions([e]); st.to_all_versions([e]); st.open_version(red); ok("a merged mod only once",sum(x["type"]=="vpk" for x in st.edits)==1)
# an animation from another version
clip=next(iter(g.clips(H))); tag=w.project_tag(); ok("the tag names the version",tag["version"]==red); st.open_version(first); idle(w); ok("another one is open",not w._is_open(tag) and w._is_open({"id":tag["id"],"name":"x"}))
base={"base":{"path":clip}}; answers[:]=[""]; ok("stop",w.take_clip(H["model"],copy.deepcopy(base),{},tag)=="" and not st.has("animation",clip) and "version" in asked[-1][1]); answers[:]=["back"]; w.take_clip(H["model"],copy.deepcopy(base),{"a":1},tag); idle(w); ok("back where it belongs",st.project["version_id"]==red and st.has("animation",clip)); st.open_version(first); ok("not here",not st.has("animation",clip)); errors.clear()
# renew takes the installed version
f=modkit.PROJECTS/"v.json"; modkit.save_project(st.project,f); from app.mod_library import LibraryWindow; import mod_library as L
lib=LibraryWindow.__new__(LibraryWindow); lib.win=w; lib.projects={st.project["id"]:[f]}; m=L.Mod(f,50,True,"My Mod - Red",ours={"project":st.project["id"],"version_of":red,"name":"?"}); w._leave_project=lambda:True; ok("the installed version opens",LibraryWindow._load(lib,m) and st.project["version_id"]==red); m.ours={"project":st.project["id"],"version_of":"","name":st.project["name"]+" - First version"}; ok("by its name, for older ones",LibraryWindow._load(lib,m) and st.project["version_id"]==first); m.ours["name"]="?"; answers[:]=["same",red]; ok("else it asks",LibraryWindow._load(lib,m) and st.project["version_id"]==red)
# pictures of the page
from app import publish_window as pw
Image.new("RGB",(64,36),"red").save(T/"a.png"); Image.new("RGB",(64,36),"blue").save(T/"b.png"); a,b=(modkit.keep_import(T/x) for x in ("a.png","b.png")); st.project["publish"]={"version":"1.0","text":"","credits":"","pictures":[a,"imports/mods/none.png"]}; w.save(); d=pw.PublishWindow(w); ok("opens though one is gone",d.pics.count()==2 and "gone" in d.pics.item(1).text()); w.save(); st.dirty=False
d.pics.setCurrentRow(1); d._remove(); ok("removing is noticed",st.project["publish"]["pictures"]==[a] and st.dirty); st.dirty=False; core.pick_file=lambda *x,**k:str(T/"b.png"); d._add(); ok("adding too",st.project["publish"]["pictures"]==[a,b] and st.dirty); st.dirty=False; d.pics.setCurrentRow(1); d._cover(); ok("and the cover",st.project["publish"]["pictures"]==[b,a] and st.dirty); ok("missing pictures don't stop the text","a picture" in publish.missing({"publish":{"pictures":["imports/mods/none.png"]}}))
# copying onto something that is off
from app import copy_window
class D(copy_window.CopyLook):
    def exec(self): [self.list.item(k).setCheckState(Qt.CheckState.Checked) for k in range(self.list.count()) if self.list.item(k).text()=="Warden"]; return 1
mw.CopyLook=D; st.start(modkit.new_project("C"),None); w.pick_hero(H["id"]); idle(w); import copy_look; body=next(m for m in mh if copy_look.kind_of(m)=="body"); wb=next(m for m in g.materials(Wd["model"]) if copy_look.kind_of(m)=="body")
def setup(): st.start(modkit.new_project("C"),None); idle(w); paint(body,77); st.put({"type":"material","path":wb,"hero":Wd["id"],"label":"Warden: Body","textures":{"TextureColor":a}}); st.set_on(modkit.find_edit(st.project,"material",wb),False); w.pick_hero(H["id"]); idle(w)
get=lambda:modkit.find_edit(st.project,"material",wb)
setup(); answers[:]=[""]; w.copy_look(); idle(w); ok("asks, and stops",get()["on"] is False and "switched off" in asked[-1][0]); answers[:]=["new"]; w.copy_look(); idle(w); ok("gives way",get()["on"] and not get().get("textures") and get()["color"]["hue"]==77,get()); setup(); answers[:]=["on"]; w.copy_look(); idle(w); ok("or both",get()["on"] and get()["textures"] and get()["color"]["hue"]==77)
# windows after an update, imports into another project
w.open_world(); W=w.world; W.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); ok("knows its game",W.game is g); n=W.list.count(); W.close(); W.game=None; W.list.clear(); w.open_world(); idle(w); ok("read again",W.list.count()==n and W.game is g)
Image.new("RGB",(3000,1500),"green").save(T/"s.png"); W.use_picture(str(T/"s.png")); st.start(modkit.new_project("Other"),None); idle(w); pump(.5); ok("not into the mod opened meanwhile",not st.edits,st.edits)
from app import start_window as sw; s=sw.StartWindow(w); ok("names",[s._name(x,"") for x in sw.GOALS if x.key in ("hud","map","taunt")]==["My HUD","My map mod","My taunts mod"],[s._name(x,"") for x in sw.GOALS if not x.hero])
ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
