"""Hands console commands to the running game, once."""
import sys,time; from pathlib import Path   # hands commands to the helper in the game, once
sys.path[:0]=["tools","."]; import modkit; R=modkit.Game().dir; f=R/"cfg/dms_hero.cfg"; L=R/"console.log"; at=L.stat().st_size; f.write_text("\n".join(sys.argv[1:])+"\n"); end=time.time()+6; ok=False
while time.time()<end and not ok:
    time.sleep(.02)
    with L.open("rb") as h: h.seek(at); ok=b"execing dms_hero" in h.read()
f.unlink(); print("done" if ok else "NOT TAKEN")
