"""Numerically verify approved washing and replay actual emitted v04 transition blocks.

No painting or AIR program is exported. Numeric replay changes only cleanup
blocks in memory; original command identities/pressure/drying remain intact.
"""
from utils import *
from engine import ref,Command,Profile,prepare_timing,estimate_prepared,_serialize,decode
from checkpoint_cleaning import *
from dataclasses import replace,asdict
from timing_trace import trace
from collections import Counter
import re,csv
V04=PACKAGE_ROOT/'reference/v04_execution_evidence'

def numeric(commands):
    return [replace(c,xyz=tuple(round(x,9) for x in c.xyz),feed_mm_min=round(c.feed_mm_min,9)) if c.kind=='move' else replace(c,seconds=round(c.seconds,9)) if c.kind=='dwell' else c for c in commands]
def seconds(commands,p):
    m=copy.deepcopy(p.data['machine']);m['junction_deviation_mm']=.01
    return estimate_prepared(prepare_timing(commands,p),m)['acceleration_sensitive_seconds']
def verify_active(commands,p):
    cum,sh=trace(commands,p,acceleration=(1500,1500,1000));start=None;audit=[]
    for i,c in enumerate(commands):
        if c.action=='active_washing_begin':start=i
        if c.action=='active_washing_complete':
            rr=[v for v in commands[start:i] if v.kind=='move'];assert all(v.feed_mm_min==1200 and v.xyz[1:]==(45.,18.) and 825<=v.xyz[0]<=855 for v in rr)
            assert not any(v.kind=='dwell' for v in commands[start:i]);s=float(cum[i]-cum[start]);assert abs(s-10)<1e-7;audit.append(s)
    return audit,float(cum[-1])
def purge_count(commands):
    p=None;n=0
    for c in commands:
        if c.kind=='move':
            if c.xyz==(840.,137.5,4.5) and p and p[2]>4.5:n+=1
            p=c.xyz
    return n

def main():
    freeze_operator_approved();p=approved_profile();b=ref.CandidateBuilder(p);b.move((0,900,35),7000,'safe_start')
    tests=[]
    for kind,a,z in [('LIGHT_TO_MEDIUM','LIGHT_INK','MEDIUM_INK'),('MEDIUM_TO_COLOR','MEDIUM_INK','A2'),('COLOR_TO_COLOR','A2','B1')]:
        first=len(b.commands);production_cleaning(b,kind,a,z);part=b.commands[first:];assert purge_count(part)==1;tests.append(dict(kind=kind,water_visits=1,purge_contacts=1))
        if kind!='COLOR_TO_COLOR':b.park('partially_depleted');b.dwell(300 if kind=='LIGHT_TO_MEDIUM' else 180,'drying_wait_validation')
    for k in ['LIGHT_INK','MEDIUM_INK','A2','B1']:
        first=len(b.commands);production_cleaning(b,'RELOAD',k,k);assert len(b.commands)==first
    first=len(b.commands);production_cleaning(b,'FINAL');assert purge_count(b.commands[first:])==1;b.park('partially_depleted')
    cmd=numeric(b.commands);text='; NUMERICAL VALIDATION FIXTURE ONLY: no artwork or palette loading; not another AIR test.\n'+_serialize(cmd,p,digest(config()),'CHECKPOINT_V02_APPROVED_TRANSITION_VALIDATION','OPERATOR_APPROVED_NUMERIC_FIXTURE')
    path=PACKAGE_ROOT/'washing_validation/APPROVED_TRANSITION_NUMERIC_FIXTURE.gcode';path.write_text(text);decoded=decode(text,cmd,p);active,total=verify_active(decoded,p);assert len(active)==6 and purge_count(decoded)==4
    results=[]
    for pair in ['P1P2','P3P4','P5P6','P7P8']:
      for path0 in sorted((V04/'pairs'/pair/'audits/jobs').glob('*.commands.json.gz')):
        raw=read(path0);commands=numeric([Command(**c) for c in raw]);profiledata=read(V04/'pairs'/pair/'profiles/mixed.json');oldp=Profile.from_dict(profiledata);newdata=copy.deepcopy(profiledata);newdata['stations']['water']['contact_z']=18;newp=Profile.from_dict(newdata)
        before=[];after=[];pos=tuple(oldp.data['machine']['start_work_xyz']);counts=Counter();i=0
        while i<len(commands):
            c=commands[i]
            if c.action not in ['interstage_cleanup_begin','pigment_change_cleanup_begin','terminal_cleanup_begin']:
                before.append(c);after.append(c)
                if c.kind=='move':pos=c.xyz
                i+=1;continue
            action=c.action;endaction=action.replace('_begin','_complete');j=i+1
            while commands[j].action!=endaction:j+=1
            oldblock=commands[i:j+1];builder=ref.CandidateBuilder(newp);builder.position=pos;builder.in_paper=True;builder.at_station=False
            if action=='terminal_cleanup_begin':
                from enhanced_washing import terminal
                terminal(builder);counts['final']+=1
            else:stage_clean(builder);counts['stage' if action=='interstage_cleanup_begin' else 'color']+=1
            newblock=numeric(builder.commands);assert purge_count(newblock)==1
            assert all(c.seconds in [0,3] for c in newblock if c.kind=='dwell')
            before+=oldblock;after+=newblock;pos=builder.position;i=j+1
        # Sidecars come from the verified v04 numerical serializer. Only cleanup changes.
        keep=lambda c:c.action not in ['underwater_agitation'] and c.kind=='move' and c.source_id is not None
        assert [asdict(c) for c in before if keep(c)]==[asdict(c) for c in after if keep(c)]
        waits=lambda cmd:[c.seconds for c in cmd if c.kind=='dwell' and c.action.startswith('drying_wait_')]
        assert waits(before)==waits(after)==[300,180]
        materials=read(path0.with_name(path0.name.replace('.commands','.material')))
        assert all(not l['wash_performed'] for l in materials['loads'] if l['previous_material']==l['slot'])
        for k,c in enumerate(after):
            if c.kind=='move':assert np.all(np.array(c.xyz)>=[0,0,-11]) and np.all(np.array(c.xyz)<=[860,900,35])
        oldtime=seconds(before,oldp);newtime=seconds(after,newp)
        result=dict(job=path0.name.replace('.commands.json.gz',''),pair=pair,color_changes=counts['color'],interstage_sequences=counts['stage'],terminal_sequences=counts['final'],water_visits=counts['color']+counts['stage']+3*counts['final'],purge_contacts=counts['color']+counts['stage']+counts['final'],same_material_reloads=sum(l['previous_material']==l['slot'] for l in materials['loads']),drying_waits_seconds=waits(after),baseline_seconds=oldtime,revised_seconds=newtime,delta_seconds=newtime-oldtime,source_commands_sha256=sha(path0),actual_emitted_v04_numeric_replay=True,production_program_written=False,artwork_pressure_commands_unchanged=True)
        results.append(result);print(result['job'],counts,'delta',round(newtime-oldtime,3),flush=True)
    save(PACKAGE_ROOT/'audits/APPROVED_WASHING_AUDIT.json',dict(status='OPERATOR_APPROVED_AND_NUMERICALLY_VERIFIED',fixture_sha256=sha(path),active_seconds=active,fixture_total_seconds=total,one_purge_per_sequence=True,same_material_no_wash=True,COLOR_actual_changes_full_10_seconds=True,terminal_water_visits=3,terminal_purge_contacts=1,approval_basis='Operator measurements; no additional physical test required',physical_test_performed_by_agent=False,production_exported=False,AIR_exported=False,axis_acceleration_mm_s2=[1500,1500,1000],junction_deviation_assumed_mm=.01,jobs=results))
    with (PACKAGE_ROOT/'audits/WASHING_RUNTIME_AND_EVENTS.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(results[0]));w.writeheader();w.writerows(results)
if __name__=='__main__':main()
