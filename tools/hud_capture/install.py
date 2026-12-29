"""Builds the camera into a small mod and installs it: install.py; install.py out takes it away again."""
import sys,os,re,json,time; sys.stdout.reconfigure(encoding="utf-8",line_buffering=True); sys.path[:0]=["tools","."]; os.environ["DMS_ADDON"]="dms_hud_capture"
import modkit,sandbox
if "out" in sys.argv: modkit.uninstall(print,modkit.Game(),only={**modkit.new_project("HUD probe"),"id":"dmsdevhud01"}); sys.exit()
from pathlib import Path
D=Path("tools/cache/hud_capture"); D.mkdir(parents=True,exist_ok=True); g=modkit.Game(); names=set()
for f in g.files:
    if f.startswith("panorama/styles/") and re.search(r"hud|citadel|base|npc|ability|item|tooltip|minimap|progress|hero|mod_|chat|toast|common",f) and "db_page" not in f:
        for y in g.decompile(f).rglob("*.css"): names|=set(re.findall(r"\.([A-Za-z_][\w-]*)",re.sub(r"\{[^{}]*\}|/\*.*?\*/|@define[^;]*;","{}",y.read_text(encoding="utf-8",errors="replace"),flags=re.S)))
    if f.startswith("panorama/layout/") and "hud" in f:
        for y in g.decompile(f).rglob("*.xml"):
            for m in re.findall(r'\bclass(?:es)?="([^"]*)"',y.read_text(encoding="utf-8",errors="replace")): names|=set(m.split())
names=sorted(n for n in names if re.fullmatch(r"[\w-]+",n)); (D/"names.json").write_text(json.dumps(names)); print(len(names),"class names",sum(map(len,names)))
PROPS="opacity visibility transform backgroundImage backgroundColor color washColor width height x y clip position fontSize fontFamily borderRadius preTransformScale2d uiScale brightness saturation opacityMask zIndex"
js=(Path("tools/hud_capture")/"dump.js").read_text().replace("@@NAMES@@"," ".join(names)).replace("@@PROPS@@",PROPS)
js="".join(l.strip()+" " for l in js.splitlines())
sandbox._JS="(() => { const look = () => { $.DispatchEvent('CitadelConCommand', 'execifexists %s'); $.Schedule(0.5, look); }; look(); })();"%sandbox.PICK+js
kept=g.cache/"sandbox"/"helper.vxml_c"; old=kept.read_bytes() if kept.exists() else None
if old: kept.unlink()
try: extra=sandbox.helper(g)
finally:
    if old: kept.write_bytes(old)
    else: kept.unlink(missing_ok=True)
P={**modkit.new_project("HUD probe"),"id":"dmsdevhud01"}
P["edits"]=[{"id":"s","type":"hud","path":"hud","screen":{"feed":{"clear":0.999}}}]   # a change nobody sees, so there is something to build
v=modkit.build(P,(D/"live.vpk").resolve(),print,g,extra=lambda *a:extra); print("helper",len(extra[sandbox.HELPER])); print("into",modkit.install(v,print,g,keep=P))
