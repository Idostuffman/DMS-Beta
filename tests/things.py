"""Plain accessories for the tests, in a collection of their own instead of the user's"""
import tempfile
from pathlib import Path
import numpy as np
import accessories as acc, source1
acc._folder=lambda d=Path(tempfile.mkdtemp()): d
# half sizes in inches, middle, and the spot in the file: x, y, z, size
SHAPES={"hat":((4,4,2),(0,0,5),[0,0,0,8]),"eyes":((.4,3.5,.8),(.4,0,0),[0,0,0,8]),"back":((.5,12,8),(-1,0,0),[0,0,0,14])}
def box(half,mid):
    v,n,t=[],[],[]
    for a in range(3):
        for s in (-1,1):
            c=np.zeros((4,3)); c[:,a]=s; c[:,(a+1)%3]=(-1,1,1,-1); c[:,(a+2)%3]=(-1,-1,1,1); k=len(v)*4; v.append(c*half+mid); m=np.zeros((4,3)); m[:,a]=s; n.append(m)
            t+=[(k,k+1,k+2),(k,k+2,k+3)] if s>0 else [(k,k+2,k+1),(k,k+3,k+2)]
    return np.concatenate(v).astype(np.float32),np.concatenate(n).astype(np.float32),np.array(t)
def thing(name,spot):
    half,mid,at=SHAPES[spot]; v,n,t=box(half,mid)
    look={"name":name,"v":v,"n":n,"uv":np.zeros((len(v),2),np.float32),"tri":t,"color":(.6,.2,.2),"alpha":None,"both":False,"normal":None,"metal":0.0,"rough":.8,"glow":None}
    return acc.keep(source1.glb([look],{"name":name}),name,spot,[float(x) for x in at])
