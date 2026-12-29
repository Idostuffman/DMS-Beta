"""Models with a great many points for the tests: a hero's own surface divided again and again, and plain shapes"""
import io, json, struct
import numpy as np
from PIL import Image

def shape(name, v, n, uv, tri, material="cloth", j=None, w=None):
    return {"name":name,"material":material,"v":np.asarray(v,float),"n":np.asarray(n,float),"uv":np.asarray(uv,float),"tri":np.asarray(tri,np.int64),"j":j,"w":w}
def sphere(k, r=20.0, mid=(0,0,40), name="ball", material="cloth"):
    """with a seam; k x 2k squares"""
    a,b=np.meshgrid(np.linspace(0,np.pi,k+1),np.linspace(0,2*np.pi,2*k+1),indexing="ij"); n=np.stack([np.sin(a)*np.cos(b),np.sin(a)*np.sin(b),np.cos(a)],-1).reshape(-1,3); n[np.abs(n)<1e-12]=0
    i=(np.arange(k)[:,None]*(2*k+1)+np.arange(2*k)).reshape(-1); t=np.concatenate([np.stack([i,i+2*k+1,i+1],1),np.stack([i+1,i+2*k+1,i+2*k+2],1)])
    g=n.reshape(k+1,2*k+1,3); g[:,-1]=g[:,0]; g[0],g[-1]=(0,0,1),(0,0,-1); v=g.reshape(-1,3)*r+mid; p=v[t]; t=t[np.linalg.norm(np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]),axis=1)>1e-9]
    return shape(name,v,g.reshape(-1,3),np.stack([b,a],-1).reshape(-1,2)/[2*np.pi,np.pi],t,material)
def finer(s):
    """Every triangle becomes four, on the rounded surface that the normals describe."""
    v,n,t=s["v"],s["n"],s["tri"]; at=np.unique(np.round(v,3),axis=0,return_inverse=True)[1].reshape(-1); smooth=np.zeros((at.max()+1,3)); np.add.at(smooth,at,n); smooth/=np.maximum(np.linalg.norm(smooth,axis=1,keepdims=True),1e-9); m=smooth[at]
    e=np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),1); u,back=np.unique(e@[len(v),1],return_inverse=True); a,b=u//len(v),u%len(v); half=lambda x:(x[a]+x[b])/2; k=back.reshape(3,-1)+len(v)
    out=m[a]+m[b]; out/=np.maximum(np.linalg.norm(out,axis=1,keepdims=True),1e-9); mid=half(v)+out*(((m[b]-m[a])*(v[b]-v[a])).sum(1)/8)[:,None]; q=half(n); q/=np.maximum(np.linalg.norm(q,axis=1,keepdims=True),1e-9)
    j=w=None
    if s["j"] is not None:
        J,W=np.concatenate([s["j"][a],s["j"][b]],1),np.concatenate([s["w"][a],s["w"][b]],1)/2; o=np.argsort(J,1); J,W=np.take_along_axis(J,o,1),np.take_along_axis(W,o,1)
        for c in range(J.shape[1]-1): same=J[:,c]==J[:,c+1]; W[same,c+1]+=W[same,c]; W[same,c]=0
        o=np.argsort(-W,1,kind="stable")[:,:4]; J,W=np.take_along_axis(J,o,1),np.take_along_axis(W,o,1); j,w=np.concatenate([s["j"],J]),np.concatenate([s["w"],W/W.sum(1,keepdims=True)])
    uv=np.concatenate([s["uv"],half(s["uv"])]); c0,c1,c2=k; a,b,c=t.T
    return {**s,"v":np.concatenate([v,mid]),"n":np.concatenate([n,q]),"uv":uv,"tri":np.concatenate([np.stack(x,1) for x in ((a,c0,c2),(c0,b,c1),(c2,c1,c),(c0,c1,c2))]),"j":j,"w":w}
def of_hero(asset, times, only=None):
    """The pieces of a hero as `shape`s with his bones, each triangle divided `times` times."""
    out=[]
    for p in asset.primitives:
        if not p.shown or only and not only(p): continue
        u,t=np.unique(p.indices,return_inverse=True); o=np.argsort(-p.joint_weights[u],1,kind="stable")[:,:4]; w=np.take_along_axis(p.joint_weights[u],o,1).astype(float); w/=np.maximum(w.sum(1,keepdims=True),1e-9); j=np.take_along_axis(p.joint_indices[u],o,1)
        j,w=np.pad(j,((0,0),(0,4-j.shape[1]))),np.pad(w,((0,0),(0,4-w.shape[1])))
        s=shape(p.mesh_name,p.v_rest[u],p.n_rest[u],p.uvs[u] if p.uvs is not None else np.zeros((len(u),2)),t.reshape(-1,3),p.material_name,j,w)
        for _ in range(times): s=finer(s)
        out.append(s)
    return out
def count(shapes): return sum(len(np.unique(s["tri"])) for s in shapes)
def write(path, shapes, asset=None, shared=False):
    """A .glb of them; those with one name are one mesh. `asset`: whose bones they have; `shared`: all primitives use one long list of points."""
    data,views,accs=bytearray(),[],[]
    def put(a,kind,comp):
        data.extend(b"\0"*(-len(data)%4)); views.append({"buffer":0,"byteOffset":len(data),"byteLength":a.nbytes}); data.extend(np.ascontiguousarray(a).tobytes())
        accs.append({"bufferView":len(views)-1,"componentType":comp,"count":a.size if kind=="SCALAR" else len(a),"type":kind,**({"min":a.min(0).tolist(),"max":a.max(0).tolist()} if kind=="VEC3" else {})}); return len(accs)-1
    turn=lambda a:np.stack([a[:,1],a[:,2],a[:,0]],1); looks=list(dict.fromkeys(s["material"] for s in shapes)); meshes={}
    def points(ss): c=lambda k:np.concatenate([s[k] for s in ss]); return {"POSITION":put((turn(c("v"))*.0254).astype("<f4"),"VEC3",5126),"NORMAL":put(turn(c("n")).astype("<f4"),"VEC3",5126),"TEXCOORD_0":put(c("uv").astype("<f4"),"VEC2",5126),**({"JOINTS_0":put(c("j").astype("<u2"),"VEC4",5123),"WEIGHTS_0":put(c("w").astype("<f4"),"VEC4",5126)} if asset else {})}
    one=points(shapes) if shared else None; at=0
    for s in shapes:
        meshes.setdefault(s["name"],[]).append({"attributes":one or points([s]),"indices":put((s["tri"]+(at if shared else 0)).reshape(-1).astype("<u4"),"SCALAR",5125),"material":looks.index(s["material"])}); at+=len(s["v"])
    b=io.BytesIO(); g=np.indices((64,64)).sum(0)//8%2; Image.fromarray(np.stack([200-60*g,120+40*g,90+0*g],-1).astype(np.uint8)).save(b,"PNG"); picture=np.frombuffer(b.getvalue(),np.uint8); put(picture,"SCALAR",5121); accs.pop(); pic=len(views)-1
    nodes=[{"name":n,"mesh":i,**({"skin":0} if asset else {})} for i,n in enumerate(meshes)]; roots=list(range(len(nodes))); g={}
    if asset:
        k=len(nodes); T=np.zeros((4,4)); T[0,1]=T[1,2]=T[2,0]=T[3,3]=1; W=np.linalg.inv(asset.skeleton.inv_rest_w_mat.astype(float)); W=T@W@T.T; W[:,:3,3]*=.0254
        for i,x in enumerate(asset.skeleton.bones):
            L=W[i] if x.parent<0 else np.linalg.inv(W[x.parent])@W[i]; nodes.append({"name":x.name,"matrix":L.T.reshape(-1).tolist()})
            if x.parent<0: roots.append(k+i)
            else: nodes[k+x.parent].setdefault("children",[]).append(k+i)
        g["skins"]=[{"joints":list(range(k,k+len(W))),"inverseBindMatrices":put(np.linalg.inv(W).transpose(0,2,1).astype("<f4").reshape(-1,16),"MAT4",5126)}]
    data.extend(b"\0"*(-len(data)%4))
    g|={"asset":{"version":"2.0"},"scene":0,"scenes":[{"nodes":roots}],"nodes":nodes,"meshes":[{"name":n,"primitives":p} for n,p in meshes.items()],"materials":[{"name":m,"pbrMetallicRoughness":{"baseColorTexture":{"index":0},"metallicFactor":0}} for m in looks],
        "textures":[{"source":0}],"images":[{"bufferView":pic,"mimeType":"image/png"}],"accessors":accs,"bufferViews":views,"buffers":[{"byteLength":len(data)}]}
    js=json.dumps(g).encode(); js+=b" "*(-len(js)%4); open(path,"wb").write(struct.pack("<4sII",b"glTF",2,28+len(js)+len(data))+struct.pack("<I4s",len(js),b"JSON")+js+struct.pack("<I4s",len(data),b"BIN\0")+data); return str(path)
