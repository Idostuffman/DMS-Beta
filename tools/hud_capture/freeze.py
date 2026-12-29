"""Waits for the n-th kill message and stops the time."""
import sys,time,subprocess; sys.path.insert(0,"tools/hud_capture"); from grab import grab
end=time.time()+40; want=int(sys.argv[1]); y=[311,390,469,548][want-1]
def shown(im): a=[im.getpixel((x,y)) for x in (230,300,340)]; return all(p[0]>220 and p[1]>205 and 170<p[2]<235 for p in a)
while time.time()<end:
    if shown(grab()[0]): break
    time.sleep(.05)
else: print("no feed")
print(subprocess.run([sys.executable,"tools/hud_capture/command.py","host_timescale 0.002"],capture_output=True,text=True).stdout,round(40-(end-time.time()),1)); time.sleep(1.5); im=grab()[0]; im.save("tools/cache/hud_capture/now.png")
