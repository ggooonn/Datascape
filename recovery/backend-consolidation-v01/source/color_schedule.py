"""Batch pigments only across noninteracting sources; retain conservative overlap order."""
from collections import defaultdict,Counter
from shapely.geometry import LineString
from shapely.ops import unary_union
from shapely.strtree import STRtree
from utils import *

def runs(ps):
    counts=[];last=None
    for p in ps:
        if p['material']!=last:counts.append(0);last=p['material']
        counts[-1]+=len(p['episode_ids'])
    return dict(material_runs=len(counts),runs_with_1_to_3_contacts=sum(x<=3 for x in counts),contacts_per_run=counts)

def schedule(ps):
    if read(ROOT/'inputs/pair_policy.json')['season']=='spring':return ps
    rows=read(ROOT/'prepared/pressure_rows.json.gz');byid={r['id']:r for r in rows};byparent=defaultdict(list)
    for r in rows:byparent[r['parent_id']].append(r)
    geometry=[]
    for p in ps:
        rr=[byid[i] for i in p['episode_ids'] if i in byid] or byparent[p['id']]
        geometry.append(unary_union([LineString(r['xy']) for r in rr]).buffer(3.0))
    tree=STRtree(geometry);out=[set() for _ in ps];indegree=[0]*len(ps);edges=[]
    for i,g in enumerate(geometry):
        for j in tree.query(g,predicate='intersects'):
            j=int(j)
            if j>i and ps[j]['material']!=ps[i]['material']:
                out[i].add(j);indegree[j]+=1;edges.append([i,j])
    import heapq
    slots=sorted({p['material'] for p in ps});rankings=[]
    for order in [slots,list(reversed(slots))]:
        for k in range(len(order)):rankings.append(order[k:]+order[:k])
    def trial(priority):
        degree=indegree.copy();heaps={slot:[] for slot in slots};available=set();weights=defaultdict(float);result=[];current=None
        def push(i):
            slot=ps[i]['material'];heapq.heappush(heaps[slot],i);available.add(slot);weights[slot]+=ps[i]['wet_length_mm']
        for i,n in enumerate(degree):
            if n==0:push(i)
        pr={v:i for i,v in enumerate(priority)} if priority else None
        while available:
            if current not in available:current=min(available,key=(lambda slot:pr[slot]) if pr else (lambda slot:(-weights[slot],slot)))
            i=heapq.heappop(heaps[current]);weights[current]-=ps[i]['wet_length_mm'];result.append(i)
            if not heaps[current]:available.remove(current)
            for j in out[i]:
                degree[j]-=1
                if degree[j]==0:push(j)
        assert len(result)==len(ps)
        return result
    candidates=[list(range(len(ps))),trial(None)]+[trial(order) for order in rankings]
    def score(indices):
        result=runs([ps[i] for i in indices]);return result['material_runs'],result['runs_with_1_to_3_contacts']
    indices=min(candidates,key=score);optimized=[ps[i] for i in indices]
    rank={v:i for i,v in enumerate(indices)};assert all(rank[a]<rank[b] for a,b in edges)
    audit=dict(algorithm='Stable material-priority topological schedule',overlap_proxy_buffer_mm=3.0,buffer_is_not_measured_wet_footprint=True,overlap_order_edges=len(edges),before=runs(ps),after=runs(optimized),input_parent_ids=[p['id'] for p in ps],output_parent_ids=[p['id'] for p in optimized],edges=edges,all_dependencies_preserved=True)
    save(ROOT/'audits'/('color_schedule_'+digest(audit['input_parent_ids'])[:12]+'.json'),audit)
    return optimized
