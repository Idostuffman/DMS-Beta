"""Picture templates (a: pages and saving, b, d: other sizes, c: colours and damage): found again after every kind of saving, lines and words gone, painting exact"""
from where import R,S,HAT
import io,sys,time,numpy as np
from PIL import Image,ImageDraw
import modkit, icon_template as t
bad=[0]; part=sys.argv[1] if len(sys.argv)>1 else "abcd"
def ok(n,c,x=""): bad[0]+=not c; print("PASS" if c else "FAIL",n,x,flush=True)
def paint(im,tag,kinds,fill=(200,30,40,255)):
    art=Image.new("RGBA",im.size); want={}
    for f in t.fields(tag):
        if f.kind in kinds:
            w,h=f.size; e=(w*.2,h*.2,w*.8,h*.8); a=Image.new("RGBA",(w,h)); ImageDraw.Draw(a).ellipse(e,fill=fill); want[f.kind]=a; art.paste(a,(f.x,f.y))
    im=im.copy(); im.alpha_composite(art); return im,want
def off(a,b):  # largest difference to the eye
    p=lambda x:np.dstack([(q:=np.asarray(x,float))[...,:3]*q[...,3:]/255,q[...,3]]); return float(np.abs(p(a)-p(b)).max())
if "a" in part:
    for k,(w,h) in {0:(97,33),1:(280,380),2:(240,320),3:(280,380),4:(50,51),5:(128,128),6:(120,200),7:(600,300)}.items():
        tag=t.tag_for(k,w,h); s=t.sheet(tag,"Someone",lambda _k:Image.new("RGBA",(w,h),(1,2,3,255))); im,want=paint(s,tag,[k]); c=t.cut(im,k)
        ok(f"{t.KINDS[k].name} alone",t.painted(s)==(tag,[]) and t.painted(im)==(tag,[k]) and off(c,want[k])<2 and modkit.fit_picture(c,w,h).size==(w,h),(s.size,off(c,want[k])))
    for w,h in ((4,4),(4096,64),(2048,2048),(8,1024)): tag=t.tag_for(0,w,h); s=t.sheet(tag); ok(f"any size {w}x{h}",t.read(s)==tag and t.cut(s).size==(w*tag.scale,h*tag.scale),s.size)
T=t.ALL; F=t.fields(T); ok("seven fields, none overlap",len(F)==7 and all(a is b or a.box[2]+t.OVER<b.box[0] or b.box[2]+t.OVER<a.box[0] or a.box[3]+t.OVER<b.box[1] or b.box[3]+t.OVER<a.box[1] for a in F for b in F))
whole=t.sheet(T,"Someone",lambda k:Image.new("RGBA",(50,50),(9,9,9,255))); im,want=paint(whole,T,range(1,8)); ok("whole page exact",t.painted(im)==(T,[f.kind for f in F]) and max(off(t.cut(im,k,T),want[k]) for k in want)<2)
im,want=paint(whole,T,[4,1]); ok("only painted fields count",sorted(t.painted(im)[1])==[1,4])
flat=Image.new("RGBA",im.size,"white"); flat.alpha_composite(im); fw=Image.new("RGBA",im.size,"white"); fw.alpha_composite(whole); b=io.BytesIO(); flat.convert("RGB").save(b,"JPEG",quality=85); j=Image.open(b).convert("RGBA"); c=np.asarray(t.cut(j,1)).astype(int); ok("JPEG: found, lines white",sorted(t.painted(flat)[1])==[1,4] and t.read(j)==T and (v:=np.abs(np.asarray(modkit.fit_picture(t.cut(j,1),280,380)).astype(int)[:66,:,:3]-255)).max()<=25,v.max())
for z in (.5,.77,1.5): r=im.resize((round(im.width*z),round(im.height*z)),Image.Resampling.LANCZOS); a=np.asarray(t.cut(r,1))[...,3]; ok(f"saved {z} times as large",t.read(r)==T and a.shape==(1140,840) and (a[:200]>60).mean()<.004,(t.read(r)==T,(a[:200]>60).mean()))
L=Image.Resampling
if "b" in part or "d" in part:
    for z in [z for z,q in ((.33,"b"),(.5,"b"),(.77,"d"),(1.5,"d")) if q in part]:
        for n,flt in (("lanczos",L.LANCZOS),("bilinear",L.BILINEAR),("nearest",L.NEAREST)):
            for src,q in (("",im),("flat ",flat)):
                r=q.resize((round(q.width*z),round(q.height*z)),flt); e=(whole if not src else fw).resize(r.size,flt); got=(sorted(t.painted(r)[1]),t.painted(e)[1]); ok(f"{src}{z} {n}: only painted fields",got==([1,4],[]),got)
    for q in (95,75) if "b" in part else (): b=io.BytesIO(); flat.convert("RGB").save(b,"JPEG",quality=q); j=Image.open(b).convert("RGBA"); b=io.BytesIO(); fw.convert("RGB").save(b,"JPEG",quality=q); e=Image.open(b); ok(f"JPEG {q}: only painted fields",(sorted(t.painted(j)[1]),t.painted(e.convert("RGBA"))[1])==([1,4],[]),t.painted(j)[1])
if "c" in part:
    def full(kind,col,x=T,base=whole): f=next(f for f in t.fields(x) if f.kind==kind); o=base.copy(); o.alpha_composite(Image.new("RGBA",f.size,col),(f.x,f.y)); return o
    for col in ((200,200,200,255),(209,209,209,255),(225,235,250,255),(240,220,215,255),(250,240,200,255),(255,255,255,255),(120,60,40,255)):
        S6=t.tag_for(6,120,200); a=[np.asarray(t.cut(x,6)) for x in (full(6,col),full(6,col,S6,t.sheet(S6)))]; ok(f"covered with {col[:3]}: exact",all((x==col).all() for x in a),[int(np.abs(x.astype(int)-col).max()) for x in a])
    S6=t.tag_for(6,120,200); f6=t.fields(S6)[0]
    for col in ((150,150,150),(205,205,205),(235,200,190)):
        art=np.full((f6.size[1],f6.size[0],4),255,np.uint8); art[(np.add.outer(np.arange(f6.size[1]),np.arange(f6.size[0]))//23)%2==0,:3]=col; q=t.sheet(S6); q.paste(Image.fromarray(art),(f6.x,f6.y)); ok(f"stripes {col} on white, all covered: exact",(np.asarray(t.cut(q,6))==art).all() and t.painted(q)[1]==[6])
    for al in (20,64,128,230):
        c=np.asarray(t.cut(full(1,(30,60,200,al)),1)).astype(int); ok(f"see-through paint {al}: even",np.ptp(c[...,3])<=4 and (al<60 or np.abs(c[...,:3]-(30,60,200)).max()<=(6 if al>60 else 20)),(np.ptp(c[...,3]),np.abs(c[...,:3]-(30,60,200)).max()))
    r=full(6,(200,30,40,255)).resize((im.width//2,im.height//2),L.LANCZOS); c=np.asarray(t.cut(r,6)).astype(int); ok("half size: full to the edges",np.abs(c-(200,30,40,255)).max()<=12,np.abs(c-(200,30,40,255)).max())
    x=im.crop((0,0,im.width,im.height-1)); ok("cropped 1 px: still right",sorted(t.painted(x)[1])==[1,4],t.painted(x))
    for n,box in (("20 px",(0,0,im.width,im.height-20)),("right",(0,0,im.width-30,im.height)),("half",(0,0,im.width//2,im.height//2))): x=im.crop(box); ok(f"cropped {n}: told",t.read(x) is None and "cropped" in t.trouble(x))
    hid=Image.new("RGBA",im.size); ok("own layer hidden: told","layer visible" in t.trouble(hid) and not t.trouble(im) and not t.trouble(Image.new("RGBA",(280,380))) and not t.trouble(Image.new("RGBA",(900,900),"white")))
    # as Photoshop writes a psd: white mixed into see-through colours
    z=np.asarray(im).astype(float); k=z[...,3:]/255; mix=Image.fromarray(np.dstack([z[...,:3]*k+255*(1-k),z[...,3]]).round().astype(np.uint8)); opn=Image.open
    class Psd: pass
    def fake(x):
        q=x.copy(); q.format="PSD"; Image.open=lambda *_a,**_k:q
        try: return modkit.open_picture("x.psd")
        finally: Image.open=opn
    ok("psd with white mixed in",sorted(t.painted(fake(mix))[1])==[1,4] and off(t.cut(fake(mix),1),want[1])<4); x=Image.new("RGBA",(9,9),(10,20,30,90)); ok("other psd untouched",(np.asarray(fake(x))==np.asarray(x)).all())
    n="upgrade_armor_piercing_debuff_shield_vmat_g_tmetalness"; s=np.asarray(t.sheet(t.tag_for(0,16,16),"",name=n).convert("L")); ok("long name fits",s[70:170,-t.EDGE+4:].min()>250)
if "a" in part:
    z=np.array(im); z[z[...,3]==0]=(255,255,255,0); ok("other colour under see-through",off(t.cut(Image.fromarray(z),1),want[1])<2)
    for n,p in (("white",Image.new("RGBA",(3000,2000),"white")),("noise",Image.fromarray(np.random.default_rng(1).integers(0,255,(900,1200,4),np.uint8)))):
        T0=time.time(); ok(f"{n} picture is no template",t.read(p) is None and t.cut(p) is p,f"{time.time()-T0:.2f} s")
    ok("not a picture",not t.is_one(R/"README.md") and not t.is_one(R/"nothing.png"))
    # edges of a cut out head keep their colour
    e=Image.new("RGBA",(800,800)); ImageDraw.Draw(e).ellipse((100,100,700,700),fill=(250,240,200,255)); r=np.asarray(modkit.fit_picture(e,50,50)); m=r[...,3]>60; ok("no dark rim",(r[m][:,:3].min(0)>=[245,235,195]).all(),r[m][:,:3].min(0))
    g=modkit.Game(); kinds=[(h["name"],sorted(t.kind_of(p) for p in h["images"])) for h in g.heroes()]; ok("every hero has all seven",all(k==[1,2,3,4,5,6,7] for _n,k in kinds),[x for x in kinds if x[1]!=[1,2,3,4,5,6,7]])
print("bad",bad[0])
