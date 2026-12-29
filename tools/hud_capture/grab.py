"""A picture of the game's window."""
import ctypes,sys,time; from ctypes import wintypes; from PIL import Image,ImageGrab
u=ctypes.windll.user32; u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
def hwnd():
    out=[]; k=ctypes.windll.kernel32
    @ctypes.WINFUNCTYPE(ctypes.c_bool,wintypes.HWND,wintypes.LPARAM)
    def cb(h,_l):
        pid=wintypes.DWORD(); u.GetWindowThreadProcessId(h,ctypes.byref(pid)); p=k.OpenProcess(0x1000,False,pid.value); b=ctypes.create_unicode_buffer(300); n=wintypes.DWORD(300)
        if p: k.QueryFullProcessImageNameW(p,0,b,ctypes.byref(n)); k.CloseHandle(p)
        if b.value.lower().endswith("deadlock.exe") and u.IsWindowVisible(h): out.append(h)
        return True
    u.EnumWindows(cb,0); return out
def grab():
    h=hwnd()[0]; r=wintypes.RECT(); u.GetClientRect(h,ctypes.byref(r)); w,hh=r.right,r.bottom; g=ctypes.windll.gdi32
    dc=u.GetDC(h); m=g.CreateCompatibleDC(dc); bm=g.CreateCompatibleBitmap(dc,w,hh); g.SelectObject(m,bm); ok=u.PrintWindow(h,m,3)
    class BI(ctypes.Structure): _fields_=[("s",wintypes.DWORD),("w",wintypes.LONG),("h",wintypes.LONG),("p",wintypes.WORD),("b",wintypes.WORD),("c",wintypes.DWORD),("z",wintypes.DWORD*5)]
    b=BI(40,w,-hh,1,32,0); buf=ctypes.create_string_buffer(w*hh*4); g.GetDIBits(m,bm,0,hh,buf,ctypes.byref(b),0); g.DeleteObject(bm); g.DeleteDC(m); u.ReleaseDC(h,dc)
    return Image.frombuffer("RGB",(w,hh),buf,"raw","BGRX",0,1),ok
if __name__=="__main__":
    t=time.time(); im,ok=grab(); print(hwnd(),im.size,ok,round(time.time()-t,2),im.resize((1,1)).getpixel((0,0))); im.save(sys.argv[1])
