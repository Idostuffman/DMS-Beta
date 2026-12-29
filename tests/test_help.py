"""The help without its window: the data is whole, the search finds what people type, errors get plain words, the report names nobody, the checks and the load line"""
import sys; sys.dont_write_bytecode=True
from where import R,S; sys.path[:0]=[str(R),str(R/"tools")]
import re, shutil, json, getpass, os
from pathlib import Path
import modkit, dmm
from tools import help_book as h, doctor, load_line
n=[0,0]
def ok(what,good,more=""): n[not good]+=1; print("PASS" if good else "FAIL",what,"" if good else more)
P,Q=h.pages(),h.problems()
# --- the data
ok("a page has all five answers",all(p[k] for p in P.values() for k in("title","what","need","how","works")) and all("wrong" in p for p in P.values()))
ok("pages lead to problems that exist",not[w for p in P.values() for w in p["wrong"] if w not in Q])
ok("a problem has all it needs",all(all(k in p for k in("id","title","symptoms","causes","checks","steps","links","tested_build","last_checked")) and p["symptoms"] and p["causes"] and p["links"] and (p["steps"] or p["checks"]) for p in Q.values()))
ok("every check exists",not[c for p in Q.values() for c in p["checks"] if c not in doctor.CHECKS])
want={"source_missing","dmx","protected","red","modeldoc","apose","cloth_still","cloth_clips","newer_blend","not_there","unrecognized","wrong_hero","matchmaking"}; ok("the 13 problems of the list",want<=set(Q),str(want-set(Q)))
ok("the glossary",{"addon","vpk","compile","decompile","dmx","vmdl","modeldoc","proxy cloth","animgraph"}<={w["word"] for w in h.words()})
T=h.topics(); ok("topics have title and sections","who_sees" in T and all(t["title"] and t["sections"] for t in T.values()))
every=json.dumps([P,list(Q.values()),list(T.values()),h.words(),h._data("errors")],ensure_ascii=False); ok("no cut-off texts","..." not in every and "…" not in every)
code="\n".join(f.read_text(encoding="utf-8") for f in [*(R/"app").rglob("*.py"),R/"tools/dmm.py"]); seen=lambda t: t in code or t.replace(" ","\\n") in code
OUT={"Replace","Program Files"}  # in Deadlock Mod Manager, in Windows
quoted={q for p in P.values() for k in("what","need","works") for q in re.findall(r'"([^"]+)"',p[k])}|{q for p in P.values() for s in p["how"] for q in re.findall(r'"([^"]+)"',s)}|{q for p in Q.values() for s in p["steps"] for q in re.findall(r'"([^"]+)"',s["yes"])}
ok("buttons it names are there",not[q for q in quoted if q not in OUT and not seen(q)],str([q for q in quoted if q not in OUT and not seen(q)]))
# --- the search
for text,id_ in {"model is red":"red","read-only":"source_missing","can't find my DMX":"dmx","skirt doesn't move":"cloth_still","A-pose":"apose","t pose":"apose","mod not showing up":"not_there","can't queue":"matchmaking","legs clipping":"cloth_clips","blend won't open":"newer_blend","unrecognized mod files":"unrecognized","MODEL RED":"red","directory is protected":"protected","modeldoc crash":"modeldoc","wrong hero":"wrong_hero"}.items():
    got=[i for k,i in h.search(text) if k=="problem"]; ok(f"finds: {text}",got[:1]==[id_],str(got))
ok("nonsense finds nothing",h.search("qwertz")==[] and h.search("  ")==[]); ok("a page by its name",("page","sounds") in h.search("sounds")); ok("a topic by its name",("topic","who_sees") in h.search("who can see this") and ("topic","who_sees") in h.search("other players")); ok("words under the mouse","VPK" in h.explain("Save as VPK") and h.explain("Save")=="")
# --- errors
for e,p in((PermissionError(13,"Permission denied","C:/a/b.txt"),"protected"),(FileNotFoundError(2,"No such file","C:/x/skirt.png"),"source_missing"),(OSError(28,"No space left on device"),""),(MemoryError(),""),(json.JSONDecodeError("x","y",0),"")):
    w=h.for_error(e); ok(f"plain words for {type(e).__name__}",w and w.problem==p and w.then and type(e).__name__ not in w.what,str(w))
ok("the file is named, not its folder","skirt.png" in h.for_error(FileNotFoundError(2,"x","C:/x/skirt.png")).what and "C:" not in h.for_error(FileNotFoundError(2,"x","C:/x/skirt.png")).what)
ok("the unknown stays unknown",h.for_error(ValueError("odd")) is None and h.for_error(KeyError("a")) is None)
# --- the report
me,home=getpass.getuser(),str(Path.home()); pc=os.environ.get("COMPUTERNAME","")
t=h.scrub("\n".join([f"{home}\\Desktop\\My stuff\\a.png",f"{home.replace(chr(92),'/')}/b.png",f"{home.replace(chr(92),chr(92)*2)}\\\\c.png","D:\\Secret Plans\\x.vpk","\\\\server\\share\\y.vpk",f"somebody@example.com {me} {pc}"]))
k={"D:\\CSDK":"<csdk>"}
hard={"D:\\Anna's Stuff\\Secret\\x.png":"<folder>/x.png",str(FileNotFoundError(2,"No","\\\\srv\\share\\a b\\y.vpk")):"[Errno 2] No: '<folder>/y.vpk'","//srv/share/dir/y.vpk":"<folder>/y.vpk",home+"ice\\Secret\\x.png":"<folder>/x.png","D:\\CSDK_old\\Private\\x.dmx":"<folder>/x.dmx","D:\\CSDK old\\Private\\x.dmx":"<folder>/x.dmx",
      "D:\\CSDK\\game\\r.exe":"<csdk>\\game\\r.exe","in D:\\Secret Plans":"in <folder>/","C:\\Users\\john.smith":"<folder>/","a@mail.my-firm.de":"<address>","https://wiki.x.gg/en/docs/a":"https://wiki.x.gg/en/docs/a","D:/q r/\u00e4 \u00f6.vpk!":"<folder>/\u00e4 \u00f6.vpk!","http://a/b 3/4 and/or 12:30":"http://a/b 3/4 and/or 12:30"}
ok("hard cases of private paths",all(h.scrub(a,k)==b for a,b in hard.items()),str([(a,h.scrub(a,k)) for a,b in hard.items() if h.scrub(a,k)!=b]))
h.remember("x "*3000+"\n"+"\n".join(f"  D:\\Secret Plans\\project\\number{i}.py" for i in range(300))); rr=h.report(doctor.About(None,{},{}),"1"); ok("a long problem is cut after the cleaning","Secret" not in rr and "project" not in rr and "number299.py" in rr)
ok("the report names nobody",not[x for x in(me,home,"Secret","My stuff","server","example.com",*([pc] if len(pc)>2 else [])) if x.lower() in t.lower()] and all(x in t for x in("a.png","b.png","c.png","x.vpk","y.vpk")),t)
from tools import taunt_studio_pipeline as pipe
m=pipe.load_manifest(); game=modkit.Game(m)
pr=modkit.new_project("Red Haze") if hasattr(modkit,"new_project") else {"id":"x","name":"Red Haze","edits":[]}
h.remember(ValueError(f"bad thing in {home}\\x\\y.txt")); a=doctor.About(game,pr,m); r=h.report(a,"1.0.0","line one\nline two",[("loads",doctor.run("loads",a))])
ok("the report has versions, problem and log",all(x in r for x in("Studio 1.0.0","Deadlock ","Blender ","bad thing in","line two","What the studio checked")) and me.lower() not in r.lower(),r)
# --- the checks: they only read, and always answer
before={f:f.stat().st_mtime_ns for f in [game.dir/"gameinfo.gi",*(game.dir/"addons").glob("*")]}
for proj in({},pr):
    for k in doctor.CHECKS:
        x=doctor.run(k,doctor.About(game,proj,m)); ok(f"check {k}{'' if proj else ' (nothing open)'}",x.state in("good","bad","note","unknown","skip") and x.text and "..." not in x.text,str(x))
        if x.do: ok(f"its button exists: {x.do}",f'"{x.do}": (' in code)
sys.path.insert(0,str(R/"tools"))
class O: dir=S/"help_off"; version=lambda self:""
shutil.rmtree(O.dir,ignore_errors=True); (O.dir/"addons").mkdir(parents=True); [(O.dir/"addons"/x).write_bytes(b"") for x in("off_pak50_dir.vpk","off2_pak51_dir.vpk","off_pak52_001.vpk","pak01_dir.vpk")]
real_dmm=dmm.installed; dmm.installed=lambda:None; q=lambda key,pr_={}:doctor.run(key,doctor.About(O(),pr_,m))
ok("mods turned off on purpose are no fault",q("names").state=="good",str(q("names"))); (O.dir/"addons"/"my mod.vpk").write_bytes(b""); ok("a wrong name is",q("names").state=="bad" and "my mod.vpk" in q("names").text and "off_" not in q("names").text)
ok("a file that can't be read is unknown",q("loads").state=="unknown",str(q("loads"))); dmm.installed=real_dmm
hud={"id":"x","name":"My HUD","edits":[]}; ok("no hero: nothing to say about the title",doctor.run("title",doctor.About(game,hud,m)).state=="skip" and doctor.run("title",doctor.About(game,{},m)).state=="skip")
ok("game not read yet is not \"not found\"",doctor.run("loads",doctor.About(None,{},m)).state=="unknown" and doctor.run("loads",doctor.About(None,{},{})).state=="bad" and "Deadlock" not in doctor.run("blender",doctor.About(None,{},m)).text)
ok("no CSDK folder: can't tell",doctor.run("tools_open",doctor.About(None,{},{})).state in("unknown","note"))
ok("messages of the studio lead to their page",h.problem_of("Haze would stand still in an A-pose. The model has lost its connection to the game's animations: its links are gone")=="apose" and h.problem_of("Deadlock does not load mods yet")=="not_there" and h.problem_of("Pick a hero first")=="")
ok("no game: every check still answers",all(doctor.run(k,doctor.About(None,{},{})).text for k in doctor.CHECKS))
ok("nothing was changed",before=={f:f.stat().st_mtime_ns for f in before})
# --- the load line, on a copy only
class G: dir=S/"help_game"
shutil.rmtree(G.dir,ignore_errors=True); G.dir.mkdir(parents=True); real=(game.dir/"gameinfo.gi").read_bytes(); f=G.dir/"gameinfo.gi"
had,run=dmm.installed,load_line.deadlock_running; dmm.installed=lambda:None; load_line.deadlock_running=lambda:False
def bare(raw):  # as Steam puts it back: only the game's own folders
    t=raw.decode("utf-8"); nl="\r\n" if "\r\n" in t else "\n"; m=re.search(r"SearchPaths[ \t]*\r?\n[ \t]*\{.*?^[ \t]*\}",t,re.M|re.S)
    keep=[x for x in m[0].split(nl) if not re.match(r'\s*"?(Mod|Write)"?\s',x) and "citadel/addons" not in x]; return (t[:m.start()]+nl.join(keep)+t[m.end():]).encode("utf-8")
plain=bare(real); f.write_bytes(plain); ok("the copy loads no mods",not modkit.addons_enabled(G))
load_line.turn_on(G); new=f.read_bytes(); ok("the lines are in",modkit.addons_enabled(G) and b"citadel/addons" in new); ok("only a few lines changed",len(set(new.splitlines())-set(plain.splitlines()))<=len(load_line.WANTED) and new.count(b"SearchPaths")==plain.count(b"SearchPaths"))
load_line.turn_on(G); ok("twice changes nothing",f.read_bytes()==new); ok("can be taken back",load_line.can_undo(G)); load_line.undo(G); ok("and is as before",f.read_bytes()==plain and not load_line.can_undo(G))
load_line.turn_on(G); f.write_bytes(new+b"// game update\n"); ok("not over a newer file",not load_line.can_undo(G))
def refused(raw):
    f.write_bytes(raw)
    try: load_line.turn_on(G); return False
    except modkit.ModError as e: return f.read_bytes()==raw and "Nothing was changed" in str(e)
ok("an odd file is left alone",refused(plain.replace(b"SearchPaths",b"Other")) and refused(re.sub(rb"(\n[ \t]*)Game([ \t]+)citadel([ \t]*\r?\n)",rb"\1Game\2citadel\3\1Game\2strange\3",plain,count=1)) and refused(b"\xff\xfe\x00"))
load_line.deadlock_running=lambda:True; f.write_bytes(plain)
try: load_line.turn_on(G); ok("not while the game runs",False)
except modkit.ModError: ok("not while the game runs",f.read_bytes()==plain)
load_line.deadlock_running=run; dmm.installed=lambda:"x"
try: load_line.turn_on(G); ok("Deadlock Mod Manager keeps its file",False)
except modkit.ModError: ok("Deadlock Mod Manager keeps its file",f.read_bytes()==plain)
dmm.installed=had; ok("the real file is as before",(game.dir/"gameinfo.gi").read_bytes()==real)
print(f"{n[0]} passed, {n[1]} failed"); sys.exit(bool(n[1]))
