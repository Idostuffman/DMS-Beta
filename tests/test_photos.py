"""The photo studio: poses, light, backgrounds, photos and films"""
import time; t00=time.time()
from base import *
import numpy as np
from PIL import Image
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
from PySide6.QtCore import QUrl
part=sys.argv[1] if len(sys.argv)>1 else "photos"
w=make((1500,900)); idle(w); st,g=w.studio,w.game
w.heroes.select(g.hero("Haze")["id"]); pump(until=lambda:w.preview.look and w.preview.look.hero["name"]=="Haze"); idle(w); pump(.3)
PW=mw.PhotoWindow
class P(PW):
    def open(self): self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); self.show(); w.ph=self
mw.PhotoWindow=P; stall[0]=0; w.preview.b_photo.click(); p=w.ph; idle(w); pump(.4); v=p.view; print("ready after",round(time.time()-t00,1))
im=lambda **k:np.asarray(v.photo(480,270,**k)).astype(int)
if part=="photos":
    ok("opens in the pose on screen",p.motion is not None and p.clips.count()>50 and p.clips.currentItem() is not None,p.clips.count())
    a=im(); ok("a photo of this size",a.shape==(270,480,3)); ok("hero in the middle, colours around",a[:,:20].std()<40 and a[60:220,200:280].std()>12)
    p.view.photo(*p._size()).save(T/"a.png"); shot(p,"photo_studio")
    v.light["strength"],v.light["fill"]=0,0.05; dark=im(); v.light["strength"],v.light["fill"]=1.2,.6; ok("light",im()[60:220,210:270].mean()>dark[60:220,210:270].mean()+10,(dark[60:220,210:270].mean(),im()[60:220,210:270].mean()))
    v.light.update(strength=.95,fill=.6); v.top=v.bottom="#ffffff"; v.light["shadow"]=0; x=im(); v.light["shadow"]=1; y=im(); d=(x-y).max(2); ok("shadow only darkens, near the feet",(d>=-2).all() and (d>40).sum()>60 and np.argwhere(d>40)[:,0].mean()>150,((d>40).sum(),np.argwhere(d>40)[:,0].mean()))
    c=im(clear=True); ok("see-through",c.shape[2]==4 and c[5,5,3]==0 and (c[...,3]>250).sum()>4000 and c[...,3].max()==255,(c[5,5],(c[...,3]>250).sum()))
    Image.fromarray(c.astype(np.uint8),"RGBA").save(T/"clear.png")
    q=next(i for i in range(p.cmb_back.count()) if p.cmb_back.itemText(i)=="From the game: Haze"); p.cmb_back.setCurrentIndex(q); p._background(); idle(w); b1=im(); ok("the game's background",v.picture is not None and b1[:40].std()>3); p.s_blur.setValue(1); v.blur=1; b2=im(); ok("blur",np.abs(np.diff(b2[:60],axis=1)).mean()<np.abs(np.diff(b1[:60],axis=1)).mean()); v.blur=.15; v.photo(1280,720).save(S/"photo_background.png")
    ok("backgrounds have names",p.cmb_back.count()>45 and all(p.cmb_back.itemText(i).split(": ")[-1].strip() for i in range(p.cmb_back.count())),[p.cmb_back.itemText(i)[15:] for i in range(3,p.cmb_back.count())])
    Image.new("RGB",(300,300),(0,200,0)).save(T/"bg.png"); core.pick_file=lambda *a:str(T/"bg.png"); p.cmb_back.setCurrentIndex(2); p._background(); ok("own picture",tuple(im()[3,3])==(0,200,0)); p.cmb_back.setCurrentIndex(0); p._background(); ok("colours again",im()[3,3].min()>240)
    b0=im(); it=next(p.clips.item(i) for i in range(p.clips.count()) if "run" in p.clips.item(i).text().lower()); p.clips.itemClicked.emit(it); idle(w); ok("another pose",np.abs(im()-b0).max()>60 and p.clip==it.data(256)); k=im(); p.s_time.setValue(p.s_time._max*.5); p._moment(p.s_time.value()); ok("another moment",np.abs(im()-k).max()>40)
    g._kinds=dict(g._kinds or {}); q=p.clips.item(0); g._kinds[q.data(256)]=True; was=p.clip; p.clips.itemClicked.emit(q); idle(w); ok("one that is no pose of its own",p.clip==was and p.lbl_pose.isVisible()); ok("the window never stalls",stall[0]<1.5,round(stall[0],2))
    n=(im(clear=True)[...,3]>200).sum(); p.chk_gun.setChecked(True); m=(im(clear=True)[...,3]>200).sum(); ok("without the weapon",not p.chk_gun.isVisible() or m<n,(n,m))
    s=im(clear=True)[...,3]>200; p.s_lens.setValue(15); p._lens(15); t=im(clear=True)[...,3]>200; ok("the lens keeps the size",.75<t.sum()/s.sum()<1.3,t.sum()/s.sum())
    p._toggle(); pump(.5); ok("plays",p.timer.isActive() and p.time>0); p._toggle()
    p.cmb_size.setCurrentIndex(2); pump(.1); ok("the view has the photo's shape",abs(v.width()/v.height()-1080/1920)<.02,(v.width(),v.height())); core.save_file=lambda *a:str(T/"tall.png"); p.save(); ok("saved",Image.open(T/"tall.png").size==(1080,1920)); p.cmb_size.setCurrentIndex(3); core.save_file=lambda *a:str(T/"big.jpg"); t0=time.time(); p.save(); ok("very big",Image.open(T/"big.jpg").size==(3840,2160),round(time.time()-t0,2))
    p.cmb_size.setCurrentIndex(0); p.keep(); p.keep(); pics=st.project["publish"]["pictures"]; ok("for sharing",len(pics)==1 and modkit.source_path(pics[0]).is_file(),pics)
else:
    p.chk_turn.setChecked(True); p.s_long.setValue(1); p.cmb_size.setCurrentIndex(0)
    core.save_file=lambda *a:str(T/"f.mp4"); t0=time.time(); p.save_film("mp4"); ok("made",pump(until=lambda:p.film is None,limit=50) and (T/"f.mp4").is_file(),(round(time.time()-t0,1),p.lbl.text(),(T/"f.mp4").exists() and (T/"f.mp4").stat().st_size)); ok("no leftovers",not list(T.glob("*.part*")))
    pl=QMediaPlayer(); sk=QVideoSink(); pl.setVideoSink(sk); got=[]; sk.videoFrameChanged.connect(lambda f:f.isValid() and got.append((f.startTime(),f.toImage() if len(got)%10==0 else None,f.size()))); pl.setSource(QUrl.fromLocalFile(str(T/"f.mp4"))); pl.play(); pump(until=lambda:pl.mediaStatus()==QMediaPlayer.MediaStatus.EndOfMedia,limit=15)
    ok("plays as a film of one second",abs(pl.duration()-1000)<60 and got and got[0][2].width()==1920,(pl.duration(),len(got),got and got[0][2])); ims=[x[1] for x in got if x[1]]; ims[1].save(str(S/"film_frame.png")); ims=[q.convertToFormat(q.Format.Format_RGB888).scaled(192,108) for q in ims]; A=[np.frombuffer(q.constBits(),np.uint8).reshape(108,q.bytesPerLine())[:,:576].reshape(108,192,3).astype(int) for q in ims]; ok("it turns",min(np.abs(a-b).max() for a,b in zip(A,A[1:]))>50); want=np.asarray(v.photo(192,108)).astype(int); ok("the colours are right",np.abs(A[0]-want)[:20].mean()<6,np.abs(A[0]-want)[:20].mean())
    core.save_file=lambda *a:str(T/"f.gif"); p.save_film("gif"); pump(until=lambda:p.film is None,limit=50); i=Image.open(T/"f.gif"); ok("gif",i.n_frames==20 and i.size==(640,360),(i.n_frames,i.size,(T/"f.gif").stat().st_size)); i.seek(5); i.convert("RGB").save(S/"gif_frame.png")
    core.save_file=lambda *a:str(T/"g.mp4"); p.s_long.setValue(10); p.save_film("mp4"); pump(.6); p.film.cancel(); pump(.5); ok("stopped",p.film is None and not (T/"g.mp4").exists() and not list(T.glob("g.part*")),(p.lbl.text(),[x.name for x in T.glob("g*")]))
p.close(); pump(.1); ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
