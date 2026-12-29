from parts_base import *
go("Billy"); w.show_page("models"); pump(.3); shot(w,"p1_start")
P=pv.look.pieces
def torso(a): return a["key"] and "upperbody" not in a["key"] and 42<a["point"][2]<50 and abs(a["point"][1])<3 and a["point"][0]>0
print("  ",{k:len(r.tri) for k,r in P.regions.items()})
x,y=vp.width()/2,vp.height()*.47
sh=vp.look_at(x,y); print("   middle:",sh and (sh["key"],sh["point"].round(1)))
move(x,y); pump(.2); shot(w,"p1_hover")
click(x,y); idle(w); ok("click opens a part",pn.part is not None,pn.part and pn.part["name"]); ok("nothing stored yet",not parts()); shot(w,"p1_picked")
n0=sum(m.sum() for m in pn.sel.values()); pn._step(1); n1=sum(m.sum() for m in pn.sel.values()); pn._step(-1); pn._step(-1); n2=sum(m.sum() for m in pn.sel.values()); ok("bigger, smaller",n1>n0>=n2,(n0,n1,n2))
click(x,y); idle(w); at=vp.look_at(x,y); vp.dropped.emit(str(T/"logo.png"),at); idle(w); x,y=there(at["point"]); ok("picture on",len(parts())==1 and len(parts()[0].get("prints",[]))==1,parts()[0].get("prints") if parts() else ""); pump(.3); shot(w,"p1_print")
q0=dict(parts()[0]["prints"][0]); past=len(st._past)
t=drag(x,y,25,30); q1=parts()[0]["prints"][0]; ok("drag moves the picture",q1["at"]!=q0["at"],(q0["at"],q1["at"],f"slowest step {1000*t:.0f} ms")); ok("one step of undo",len(st._past)==past+1,len(st._past)-past)
cam=(vp.yaw_deg,vp.pitch_deg); drag(30,vp.height()/2,40,0); ok("drag beside it turns the view",vp.yaw_deg!=cam[0]); vp.yaw_deg,vp.pitch_deg=cam; pump(.1)
for _ in range(4): wheel(x,y,1,Qt.KeyboardModifier.ControlModifier); pump(.02)
pump(.6); idle(w); q2=parts()[0]["prints"][0]; ok("wheel: bigger",q2["width"]>q1["width"]*1.2,(q1["width"],q2["width"])); ok("the wheel is one step",len(st._past)==past+2)
pump(.2); shot(w,"p1_moved")
pn.chk_pattern.click(); idle(w); ok("pattern",parts()[0]["prints"][0].get("mode")=="pattern"); shot(w,"p1_pattern"); w.undo(); idle(w); ok("undo",parts()[0]["prints"][0].get("mode") is None and pn.part is not None)
pn.colors.sliders["hue"].setValue(120); pn.colors.live.emit(pn.colors.value()); pump(.2); pn.colors.done.emit(pn.colors.value()); idle(w); ok("colour",parts()[0]["color"]=={"hue":120.0},parts()[0].get("color")); shot(w,"p1_color")
pn.b_hide.click(); idle(w); ok("hidden",parts()[0].get("hide") is True); shot(w,"p1_hidden"); ok("hidden part is not hit",not pn._mine(vp.look_at(x,y) or {"key":"","face":0})); pn.b_hide.click(); idle(w); ok("shown again",not parts()[0].get("hide"))
end()
