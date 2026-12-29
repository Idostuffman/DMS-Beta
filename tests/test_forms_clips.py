"""Every animation in a hero's list moves the hero's own skeleton, and nobody lost theirs. part of parts"""
import sys; from where import R,S,HAT; R=str(R); sys.path[:0]=[R,R+r"\tools"]; sys.dont_write_bytecode=True
import modkit
g=modkit.Game(); k,n=map(int,sys.argv[1:3]) if len(sys.argv)>2 else (0,1); bones=lambda f:{r for r in g.references(f) if r.endswith(".vnmskel")}
for h in g.playable()[k::n]:
    own,cl=bones(h["model"]),g.clips(h); wrong=[c for c in cl if own and not own&bones(c)]; good=not wrong and len(cl)>=(10 if h.get("of") else 80); print("PASS" if good else "FAIL",h["name"],len(cl),wrong[:3],flush=True)
