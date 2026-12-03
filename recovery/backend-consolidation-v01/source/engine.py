import sys,copy,math,argparse,csv,gzip,json,hashlib
from pathlib import Path
from dataclasses import asdict,replace
from collections import Counter,defaultdict
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter1d
from scipy.interpolate import PchipInterpolator
from utils import ROOT,PACKAGE_ROOT,read,save,length,arc,digest
sys.path.insert(0,str(PACKAGE_ROOT/'reference/r03h/source'))
import production as ref
from datascape.gcode.production.profiles import Profile
from datascape.gcode.production.trajectory import Command,_station_geometry,lip_stripping_points,emit_station_operation,shallow_wipe_points
from datascape.gcode.production.exporter import _serialize,_MOVE,_DWELL
from datascape.gcode.production.timing import prepare_timing,estimate_prepared


def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def profile(medium='mixed'):
    source=PACKAGE_ROOT/'inputs'/('R03h_color.json' if medium=='color' else 'R03h_ink.json');d=read(source);cap=4 if medium=='color' else 6
    d['profile_id']='Datascape-Exhibition-Final-v01-'+medium.upper();d['notes']='Supervised numerical candidate. Accepted Spring pressure sidecar is frozen; hardware installed-config readback and timed drying behavior remain physical checks.'
    d['machine']['start_work_xyz']=[0,900,35];d['machine']['axis_acceleration_mm_s2']=[1500,1500,1000];d['machine']['axis_max_rate_mm_min']=[20000,20000,8000];d['machine']['machine_bounds_xyz']=[[0,0,-11],[860,900,35]]
    d['motion']['paper_contact_z_range']=[10-cap,10]
    for b in d['brush_profiles'].values():b['knots']=[[0,0],[1,-cap]];b['paper_first_touch_z_mm']=10
    for name,s in d['stations'].items():
        if s['kind']=='palette':s.update(immersion_mm=1.,dwell_seconds=1.)
        elif name in ['light_ink','dark_ink','ink']:s.update(immersion_mm=.5,dwell_seconds=.5)
    d['stations']['sponge']['surface_z']+=3
    d['stations']['sponge']['approach_z']+=3
    d['stations']['sponge']['alternate_contact_target_z']+=3
    d['stations']['water']['contact_z']=18
    p=Profile.from_dict(d);save(ROOT/f'profiles/{medium}.json',d);return p

def quick_load(b,slot,medium):
    role=('light_ink' if slot=='LIGHT_INK' else 'dark_ink') if medium=='ink' else slot
    s=b.profile.data['stations'][role];dip,_=_station_geometry(s,tuple);first=len(b.commands);dwell=.5 if medium=='ink' else 1.
    b.marker('load_begin',slot);b.time_context='station_transfer';b.station_entry=True;b.xy(dip[:2],35,'partially_depleted');b.station_entry=False;b.time_context='station_handling'
    b.move((*dip[:2],s['approach_z']),2000,'station_approach');b.move(dip,2000,'station_shallow_dip',travel_phase='immersion');b.dwell(dwell,'shallow_load_dwell')
    lateral=(dip[0]+3,dip[1],dip[2]);b.move(lateral,3000 if medium=='ink' else 2000,'station_shallow_lateral',travel_phase='palette_loading')
    lip=lip_stripping_points(s)
    if lip:
        a,contact,end,retract=lip;b.move((*lateral[:2],a[2]),2000,'station_vertical_exit',travel_phase='withdrawal');b.move(a,3000,'station_lip_approach')
        if a!=contact:b.move(contact,2000,'station_lip_contact')
        b.move(end,3000,'station_lip_strip');b.move(retract,2000,'station_lip_retract')
    else:
        b.move((*lateral[:2],35),2000,'station_vertical_exit',travel_phase='withdrawal');x=811 if slot[0] in 'AC' else 850;y=s['center_xy'][1]
        b.time_context='station_transfer';b.xy((x,y),35,'partially_depleted');b.time_context='station_handling';b.move((x,y,28),2000,'station_palette_lip_contact');b.move((x-15,y,28),3000,'station_palette_lip_strip');b.move((x-15,y,35),2000,'station_palette_lip_retract')
    b.time_context=None;b.at_station=True;b.in_paper=False;b.marker('load_complete',slot)
    # Nominal endpoint/bottom checks; no claim of measured liquid or holder clearance.
    floor=s['deep_surface_xyz'][2] if medium=='ink' else s['bottom_z'];gap=s.get('stone_gap_mm',s.get('bottom_gap_mm'))
    assert dip[2]-floor>=gap
    if medium=='color':assert 3<=s['radius_mm']
    return dict(slot=slot,station=role,hardware_id=s['hardware_id'],dip_xyz=list(dip),lateral_xyz=list(lateral),immersion_mm=.5 if medium=='ink' else 1,dwell_seconds=dwell,reference_liquid_G54_z=s['liquid_reference_z'],nominal_floor_clearance_mm=dip[2]-floor,actual_liquid_surface_verified=False,full_tool_clearance_verified=False,first_command=first,last_command=len(b.commands)-1)

def water(b,action,cycles=1,dwell=5):
    w=b.profile.data['stations']['water'];x,y=w['center_xy'];z=w['contact_z'];first=len(b.commands);b.marker(action+'_begin');b.time_context='station_transfer';b.xy((x,y),35,'partially_depleted');b.time_context='station_handling'
    b.move((x,y,w['approach_z']),2000,'station_container_approach');b.move((x,y,z),1000,'station_container_immersion');b.dwell(dwell,'container_'+action+'_dwell')
    for _ in range(cycles):b.move((x,y,z+w['vertical_agitation_release_mm']),1000,'station_container_vertical_release');b.move((x,y,z),1000,'station_container_vertical_reentry')
    b.move((x,y,w['approach_z']),2000,'station_container_withdraw');b.lift(35);lip=w['lip_start_xyz'];b.time_context='station_transfer';b.xy(lip[:2],35,'partially_depleted');b.time_context='station_handling';b.move(lip,1000,'station_container_lip_contact');b.move((lip[0]+w['lip_relative_x_mm'],lip[1],lip[2]),w['lip_feed_mm_min'],'station_container_lip_strip');b.lift(35);b.time_context=None;b.at_station=True;b.in_paper=False;b.marker(action+'_complete')
    return dict(action=action,first_command=first,last_command=len(b.commands)-1,cycles=cycles,dwell_seconds=dwell)

def absorb(b,reps):
    first=len(b.commands);s=copy.deepcopy(b.profile.data['stations']['sponge']);s['repetitions']=reps;s['dwell_seconds']=4
    emit_station_operation(b,s,'absorbent_contact','partially_depleted',lambda s:_station_geometry(s,tuple),lambda s:shallow_wipe_points(s,tuple))
    return dict(action='absorbent_contact',contacts=reps,first_command=first,last_command=len(b.commands)-1)

def change_wash(b):return [water(b,'pigment_change_wash'),absorb(b,1),water(b,'controlled_rewet',0,1)]

def terminal(b):
    first=len(b.commands);b.marker('terminal_cleanup_begin');ops=[water(b,'terminal_water_visit',3,10) for _ in range(3)];ops.append(absorb(b,2));b.park('partially_depleted');b.marker('terminal_cleanup_complete')
    return dict(first_command=first,last_command=len(b.commands)-1,operations=ops,water_visits=3,absorbent_contacts=2,final_park=list(b.position))

def decode(text,commands,p,air=False):
    lines=iter(x for x in text.splitlines() if x and not x.startswith(';'));assert next(lines)=='G21 G90 G94 G54';out=[];pos=tuple(p.data['machine']['start_work_xyz'])
    for c in commands:
        if c.kind=='marker':out.append(c);continue
        line=next(lines);assert len(line)<=120
        if c.kind=='move':
            match=_MOVE.fullmatch(line);assert match;v=list(map(float,match.groups()));q=tuple(v[:3]);feed=v[3]
            assert np.allclose(v,(*c.xyz,c.feed_mm_min),atol=5.1e-10,rtol=0);ref.check_numeric(pos,q,feed,c.action,p,air)
            if c.time_category=='station_transfer' and pos[:2]!=q[:2]:assert pos[2]==q[2]==35
            if c.action=='travel' and pos[:2]!=q[:2]:assert pos[2]==q[2] and q[2] in (20,35)
            c=replace(c,xyz=q,feed_mm_min=feed);pos=q
        elif c.kind=='dwell':
            match=_DWELL.fullmatch(line);assert match;seconds=float(match[1]);assert abs(seconds-c.seconds)<5.1e-10;c=replace(c,seconds=seconds)
        else:raise AssertionError('Unexpected pause')
        out.append(c)
    assert next(lines)=='M2' and next(lines,None) is None and pos==(800.,800.,35.)
    return out

def model(commands,p):
    blocks=prepare_timing(commands,p);models={}
    for label,accel in [('X1500_Y1500',[1500,1500,1000])]:
        m=copy.deepcopy(p.data['machine']);m['junction_deviation_mm']=.01;m['axis_acceleration_mm_s2']=accel;models[label]=estimate_prepared(blocks,m)
    return dict(models=models,calculated_from_emitted_numeric_XYZ_feed_dwell=True,axis_rates_mm_min=[20000,20000,8000],Z_acceleration_basis='inherited1000, not newly measured',junction_deviation_assumed_mm=.01,physical_runtime_verified=False)

# Enhanced routines are bound here for the existing stateful generator.
from enhanced_washing import bind
water,absorb,change_wash,terminal = bind(globals())
