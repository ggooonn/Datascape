"""Frozen R03h vectors through the existing FluidNC IR and serializer.

The numerical sink checks axis limits; it does not fabricate swept clearance
or invoke the backend's physically authorized painting exporter.
"""
from run import *
from copy import deepcopy
from collections import Counter,defaultdict
from dataclasses import asdict,replace
from math import dist
from scipy.interpolate import PchipInterpolator
from datascape.gcode.production.profiles import Profile
from datascape.gcode.production.trajectory import Builder,Command,serialized_feed_cap,_station_geometry,lip_stripping_points,emit_station_operation,shallow_wipe_points
from datascape.gcode.production.exporter import _serialize
from datascape.gcode.production.timing import prepare_timing,estimate_prepared
import legacy_scheduler as inherited

BANNER='; PROVISIONAL PHYSICAL-EXECUTION CANDIDATE - NOT PHYSICALLY VALIDATED\n'
POLICY=dict(paper_first_touch_z_mm=10,additional_backing_offset_mm=0,theoretical_capacity_mm=8,
 ink_compression_cap_mm=6,color_compression_cap_mm=4,ink_distance_limit_mm=1200,ink_contact_limit=10,
 color_distance_limit_mm=600,color_contact_limit=8,immersion_mm=.5,dwell_seconds=.5,lateral_mm=3,
 draw_mm_min=6000,load_exit_mm_min=2000,ink_lateral_lip_mm_min=3000,
 same_material_washing=False,terminal_washing=False,routine_M0=False,hardware_executed=False,
 status='PROVISIONAL_PHYSICAL_EXECUTION_CANDIDATE',liquid_level_status='Inherited G54 absolute references; operator explicitly selected provisional use; not newly measured')

def records(rows):return [dict(id=r['id'],medium=r['medium'],material=r['material'],phase=r['phase'],atomic_source_id=r['atomic_source_id'],sequence=i,source=r,pressure=r['pressure_intent'],pressure_provenance=r['pressure_provenance']) for i,r in enumerate(rows)]

def weighted_quantile(x,w,q):
 i=np.argsort(x,kind='stable');x=np.asarray(x)[i];w=np.asarray(w)[i];return np.interp(q,(np.cumsum(w)-w*.5)/w.sum(),x,left=x[0],right=x[-1])

def distribution(rows,medium):
 xs=[];ws=[]
 for r in rows:
  if r['medium']!=medium:continue
  p=np.asarray(r['pressure_intent']);l=np.linalg.norm(np.diff(r['xy_mm'],axis=0),axis=1)
  w=np.zeros(len(p));w[:-1]+=l/2;w[1:]+=l/2;xs.extend(p);ws.extend(w)
 return np.asarray(xs),np.asarray(ws)

def prepare():
 rows=read(ROOT/'inputs/artwork/R03h_P1_P8.json.gz')['rows'];maps={}
 for medium,cap in [('ink',6.),('color',4.)]:
  p,w=distribution(rows,medium);qs=[0,.1,.5,.8,.9,.97,.995,1.];ps=weighted_quantile(p,w,qs);ps[0]=0.;ps[-1]=max(p)
  # Quantile anchors avoid treating the narrow, nearly saturated artistic
  # pressure range as a linear physical dose. No overlap feature enters here.
  cs=np.array([0,.025,.10,.16,.22,.34,.62,1.])*cap
  xx=[];yy=[]
  for x,y in zip(ps,cs):
   if xx and x<=xx[-1]+1e-13:yy[-1]=float(y)
   else:xx.append(float(x));yy.append(float(y))
  # Full theoretical 0..8 mm is retained as a separate calibration response.
  # Production plateaus at its material cap above the observed maximum.
  if xx[-1]<1:xx.append(1.);yy.append(cap)
  curve=PchipInterpolator(xx,yy);mesh=np.unique(np.r_[np.linspace(0,1,513),weighted_quantile(p,w,np.linspace(0,1,1025)),xx])
  values=np.clip(curve(mesh),0,cap);values=np.maximum.accumulate(values)
  knots=[[float(x),-float(c)] for x,c in zip(mesh,values)]
  maps[medium]=dict(quantiles=qs,pressure_anchors=xx,compression_anchors_mm=yy,theoretical_capacity_mm=8,
   theoretical_compression_rule='8 * production_response / material_cap; separate 6..8 INK coupons only',
   production_cap_mm=cap,fit='Monotone PCHIP evaluated into immutable dense piecewise-linear backend LUT',
   lookup_knots_signed_mm=knots,overlap_density_used=False,length_weighted=True,
   source_vertex_percentiles={str(q):float(np.percentile(p,q)) for q in [0,10,25,50,75,90,95,99,99.5,100]})
  d=read(ROOT/f'inputs/profiles/R03b_{medium}.json');d['profile_id']='R03h-'+medium.upper()+'-PROVISIONAL';d['status']='nominal_review';d['evidence']=[]
  d['notes']='Frozen R03h artistic intent; independent physical execution LUT. Paper touch10 already includes mounting. Absolute station levels retained as unmeasured candidates. No physical certification.'
  for key,b in d['brush_profiles'].items():
   b['knots']=knots;b['paper_first_touch_z_mm']=10;b['status']='unverified';b['notes']='Execution-only pressure LUT; original artistic intent unchanged; physical response uncalibrated.'
  d['material'].update(ink_reload_mm=1200,color_reload_mm=600,end_cleanup=False)
  d['motion'].update(draw_mm_min=6000,paper_contact_z_range=[10-cap,10],station_approach_mm_min=2000)
  for name,s in d['stations'].items():
   if name in ['light_ink','dark_ink','ink'] or s['kind']=='palette':
    s.update(immersion_mm=.5,dwell_seconds=.5,agitation_cycles=0)
    if 'shallow_wipe' in s:s['shallow_wipe']['enabled']=False
    for k in ['immersion','withdrawal','palette_loading']:s['phase_feeds_mm_min'][k]=2000
    s['phase_feeds_mm_min']['agitation']=3000
    if s.get('lip_stripping'):
     s['lip_stripping'].update(contact_feed_mm_min=3000,contact_feed_cap_mm_min=3000,approach_xy_mm_min=3000)
  # WELL_2 and generic ink alias remain documented but are never selected.
  save(ROOT/f'profiles/R03h_{medium}.json',d)
 save(ROOT/'profiles/pressure_mapping.json',maps);save(ROOT/'policy.json',POLICY)
 print('Pressure mapping prepared from frozen vectors; original intent retained',flush=True)

def check_numeric(a,z,feed,action,profile,air=False):
 m=profile.data['machine'];v=profile.data['motion']
 assert all(np.isfinite([*a,*z,feed])) and feed>0
 for p in [a,z]:assert all(lo-1e-9<=x+o<=hi+1e-9 for x,o,lo,hi in zip(p,m['g54_to_machine_xyz'],*m['machine_bounds_xyz'])),('axis bounds',p)
 l=dist(a,z)
 if l:
  rates=[abs(q-p)/l*feed for p,q in zip(a,z)];assert all(x<=y+1e-6 for x,y in zip(rates,m['axis_max_rate_mm_min']))
  zcap=v['pressure_z_mm_min'] if action in ['draw','pressure_variation','initial_contact','release','paper_release_clearance','calibration_compression'] else v['z_travel_mm_min']
  assert rates[2]<=zcap+1e-6
 if air:assert a[2]>=35-1e-9 and z[2]>=35-1e-9

class CandidateBuilder(Builder):
 """Existing Builder travel and IR, envelope-only numerical sink."""
 def __init__(self,p):
  self.profile=p;self.m=p.data['machine'];self.v=p.data['motion'];self.position=tuple(self.m['start_work_xyz']);self.commands=[];self.counts=Counter();self.lengths=Counter();self.in_paper=False;self.last_panel=None;self.at_station=False;self.time_context=None;self.paper_transfer_height=20
 def move(self,target,feed,action,state='ordinary_travel',**lineage):
  target=tuple(float(x) for x in target);length3=dist(self.position,target)
  if length3:
   unit=[abs(z-a)/length3 for a,z in zip(self.position,target)];feed=min([feed]+[cap/u for cap,u in zip(self.m['axis_max_rate_mm_min'],unit) if u])
   if unit[2]:feed=min(feed,(self.v['pressure_z_mm_min'] if action in ['draw','pressure_variation'] else self.v['z_travel_mm_min'])/unit[2])
  feed=serialized_feed_cap(self.position,target,feed,self.m,self.v,action);check_numeric(self.position,target,feed,action,self.profile)
  l=dist(self.position,target);self.lengths['non_draw_mm' if action!='draw' else 'draw_3d_mm']+=l
  category=self.time_context or ('drawing' if action=='draw' else 'paper_engagement' if action in ['approach','initial_contact','pressure_variation','release','paper_release_clearance','retract'] else 'station_handling' if action.startswith('station_') else 'non_drawing_travel')
  self.commands.append(Command('move',action,target,feed,state,time_category=category,**lineage));self.position=target
 def dwell(self,seconds,action):self.commands.append(Command('dwell',action,seconds=seconds,time_category='station_handling'))
 def marker(self,action,message='',**lineage):self.commands.append(Command('marker',action,message=message,**lineage))

def quick_load(b,slot,medium):
 role='light_ink' if medium=='ink' else slot;s=b.profile.data['stations'][role];dip,_=_station_geometry(s,tuple);first=len(b.commands)
 b.time_context='station_transfer';b.station_entry=True;b.xy(dip[:2],35,'partially_depleted');b.station_entry=False;b.time_context='station_handling'
 b.move((*dip[:2],s['approach_z']),2000,'station_approach');b.move(dip,2000,'station_shallow_dip',travel_phase='immersion');b.dwell(.5,'shallow_load_dwell')
 lateral=(dip[0]+3,dip[1],dip[2]);b.move(lateral,3000 if medium=='ink' else 2000,'station_shallow_lateral',travel_phase='palette_loading')
 lip=lip_stripping_points(s)
 if lip:
  a,contact,end,retract=lip
  b.move((*lateral[:2],a[2]),2000,'station_vertical_exit',travel_phase='withdrawal');b.move(a,3000,'station_lip_approach')
  if a!=contact:b.move(contact,2000,'station_lip_contact')
  b.move(end,3000,'station_lip_strip');b.move(retract,2000,'station_lip_retract')
  lip_status='Inherited operator-registered WELL_1 lip; swept holder clearance not certified'
 else:
  b.move((*lateral[:2],35),2000,'station_vertical_exit',travel_phase='withdrawal')
  x=811 if slot[0] in 'AC' else 850;y=s['center_xy'][1]
  b.time_context='station_transfer';b.xy((x,y),35,'partially_depleted');b.time_context='station_handling'
  b.move((x,y,28),2000,'station_palette_lip_contact');b.move((x-15,y,28),3000,'station_palette_lip_strip');b.move((x-15,y,35),2000,'station_palette_lip_retract')
  lip_status='Inherited numerical color lip; not measured physical contact/clearance'
 b.time_context=None;b.at_station=True;b.in_paper=False;b.marker('load_complete',slot)
 return dict(action='pigment_load',slot=slot,station=role,hardware_id=s['hardware_id'],first_command=first,last_command=len(b.commands)-1,
  dip_xyz=dip,liquid_reference_G54_z=s['liquid_reference_z'],liquid_level_measured=False,immersion_mm=.5,dwell_seconds=.5,lateral_mm=3,lip_status=lip_status)

def change_wash(b):
 """Inherited container and zero-compression purge, only at pigment change."""
 operations=[]
 def water(action,cycles,dwell):
  w=b.profile.data['stations']['water'];first=len(b.commands);x,y=w['center_xy'];z=w['contact_z'];b.time_context='station_transfer';b.xy((x,y),35,'partially_depleted');b.time_context='station_handling'
  b.move((x,y,w['approach_z']),2000,'station_container_approach');b.move((x,y,z),1000,'station_container_immersion');b.dwell(dwell,'container_'+action+'_dwell')
  for _ in range(cycles):
   b.move((x,y,z+w['vertical_agitation_release_mm']),1000,'station_container_vertical_release');b.move((x,y,z),1000,'station_container_vertical_reentry')
  b.move((x,y,w['approach_z']),2000,'station_container_withdraw');b.lift(35)
  lip=w['lip_start_xyz'];b.time_context='station_transfer';b.xy(lip[:2],35,'partially_depleted');b.time_context='station_handling';b.move(lip,1000,'station_container_lip_contact')
  end=(lip[0]+w['lip_relative_x_mm'],lip[1],lip[2]);b.move(end,w['lip_feed_mm_min'],'station_container_lip_strip');b.lift(35);b.time_context=None;b.at_station=True
  operations.append(dict(action=action,station='water',first_command=first,last_command=len(b.commands)-1))
 water('pigment_change_wash',1,b.profile.data['stations']['water']['dwell_seconds'])
 first=len(b.commands);s=b.profile.data['stations']['sponge'];assert s['compression_mm']==0
 emit_station_operation(b,s,'absorbent_contact','partially_depleted',lambda s:_station_geometry(s,tuple),lambda s:shallow_wipe_points(s,tuple))
 operations.append(dict(action='absorbent_contact',station='sponge',first_command=first,last_command=len(b.commands)-1))
 water('controlled_rewet',0,1.)
 return operations

def unit_plan(rows,medium,panel,label):
 units,original=inherited.make_units(records(rows),medium,panel);edges,details=inherited.constraints(units,medium)
 if medium=='color':
  edges=set(edges)|set(tuple(e) for e in details['same_layer_cross_pigment_proxy_pairs']);frozen=ROOT/f'inputs/order/{label}_COLOR_constraints.json.gz'
  if frozen.exists():
   old=read(frozen);idx={tuple(u['key']):i for i,u in enumerate(units)}
   assert set(idx)=={tuple(u['key']) for u in old['units']};mapping={i:idx[tuple(u['key'])] for i,u in enumerate(old['units'])}
   edges|={(mapping[a],mapping[z]) for a,z in old['edges']}
   for oi,ni in mapping.items():units[ni]['rank']=old['units'][oi]['original_atomic_rank']
  edges=sorted(edges)
 for u in units:
  pairs=[(np.asarray(f.work_xy),np.linalg.norm(np.diff(f.work_xy,axis=0),axis=1)) for f in u['fragments']]
  u['physical_center_y_mm']=sum(float((((p[:-1,1]+p[1:,1])/2)*l).sum()) for p,l in pairs)/max(u['length_mm'],1e-12)
 outgoing=defaultdict(list);degree=[0]*len(units)
 for a,z in edges:outgoing[a].append(z);degree[z]+=1
 ready={i for i,d in enumerate(degree) if d==0};order=[];current=None;decisions=[]
 slots=read(ROOT/'inputs/policy.PR45.json')['physical_slot_order'];slots+=sorted({u['physical_slot'] for u in units}-set(slots));priority={s:i for i,s in enumerate(slots)}
 for phase in sorted({u['phase'] for u in units}):
  todo={i for i,u in enumerate(units) if u['phase']==phase}
  while todo:
   available=ready&todo;assert available,'cyclic protected source dependencies'
   if medium=='ink':i=min(available,key=lambda j:(units[j]['rank'],units[j]['id']))
   else:
    same={j for j in available if units[j]['physical_slot']==current};pool=same or available
    i=min(pool,key=lambda j:(0 if same else priority[units[j]['physical_slot']],units[j]['physical_center_y_mm'],units[j]['rank'],units[j]['id']))
   decisions.append(dict(index=i,ready_count=len(available),selected_y_mm=units[i]['physical_center_y_mm'],same_material_ready=sum(units[j]['physical_slot']==current for j in available)))
   current=units[i]['physical_slot'];order.append(i);ready.remove(i);todo.remove(i)
   for j in outgoing[i]:
    degree[j]-=1
    if degree[j]==0:ready.add(j)
 rank={i:k for k,i in enumerate(order)};assert len(order)==len(units) and all(rank[a]<rank[z] for a,z in edges)
 return units,original,order,edges,dict(policy='All protected dependencies and phase barriers first. COLOR keeps current pigment when ready; choose lowest physical G54 Y among ready same-pigment units. Restart at lowest ready unit on pigment change. No reversal or bridging.',decisions=decisions,protected_edges=len(edges),frozen_R03h_graph_used=medium=='color' and frozen.exists())

def draw_unit(b,u,medium):
 for f in u['fragments']:
  start=f.work_xy[0];b.time_context='station_transfer' if b.at_station else None;b.xy(start,35 if b.at_station else 20,'wet_loaded');b.time_context=None;b.at_station=False
  for z,feed,action in [(20,7000,'paper_hover'),(15,7000,'approach'),(10,2000,'initial_contact')]:b.move((*start,z),feed,action,'wet_loaded')
  b.marker('path_begin',f.stroke.stroke_id,source_id=f.stroke.origin_id,fragment_id=f.stroke.stroke_id)
  brush=b.profile.brush_for(medium,u['physical_slot'])
  for k,(xy,p) in enumerate(zip(f.work_xy,f.stroke.points)):
   b.move((*xy,brush.work_z_for(p.pressure)),2000 if k==0 else 6000,'pressure_variation' if k==0 else 'draw','wet_loaded',source_id=f.stroke.origin_id,fragment_id=f.stroke.stroke_id,source_vertex=k,artistic_pressure=p.pressure)
  b.marker('path_complete',f.stroke.stroke_id,source_id=f.stroke.origin_id,fragment_id=f.stroke.stroke_id)
  for z,feed,action in [(10,2000,'release'),(15,2000,'paper_release_clearance'),(20,7000,'retract')]:b.move((*b.position[:2],z),feed,action,'wet_loaded')
  b.in_paper=True

def build(units,order,p,medium):
 b=CandidateBuilder(p);loaded=None;distance=0.;contacts=0;loads=[];ops=[];events=[];limit=1200 if medium=='ink' else 600;climit=10 if medium=='ink' else 8
 b.marker('provisional_candidate','Paper touch10; liquid levels and physical pressure/clearance untested')
 for i in order:
  u=units[i];slot='LIGHT_INK' if medium=='ink' else u['physical_slot'];reasons=[]
  if loaded is None:reasons=['initial_load']
  elif loaded!=slot:reasons=['pigment_change']
  else:reasons=(['distance_limit'] if distance>=limit-1e-8 else [])+(['contact_limit'] if contacts>=climit else [])
  if reasons:
   if 'pigment_change' in reasons:ops+=change_wash(b)
   op=quick_load(b,slot,medium);ops.append(op);loads.append(dict(before_atomic=u['id'],slot=slot,previous_slot=loaded,reasons=reasons,previous_distance_mm=distance,previous_contacts=contacts,both_counters_reset=True,wash_performed='pigment_change' in reasons,**{k:op[k] for k in ['first_command','last_command']}));loaded=slot;distance=0.;contacts=0
  before=dict(distance_mm=distance,contacts=contacts);b.marker('atomic_source_begin',u['id']);first=len(b.commands);draw_unit(b,u,medium);b.marker('atomic_source_complete',u['id']);actual=sum(c.action=='initial_contact' for c in b.commands[first:]);assert actual==len(u['fragments'])
  distance+=u['length_mm'];contacts+=actual;events.append(dict(atomic_id=u['id'],source_ids=u['record_ids'],slot=slot,length_mm=u['length_mm'],contacts=actual,before=before,after=dict(distance_mm=distance,contacts=contacts),distance_overrun_mm=max(0,distance-limit),contact_overrun=max(0,contacts-climit),first_command=first,last_command=len(b.commands)-1))
 b.park('partially_depleted');return b.commands,dict(loads=loads,operations=ops,events=events,distance_limit_mm=limit,contact_limit=climit,service_policy='When either counter reaches threshold, service at the next complete atomic-source boundary. Indivisible-source overruns retained and reported. No preemptive split.',terminal_wash=False)

def flatten_air(commands,p):
 out=[];previous=tuple(p.data['machine']['start_work_xyz'])
 for c in commands:
  assert c.kind!='pause'
  if c.kind=='move':
   xyz=(*c.xyz[:2],35.);feed=serialized_feed_cap(previous,xyz,c.feed_mm_min,p.data['machine'],p.data['motion'],'travel');c=replace(c,xyz=xyz,feed_mm_min=feed);previous=xyz
  out.append(c)
 return out

def runtime(commands,p):
 blocks=prepare_timing(commands,p);out={}
 for label,accel,jd in [('recorded_acceleration_assumed_junction',p.data['machine']['axis_acceleration_mm_s2'],.01),('conservative_sensitivity',[100,100,100],.01)]:
  m=deepcopy(p.data['machine']);m.update(axis_acceleration_mm_s2=accel,junction_deviation_mm=jd);out[label]=estimate_prepared(blocks,m)
 return dict(models=out,actual_junction_deviation_recorded=p.data['machine']['junction_deviation_mm'],physical_runtime_verified=False,manual_setup_drying_and_streaming_overhead_included=False)

def generate(season_indices):
 from verification import readback
 summary=read(ROOT/'audits/jobs_summary.json') if (ROOT/'audits/jobs_summary.json').exists() else {}
 for si in season_indices:
  season=SEASONS[si];a=2*si+1;rows=read(ROOT/f'inputs/artwork/R03h_{season}.json.gz')['rows'];group='P1_P4' if si<2 else 'P5_P8'
  for label,panel in [(f'P{a}P{a+1}',None),(f'P{a}',0),(f'P{a+1}',1)]:
   for medium in ['ink','color']:
    name=f'R03h_{label}_{medium.upper()}_PROVISIONAL';p=Profile.load(ROOT/f'profiles/R03h_{medium}.json');units,original,order,edges,sched=unit_plan(rows,medium,panel,label)
    commands,material=build(units,order,p,medium);plan=dict(name=name,season=season,panel=panel,source_sha256=sha(ROOT/f'inputs/artwork/R03h_{season}.json.gz'),profile_sha256=p.sha256,order=order,edges=edges)
    header=BANNER+'; Paper G54 Z10; NO extra backing offset. INK/COLOR separate; pair and panel programs are alternatives.\n; Verify contact, pressure, liquid levels and full-tool clearance before physical execution. No routine M0.\n'
    text=header+_serialize(commands,p,digest(plan),name,'provisional');path=ROOT/f'programs/{group}/{name}.gcode';path.write_text(text,encoding='utf-8')
    air=flatten_air(commands,p);airtext=header+_serialize(air,p,digest(plan),name+'_AIR','provisional_air');airpath=path.with_name(name+'_AIR.gcode');airpath.write_text(airtext,encoding='utf-8')
    rb=readback(text,commands,p,units,order,original,medium,panel);arb=readback(airtext,air,p,units,order,original,medium,panel,air=True)
    save(ROOT/f'audits/jobs/{name}.commands.json.gz',[asdict(c) for c in commands]);save(ROOT/f'audits/jobs/{name}.material.json.gz',material)
    save(ROOT/f'audits/jobs/{name}.schedule.json.gz',dict(**plan,scheduling=sched,units=[dict(id=u['id'],key=u['key'],rank=u['rank'],source_ids=u['record_ids'],length_mm=u['length_mm'],physical_center_y_mm=u['physical_center_y_mm'],fragments=[asdict(f) for f in u['fragments']]) for u in units]))
    save(ROOT/f'audits/jobs/{name}.readback.json',dict(contact=rb,air=arb));save(ROOT/f'audits/jobs/{name}.runtime.json',runtime(commands,p))
    ev=material['events'];ls=material['loads'];changes=sum('pigment_change' in l['reasons'] for l in ls)
    summary[name]=dict(season=season,panels=label,panel=panel,medium=medium,group=group,program=path.relative_to(ROOT).as_posix(),air_program=airpath.relative_to(ROOT).as_posix(),sha256=sha(path),air_sha256=sha(airpath),drawing_length_mm=sum(e['length_mm'] for e in ev),atomic_sources=len(units),paths=sum(e['contacts'] for e in ev),loads=len(ls),same_material_replenishments=len(ls)-changes-1,pigment_changes=changes,washes=changes,maximum_distance_overrun_mm=max((e['distance_overrun_mm'] for e in ev),default=0),maximum_contact_overrun=max((e['contact_overrun'] for e in ev),default=0),source_order_edges=len(edges),paper_minimum_z_mm=rb['paper_Z_range_mm'][0],runtime_minutes=runtime_summary(ROOT/name,commands,p))
    save(ROOT/'audits/jobs_summary.json',summary);print(name,len(units),'sources',len(ls),'loads; readback passed',flush=True)

def runtime_summary(unused,commands,p):
 r=runtime(commands,p)['models'];return {k:float(v['acceleration_sensitive_seconds']/60) for k,v in r.items()}

def coupons():
 from verification import generic_readback
 specs=[('INK_LIGHT_TO_CAP','ink',[.25,.5,1,2,3,4,5,6]),('COLOR_INITIAL_TO_CAP','color',[.25,.5,1,1.5,2,3,4]),('INK_RESERVED_6_TO_8_CALIBRATION_ONLY','ink',[6,6.5,7,7.5,8])]
 reports={}
 for label,medium,depths in specs:
  p=Profile.load(ROOT/f'profiles/R03h_{medium}.json');b=CandidateBuilder(p);slot='LIGHT_INK' if medium=='ink' else 'A2';ops=[]
  b.marker('separate_physical_coupon',label);op=quick_load(b,slot,medium);ops.append(op)
  for i,c in enumerate(depths):
   start=(40.,50.+i*25);b.time_context='station_transfer' if b.at_station else None;b.xy(start,35 if b.at_station else 20,'wet_loaded');b.time_context=None;b.at_station=False
   b.move((*start,15),2000,'approach');b.move((*start,10),2000,'initial_contact');b.move((*start,10-c),2000,'calibration_compression');b.move((100.,start[1],10-c),6000,'draw');b.move((100.,start[1],10),2000,'release');b.lift(20)
  b.park('partially_depleted');name='R03h_'+label+'_PROVISIONAL';text=BANNER+'; SEPARATE PHYSICAL CALIBRATION COUPON. Never append to artwork.\n'+_serialize(b.commands,p,digest(dict(coupon=label,depths=depths)),name,'coupon_provisional');path=ROOT/f'coupons/{name}.gcode';path.write_text(text,encoding='utf-8')
  air=flatten_air(b.commands,p);at=BANNER+_serialize(air,p,digest(depths),name+'_AIR','coupon_air_provisional');path.with_name(name+'_AIR.gcode').write_text(at,encoding='utf-8')
  rb=generic_readback(text,b.commands,p);arb=generic_readback(at,air,p,air=True)
  save(ROOT/f'audits/{name}.commands.json.gz',[asdict(c) for c in b.commands]);reports[name]=dict(medium=medium,slot=slot,compression_mm=depths,drawing_minimum_z_mm=10-max(depths),paper_line_work_xy_start=[40,50],stroke_length_mm=60,readback=rb,air_readback=arb,separate_reserved_calibration='RESERVED' in label,physical_test_performed=False,operations=ops)
 save(ROOT/'audits/coupons.json',reports);print('Three separate pressure coupons and matching AIR programs verified',flush=True)
