"""The camera's read-out of every panel, from the game's log."""
import re,json; from pathlib import Path
D=Path("tools/cache/hud_capture"); LOG=D/"log_final.txt"
def runs():
    names=json.loads((D/"names.json").read_text()); out=[]; now={}; cur=""; ok=True
    for m in re.finditer(r"DMS\|(\w+)\|(\d+)\|(\d+)\|(.*?)\|\r?$",LOG.read_text("utf-8","replace"),re.M):
        cur=m[4] if m[2]=="0" else cur+m[4]
        if int(m[2])!=int(m[3])-1: continue
        if m[1]=="START": now={"head":json.loads(cur),"p":[]}
        elif m[1]=="END": now["end"]=1; out.append(now)
        elif m[1][0]=="P" and now:
            try: o=json.loads(cur)
            except ValueError: o={"bad":cur[:80]}
            o["c"]=[names[k] for k in o.get("c",[])]; now["p"].append(o)
    return out
if __name__=="__main__":
    r=runs(); print(len(r),[(x["head"]["panels"],len(x["p"])) for x in r])
