"""Stateful one-brush execution with atomic reloads and timed interstage drying."""
import copy,itertools,sys
from dataclasses import asdict
from collections import Counter
import numpy as np
from utils import *
from engine import profile,ref,quick_load,change_wash,terminal,water,absorb,decode,model,_serialize
from artwork import select,ordered,draw_episode

STAGES=[('LIGHT_INK','ink','LIGHT_INK'),('MEDIUM_INK','ink','MEDIUM_INK'),('COLOR','color',None)]

def interstage(b,after,before,seconds):
    from enhanced_washing import stage_cleanup
    first=len(b.commands)
    operations=stage_cleanup(b,after+'->'+before)
    b.park('partially_depleted')
    wait_first=len(b.commands);b.dwell(seconds,'drying_wait_'+after+'_to_'+before)
    return dict(after=after,before=before,first_command=first,cleanup_last_command=wait_first-1,last_command=len(b.commands)-1,operations=operations,water_visits=1,absorbent_contacts=1,park_before_wait=[800,800,35],drying_wait_seconds=seconds,wait_command=wait_first,physical_drying_verified=False)

def build(parents,rows,mode,p,settings):
    b=ref.CandidateBuilder(p);b.move(tuple(p.data['machine']['start_work_xyz']),7000,'safe_start');loaded=None;clean=True;distance=0.;contacts=0;loads=[];operations=[];events=[];service=[];transitions=[];stage_audit=[];selection=[]
    stages=STAGES if mode=='INTEGRATED' else [s for s in STAGES if s[0]==mode]
    for si,(stage,medium,slotfilter) in enumerate(stages):
        ps=ordered(parents,medium,slotfilter);linear=[];stagefirst=len(b.commands);b.marker('material_stage_begin',stage)
        for parent in ps:
            previous=None
            for ident in parent['episode_ids']:
                gap=next((g for g in parent['segments'] if g['kind']=='lifted' and g['from_episode']==previous and g['to_episode']==ident),None);linear.append((parent,rows[ident],gap));previous=ident
        lim=settings['ink_distance_limit_mm' if medium=='ink' else 'color_distance_limit_mm'];clim=settings['ink_contact_limit' if medium=='ink' else 'color_contact_limit'];seenparents=set();previousdrawparent=None
        # Atomic IDs are contiguous execution sources. Known upcoming source
        # budgets allow preemptive service without splitting a wet trajectory.
        for atomic,items in itertools.groupby(linear,key=lambda item:item[1]['atomic_source_id']):
            unit=list(items);slots={r['material'] for _,r,_ in unit};assert len(slots)==1;slot=next(iter(slots));unitlength=sum(r['length_mm'] for _,r,_ in unit);unitcontacts=len(unit);reasons=[]
            if loaded is None:reasons=['initial_load']
            elif loaded!=slot:reasons=['material_change']
            elif clean:reasons=['clean_brush_requires_load']
            elif distance>=lim-1e-8 or contacts>=clim:reasons=['distance_limit' if distance>=lim-1e-8 else 'contact_limit']
            elif distance>0 and (distance+unitlength>lim+1e-8 or contacts+unitcontacts>clim):reasons=['preemptive_atomic_boundary']
            wash=False;wash_source=None
            if reasons:
                if loaded is not None and loaded!=slot:
                    wash=True
                    if clean:wash_source='interstage_complete_cleanup'
                    else:operations+=change_wash(b);wash_source='actual_material_change_full_10s_one_purge'
                op=quick_load(b,slot,medium);operations.append(op);loads.append(dict(**op,stage=stage,reasons=reasons,previous_material=loaded,previous_distance_mm=distance,previous_contacts=contacts,both_counters_reset=True,wash_performed=wash,wash_source=wash_source,atomic_source=atomic));loaded=slot;clean=False;distance=0.;contacts=0
            for ui,(parent,r,gap) in enumerate(unit):
                if parent['id'] not in seenparents:b.marker('parent_begin',parent['id']);seenparents.add(parent['id'])
                if reasons and ui==0:
                    if gap is not None:service.append(dict(parent_id=parent['id'],before_episode=r['id'],at_valid_released_gap=True))
                    gap=None
                if previousdrawparent!=parent['id']:gap=None
                before=dict(distance_mm=distance,contacts=contacts);first=len(b.commands);draw_episode(b,r,gap);distance+=r['length_mm'];contacts+=1
                events.append(dict(stage=stage,medium=medium,family=r['family'],parent_id=parent['id'],episode_id=r['id'],atomic_source_id=atomic,source_ids=r['members'],material=slot,length_mm=r['length_mm'],before=before,after=dict(distance_mm=distance,contacts=contacts),distance_limit_mm=lim,contact_limit=clim,distance_overrun_mm=max(0,distance-lim),contact_overrun=max(0,contacts-clim),atomic_unit_length_mm=unitlength,atomic_unit_contacts=unitcontacts,first_command=first,last_command=len(b.commands)-1,continued_at_Z15=gap is not None));previousdrawparent=parent['id']
        b.marker('material_stage_complete',stage);stage_audit.append(dict(stage=stage,first_command=stagefirst,last_command=len(b.commands)-1,parents=[p['id'] for p in ps],episode_order=[r['id'] for _,r,_ in linear]));selection.extend(r['id'] for _,r,_ in linear)
        if si<len(stages)-1:
            nextstage=stages[si+1][0];seconds=settings['LIGHT_to_MEDIUM_wait_seconds' if stage=='LIGHT_INK' else 'MEDIUM_to_COLOR_wait_seconds'];transitions.append(interstage(b,stage,nextstage,seconds));clean=True
    cleanup=terminal(b)
    return b.commands,dict(loads=loads,operations=operations,events=events,service_breaks=service,interstage_transitions=transitions,stages=stage_audit,terminal=cleanup,expected_episode_order=selection,policy='Actual wet episodes; complete atomic source units; preemptive service when next complete unit cannot fit; unavoidable atomic overruns reported; no same-material washing')

def validate(commands,air,rows,material,p):
    from verify_enhanced import validate
    return validate(commands,air,rows,material,p)

def emit(label,panel,mode):
    from checkpoint_cleaning import config
    if not config()['production_regeneration_enabled']:raise RuntimeError('Seasonal artistic review checkpoint: production export disabled.')
    settings=read(PACKAGE_ROOT/'inputs/execution_settings.json');parents,rows=select(panel);p=profile('color' if mode=='COLOR' else 'ink' if mode!='INTEGRATED' else 'mixed');name=read(ROOT/'inputs/pair_policy.json').get('filename_prefix','Datascape_Exhibition_v03')+f'_{label}_{mode}';cmd,mat=build(parents,rows,mode,p,settings)
    policy=read(ROOT/'inputs/pair_policy.json');header_proposal='; UNAPPROVED PALETTE PROPOSAL: original SKY_TARGET has no physical slot; candidate executes it with existing A3. Review separate proposal before wet use.\n' if policy.get('SKY_TARGET_execution_proposal') else '';refonly=policy['season']=='spring' and label!='P1';header='; OPERATOR-APPROVED WASHING PROFILE. ARTWORK ACCEPTANCE IS SOURCE-REVISION SPECIFIC.\n; '+('SPRING REFERENCE ONLY: P2 already produced; avoid unintended reprinting.\n; ' if refonly else '')+'LIGHT WELL_1 -> complete wash/wipe -> parked configurable wait -> MEDIUM WELL_2 inclD -> wash/wipe/wait -> COLOR.\n; Reload INK1200mm OR20 real contacts; COLOR600mm OR15; no same-material wash.\n; Paper Z10; INK cap6/COLOR cap4. Backend-only revision: all original drawing geometry and pressure preserved.\n; StartG54 0,900,35; machineY=900-artworkY; final park800,800,35.\n; Washing XY/Z/feed/duration approved by operator measurements. Numerical verification is separately recorded.\n'
    plan=dict(name=name,settings_sha256=sha(PACKAGE_ROOT/'inputs/execution_settings.json'),pressure_rows_sha256=sha(ROOT/'prepared/pressure_rows.json.gz'),parent_source_sha256=sha(ROOT/'prepared/parents.json.gz'),panel=panel,mode=mode,reference_only=refonly)
    header+='; V04: water X825..855 Y45 Z18 F1200 / 10s; one purge; PURGE contact Z4.5, approach Z6.5. AIR checked internally only.\n'
    text=header_proposal+header+_serialize(cmd,p,digest(plan),name,'SUPERVISED_PROVISIONAL')
    out=ROOT/'programs';out.mkdir(parents=True,exist_ok=True);wet=out/(name+'.gcode');wet.write_text(text)
    decoded=decode(text,cmd,p);aircmd=ref.flatten_air(cmd,p)
    airtext=header+_serialize(aircmd,p,digest(plan),name+'_INTERNAL_CHECK','NUMERIC_CHECK')
    air=decode(airtext,aircmd,p,True);rb=validate(decoded,air,rows,mat,p);rt=model(decoded,p)
    audit=ROOT/'audits/jobs';audit.mkdir(parents=True,exist_ok=True);save(audit/(name+'.commands.json.gz'),[asdict(c) for c in cmd]);save(audit/(name+'.material.json.gz'),mat);save(audit/(name+'.schedule.json.gz'),dict(**plan,episode_order=mat['expected_episode_order'],stages=mat['stages']));save(audit/(name+'.readback.json'),rb);save(audit/(name+'.runtime.json'),dict(wet=rt))
    summary=dict(name=name,label=label,panel=panel,mode=mode,reference_only=refonly,wet_program=wet.relative_to(ROOT).as_posix(),wet_sha256=sha(wet),contacts=len(mat['events']),wet_length_mm=sum(e['length_mm'] for e in mat['events']),loads=len(mat['loads']),same_material_reloads=sum(l['previous_material']==l['slot'] for l in mat['loads']),material_changes=sum(l['wash_performed'] for l in mat['loads']),material_sequence=[l['slot'] for i,l in enumerate(mat['loads']) if i==0 or mat['loads'][i-1]['slot']!=l['slot']],maximum_contact_overrun=max(e['contact_overrun'] for e in mat['events']),maximum_distance_overrun_mm=max(e['distance_overrun_mm'] for e in mat['events']),added_dwell_seconds=sum(t['drying_wait_seconds'] for t in mat['interstage_transitions']),runtime_minutes={k:v['acceleration_sensitive_seconds']/60 for k,v in rt['models'].items()},readback_passed=True,artistically_approved=policy['season']=='spring',supervised_physical_qualification_pending=True)
    sf=ROOT/'audits/program_summary.json';ss=read(sf) if sf.exists() else {};ss[name]=summary;save(sf,ss);print(name,round(summary['runtime_minutes']['X1500_Y1500'],2),'min',summary['contacts'],'contacts',summary['loads'],'loads',flush=True)

def main():
    policy=read(ROOT/'inputs/pair_policy.json');pair=''.join(policy['panels']);labels=[(policy['panels'][0],0),(pair,None),(policy['panels'][1],1)]
    for label,panel in labels:
        for mode in ['INTEGRATED']:emit(label,panel,mode)

if __name__=='__main__':main()
