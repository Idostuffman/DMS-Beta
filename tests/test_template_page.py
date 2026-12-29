"""Templates on the Icons and portraits page: paint, save, one page for all, bring back"""
from base import *
import numpy as np, tempfile
from PIL import Image,ImageDraw
from app import paint_link as PL
import icon_template as t
opened=[]; PL.launch=lambda prog,f:opened.append(Path(f)); m=p2.load_manifest(); m.setdefault("paths",{})["paint_exe"]=PL.DEFAULT; p2.save_manifest(m)
w=make((1400,860)); idle(w); pv,st,pi=w.preview,w.studio,w.pages["pictures"]
def go(h): w.heroes.select(w.game.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
ed=lambda p:modkit.find_edit(st.project,"image",p)
def paint(f,kinds,col=(0,200,255,255)):
    im=Image.open(f).convert("RGBA"); d=ImageDraw.Draw(im)
    for x in t.fields(t.read(im)):
        if x.kind in kinds: a,b=x.size; d.ellipse((x.x+a*.1,x.y+b*.1,x.x+a*.9,x.y+b*.9),fill=col)
    im.save(f)
def press(a): answers[:]=[a]; pi.b_template.click(); idle(w); pump(.3)
go("Billy"); w.show_page("pictures"); idle(w); card=pi.path; P={t.kind_of(p):p for p in w.hero["images"]}; ok("weapon has its name",sum("Weapon picture" in pi.list.item(i).text() for i in range(pi.list.count()))==1); shot(w,"tpl_page")
press(""); ok("cancel does nothing",not opened and not st.edits and len(asked[-1][2])==4,asked[-1][2])
press("paint all"); ok("page opened",len(opened)==1 and t.is_one(opened[0]),opened); f=opened[0]
im=Image.open(f).convert("RGBA"); im.putpixel((5,im.height-5),(0,0,0,255)); im.save(f); pump(2); idle(w); ok("saved empty: explained, not used",not st.edits and "still empty" in w._said,w._said)
n=len(st._past); paint(f,[1,4,7]); pump(until=lambda:ed(card),limit=10); idle(w); ok("three fields painted: three pictures",sorted(t.kind_of(e["path"]) for e in st.edits)==[1,4,7] and len(st._past)==n+1,w._said); shot(w,"tpl_painted")
for k in (1,4): pi._picture(P[k],ed(P[k]),400); a=pi.pics[(P[k],ed(P[k])["file"],400)]; h,q=a.shape[:2]; ok(f"only the painting {k}",(q,h) in ((280,380),(50,51)) and a[h//2,q//2].tolist()==[0,200,255,255] and a[:h//20,:].max()==0 and a[:,:q//20].max()==0,a.shape)
b=modkit.build_edit(w.game,ed(card),lambda s:None); d=Path(tempfile.mkdtemp()); (d/"c.vtex_c").write_bytes(b[card]); w.game._cli("-i",str(d/"c.vtex_c"),"-o",str(d/"o.png"),"-d"); o=next(x for x in d.rglob("*.png") if x.is_file()); q=np.asarray(Image.open(o).convert("RGBA")); ok("built picture",q.shape[:2]==(380,280) and np.abs(q[190,140].astype(int)-[0,200,255,255]).max()<4 and q[:20,:,3].max()==0,q.shape)
press("paint all"); ok("goes on with the same page",opened[-1]==f,opened[-1].name)
paint(f,[5],(255,0,0,255)); pump(until=lambda:ed(P[5]),limit=10); idle(w); ok("one more field later",len(st.edits)==4 and len({e["file"] for e in st.edits})==1); st.undo(); idle(w); ok("undo takes back one save",len(st.edits)==3)
press("paint"); ok("single one is another file",opened[-1]!=f and t.read(Image.open(opened[-1]).convert("RGBA")).kind==1,opened[-1].name)
core.save_file=lambda *a:str(S/a[2]); press("save all"); page=S/"Billy pictures template.png"; ok("page as a file",page.exists() and t.is_one(page)); press("save"); one=S/"Billy Hero card template.png"; ok("single one as a file",one.exists() and t.is_one(one),[x.name for x in S.glob("*.png")])
errors.clear(); pi.use_picture(str(page)); idle(w); ok("empty one refused",len(errors)==1 and "Nothing is painted" in str(errors[0]),errors); errors.clear()
go("Haze"); w.show_page("pictures"); idle(w); paint(page,[4]); n=len(asked); w.take_file(str(page)); idle(w); to=next(p for p in w.hero["images"] if t.kind_of(p)==4); ok("dropped: finds its place, no question",bool(ed(to)) and pi.path==to and len(asked)==n,(pi.path,w._said))
pi.search.setText("bullet_resilience"); pump(.4); idle(w); pi.list.setCurrentRow(0); idle(w); press("save"); ok("any other picture: two choices",len(asked[-1][2])==2 and not errors,(asked[-1][2],errors))
f=next(x for x in S.glob("*template.png") if x not in (page,one)); p=pi.path; paint(f,[0]); pi.use_picture(str(f)); idle(w); ok("and it comes back",bool(ed(p)),(f.name,p,errors))
pi.use_picture(str(page)); idle(w); ok("hero page over another picture",bool(ed(to)) and not errors,errors)
bad_=S/"cropped.png"; x=Image.open(page).convert("RGBA"); x.crop((0,0,x.width,x.height-20)).save(bad_); before=len(st._past); w.take_file(str(bad_)); idle(w); ok("cropped file refused",len(errors)==1 and "cropped" in str(errors[0]) and len(st._past)==before,errors); errors.clear()
def wipe(f,kind):
    im=Image.open(f).convert("RGBA"); x=next(x for x in t.fields(t.read(im)) if x.kind==kind); im.paste((0,0,0,0),x.box); im.save(f)
def field(f,k): return k in t.painted(Image.open(f).convert("RGBA"))[1]
go("Seven"); w.show_page("pictures"); idle(w); P={t.kind_of(p):p for p in w.hero["images"]}; press("paint all"); f=opened[-1]
im=Image.open(f).convert("RGBA"); im.putpixel((5,im.height-5),(0,0,0,255)); im.save(f); pump(2); idle(w); press("paint all"); ok("empty save keeps the page",opened[-1]==f,opened[-1].name)
paint(f,[1,4]); pump(until=lambda:ed(P[4]),limit=10); idle(w); wipe(f,4); pump(until=lambda:not (ed(P[4]) or {}).get("file"),limit=10); idle(w); ok("erased field: game's picture back",bool(ed(P[1])) and not (ed(P[4]) or {}).get("file") and "Back to the game's: Minimap icon" in w._said,w._said)
press("paint all"); ok("still the same page",opened[-1]==f,opened[-1].name)
paint(f,[5]); pump(until=lambda:ed(P[5]),limit=10); idle(w); st.undo(); idle(w); press("paint all"); ok("after undo: goes on with the page in use",field(opened[-1],1) and not field(opened[-1],5),opened[-1].name)
f=opened[-1]; pi.select(P[1]); idle(w); press("paint"); one_=opened[-1]; paint(f,[4,5],(0,255,0,255)); paint(one_,[1],(255,255,0,255)); pump(until=lambda:"_template_" in Path((ed(P[1]) or {}).get("file","")).name and ed(P[5]),limit=12); idle(w); ok("two saved at once: both arrive","_template_" in Path(ed(P[1])["file"]).name and bool(ed(P[4])) and bool(ed(P[5])),(ed(P[1]),bool(ed(P[4])),bool(ed(P[5]))))
own_=ed(P[1])["file"]; paint(f,[6],(9,9,200,255)); pump(until=lambda:ed(P[6]),limit=10); idle(w); ok("newer picture from elsewhere stays",ed(P[1])["file"]==own_ and bool(ed(P[6])) and "Left alone" in w._said,w._said)
pi.select(P[5]); idle(w); pi.b_paint.click(); idle(w); pump(.3); ok("paint on one picture of a page: only that one",Image.open(opened[-1]).size==(768,768) and t.read(Image.open(opened[-1]).convert("RGBA")) is None,(opened[-1].name,Image.open(opened[-1]).size)); pi.select(P[1]); idle(w)
x=Image.open(one_).convert("RGBA"); n=ed(P[1])["file"]; x.crop((0,0,x.width,x.height-300)).save(one_); pump(until=lambda:errors,limit=10); idle(w); ok("cropped in the paint program: told once",len(errors)==1 and "cropped" in str(errors[0]) and ed(P[1])["file"]==n,errors); errors.clear()
w.resize(1280,700); pump(.5); paint(f,range(1,8),(9,200,30,255)); pump(until=lambda:"_page_" in (ed(P[7]) or {}).get("file",""),limit=10); idle(w); pi.list.verticalScrollBar().setValue(9999); pump(1); idle(w)
def mid(i): q=pi.list.item(i).icon().pixmap(38,38).toImage().pixelColor(19,19); return (q.red(),q.green(),q.blue())
ok("list shows all new pictures",all(abs(mid(i)[1]-200)<25 and mid(i)[0]<60 for i in range(pi.list.count()) if pi.list.item(i).icon().availableSizes()),[mid(i) for i in range(pi.list.count())])
ok("no errors",not errors,errors); sys.stdout.flush(); os._exit(0)
