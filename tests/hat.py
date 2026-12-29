import json,struct,io
import numpy as np
from PIL import Image
def hat(path):
    """a brim and a crown, red with a checker band, metallic, with emission; no skeleton; Y up, metres"""
    v=[];n=[];uv=[];t=[]
    def ring(r0,y0,r1,y1,k=32):
        b=len(v)
        for i in range(k+1):
            a=2*np.pi*i/k
            for r,y,q in((r0,y0,0),(r1,y1,1)): v.append((r*np.cos(a),y,r*np.sin(a))); d=np.array([(y1-y0)*np.cos(a),r0-r1,(y1-y0)*np.sin(a)]); d=d/max(np.linalg.norm(d),1e-9); n.append(tuple(d)); uv.append((i/k,q))
        for i in range(k): a=b+2*i; t.extend([(a,a+1,a+2),(a+2,a+1,a+3)])
    ring(.2,0,.12,.01); ring(.12,.01,.11,.14); ring(.11,.14,.001,.15); ring(.12,0,.2,0)
    v=np.array(v,np.float32);n=np.array(n,np.float32);uv=np.array(uv,np.float32);t=np.array(t,np.uint16)
    def png(a): f=io.BytesIO(); Image.fromarray(a.astype(np.uint8)).save(f,"PNG"); return f.getvalue()
    g=np.indices((256,256)).sum(0)//32%2
    col=np.stack([200-60*g,30+0*g,30+90*g],-1); mr=np.stack([0*g,90+100*g,255*(1-g)],-1); em=np.stack([255*g*(np.indices((256,256))[0]>200)]*3,-1); nm=np.stack([128+40*g,128+0*g,250+0*g],-1)
    blobs=[t.tobytes(),v.tobytes(),n.tobytes(),uv.tobytes(),*(png(x) for x in(col,mr,em,nm))]; data=b"";views=[]
    for b in blobs: data+=b"\0"*(-len(data)%4); views.append({"buffer":0,"byteOffset":len(data),"byteLength":len(b)}); data+=b
    data+=b"\0"*(-len(data)%4)
    js={"asset":{"version":"2.0"},"scene":0,"scenes":[{"nodes":[0]}],"nodes":[{"mesh":0,"name":"hat"}],"meshes":[{"name":"hat","primitives":[{"attributes":{"POSITION":1,"NORMAL":2,"TEXCOORD_0":3},"indices":0,"material":0}]}],
    "materials":[{"name":"felt","pbrMetallicRoughness":{"baseColorTexture":{"index":0},"metallicRoughnessTexture":{"index":1},"metallicFactor":1,"roughnessFactor":0.8},"emissiveTexture":{"index":2},"emissiveFactor":[1,.6,.1],"normalTexture":{"index":3},"doubleSided":True}],
    "textures":[{"source":i} for i in range(4)],"images":[{"bufferView":4+i,"mimeType":"image/png"} for i in range(4)],"bufferViews":views,"buffers":[{"byteLength":len(data)}],
    "accessors":[{"bufferView":0,"componentType":5123,"count":t.size,"type":"SCALAR"},{"bufferView":1,"componentType":5126,"count":len(v),"type":"VEC3","min":v.min(0).tolist(),"max":v.max(0).tolist()},{"bufferView":2,"componentType":5126,"count":len(v),"type":"VEC3"},{"bufferView":3,"componentType":5126,"count":len(v),"type":"VEC2"}]}
    j=json.dumps(js).encode(); j+=b" "*(-len(j)%4)
    open(path,"wb").write(struct.pack("<4sII",b"glTF",2,28+len(j)+len(data))+struct.pack("<I4s",len(j),b"JSON")+j+struct.pack("<I4s",len(data),b"BIN\0")+data)
