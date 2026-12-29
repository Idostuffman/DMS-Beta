"""The helper that picks a hero, alone in a made-up game: goes in without a mod, comes out once the game is closed, and nothing else is touched"""
from base import *
import sandbox
from app import game_test
G=T/"game"; A=G/"addons"; A.mkdir(parents=True); (G/"cfg").mkdir()
class FG: dir=G; pak=G/"pak"; cache=G
B=modkit.build_mod.build_vpk_v2; sandbox.helper=lambda g,log=print:{sandbox.HELPER:b"helper"}; run=[]; sandbox.pids=lambda:list(run)
B({"models/x.vmdl_c":b"theirs"},A/"pak99_dir.vpk"); B({sandbox.HELPER:b"a mod that changes it"},A/"pak01_dir.vpk"); (A/"pak50_dir.vpk").write_bytes(b"broken"); (A/"notes.txt").write_text("x"); before={p.name:p.read_bytes() for p in A.iterdir()}
now=lambda:{p.name for p in A.iterdir()}; same=lambda:all((A/n).read_bytes()==d for n,d in before.items())
sandbox.lone_in(FG); ok("in the last free place",now()-set(before)=={"pak98_dir.vpk"} and same(),now()); ok("not one of the user's mods",modkit.mod_note(A/"pak98_dir.vpk") is None and modkit.read_vpk(A/"pak98_dir.vpk")[sandbox.HELPER]==b"helper")
sandbox.lone_in(FG); ok("only once",len(now())==len(before)+1); sandbox.lone_out(FG); ok("out again",now()==set(before) and same(),now()); sandbox.lone_out(FG); ok("twice is no trouble",same())
sandbox.lone_in(FG); sandbox.lone_out(FG,900); a="pak98_dir.vpk" in now(); os.utime(A/"pak98_dir.vpk",(5,5)); run[:]=[7]; sandbox.lone_out(FG,900); sandbox.lone_out(FG); b="pak98_dir.vpk" in now(); run.clear(); sandbox.lone_out(FG,900); ok("another studio leaves it while it is new or the game runs",a and b and now()==set(before),(a,b,now()))
run[:]=[7]
try: sandbox.lone_in(FG); e=""
except modkit.ModError as x: e=str(x)
ok("not while Deadlock runs","still running" in e and now()==set(before)); run.clear()
def full(*a): raise OSError(28,"No space left on device")
modkit.build_mod.build_vpk_v2=full
try: sandbox.lone_in(FG); e=""
except modkit.ModError as x: e=str(x)
ok("a full disk","disk full" in e and now()==set(before),now()); modkit.build_mod.build_vpk_v2=B
# a whole test
game_test.time=type("t",(),{"sleep":staticmethod(lambda _s:time.sleep(.05)),"monotonic":staticmethod(time.monotonic)}); seen=[]; done=[]
class Run:
    def __init__(self,g,hero): self.hero,self.pid=hero,0
    def start(self): seen.append(now()-set(before)); run[:]=[9]
    def wait(self,say): self.pid=9; return True
    def stop(self): pass
sandbox.Run=Run; t=game_test.GameTest(); t.done.connect(lambda h,f:done.append((h,f))); t.start(FG,{"id":"hero_haze"},True); pump(until=lambda:done,limit=5); pump(.3); ok("there while Deadlock runs",seen==[{"pak98_dir.vpk"}] and done==[({"id":"hero_haze"},"")] and "pak98_dir.vpk" in now(),(seen,done)); run.clear(); pump(until=lambda:now()==set(before),limit=5); ok("gone when it is closed",now()==set(before) and same(),now())
seen.clear(); t.start(FG,{"id":"hero_haze"}); pump(until=lambda:len(done)>1,limit=5); ok("a mod's own test has it inside",seen==[set()]); run.clear()
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
