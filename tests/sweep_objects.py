import sys,os,time,collections; k,n=int(sys.argv[1]),int(sys.argv[2]); os.environ["QT_QPA_PLATFORM"]="offscreen"; from where import R,S,HAT; R=str(R); os.chdir(R); sys.path[:0]=[R,R+"/tools"]
from app import mod_core as core; from app.mod_preview import Look; import modkit,part_edit
g=core.SafeGame(); T=time.time(); O=g.objects()
if k==0:
    c=collections.Counter(o["group"] for o in O); print(c); [print(x,[o["name"] for o in O if o["group"]==x][:70]) for x in modkit.OBJECT_GROUPS[:4]]
pick=[]
for i,x in enumerate(modkit.OBJECT_GROUPS):
    ys=[y for y in O if y["group"]==x]; pick+=ys[::max(1,len(ys)//(14 if i==0 else 6))]
for o in pick[k::n]:
    if time.time()-T>60: print("TIME"); break
    t=time.time()
    try: L=Look(g,o); s=f"prims {len(L.original.primitives)} mats {len(L.materials)} clips {len(g.clips(o))} regions {len(L.pieces.parts) if hasattr(L.pieces,'parts') else ''}"
    except Exception as x: s="FAIL "+type(x).__name__+" "+str(x)[:160]
    print("FAIL" if s.startswith("FAIL") else "ok",o["group"][:9],o["name"],s,f"{time.time()-t:.1f}s",flush=True)
sys.stdout.flush(); os._exit(0)
