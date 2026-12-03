"""Approved washing adapter for the reusable v04 stateful execution generator."""
import copy
from utils import *
E=None

def bind(engine):
    global E
    E=engine
    return water,engine['absorb'],change_wash,terminal

def contact(b,seconds,label):
    from datascape.gcode.production.trajectory import emit_station_operation,_station_geometry,shallow_wipe_points
    first=len(b.commands);s=copy.deepcopy(b.profile.data['stations']['sponge']);s['repetitions']=1;s['dwell_seconds']=seconds
    b.marker(label+'_begin');emit_station_operation(b,s,'absorbent_contact','partially_depleted',lambda s:_station_geometry(s,tuple),lambda s:shallow_wipe_points(s,tuple));b.marker(label+'_complete')
    return dict(action=label,contacts=1,first_command=first,last_command=len(b.commands)-1,dwell_seconds=seconds,existing_verified_location='PURGE',contact_z=4.5)


def settings():
    from checkpoint_cleaning import config
    return config()

def water(b,action,cycles=1,dwell=5,active_seconds=None):
    from checkpoint_cleaning import water_motion,config,require_frozen_approval
    require_frozen_approval()
    # Every intentional underwater wash uses the accepted reciprocal profile.
    return water_motion(b,config()['active_seconds'] if active_seconds is None else active_seconds)

def clean(b,visits=1):
    from checkpoint_cleaning import water_motion,single_purge,config,require_frozen_approval
    require_frozen_approval()
    ops=[water_motion(b,config()['active_seconds']) for _ in range(visits)]
    ops.append(single_purge(b))
    return ops

def stage_cleanup(b,label):
    b.marker('interstage_cleanup_begin',label)
    ops=clean(b)
    b.marker('interstage_cleanup_complete',label)
    return ops

def change_wash(b):
    b.marker('pigment_change_cleanup_begin')
    ops=clean(b)
    b.marker('pigment_change_cleanup_complete')
    return ops

def terminal(b):
    first=len(b.commands);b.marker('terminal_cleanup_begin')
    ops=clean(b,3);b.park('partially_depleted');b.marker('terminal_cleanup_complete')
    return dict(first_command=first,last_command=len(b.commands)-1,operations=ops,water_visits=3,absorbent_contacts=1,final_park=list(b.position))
