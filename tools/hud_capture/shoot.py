"""Takes the pictures the camera asks for: shoot.py final <seconds>. The log they are read from is kept with them."""
import re,json,sys,time; from pathlib import Path; sys.path.insert(0,str(Path(__file__).parent)); from grab import grab
sys.path[:0]=["tools","."]; import modkit; LOG=modkit.Game().dir/"console.log"; D=Path("tools/cache/hud_capture")/sys.argv[1]; D.mkdir(parents=True,exist_ok=True)
at=LOG.stat().st_size; end=time.time()+float(sys.argv[2]); buf=""; got=0; late=[]
def tail():
    global at
    with LOG.open("rb") as f: f.seek(at); b=f.read()
    at+=len(b); return b.decode("utf-8","replace")
while time.time()<end:
    buf+=tail(); m=list(re.finditer(r"DMS\|NOW\|0\|1\|\[(\d+),(-?\d+),(\d)\]\|",buf))
    if m:
        r=tuple(map(int,m[-1].groups())); 
        if len(m)>1: late+= [tuple(map(int,x.groups())) for x in m[:-1]]
        buf=buf[m[-1].end():]; im,ok=grab(); buf+=tail()
        if "DMS|NOW" in buf: late.append(r)
        im.save(D/f"{r[0]}_{r[1]:03d}_{r[2]}.png",compress_level=1); got+=1
    if "DMS|DONE" in buf: print("done",got,"late",late); break
    time.sleep(.01)
else: print("time is up",got,late)

import shutil; shutil.copy(LOG,D.parent/f"log_{sys.argv[1]}.txt")
