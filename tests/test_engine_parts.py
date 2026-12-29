"""The mod engine in parts: `modkit` has everything, there is only one of it, and what the tests put into it reaches every part."""
from base import *
import ast, builtins, dis, importlib, types
P=modkit._PARTS
ok("one engine under both names",importlib.import_module("tools.modkit") is modkit and "tools.kit_base" not in sys.modules)
ok("a builder for every kind of edit",set(modkit.BUILDERS)=={"material","image","model","animation","sound","file","vpk","effect","hud","world"},sorted(modkit.BUILDERS))
old=modkit.save_bytes; modkit.save_bytes=mark=object(); miss=[p.__name__ for p in P if "save_bytes" in vars(p) and p.save_bytes is not mark]; modkit.save_bytes=old; ok("a replaced function reaches every part",not miss and all(p.save_bytes is old for p in P if "save_bytes" in vars(p)),miss)
def codes(c):
    yield c
    for k in c.co_consts:
        if isinstance(k,types.CodeType): yield from codes(k)
bad=[]
for p in P:
    for c in codes(compile(Path(p.__file__).read_text(encoding="utf-8"),p.__file__,"exec")):
        bad+=[(p.__name__,c.co_name,i.argval) for i in dis.get_instructions(c) if i.opname=="LOAD_GLOBAL" and i.argval not in vars(p) and not hasattr(builtins,i.argval)]
ok("no part uses a name it doesn't have",not bad,bad[:5])
needs={p.__name__:{n.module for n in ast.parse(Path(p.__file__).read_text(encoding="utf-8")).body if isinstance(n,ast.ImportFrom) and (n.module or "").startswith("kit_")} for p in P}; order=[]
while len(order)<len(needs):
    free=[k for k in needs if k not in order and needs[k]<=set(order)]
    if not free: break
    order+=free
ok("no two parts need each other",len(order)==len(needs),[k for k in needs if k not in order])
two={}
for p in P:
    for n in ast.parse(Path(p.__file__).read_text(encoding="utf-8")).body:
        if isinstance(n,(ast.FunctionDef,ast.ClassDef)): two.setdefault(n.name,[]).append(p.__name__)
ok("every function has one home",all(len(v)==1 for v in two.values()),{k:v for k,v in two.items() if len(v)>1})
code=(R/"tools/kit_compile.py").read_text(encoding="utf-8"); ok("a change in any building part builds again",all(f'"{p.__name__}.py"' in code for p in P if p.__name__!="kit_install"))
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0 if not n_ok[1] else 1)
