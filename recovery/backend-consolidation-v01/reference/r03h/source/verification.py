"""Independent emitted-program readback and frozen-vector/material audits."""
from run import *
from collections import Counter,defaultdict
from dataclasses import asdict
from math import dist
from datascape.gcode.production.exporter import _MOVE,_DWELL
from datascape.gcode.production.profiles import Profile
from datascape.gcode.production.trajectory import Command,_station_geometry
from datascape.gcode.models import Point,Stroke,SourceLocation,SourceSpan
from datascape.gcode.motion import Fragment
from production import BANNER,check_numeric,flatten_air,weighted_quantile

def generic_readback(text,commands,p,air=False):
 assert text.startswith(BANNER);lines=[x for x in text.splitlines() if x and not x.startswith(';')];expected=[c for c in commands if c.kind!='marker']
 assert lines[0]=='G21 G90 G94 G54' and lines[-1]=='M2' and len(lines)==len(expected)+2
 position=tuple(p.data['machine']['start_work_xyz']);bounds=[list(position),list(position)];maximum_rates=[0.,0.,0.]
 for line,c in zip(lines[1:-1],expected):
  assert len(line)<=120
  if c.kind=='move':
   match=_MOVE.fullmatch(line);assert match;values=list(map(float,match.groups()));xyz=tuple(values[:3]);feed=values[3]
   assert all(abs(a-z)<=5.1e-10 for a,z in zip(values,(*c.xyz,c.feed_mm_min)))
   check_numeric(position,xyz,feed,c.action,p,air)
   if c.action=='travel' and xyz[:2]!=position[:2]:assert abs(xyz[2]-position[2])<1e-9 and xyz[2] in (20,35)
   if c.time_category=='station_transfer' and xyz[:2]!=position[:2]:assert abs(position[2]-35)<1e-9 and xyz[2]==35
   l=dist(position,xyz)
   for k in range(3):
    bounds[0][k]=min(bounds[0][k],xyz[k]);bounds[1][k]=max(bounds[1][k],xyz[k])
    if l:maximum_rates[k]=max(maximum_rates[k],abs(xyz[k]-position[k])/l*feed)
   position=xyz
  elif c.kind=='dwell':
   match=_DWELL.fullmatch(line);assert match and abs(float(match[1])-c.seconds)<5.1e-10
  else:raise AssertionError('Unexpected pause/command')
 assert position==(800.,800.,35.) and all(c.kind!='pause' for c in commands)
 return dict(passed=True,numeric_commands=len(expected),all_XYZ_feed_dwell_read_back=True,axis_envelope_G54=bounds,maximum_projected_axis_feeds_mm_min=maximum_rates,expected_start_G54_xyz=list(p.data['machine']['start_work_xyz']),terminal_G54_xyz=list(position),M0_count=0,air_all_Z35=air,physical_clearance_certified=False,hardware_executed=False)

def readback(text,commands,p,units,order,original,medium,panel,air=False):
 result=generic_readback(text,commands,p,air);byfragment={f.stroke.stroke_id:f for u in units for f in u['fragments']};paths=[];seen=defaultdict(list);active=None;atomic=None;paper=[];draw_feed_limited=0;brushes={s:p.brush_for(medium,s) for s in {f.stroke.color_slot for u in units for f in u['fragments']}}
 for c in commands:
  if c.action=='atomic_source_begin':assert atomic is None;atomic=c.message
  if c.action=='atomic_source_complete':assert atomic==c.message;atomic=None
  if c.action=='path_begin':assert active is None;active=c.fragment_id;paths.append(active)
  if c.action=='path_complete':assert active==c.fragment_id;active=None
  if atomic is not None:assert not(c.time_category=='station_handling')
  if c.artistic_pressure is None:continue
  assert c.fragment_id==active;f=byfragment[c.fragment_id];src=original[f.stroke.origin_id];k=c.source_vertex
  if f.stroke.source_locations:
   v=f.stroke.source_locations[k];a=src.points[v.segment];z=src.points[v.segment+1];t=v.t;origin=(a.x+(z.x-a.x)*t,a.y+(z.y-a.y)*t,a.pressure+(z.pressure-a.pressure)*t)
  else:a=src.points[k];origin=(a.x,a.y,a.pressure)
  expectedz=35. if air else brushes[src.color_slot].work_z_for(origin[2])
  assert abs(c.xyz[0]-origin[0])<1e-9 and abs(c.xyz[1]-(900-origin[1]))<1e-9 and abs(c.artistic_pressure-origin[2])<1e-12 and abs(c.xyz[2]-expectedz)<1e-9
  lo,hi=(0,600) if panel is None else (panel*300,(panel+1)*300)
  assert lo-1e-9<=c.xyz[0]<=hi+1e-9 and 1.5-1e-8<=c.xyz[1]<=900+1e-9
  if not air:assert (4 if medium=='ink' else 6)-1e-9<=c.xyz[2]<=10+1e-9
  seen[c.fragment_id].append(k);paper.append(c.xyz[2]);draw_feed_limited+=c.action=='draw' and c.feed_mm_min<6000-1e-6
 assert active is None and atomic is None and paths==[f.stroke.stroke_id for i in order for f in units[i]['fragments']]
 for ident,f in byfragment.items():assert seen[ident]==list(range(len(f.stroke.points)))
 result.update(source_arc_XY_pressure_verified=True,pressure_samples=sum(map(len,seen.values())),paths=len(paths),paper_Z_range_mm=[min(paper),max(paper)],draw_segments_below_F6000_for_axis_Z_limits=draw_feed_limited,source_continuity_preserved=True)
 return result

def segment_arrays(rows,medium,p):
 result=[]
 for r in rows:
  if r['medium']!=medium:continue
  a=np.asarray(r['pressure_intent']);l=np.linalg.norm(np.diff(r['xy_mm'],axis=0),axis=1);brush=p.brush_for(medium,r['material']);c=np.array([10-brush.work_z_for(float(x)) for x in a]);result.append((a,c,l))
 return result

def exact_distribution(arrays,which,edges):
 a=np.concatenate([r[which][:-1] for r in arrays]);z=np.concatenate([r[which][1:] for r in arrays]);w=np.concatenate([r[2] for r in arrays]);low=np.minimum(a,z);high=np.maximum(a,z);delta=high-low;flat=delta<1e-14
 def cdf(x):return float((w*np.where(flat,(high<=x).astype(float),np.clip((x-low)/np.maximum(delta,1e-30),0,1))).sum()/w.sum())
 percentiles={}
 for q in [0,10,25,50,75,90,95,97,99,99.5,100]:
  lo=float(low.min());hi=float(high.max())
  if q==0:x=lo
  elif q==100:x=hi
  else:
   for _ in range(55):
    mid=(lo+hi)/2
    if cdf(mid)<q/100:lo=mid
    else:hi=mid
   x=(lo+hi)/2
  percentiles[str(q)]=x
 bins=[]
 for i,(lo,hi) in enumerate(zip(edges,edges[1:])):
  lower=0 if i==0 else cdf(np.nextafter(lo,-np.inf));upper=cdf(hi if i==len(edges)-2 else np.nextafter(hi,-np.inf));fraction=max(0,upper-lower);bins.append(dict(lower=lo,upper=hi,length_mm=fraction*float(w.sum()),length_fraction=fraction))
 return dict(percentiles=percentiles,histogram=bins,total_length_mm=float(w.sum()),length_weighted_mean=float(((a+z)*.5*w).sum()/w.sum()),definition='Exact length distribution along linearly interpolated emitted endpoint values; point masses retained. Compression is piecewise linear in XYZ between emitted vertices.')

def pressure_audit(rows):
 output={}
 for m,cap in [('ink',6),('color',4)]:
  p=Profile.load(ROOT/f'profiles/R03h_{m}.json');arrays=segment_arrays(rows,m,p);intent=exact_distribution(arrays,0,np.linspace(0,1,21));comp=exact_distribution(arrays,1,np.arange(0,cap+.5,.5));vertices=np.concatenate([r[0] for r in arrays]);c=np.concatenate([r[1] for r in arrays])
  output[m]=dict(original_intent=intent,emitted_compression_mm=comp,vertex_samples=len(vertices),vertex_intent_percentiles={str(q):float(np.percentile(vertices,q)) for q in [0,10,25,50,75,90,95,99,100]},emitted_minimum_paper_Z_mm=float(10-max(c)),production_cap_mm=cap,theoretical_capacity_mm=8,additional_backing_offset_mm=0,overlap_density_used=False,physical_response_calibrated=False)
 save(ROOT/'audits/pressure_distribution.json',output);return output

def material_audit(rows):
 from geometry import clip_rows
 palette=read(ROOT/'inputs/palette.spring_v13.json')['slots'];overall={};panels={};pairs={};total_color=sum(length(r['xy_mm']) for r in rows if r['medium']=='color')
 def summary(rr):
  result={}
  for r in rr:
   slot='LIGHT_INK' if r['medium']=='ink' else r['material'];u=result.setdefault(slot,dict(medium=r['medium'],palette_name='Medium ink (single WELL_1 / LIGHT_INK)' if r['medium']=='ink' else palette[slot]['name'],path_count=0,atomic_ids=set(),length_mm=0.,bands_mm=dict(upper=0.,middle=0.,lower=0.)))
   u['path_count']+=1;u['atomic_ids'].add(r['atomic_source_id']);xy=np.asarray(r['xy_mm']);u['length_mm']+=length(xy)
   for a,z in zip(xy,xy[1:]):
    l=float(np.linalg.norm(z-a));cuts=[0.,1.]
    if z[1]!=a[1]:cuts+= [(v-a[1])/(z[1]-a[1]) for v in [300,600] if 0<(v-a[1])/(z[1]-a[1])<1]
    cuts.sort()
    for t0,t1 in zip(cuts,cuts[1:]):
     y=a[1]+(z[1]-a[1])*(t0+t1)/2;band='upper' if y<300 else 'middle' if y<600 else 'lower';u['bands_mm'][band]+=l*(t1-t0)
  ct=sum(u['length_mm'] for u in result.values() if u['medium']=='color')
  for s,u in result.items():
   u['atomic_source_count']=len(u.pop('atomic_ids'));u['percentage_of_region_COLOR_length']=u['length_mm']/ct*100 if u['medium']=='color' and ct else None;u['percentage_of_all_COLOR_length']=u['length_mm']/total_color*100 if u['medium']=='color' else None;u['band_proportions']={k:v/u['length_mm'] for k,v in u['bands_mm'].items()};assert abs(sum(u['bands_mm'].values())-u['length_mm'])<1e-6
  return result
 overall=summary(rows)
 for pi in range(8):panels[f'P{pi+1}']=summary(clip_rows(rows,pi*300,(pi+1)*300))
 for si,s in enumerate(SEASONS):pairs[f'P{si*2+1}P{si*2+2}']=dict(season=s,pigments=summary(clip_rows(rows,si*600,(si+1)*600)))
 for slot,u in overall.items():assert abs(sum(p.get(slot,{}).get('length_mm',0) for p in panels.values())-u['length_mm'])<1e-5
 output=dict(status='Exact source-vector path lengths; no consumption volume inferred',band_definition='Projected artwork Y thirds: upper [0,300), middle [300,600), lower [600,900] mm; not geological elevation or distance.',palette_name_provenance='Frozen user-provided physical palette labels; swatches do not certify wet mixtures.',pigments=overall,per_panel=panels,per_seasonal_pair=pairs,total_COLOR_length_mm=total_color,total_INK_length_mm=overall['LIGHT_INK']['length_mm'],ink_material='One medium-strength ink in WELL_1 / LIGHT_INK; dilution uncalibrated',WELL_2_used=False,volume_ml=None,mass_g=None,dilution_ratio=None)
 save(ROOT/'audits/material_inventory.json',output);return output

def station_audit():
 result={}
 for medium in ['ink','color']:
  p=Profile.load(ROOT/f'profiles/R03h_{medium}.json');prior=read(ROOT/f'inputs/profiles/R03b_{medium}.json');stations={}
  roles=['light_ink'] if medium=='ink' else sorted({r['material'] for r in read(ROOT/'inputs/artwork/R03h_P1_P8.json.gz')['rows'] if r['medium']=='color'})
  for role in roles:
   s=p.data['stations'][role];old=prior['stations'][role];dip,_=_station_geometry(s,tuple);lateral=(dip[0]+3,dip[1],dip[2]);assert abs(s['liquid_reference_z']-dip[2]-.5)<1e-9
   for key in ['center_xy','deep_surface_xyz','shallow_surface_xyz','registered_region_xy']:
    if key in old:assert s[key]==old[key]
   if role=='light_ink':assert s['lip_stripping']['measured_contact_xyz']==old['lip_stripping']['measured_contact_xyz'] and s['hardware_id']=='WELL_1'
   floor=s['deep_surface_xyz'][2] if role=='light_ink' else s['bottom_z'];assert dip[2]-floor>0
   if s['kind']=='palette':assert dist(dip[:2],lateral[:2])<=s['radius_mm']
   stations[role]=dict(hardware=s['hardware_id'],liquid_reference_G54_Z=s['liquid_reference_z'],dip_G54_xyz=dip,lateral_end_xyz=lateral,nominal_floor_gap_mm=dip[2]-floor,dwell_seconds=.5,immersion_mm=.5,liquid_level_measured=False,nominal_geometry_check_passed=True,swept_holder_clearance_certified=False)
  result[medium]=dict(stations=stations,paper_touch_not_used_to_infer_liquid_Z=True,preserved_registered_geometry=True,full_tool_swept_clearance_verified=False,backend_painting_gate_issues=p.issues('painting',roles if medium=='color' else [],[medium]))
 save(ROOT/'audits/stations.json',result);return result

def decode_units(plan):
 units=[];original={}
 for u in plan['units']:
  v=deepcopy_local(u);fragments=[]
  for f in u['fragments']:
   d=dict(f['stroke']);d['points']=tuple(Point(**x) for x in d['points']);d['source_locations']=tuple(SourceLocation(**x) for x in d['source_locations']);d['source_spans']=tuple(SourceSpan(**x) for x in d['source_spans']);s=Stroke(**d);fragments.append(Fragment(s,f['panel'],f['setup'],tuple(map(tuple,f['work_xy']))))
  v['fragments']=fragments;units.append(v)
 return units
def deepcopy_local(x):return json.loads(json.dumps(x))

def verify_material(material,commands,medium):
 limit=1200 if medium=='ink' else 600;climit=10 if medium=='ink' else 8;loads=material['loads'];bybefore={l['before_atomic']:l for l in loads};distance=0.;contacts=0;loaded=None;overs=[]
 for e in material['events']:
  slot=e['slot'];reasons=['initial_load'] if loaded is None else ['pigment_change'] if slot!=loaded else (['distance_limit'] if distance>=limit-1e-8 else [])+(['contact_limit'] if contacts>=climit else [])
  if reasons:
   l=bybefore[e['atomic_id']];assert l['reasons']==reasons and abs(l['previous_distance_mm']-distance)<1e-6 and l['previous_contacts']==contacts and l['both_counters_reset'] and l['wash_performed']==('pigment_change' in reasons);loaded=slot;distance=0.;contacts=0
  else:assert e['atomic_id'] not in bybefore
  assert abs(e['before']['distance_mm']-distance)<1e-6 and e['before']['contacts']==contacts
  block=commands[e['first_command']:e['last_command']+1];actual=sum(c.kind=='move' and c.action=='initial_contact' for c in block);assert actual==e['contacts'];assert all(not c.action.startswith('station_') for c in block)
  distance+=e['length_mm'];contacts+=actual;assert abs(e['after']['distance_mm']-distance)<1e-6 and e['after']['contacts']==contacts
  if distance>limit+1e-8 or contacts>climit:overs.append(dict(atomic_id=e['atomic_id'],source_ids=e['source_ids'],distance_overrun_mm=max(0,distance-limit),contact_overrun=max(0,contacts-climit),indivisible_source_length_mm=e['length_mm'],indivisible_source_contacts=actual,terminal_source=e is material['events'][-1]))
 changes=sum('pigment_change' in l['reasons'] for l in loads);washes=sum(o['action']=='pigment_change_wash' for o in material['operations']);assert changes==washes
 if medium=='ink':assert changes==0 and all(l['slot']=='LIGHT_INK' for l in loads) and all(o['hardware_id']=='WELL_1' for o in material['operations'])
 for l in loads:
  block=commands[l['first_command']:l['last_command']+1];assert sum(c.kind=='dwell' and c.seconds==.5 for c in block)==1
  assert any(c.action=='station_shallow_lateral' for c in block)
 return dict(passed=True,actual_contacts=sum(e['contacts'] for e in material['events']),loads=len(loads),pigment_changes=changes,washes=washes,overruns=overs,counters_reset_after_every_load=True,service_at_next_complete_source_boundary=True,terminal_unserviced_overrun=bool(overs and overs[-1]['terminal_source']))

def main():
 import ast
 from production import unit_plan
 for p in (ROOT/'source').glob('*.py'):ast.parse(p.read_text(encoding='utf-8'))
 frozen=read(ROOT/'inputs/APPROVED_R03h_SHA256.json');original_root=ROOT.parent/'R03h'
 if original_root.exists():assert all(sha(original_root/n)==h for n,h in frozen.items()),'Approved artwork package changed'
 assert all(sha(p)==frozen['artwork/'+p.name] for p in (ROOT/'inputs/artwork').iterdir())
 for p in (ROOT/'reference/backend/src').rglob('*.py'):assert sha(p)==frozen[p.relative_to(ROOT).as_posix()]
 for p in (ROOT/'inputs/profiles').glob('*.json'):assert sha(p)==frozen['inputs/profiles/'+p.name]
 rows=read(ROOT/'inputs/artwork/R03h_P1_P8.json.gz')['rows'];mat=material_audit(rows);pres=pressure_audit(rows);station_audit();summary=read(ROOT/'audits/jobs_summary.json');results={}
 assert len(summary)==24
 for name,s in summary.items():
  medium=s['medium'];p=Profile.load(ROOT/f'profiles/R03h_{medium}.json');season=s['season'];rr=read(ROOT/f'inputs/artwork/R03h_{season}.json.gz')['rows'];units,original,order,edges,sched=unit_plan(rr,medium,s['panel'],s['panels'])
  commands=[Command(**c) for c in read(ROOT/f'audits/jobs/{name}.commands.json.gz')];saved=read(ROOT/f'audits/jobs/{name}.schedule.json.gz');assert order==saved['order'] and edges==[tuple(e) for e in saved['edges']]
  rank={i:k for k,i in enumerate(order)};assert all(rank[a]<rank[z] for a,z in edges)
  assert sha(ROOT/s['program'])==s['sha256'] and sha(ROOT/s['air_program'])==s['air_sha256']
  rb=readback((ROOT/s['program']).read_text(),commands,p,units,order,original,medium,s['panel']);arb=readback((ROOT/s['air_program']).read_text(),flatten_air(commands,p),p,units,order,original,medium,s['panel'],air=True)
  material=read(ROOT/f'audits/jobs/{name}.material.json.gz');mr=verify_material(material,commands,medium);assert abs(sum(u['length_mm'] for u in units)-s['drawing_length_mm'])<1e-6
  # A separate algorithm checks every COLOR selection is the lowest ready
  # same-pigment source, allowing only dependency-imposed local inversions.
  if medium=='color':
   done=set();last=None;inversions=0;last_y=None;incoming=defaultdict(set)
   for a,z in edges:incoming[z].add(a)
   for i in order:
    u=units[i];available=[j for j,v in enumerate(units) if j not in done and v['phase']==u['phase'] and incoming[j]<=done]
    same=[j for j in available if units[j]['physical_slot']==last]
    if same:assert u['physical_slot']==last
    candidates=[j for j in available if units[j]['physical_slot']==u['physical_slot']];assert u['physical_center_y_mm']<=min(units[j]['physical_center_y_mm'] for j in candidates)+1e-9
    if last==u['physical_slot'] and last_y is not None and u['physical_center_y_mm']<last_y-1e-9:inversions+=1
    done.add(i);last=u['physical_slot'];last_y=u['physical_center_y_mm']
   mr['dependency_limited_bottom_to_top_inversions']=inversions
  results[name]=dict(readback=rb,air=arb,material=mr,protected_edges_verified=len(edges))
  print(name,'independent audit passed',flush=True)
 # Pair and panel alternatives must cover exactly the same length per material.
 for si in range(4):
  a=si*2+1
  for m in ['INK','COLOR']:
   pair=summary[f'R03h_P{a}P{a+1}_{m}_PROVISIONAL']['drawing_length_mm'];panels=sum(summary[f'R03h_P{n}_{m}_PROVISIONAL']['drawing_length_mm'] for n in [a,a+1]);assert abs(pair-panels)<1e-5
 cou=read(ROOT/'audits/coupons.json');assert len(cou)==3
 for name,c in cou.items():
  p=Profile.load(ROOT/f'profiles/R03h_{c["medium"]}.json');commands=[Command(**x) for x in read(ROOT/f'audits/{name}.commands.json.gz')];generic_readback((ROOT/f'coupons/{name}.gcode').read_text(),commands,p)
  generic_readback((ROOT/f'coupons/{name}_AIR.gcode').read_text(),flatten_air(commands,p),p,air=True)
  actual=[x.xyz[2] for x in commands if x.action=='draw'];assert min(actual)==c['drawing_minimum_z_mm']
 assert len(list((ROOT/'programs').rglob('*.gcode')))==48 and len(list((ROOT/'coupons').glob('*.gcode')))==6
 save(ROOT/'audits/verification.json',dict(passed=True,original_R03h_files_unchanged=len(frozen),artwork_contact_programs=24,matching_AIR_programs=24,pressure_coupon_programs=3,matching_coupon_AIR_programs=3,source_vectors_and_artistic_pressure_preserved=True,all_programs=results,all_profile_physical_gates_satisfied=False,hardware_executed=False,official_backend_unchanged=True,material_volume_or_dilution_invented=False))
 print('54 provisional programs audited; approved artwork unchanged',flush=True)
