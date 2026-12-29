"""Map and Hideout: the window, and what is built from it. "window" or "build" """
from base import *
import world, numpy as np
from PIL import Image
if sys.argv[1]=="build":
    game=modkit.Game(); im=Image.new("RGB",(600,300),(200,40,160)); im.save(T/"s.png"); sk=world.skies(game); f=next(k for k,v in sk.items() if v=="Purple sunset")
    e={"id":"w","type":"world","path":"world","light":{"bright":1.2,"warm":.4,"color":1.3},"sky":{"match":{"from":f,"bright":.5}},"textures":{"hideout":str(T/"s.png")}}
    t=time.time(); out=modkit.build_edit(game,e,lambda *_a:None); now=world.places(game); print(round(time.time()-t,1),{k:len(v) for k,v in out.items()})
    ok("light and both skies",now["match"]["post"] in out and now["match"]["sky"] in out and now["hideout"]["sky"] in out); ok("nothing of the PC inside",all(Path.home().name.encode() not in v for v in out.values()))
    ok("only the sky",set(modkit.build_edit(game,{**e,"light":{},"textures":{}},lambda *_a:None))&{now["match"]["post"],now["hideout"]["sky"]}==set())
    ok("names",len(sk)>45 and all(v and not any(c in v for c in "_.") for v in sk.values()) and len(set(sk.values()))==len(sk),len(sk)); missing=[n for n in world._SKY if f"materials/skybox/{n}.vmat_c" not in game.files]; ok("the list fits this game",len(missing)<5,missing)
    a=np.random.default_rng(1).random((20,20,3)).astype(np.float32); ok("no light, no change",np.abs(world.grade(a,{})-a).max()<1e-3)
    print("done"); sys.stdout.flush(); os._exit(0)
from app import world_window as ww
w=make((1500,900)); idle(w); st=w.studio; ed=lambda:next((e for e in st.edits if e["type"]=="world"),None)
w.open_world(); D=w.world; D.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); ok("opens",D.isVisible() and D.list.count()>45 and D.pic.image is not None and D.sky.image is not None,D.list.count()); ok("nothing changed by looking",not st.edits); shot(D,"world")
pump(until=lambda:len(D.asked)>4); idle(w); ok("pictures of what can be seen only",len(D.asked)<25,len(D.asked))
before=D.pic.image.copy(); s=D.light["warm"]; s.setValue(.8); s.value_changed.emit(.8); ok("preview moves along",D.pic.image!=before and not st.edits); s.edit_finished.emit(); ok("kept",ed()["light"]=={"warm":.8})
it=next(D.list.item(i) for i in range(D.list.count()) if D.list.item(i).text()=="Purple sunset"); D.list.itemClicked.emit(it); idle(w); ok("sky",list(ed()["sky"])==["match"] and "Purple sunset" in D.lbl_sky.text()); shot(D,"world_changed")
D.place._buttons["hideout"].click(); idle(w); ok("the Hideout has its own","own" in D.lbl_sky.text() and D.list.currentItem().text()==ww.GAME,D.lbl_sky.text()); Image.new("RGB",(400,200),(10,90,200)).save(T/"my sky.png"); D.use_picture(str(T/"my sky.png")); idle(w); ok("own picture",ed()["textures"].get("hideout") and "my_sky" in D.lbl_sky.text(),D.lbl_sky.text()); shot(D,"world_own")
D.s_sky.setValue(1.5); D.s_sky.value_changed.emit(1.5); D.s_sky.edit_finished.emit(); ok("brightness with it",ed()["sky"]["hideout"]=={"bright":1.5}); D.list.itemClicked.emit(D.list.item(0)); idle(w); ok("back to the game's","hideout" not in ed().get("textures",{}))
w.undo(); idle(w); ok("undo",ed()["textures"].get("hideout")); f=T/"m.json"; modkit.save_project(st.project,f); ok("saved",next(e for e in modkit.load_project(f)["edits"] if e["type"]=="world")==ed())
D._no_light(); ok("light back","light" not in ed() or not ed()["light"]); D._pictures("Posters and signs"); idle(w); ok("posters",w.page=="pictures" and w.pages["pictures"].list.count()>20,w.pages["pictures"].list.count())
ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
