import sys,os,time,numpy as np; from where import R,S,HAT; R=str(R); os.chdir(R); W=sys.argv[1]; sys.path[:0]=[R,R+r"\tools"]; sys.dont_write_bytecode=True
import modkit, model_swap as ms; from PIL import Image; from pathlib import Path
g=modkit.Game(); n=[0,0]; O=g.objects()
modkit.IMPORTS=S/("imp_"+W)
def ok(a,c,x=""): n[0 if c else 1]+=1; print("PASS" if c else "FAIL",a,x,flush=True)
def obj(s): return next(o for o in O if s in o["model"])
def edit(o,file): 
    a=ms.hero_asset(g,o["model"]); return {"type":"model","path":o["model"],"hero":o["id"],"label":o["name"],"id":"x","file":file,"replace":list(dict.fromkeys(ms.base_part(p.mesh_name.split(".")[-1]) for p in a.primitives)),"fit":"auto"}
def go(a,f):
    t=time.time()
    try: r=f(); ok(a,True,f"{r} {time.time()-t:.1f}s")
    except Exception as e: ok(a,False,type(e).__name__+": "+str(e)[:260].replace("\n"," / "))
png=S/f"flat_{W}.png"; Image.new("RGB",(64,64),(128,128,255)).save(png)
if W=="a":
    for s in ("laser_mine","tripmine","explosive_trap","payload"):
        try: o=obj(s)
        except StopIteration: print("   no",s); continue
        go("hat on "+o["name"],lambda:len(modkit.build_edit(g,edit(o,HAT),lambda *_:0)))
    J,Wt=ms._nearest(np.zeros((3,3)),np.ones((9,3)),np.zeros((9,4),int),np.tile([1.,0,0,0],(9,1)),1); ok("one bone weighs one",Wt.sum(1).tolist()==[1,1,1])
if W=="b":
    m=next(f for o in O for f in g.materials(o["model"]) if "powerup_deadcoin_red" in f); ok("shared picture is seen",modkit.colour_texture(g,m) is None)
    go("own copy for one coin",lambda:[k for k in modkit.build_edit(g,{"type":"material","path":m,"id":"m","label":"coin","color":{"hue":90.0}},lambda *_:0) if "deadcoin_color_png" in k and 1/0] or "fine")
    f=next(f for o in O for f in g.materials(o["model"]) if "hideout_vertex_metal_chrome_full_color" in f)
    go("bumps where all was flat",lambda:len(modkit.build_edit(g,{"type":"material","path":f,"id":"m","label":"flat","textures":{"TextureNormal1":str(png)}},lambda *_:0)))
    go("layered material recoloured",lambda:len(modkit.build_edit(g,{"type":"material","path":"materials/blends/tree_large_blend_01.vmat_c","id":"m","label":"layer","color":{"hue":90.0}},lambda *_:0)))
    ok("in words",modkit.in_words(list("abcdefgh"))=="a, b, c, d, e, f and 2 others")
if W=="c":
    for s in ("props_endgame/shrine","shrine","arch_storefront_block_64_top"):
        try: o=obj(s)
        except StopIteration: print("   no",s); continue
        go("hat on "+o["name"]+" "+o["model"],lambda:len(modkit.build_edit(g,edit(o,HAT),lambda *_:0)))
print(f"{n[0]} passed, {n[1]} failed"); sys.stdout.flush(); os._exit(0)
