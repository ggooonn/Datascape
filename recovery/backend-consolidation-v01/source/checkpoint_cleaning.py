"""Operator-approved checkpoint v02 washing; production artwork remains review-gated."""
import copy
from dataclasses import asdict
from utils import *
from engine import ref,Profile,Command,prepare_timing,estimate_prepared,_serialize,decode
from enhanced_washing import contact

CONFIG=PACKAGE_ROOT/'inputs/checkpoint_v02_cleaning.json'

def approved_profile():
    d=read(PACKAGE_ROOT/'reference/v04_mixed_profile.json')
    assert d['stations']['water']['center_xy']==[840,45]
    assert d['stations']['sponge']['surface_z']==4.5 and d['stations']['sponge']['approach_z']==6.5
    d['profile_id']='Datascape-checkpoint-v02-washing-OPERATOR-APPROVED'
    d['notes']='Operator-approved Z18/F1200/10s/one purge. Numerical verification is separate from operator clearance approval. Artwork not regenerated.'
    d['stations']['water']['contact_z']=18
    return Profile.from_dict(d)

def config():
    c=read(CONFIG)
    assert c['water_center_xy']==[840,45] and c['endpoints_xy']==[[825,45],[855,45]]
    assert c['water_z']==18 and c['washing_feed_mm_min']==1200
    assert 5<c['active_seconds']<=120
    assert c['purge_xy']==[840,137.5] and c['purge_z']==4.5 and c['purge_dwell_seconds']==3
    assert c['purge_contacts']==1 and c['drying_wait_seconds']==[300,180]
    return c

def reciprocal_path(seconds,p):
    """Keep F1200 exactly; solve only the final partial excursion, including reversals."""
    c=config();center=c['water_center_xy'];left,right=c['endpoints_xy'];feed=c['washing_feed_mm_min'];z=c['water_z']
    d=copy.deepcopy(p.data);d['machine']['start_work_xyz']=[*center,z];local=Profile.from_dict(d)
    machine=copy.deepcopy(d['machine']);machine['junction_deviation_mm']=.01
    def duration(points):
        commands=[Command('move','underwater_agitation',tuple([*xy,z]),float(feed),'ordinary_travel') for xy in points]
        return estimate_prepared(prepare_timing(commands,local),machine)['acceleration_sensitive_seconds']
    points=[];cycles=0
    while duration(points+[left,right,center])<=seconds:
        points +=[left,right,center];cycles+=1
    if abs(duration(points)-seconds)>1e-8:
        # First try a closed partial excursion on the left side. If it is too short,
        # continue toward the opposite endpoint before returning to the center.
        if duration(points+[left,center])>=seconds:
            low,high=0.,15.
            for _ in range(48):
                mid=(low+high)/2;test=points+[[center[0]-mid,center[1]],center]
                if duration(test)<seconds:low=mid
                else:high=mid
            points +=[[center[0]-(low+high)/2,center[1]],center]
        else:
            low,high=-15.,15.
            for _ in range(48):
                mid=(low+high)/2;test=points+[left,[center[0]+mid,center[1]],center]
                if duration(test)<seconds:low=mid
                else:high=mid
            points +=[left,[center[0]+(low+high)/2,center[1]],center]
    assert abs(duration(points)-seconds)<1e-7
    assert all(825<=xy[0]<=855 and xy[1]==45 for xy in points)
    return points,dict(requested_seconds=seconds,modeled_seconds=duration(points),feed_mm_min=feed,complete_cycles=cycles,remaining_partial_excursion=True,path_length_mm=length([[*center]]+points))

def water_motion(b,seconds):
    c=config();w=b.profile.data['stations']['water'];x,y=c['water_center_xy'];z=c['water_z'];first=len(b.commands)
    b.marker('checkpoint_wash_begin');b.time_context='station_transfer';b.xy((x,y),35,'partially_depleted');b.time_context='washing'
    b.move((x,y,w['approach_z']),1000,'station_container_approach')
    b.move((x,y,20),300,'previous_wash_depth')
    b.move((x,y,z),120,'approved_deeper_entry')
    # Zero-time synchronization boundaries give a reproducible, stopped start/end
    # without using stationary dwell to fill the requested active-washing time.
    b.dwell(0,'wash_timing_sync_before');b.marker('active_washing_begin')
    points,audit=reciprocal_path(seconds,b.profile)
    for xy in points:b.move((*xy,z),1200,'underwater_agitation')
    b.marker('active_washing_complete');b.dwell(0,'wash_timing_sync_after')
    b.move((x,y,w['approach_z']),1000,'station_container_withdraw');b.lift(35)
    lip=w['lip_start_xyz'];b.time_context='station_transfer';b.xy(lip[:2],35,'partially_depleted');b.time_context='washing'
    b.move(lip,1000,'station_container_lip_contact');b.move((lip[0]+w['lip_relative_x_mm'],lip[1],lip[2]),w['lip_feed_mm_min'],'station_container_lip_strip');b.lift(35)
    b.time_context=None;b.at_station=True;b.in_paper=False;b.marker('checkpoint_wash_complete')
    return dict(**audit,first_command=first,last_command=len(b.commands)-1,water_Z=z,water_XY_bounds=[[825,45],[855,45]])

def single_purge(b):
    c=config();return contact(b,c['purge_dwell_seconds'],'purge')

def stage_clean(b):
    """One stage wash and exactly one physical absorbent contact."""
    audit=water_motion(b,config()['active_seconds']);purge=single_purge(b)
    return dict(wash=audit,purge=purge,physical_purge_contacts=1,duplicate_final_wipe_removed=True)

def production_recipe(kind,from_material=None,to_material=None):
    c=config()
    if kind!='FINAL' and from_material is not None and from_material==to_material:
        return dict(wash=False,purge_contacts=0)
    if kind in ['LIGHT_TO_MEDIUM','MEDIUM_TO_COLOR','COLOR_TO_COLOR']:
        return dict(wash=True,seconds=c['active_seconds'],purge_contacts=1)
    if kind=='FINAL':
        return dict(wash=True,water_visits=3,seconds_per_visit=c['active_seconds'],purge_contacts_after_all_visits=1)
    raise ValueError('Unknown cleaning transition '+kind)

def require_operator_approval():
    q=read(PACKAGE_ROOT/'inputs/operator_approval.json')
    assert q['status']=='OPERATOR_APPROVED'
    assert all(q[k] is True for k in ['Z18_approved','XY_range_approved','F1200_approved','duration_approved','single_purge_approved'])
    return q

def freeze_operator_approved():
    q=require_operator_approval()
    record=dict(status='OPERATOR_APPROVED_FROZEN',cleaning_config_sha256=sha(CONFIG),approval=q,physical_test_performed_by_agent=False)
    save(PACKAGE_ROOT/'inputs/FROZEN_WASH_PROFILE.json',record)
    return record

def _emit_recipe(b,kind,recipe):
    if not recipe['wash']:return recipe
    if kind=='FINAL':
        for _ in range(recipe['water_visits']):water_motion(b,recipe['seconds_per_visit'])
        single_purge(b)
        return dict(wash=True,water_visits=3,purge_contacts=1)
    return stage_clean(b)

def require_frozen_approval():
    """Use existing operator approval and reject drift from its frozen settings."""
    approval=require_operator_approval()
    lock=PACKAGE_ROOT/'inputs/FROZEN_WASH_PROFILE.json'
    if not lock.exists() or read(lock)['cleaning_config_sha256']!=sha(CONFIG):
        raise RuntimeError('Approved washing configuration differs from frozen version.')
    return approval

def production_cleaning(b,kind,from_material=None,to_material=None):
    require_frozen_approval()
    return _emit_recipe(b,kind,production_recipe(kind,from_material,to_material))

def build_test():
    p=approved_profile();b=ref.CandidateBuilder(p);b.move((0,900,35),7000,'safe_start');audit=stage_clean(b);b.park('partially_depleted')
    return p,b.commands,audit

# Exporting additional AIR or production artwork is deliberately not an entrypoint.
candidate_profile = approved_profile  # Backwards-compatible profile accessor.
