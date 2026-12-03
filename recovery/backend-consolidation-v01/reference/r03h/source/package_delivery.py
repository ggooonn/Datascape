"""Checksummed source and prioritized downloadable candidate packages."""
from run import *
import zipfile

def archive(target,members):
 hashes={n:hashlib.sha256(b).hexdigest() for n,b in members.items()};members=dict(members);members['MANIFEST_SHA256.json']=encode(hashes)
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
  for n,b in sorted(members.items()):
   info=zipfile.ZipInfo(n,date_time=(2026,10,31,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,b)
 with zipfile.ZipFile(target) as z:
  assert z.testzip() is None
  assert all(hashlib.sha256(z.read(n)).hexdigest()==h for n,h in hashes.items())
 return dict(filename=target.name,bytes=target.stat().st_size,sha256=sha(target),members_verified=len(hashes),CRC_passed=True,all_member_SHA256_verified=True,status='PROVISIONAL_PHYSICAL_EXECUTION_CANDIDATE')

def main():
 assert read(ROOT/'audits/verification.json')['passed'] and read(ROOT/'audits/review_verification.json')['passed']
 assert read(ROOT/'audits/reproducibility.json')['passed'],'Complete independent regeneration must pass before final packaging'
 allfiles={p.relative_to(ROOT).as_posix():p.read_bytes() for p in ROOT.rglob('*') if p.is_file() and p.name!='MANIFEST_SHA256.json' and '__pycache__' not in str(p)}
 save(ROOT/'MANIFEST_SHA256.json',{n:hashlib.sha256(b).hexdigest() for n,b in allfiles.items()});reports={}
 for group in ['P1_P4','P5_P8']:
  for medium in ['INK','COLOR']:
   select={n:b for n,b in allfiles.items() if n.startswith(f'programs/{group}/') and f'_{medium}_PROVISIONAL' in n}
   # Normal pressure coupons only. Reserved6..8 never enters artwork packages.
   select.update({n:b for n,b in allfiles.items() if n.startswith('coupons/') and (('INK_LIGHT_TO_CAP' in n) if medium=='INK' else ('COLOR_INITIAL_TO_CAP' in n))})
   for n,b in allfiles.items():
    if n in ['README.md','policy.json','R03h_Execution_Review.html'] or n.startswith('reports/') or n in ['audits/material_inventory.json','audits/pressure_distribution.json','audits/stations.json','audits/verification.json','audits/pair_route_totals.json','profiles/pressure_mapping.json',f'profiles/R03h_{medium.lower()}.json']:select[n]=b
   # Include full per-program command lineage and counter/ordering evidence.
   for n,b in allfiles.items():
    if n.startswith('audits/jobs/') and f'_{medium}_PROVISIONAL.' in n:
     job=n.split('/')[-1].split('.')[0]
     if any(job in s for s in select if s.startswith('programs/')):select[n]=b
   select['DELIVERY_READ_FIRST.txt']=('PROVISIONAL PHYSICAL-EXECUTION CANDIDATES\n'+group+' '+medium+' contact and matching AIR files.\nPair and individual programs are alternatives. Do not execute both.\nNormal pressure coupon included separately. Reserved6..8mm INK coupon excluded.\nOpen R03h_Execution_Review.html for the full audit; links for other delivery sets\nrequire their separate archive. Reproduction source is in the complete\nDatascape_R03h_Execution_Source_Audit_PROVISIONAL.zip package.\nAll actual paper contact, pressure, liquid levels and full-tool clearance\nremain to be physically tested.\n').encode()
   target=ROOT.parent/f'Datascape_R03h_{group}_{medium}_PROVISIONAL.zip';reports[target.name]=archive(target,select);print(target.name,'verified',flush=True)
 target=ROOT.parent/'Datascape_R03h_Execution_Source_Audit_PROVISIONAL.zip';reports[target.name]=archive(target,allfiles);print(target.name,'verified',flush=True)
 reserved={n:b for n,b in allfiles.items() if 'INK_RESERVED_6_TO_8_CALIBRATION_ONLY' in n or n in ['README.md','audits/coupons.json']}
 target=ROOT.parent/'Datascape_R03h_INK_6_8mm_SEPARATE_CALIBRATION_ONLY.zip';reports[target.name]=archive(target,reserved)
 save(ROOT.parent/'Datascape_R03h_Execution_Package_Verification.json',dict(packages=reports,all_packages_verified=True,hardware_executed=False,source_vectors_unchanged=True,Library_upload_available=False,storage='Local workspace; no ChatGPT Library upload tool exposed in this session'))
 print('All six packages verified; no machine connection or physical authorization',flush=True)
