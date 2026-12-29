import sys; import where; from where import R,S,HAT; R=str(R); sys.path[:0]=[R,R+r"\tools"]; sys.dont_write_bytecode=True
import modkit,re,numpy as np
from pathlib import Path
from app import clip_edit; from app.scene_graph import export_character_to_taunt_entry as exp
where.need_mods(); g=modkit.Game(); m=modkit.mod_animations(g)[0]; c=next(x for x in m["clips"] if "dash" in x); f=modkit.mod_clip(g,m["file"],c)
def path(p):
    t=g._cli("-i",str(p),"-b","DATA"); b=re.search(r"m_rootMotion = .*?m_transforms = \s*\[(.*?)\]\s*m_nNumFrames",t,re.S); return np.array(re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?",b[1]),float).reshape(-1,8) if b else None
a,b=path(g.loose(c)),path(f); print("game",a[[0,-1],:3],"mod",b[[0,-1],:3])
h=g.hero("Yamato"); sc,asset=clip_edit.open_clip(g,h,c,{"type":"animation","path":c,"clip":str(f)}); o=sc.get_active_hero()
r=modkit.build_edit(g,{"type":"animation","path":c,"taunt":exp(sc,o,asset,"x")}); p=S/"dash.vnmclip_c"; p.write_bytes(r[c]); n=path(p); print("built",n[[0,-1],:3]); print("PASS" if np.abs(n[-1,:3]-b[-1,:3]).max()<1 else "FAIL")
