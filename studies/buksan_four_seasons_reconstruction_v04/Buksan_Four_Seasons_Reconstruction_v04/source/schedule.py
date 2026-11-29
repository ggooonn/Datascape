"""Four visual INK phases with spatial jumps and deterministic approximate metrics."""
from collections import defaultdict
import math

import numpy as np
from shapely.geometry import LineString, box
from shapely.strtree import STRtree

from scene import FRAME, clip_row, length, resample


def nearby_graph(paths):
    lines=[LineString(r["xy"]) for r in paths]
    pairs=STRtree(lines).query(lines,predicate="dwithin",distance=2.25)
    lookup=defaultdict(set)
    for i,j in zip(*pairs):
        if i>=j:
            continue
        a,b=lines[i],lines[j]
        if a.intersection(b.buffer(2.25,quad_segs=3)).length < min(4.8,a.length*.54,b.length*.54):
            continue
        lookup[int(i)].add(int(j))
        lookup[int(j)].add(int(i))
    return lookup


def adjacent_conflicts(order, lookup):
    return sum(b in lookup[a] for a,b in zip(order,order[1:]))


def disjoint_passes(paths):
    """Consecutive y bands preserve a descending tendency. Inside each band skip close lines."""
    coords=np.asarray([np.mean(r["xy"],axis=0) for r in paths])
    closest=nearby_graph(paths)
    natural=sorted(range(len(paths)),key=lambda i:(coords[i,1],coords[i,0],paths[i]["id"]))
    split=[[],[]]
    indexed={}
    for i in natural:
        weights=[0,0]
        for other in closest[i]:
            if other in indexed:
                weights[indexed[other]]+=1
        side=int(weights[0]>weights[1])
        if weights[0]==weights[1]:
            side=int(len(split[0])>len(split[1]))
        indexed[i]=side
        split[side].append(i)
    scheduled=[]
    travel=0.
    for stage, items in enumerate(split):
        order=[]
        bins=defaultdict(list)
        band_mm=40.
        for i in items:
            bins[int(coords[i,1]//band_mm)].append(i)
        for n,inds in sorted(bins.items()):
            inds.sort(key=lambda i:(int(coords[i,0]//44) if n%2==0 else -int(coords[i,0]//44),
                                    coords[i,1],paths[i]["id"]))
            while inds:
                if not order:
                    order.append(inds.pop(0))
                    continue
                prev=order[-1]
                vicinity=closest[prev]
                target=next((j for j,k in enumerate(inds[:16]) if k not in vicinity),0)
                order.append(inds.pop(target))
        travel+=sum(float(np.linalg.norm(paths[a]["xy"][-1]-paths[b]["xy"][0])) for a,b in zip(order,order[1:]))
        scheduled.append(order)
    return scheduled, {
        "top_down_adjacent_close_pairs":adjacent_conflicts(natural,closest),
        "scheduled_within_pass_adjacent_close_pairs":sum(adjacent_conflicts(o,closest) for o in scheduled),
        "original_comparisons":max(0,len(natural)-1),
        "scheduled_comparisons":sum(max(0,len(o)-1) for o in scheduled),
        "penup_within_pass_chord_mm":round(travel,2)
    }


def schedule(rows):
    ink=[r for r in rows if r["medium"]=="ink"]
    audit={}
    for offset,mat in ((1,"LIGHT_INK"),(3,"MEDIUM_INK")):
        paths=[r for r in ink if r["material"]==mat]
        stages,checks=disjoint_passes(paths)
        audit[mat]=checks
        for n,each in enumerate(stages,offset):
            for rank,index in enumerate(each):
                paths[index]["ink_phase"]=n
                paths[index]["phase_order"]=rank
    for p in rows:
        if p["medium"]=="color":
            p["ink_phase"]=0
    return audit


def pane(rows, side):
    left,right=side*300,(side+1)*300
    # A seam-coincident path belongs to the right panel only.
    selected=[]
    mask=box(left,0,right,900)
    for p in rows:
        mi,ma=p["xy"][:,0].min(),p["xy"][:,0].max()
        if ma<left or mi>right or side==0 and mi==ma==right:
            continue
        selected.extend(clip_row(p,mask,.001,"panel",inside=True))
    return selected


def density(rows, side):
    grid=np.zeros((45,15))
    for p in rows:
        if p["medium"]!="ink":
            continue
        q=resample(p["xy"],2.)
        mid=(q[:-1]+q[1:])*.5
        dl=np.linalg.norm(np.diff(q,axis=0),axis=1)
        ij=((mid-[300*side,0.])/20).astype(int)
        ij=np.clip(ij,[0,0],[14,44])
        np.add.at(grid,(ij[:,1],ij[:,0]),dl)
    return grid


def metrics(rows,side):
    data={}
    for medium in ("ink","color"):
        p=[r for r in rows if r["medium"]==medium]
        lengths=np.array([length(r["xy"]) for r in p])
        mm=float(lengths.sum())
        materials={}
        for key in sorted({r["material"] if medium=="ink" else r["color_role"] for r in p}):
            role=[r for r in p if (r["material"] if medium=="ink" else r["color_role"])==key]
            materials[key]={"paths":len(role),"mm":round(sum(length(r["xy"]) for r in role),2)}
        data[medium]=dict(paths=len(p),stroke_mm=round(mm,2),short_under_6mm=int(np.sum(lengths<6.)),
                          counts_and_lengths=materials)
        if medium=="ink" and lengths.size:
            comp=float(np.average([np.average((q["compression_mm"][:-1]+q["compression_mm"][1:])*.5,
                            weights=np.maximum(1e-9,np.linalg.norm(np.diff(q["xy"],axis=0),axis=1))) for q in p],
                            weights=lengths))
            data[medium]["mean_provisional_compression_mm"]=round(comp,3)
    data["plotting_proxy"]={
        "draw_only_min_at_6000":round((data["ink"]["stroke_mm"]+data["color"]["stroke_mm"])/6000,2),
        "ink_load_floor_1200_or_20":max(math.ceil(data["ink"]["paths"]/20),math.ceil(data["ink"]["stroke_mm"]/1200)),
        "color_load_floor_600_or_15":max(math.ceil(data["color"]["paths"]/15),math.ceil(data["color"]["stroke_mm"]/600)),
    }
    grid=density(rows,side)
    data["ink_grid_20mm"]={
        "nonempty_cells":int((grid>5).sum()),
        "median_active_mm":round(float(np.median(grid[grid>5])),2),
        "p90_active_mm":round(float(np.percentile(grid[grid>5],90)),2),
        "peak_mm":round(float(grid.max()),2)
    }
    data["new_ink_phase_counts"]={str(i):sum(r.get("ink_phase")==i for r in rows) for i in (1,2,3,4)}
    return data,grid
