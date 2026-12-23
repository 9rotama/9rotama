"""筒（スイープ）メッシュから、端の蓋を起点にリング列を復元する"""
import math
from collections import defaultdict
def sub(a,b): return [a[i]-b[i] for i in range(3)]
def cross(a,b): return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
def dot(a,b): return sum(x*y for x,y in zip(a,b))
def norm(a):
    l=math.sqrt(dot(a,a)) or 1.0; return [x/l for x in a]
def mean(ps): return [sum(p[i] for p in ps)/len(ps) for i in range(3)]

def weld(tris):
    ids,pos,F={},[],[]
    for t in tris:
        f=[]
        for v in t["v"]:
            k=tuple(round(x,4) for x in v)
            if k not in ids: ids[k]=len(pos); pos.append(v)
            f.append(ids[k])
        F.append(f)
    return pos,F

def components(pos,F):
    """[(面のindex列)] を連結成分ごとに返す"""
    par=list(range(len(pos)))
    def find(a):
        while par[a]!=a: a=par[a]
        return a
    for f in F:
        for b in f[1:]: par[find(b)]=find(f[0])
    d=defaultdict(list)
    for i,f in enumerate(F): d[find(f[0])].append(i)
    return list(d.values())

def rings(pos,F,n=8):
    adj=defaultdict(set)
    for f in F:
        for a in f:
            adj[a]|=set(f)-{a}
    total=len(adj)
    normals=[norm(cross(sub(pos[f[1]],pos[f[0]]),sub(pos[f[2]],pos[f[0]]))) for f in F]
    for s in range(len(F)):
        cap=set(F[s]); grew=True
        while grew:
            grew=False
            for f,nn in zip(F,normals):
                if len(cap&set(f))==2 and dot(nn,normals[s])>0.999: cap|=set(f); grew=True
        if len(cap)!=n: continue
        layers,seen=[cap],set(cap)
        while len(seen)<total:
            nx=set().union(*(adj[a] for a in layers[-1]))-seen
            if len(nx)!=n: break
            layers.append(nx); seen|=nx
        if len(seen)==total:
            return [[pos[i] for i in L] for L in layers]
    raise ValueError("リングを復元できない")
