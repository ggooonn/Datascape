from run import *
from collections import Counter,defaultdict
from shapely.geometry import LineString
from shapely.ops import unary_union
from shapely import STRtree
from datascape.gcode.models import Point,Stroke,Panel
from datascape.gcode.clipping import clip_stroke
from datascape.gcode.motion import Fragment
def make_units(records,medium,panel):
    picked=[r for r in records if r['medium']==medium];units=[];bykey={};original={}
    for r in picked:
        points=tuple(Point(float(x),float(y),float(p)) for (x,y),p in zip(r['source']['xy_mm'],r['pressure']))
        source=Stroke(r['id'],points,str(r['source'].get('layer',r['source'].get('source_family','unknown'))),
            'INK' if medium=='ink' else r['material'],medium,order_group=r['phase'],sequence=r['sequence'],reorderable=False,reversible=False,
            pressure_sidecar_sha256=r['pressure_provenance'].get('pressure_sidecar_sha256'))
        original[source.stroke_id]=source
        if panel is None:parts=(source,)
        else:parts=clip_stroke(source,Panel('ODD' if panel==0 else 'EVEN',panel*300,(panel+1)*300,excluded_boundary_x=300 if panel else None))
        fragments=[Fragment(s,'PAIR' if panel is None else 'ODD' if panel==0 else 'EVEN','SEASONAL_PAIR_G54',tuple((p.x,900-p.y) for p in s.points)) for s in parts]
        if not fragments:continue
        key=(r['phase'],r['material'],r['atomic_source_id'])
        if key not in bykey:
            bykey[key]=len(units);units.append(dict(id='atomic/'+digest(key)[:24],key=list(key),phase=r['phase'],rank=r['sequence'],
                physical_slot=r['material'],fragments=[],record_ids=[],source_records=[],length_mm=0.,dose_factor=1.))
        u=units[bykey[key]];u['fragments']+=fragments;u['record_ids'].append(r['id']);u['source_records'].append(r)
        u['length_mm']+=sum(length(f.work_xy) for f in fragments)
    return units,original

def constraints(units,medium):
    shapes=[]
    for u in units:
        widths={r['id']:max(r['source'].get('width_profile_mm',[r['source'].get('width_mm',.4)])) for r in u['source_records']}
        shapes.append(unary_union([LineString(f.work_xy).buffer(widths[f.stroke.origin_id]/2+.25,quad_segs=4) for f in u['fragments']]))
    edges=set();pair_count=0;incidental=[]
    for phase in sorted({u['phase'] for u in units}):
        members=[i for i,u in enumerate(units) if u['phase']==phase]
        local=[shapes[i] for i in members]
        if local:
            pairs=STRtree(local).query(local,predicate='intersects')
            for a,b in pairs.T:
                if a>=b:continue
                i,j=members[int(a)],members[int(b)]
                if units[i]['rank']>units[j]['rank']:i,j=j,i
                pair_count+=1
                if medium=='color' and units[i]['physical_slot']!=units[j]['physical_slot']:
                    # Same-layer stochastic field order is not a declared physical precedence.
                    # Preserve all role/layer barriers; report this material-order interpretation.
                    incidental.append((i,j))
                else:edges.add((i,j))
        last={}
        for i in sorted(members,key=lambda i:units[i]['rank']):
            u=units[i];r=u['source_records'][0]['source'];owner=r.get('group_id') or r.get('owner_id') or u['id']
            key=(owner,u['physical_slot'])
            if key in last:edges.add((last[key],i))
            last[key]=i
    return sorted(edges),dict(same_layer_cross_pigment_proxy_pairs=incidental,overlap_proxy_edges=pair_count,protected_edges=len(edges),guard_mm=.25,
        guard_status='Authored width proxy, not measured wet-brush spread',phase_barriers='Retain inherited/new and source layer phases')

def schedule(units,edges,medium):
    outgoing=defaultdict(list);degree=[0]*len(units)
    for a,b in edges:outgoing[a].append(b);degree[b]+=1
    palette=read(ROOT/'inputs/palette.spring_v13.json')['slots'];policy=read(ROOT/'inputs/policy.PR45.json')
    preferred=['LIGHT_INK','DARK_INK'] if medium=='ink' else policy['physical_slot_order']
    def brightness(slot):
        h=palette[slot]['preview_hex'].lstrip('#');rgb=[int(h[i:i+2],16)/255 for i in [0,2,4]]
        return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2]
    extra=sorted({u['physical_slot'] for u in units}-set(preferred),key=lambda s:(-brightness(s),s)) if medium=='color' else []
    priority={s:i for i,s in enumerate(preferred+extra)}
    ready={i for i,d in enumerate(degree) if not d};done=[];current=None
    for phase in sorted({u['phase'] for u in units}):
        todo={i for i,u in enumerate(units) if u['phase']==phase}
        while todo:
            available=ready&todo
            if not available:raise ValueError('Protected source dependencies are cyclic or cross an unfinished phase')
            same={i for i in available if units[i]['physical_slot']==current}
            i=min(same or available,key=lambda i:(0 if same else priority[units[i]['physical_slot']],units[i]['rank'],units[i]['id']))
            current=units[i]['physical_slot'];done.append(i);ready.remove(i);todo.remove(i)
            for j in outgoing[i]:
                degree[j]-=1
                if not degree[j]:ready.add(j)
    rank={i:k for k,i in enumerate(done)};assert len(done)==len(units) and all(rank[a]<rank[b] for a,b in edges)
    return done,dict(material_preference=preferred+extra,all_protected_edges_preserved=True,global_source_order_preserved=False,
        ordering_policy='Strict inherited/new layer phases, source atomicity and direction, within-material/owner order. Ink protects local overlap order. Color batches same-layer pigments; differing preview overlap order explicitly audited')
