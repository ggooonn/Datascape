"""Accepted v03 drawing and source-preserving panel selection."""
import copy,math
from dataclasses import asdict
import numpy as np
from utils import *
from engine import ref
from datascape.gcode.models import Stroke,Point,Panel
from datascape.gcode.clipping import clip_stroke

def draw_episode(b,r,continuation=None):
    p=np.asarray(r['xy']);xy=np.c_[p[:,0],900-p[:,1]];start=tuple(xy[0])
    if continuation is not None and not b.at_station:
        assert abs(b.position[2]-15)<1e-8
        q=np.asarray(continuation['xy']);assert np.linalg.norm(q[0]-np.array([b.position[0],900-b.position[1]]))<1e-5
        b.marker('lifted_parent_begin',r['parent_id'])
        for x,y in q[1:]:b.move((x,900-y,15),6000,'parent_lifted_continuation','wet_loaded',source_id=r['parent_id'])
        b.marker('lifted_parent_complete',r['parent_id'])
        assert np.linalg.norm(np.array(b.position[:2])-start)<1e-5
    else:
        b.time_context='station_transfer' if b.at_station else None;b.xy(start,35 if b.at_station else 20,'wet_loaded');b.time_context=None;b.at_station=False
        b.move((*start,20),7000,'paper_hover');b.move((*start,15),7000,'approach')
    b.move((*start,10),2000,'initial_contact','wet_loaded');b.marker('path_begin',r['id'],source_id=r['id'],fragment_id=r['id'])
    for k,(point,intent,comp) in enumerate(zip(xy,r['intent'],r['compression_mm'])):b.move((*point,10-comp),2000 if k==0 else 6000,'pressure_variation' if k==0 else 'draw','wet_loaded',source_id=r['id'],fragment_id=r['id'],source_vertex=k,artistic_pressure=float(intent))
    b.marker('path_complete',r['id'],source_id=r['id'],fragment_id=r['id']);b.move((*b.position[:2],10),2000,'release','wet_loaded');b.move((*b.position[:2],15),2000,'paper_release_clearance','wet_loaded');b.in_paper=True;b.at_station=False

def select(panel=None):
    rows=read(ROOT/'prepared/pressure_rows.json.gz');parents=read(ROOT/'prepared/parents.json.gz');byid={r['id']:r for r in rows}
    if panel is None:return parents,byid
    clipped={};newparents=[];audit=[]
    for parent in parents:
        rrs=[]
        for ident in parent['episode_ids']:
            r=byid[ident];src=Stroke(ident,tuple(Point(float(x),float(y),float(v)) for (x,y),v in zip(r['xy'],r['intent'])),'E2R2-v02',r['material'],r['medium'])
            for part in clip_stroke(src,Panel(read(ROOT/'inputs/pair_policy.json')['panels'][panel],panel*300,(panel+1)*300,excluded_boundary_x=300 if panel else None)):
                z=copy.deepcopy(r);z['id']=part.stroke_id;z['pair_episode_id']=ident;z['xy']=[[p.x,p.y] for p in part.points];z['intent']=[p.pressure for p in part.points];z['length_mm']=length(z['xy'])
                if z['length_mm']<1e-6:continue
                if part.source_locations:
                    for key in ['compression_mm','density_equivalent_lines','neighbor_spacing_mm','baseline_compression_mm','before_compression_mm','selected_increment_mm']:
                        a=r[key];z[key]=[a[v.segment]+(a[v.segment+1]-a[v.segment])*v.t for v in part.source_locations]
                z['clip_source_locations']=[asdict(v) for v in part.source_locations];clipped[z['id']]=z;rrs.append(z)
                if z['length_mm']<30:audit.append(dict(id=z['id'],pair_id=ident,length_mm=z['length_mm'],status='legitimate clipped wet episode, not deleted by an obsolete30mm rule'))
        if not rrs:continue
        z=copy.deepcopy(parent);z['episode_ids']=[r['id'] for r in rrs];z['segments']=[]
        for j,r in enumerate(rrs):
            if j:
                prev=rrs[j-1];oldgap=next((s for s in parent['segments'] if s['kind']=='lifted' and s['from_episode']==prev.get('pair_episode_id') and s['to_episode']==r.get('pair_episode_id')),None)
                if oldgap:
                    g=copy.deepcopy(oldgap);g['from_episode']=prev['id'];g['to_episode']=r['id'];z['segments'].append(g)
            z['segments'].append(dict(kind='wet',episode_id=r['id']))
        z['episodes']=len(rrs);z['wet_length_mm']=sum(r['length_mm'] for r in rrs);newparents.append(z)
    save(ROOT/f'audits/P{panel+1}_clipping.json',dict(registration_X=[panel*300,(panel+1)*300],short_wet_episodes_preserved=audit,no_recentering=True));return newparents,clipped

def ordered(parents,medium,material=None):
    policy=read(ROOT/'inputs/pair_policy.json')
    ps=[p for p in parents if p['medium']==medium and(material is None or p['material']==material)]
    rows=read(ROOT/'prepared/pressure_rows.json.gz');byid={r['id']:r for r in rows}
    for p in ps:
        # Pair-derived parent center is preserved in individual alternatives.
        rr=[byid.get(i) for i in p['episode_ids'] if i in byid]
        if not rr:rr=[r for r in rows if r['parent_id']==p['id']]
        p['machine_center_y']=sum((900-float(np.mean(np.asarray(r['xy'])[:,1])))*r['length_mm'] for r in rr)/sum(r['length_mm'] for r in rr)
    slots=policy['physical_slot_order'];slots+=sorted({p['material'] for p in ps}-set(slots));rank={s:i for i,s in enumerate(slots)}
    return sorted(ps,key=lambda p:(p['phase'],rank[p['material']],-p['machine_center_y'],p['id'])) if medium=='color' else sorted(ps,key=lambda p:((p['phase'] if policy['season']!='spring' else 0),p['family']=='D',-p['machine_center_y'],p['id']))

_original_ordered=ordered
def ordered(parents,medium,material=None):
    result=_original_ordered(parents,medium,material)
    if medium=='color':
        from color_schedule import schedule
        return schedule(result)
    return result
