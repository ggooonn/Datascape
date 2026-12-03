import json,gzip,hashlib,sys,copy
from pathlib import Path
import numpy as np
PACKAGE_ROOT=Path(__file__).resolve().parents[1]
ROOT=Path(__import__("os").environ.get("DATASCAPE_PAIR_ROOT",str(PACKAGE_ROOT)))
sys.dont_write_bytecode=True
def read(p):
    p=Path(p);b=p.read_bytes();return json.loads(gzip.decompress(b) if p.suffix=='.gz' else b)
def save(p,o):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);b=(json.dumps(o,ensure_ascii=False,sort_keys=True,allow_nan=False,default=lambda v:v.tolist() if isinstance(v,np.ndarray) else v.item() if isinstance(v,np.generic) else str(v))+'\n').encode();p.write_bytes(gzip.compress(b,mtime=0) if p.suffix=='.gz' else b)
def length(p):return float(np.linalg.norm(np.diff(np.asarray(p),axis=0),axis=1).sum())
def arc(p):return np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))]
def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True).encode()).hexdigest()
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def norm(v):return v/max(np.linalg.norm(v),1e-12)
def sample(p,step=1.5):
    p=np.asarray(p,float);d=arc(p);t=np.unique(np.r_[d,np.linspace(0,d[-1],max(2,int(np.ceil(d[-1]/step))+1))]);return np.c_[np.interp(t,d,p[:,0]),np.interp(t,d,p[:,1])]
def oriented(p,values=None,terrain=False):
    p=np.asarray(p,float);delta=p[-1]-p[0];reverse=delta[0]<0 if terrain else delta[1]<-1 or(abs(delta[1])<=1 and delta[0]<0)
    return (p[::-1].copy() if reverse else p.copy()),(np.asarray(values)[::-1].copy() if reverse and values is not None else np.asarray(values).copy() if values is not None else None),bool(reverse)
def interp_values(p,values,q):
    from shapely.geometry import LineString,Point
    p=np.asarray(p);line=LineString(p);d=arc(p);t=[line.project(Point(pt)) for pt in q];return np.interp(t,d,values)
def hermite(a,b,ta,tb,step=1.5):
    a=np.asarray(a);b=np.asarray(b);gap=np.linalg.norm(b-a);n=max(3,int(np.ceil(gap/step))+1);t=np.linspace(0,1,n)[:,None];va=norm(ta)*gap*.65;vb=norm(tb)*gap*.65
    return (2*t**3-3*t**2+1)*a+(t**3-2*t**2+t)*va+(-2*t**3+3*t**2)*b+(t**3-t**2)*vb
