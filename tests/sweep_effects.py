import sys,os,time,pickle; k,n=int(sys.argv[1]),int(sys.argv[2]); from where import R,S,HAT; R=str(R); os.chdir(R); sys.path[:0]=[R,R+"/tools"]
import modkit,effects
g=modkit.Game(); T=time.time(); bad=0
for h in g.heroes()[k::n]:
    if len(sys.argv)>3 and h['name'] not in sys.argv[3].split(','): continue
    if time.time()-T>62: print("TIME",h["name"]); break
    t=time.time(); c=effects.catalog(g,h["id"]); a=time.time()-t
    if not c["groups"]: print("FAIL none",h["name"]); bad+=1; continue
    e=effects.merged([dict(type="effect",path=f"{h['id']}/*",color={"hue":90},label=h["name"]+": x")])[0]
    want=effects.plan(c,e)
    try: f=modkit.build_edit(g,e,lambda s:None); miss=[x for x in want if x+"_c" not in f]
    except Exception as x: f={}; miss=[str(x)[:300]]
    bad+=bool(miss); print("FAIL" if miss else "ok",h["name"],{q["name"]:len(q["files"]) for q in c["groups"]},len(want),"built",len(f),"missing",miss[:3],f"{a:.1f}s {time.time()-t:.1f}s",flush=True)
print(bad,"bad"); sys.stdout.flush(); os._exit(0)
