"""The package for a mod site"""
from base import *
import publish, source1, zipfile, numpy as np
from PIL import Image
w=make((1500,900)); idle(w); st,g=w.studio,w.game; H=g.hero("Haze"); W=g.hero("Warden")
from app import publish_window as pw
class P(pw.PublishWindow):
    def open(self): self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); self.show(); w.pub=self
mw.PublishWindow=P; opened=[]; pw.os.startfile=lambda f:opened.append(Path(f))
tri=dict(name="a",v=np.array([[0,0,0],[1,0,0],[0,1,0]],float),n=np.array([[0,0,1]]*3,float),uv=np.zeros((3,2)),tri=np.array([[0,1,2]]),color=(1,0,0))
(T/"h.glb").write_bytes(source1.glb([tri],{"name":"Ghastly Gibus","from":"Team Fortress 2"})); hat=modkit.keep_import(T/"h.glb")
st.put({"type":"material","path":g.materials(H["model"])[0],"hero":H["id"],"label":"Haze: Body","color":{**modkit.COLOR_DEFAULTS,"hue":50}})
st.put({"type":"model","path":W["model"],"hero":W["id"],"label":"Warden","parts":[{"id":"a","name":"Ghastly Gibus","model":{"file":hat,"add":True,"spot":"hat"}}]})
st.put({"type":"vpk","path":"","file":hat,"label":"Cool skin"}); idle(w)
answers[:]=["site"]; w.share(); p=w.pub; ok("whose work",len(publish.others_work(st.project))==2 and "Team Fortress 2" in p.lbl_others.text() and "Cool skin" in p.lbl_others.text(),p.lbl_others.text())
ok("what is missing","a picture, a description, your name" in p.lbl.text(),p.lbl.text()); p._draft(); t=p.ed_text.toPlainText(); ok("a start for the text","Haze" in t and "Warden" in t and "Ghastly Gibus" in t and "Haze: Body" in t,t); p._draft(); ok("not twice",p.ed_text.toPlainText()==t)
for i,c in enumerate(((255,0,0),(0,255,0),(0,0,255))):
    Image.new("RGB",(320,180),c).save(T/f"{i}.png"); core.pick_file=lambda *a,i=i:str(T/f"{i}.png"); p._add()
p.pics.setCurrentRow(2); p._cover(); p.pics.setCurrentRow(1); p._remove(); ok("pictures",p.pics.count()==2 and p.pics.item(0).text()=="Cover"); p.ed_author.setText("Tester"); p.ed_version.setText("1.2"); p.ed_credits.setPlainText("Hat by Valve"); p.ed_name.setText("Night Shift"); ok("all there",p.lbl.text()=="Everything is there."); pump(.1); shot(p,"publish")
# two versions, each a zip
modkit.build=lambda pr,o,log,game,**k:((T/"x.vpk").write_bytes(pr["name"].encode()),T/"x.vpk")[1]
def dialog(job,title,done,**k): job(lambda *_a:None); told.append(done); return True
w._dialog=dialog; core.pick_folder=lambda *_a:str(T/"out"); (T/"out").mkdir(); p.make(); D=T/"out"/"Night Shift 1.2"; n=sorted(x.name for x in D.iterdir()); ok("the folder",n==["Cover.png","Description.txt","Night Shift 1.2.zip","Picture 2.png"] and opened==[D],n)
ok("the cover is the one chosen",Image.open(D/"Cover.png").getpixel((5,5))[:3]==(0,0,255)); d=(D/"Description.txt").read_text(encoding="utf-8"); ok("the text",all(x in d for x in ("Hat by Valve","How to install","Other players"))); z=zipfile.ZipFile(D/"Night Shift 1.2.zip"); r=z.read("README.txt").decode(); ok("readme",r.startswith("Night Shift, version 1.2") and "Tester" in r,r[:80]); ok("kept in the project",st.project["name"]=="Night Shift" and st.project["author"]=="Tester" and w.ed_name.text()=="Night Shift")
st.add_version("Blue"); (D/"mine.txt").write_text("x"); p._files().pop(); p._store(); p.make(); n=sorted(x.name for x in D.iterdir()); ok("every version, old picture gone, other files stay","mine.txt" in n and "Picture 2.png" not in n and sum(x.endswith(".zip") for x in n)==3,n); p._draft(); ok("versions are named","2 versions" in p.ed_text.toPlainText())
p.close(); f=T/"s.json"; modkit.save_project(st.project,f); ok("saved",modkit.load_project(f)["publish"]["version"]=="1.2"); ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
