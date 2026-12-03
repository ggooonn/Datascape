"""Reproducible offline execution candidates; no controller or device I/O."""
import sys,json,gzip,hashlib,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/'reference/backend/src'))
import numpy as np
SEASONS=['spring','summer','autumn','winter']
def read(p):
 p=Path(p);b=p.read_bytes();return json.loads(gzip.decompress(b) if p.suffix=='.gz' else b)
def encode(o):return (json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False,default=lambda x:x.item() if isinstance(x,np.generic) else str(x))+'\n').encode()
def save(p,o):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);b=encode(o);p.write_bytes(gzip.compress(b,mtime=0) if p.suffix=='.gz' else b)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def digest(o):return hashlib.sha256(encode(o)).hexdigest()
def length(p):return float(np.linalg.norm(np.diff(np.asarray(p),axis=0),axis=1).sum())
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['prepare','first','second','coupons','verify','report','package','all']);v=ap.parse_args().stage
 if v in ['prepare','all']:
  import production;production.prepare()
 if v in ['first','second','all']:
  import production
  if v in ['first','all']:production.generate([0,1])
  if v in ['second','all']:production.generate([2,3])
 if v in ['coupons','all']:
  import production;production.coupons()
 if v in ['verify','all']:
  import verification;verification.main()
 if v in ['report','all']:
  import reports;reports.main()
 if v=='all':
  import reproduce;reproduce.main()
 if v in ['package','all']:
  import package_delivery;package_delivery.main()
