"""Recompose Buksan's banks around a bottom-open, unpainted water reserve."""
from collections import Counter
from dataclasses import replace
import json

import numpy as np
import shapely
from scipy.interpolate import PchipInterpolator
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union, substring

from catalog.canopy_area_v04 import regional_canopy, localize_color
from catalog.canopy_v03 import CanopyField
from catalog.color_v03 import vegetation_color
from catalog.geometry import curve, length, poly_parts, resample, rng, stroke
from catalog.ground_attachment_v07 import root_contacts, rock_contacts
from catalog.ground_enrichment_v08 import enrich
from catalog.refined_vegetation import specimen
from catalog.rock_families_v06 import family_member
from catalog.rock_overlap_v05 import compose
from catalog.vegetation import family_traits
from freeze_inputs import ROOT, SEASONS
from middle_ground import autumn_leaf_edges, terrain_slope, winter_twigs
from scene import ProjectedTerrain, clip_row, mixed, new_row, sample_field
from revision import field_sample

PLAN=json.loads((ROOT/"inputs/open_water.json").read_text())
SEED=PLAN["seed"]
SHORE=np.array(PLAN["shore"],float)
EDGE=PchipInterpolator(*SHORE.T)
VIEW=box(0,0,600,900)
WATER_SETBACK_MM=.55
AFFECTS={"summer":box(413,475,600,900),"autumn":box(0,450,600,900),"winter":box(0,443,600,900)}
MATERIAL_ROLES={"silhouette","rock_fracture","face_boundary","trunk","codominant","branch","winter_twig"}
CANOPY_ROLES={"canopy","canopy_area","canopy_color","vegetation_color","canopy_primary","canopy_glaze"}


def easing(x,a,b):
    u=np.clip((x-a)/(b-a),0.,1.)
    return u*u*(3-2*u)


def season_offset(season):
    return SEASONS.index(season)*600


def outline():
    x=np.linspace(SHORE[0,0],SHORE[-1,0],900)
    y=EDGE(x)
    return Polygon(np.r_[np.c_[x,y],[[x[-1],900],[x[0],900]]]).buffer(0)


def island():
    p=np.array(PLAN["island"],float)
    return Polygon(curve(np.r_[p,[p[0]]],bend=.61,step=1)).buffer(0)


def geometry(season):
    off=season_offset(season)
    surface=affinity.translate(outline(),-off).intersection(VIEW)
    land_island=affinity.translate(island(),-off).intersection(surface)
    open_water=surface.difference(land_island)
    return open_water, land_island


def geometry_parts(obj):
    if obj.geom_type=="LineString":
        return [obj]
    return [part for part in getattr(obj,"geoms",()) if part.geom_type=="LineString"]


def sea_palette(season,x,role):
    u=season_offset(season)+x
    if season in ("summer","autumn"):
        t=float(easing(u,1080,1340))
        if role in CANOPY_ROLES or role=="structural":
            return mixed("#6b8d77","#a47644",t)
        if role in ("accent","canopy_glaze"):
            return mixed("#a2ad73","#b08248",t)
        return mixed("#8ea299","#a2957b",t)
    if role in CANOPY_ROLES or role=="structural":
        return mixed("#7c8a7d","#6f8cb5",float(easing(u,1842,2220)))
    return mixed("#8f9698","#6e91bf" if role in ("mineral","ground")
                 else "#8679ae",float(easing(u,1826,2200)))


def painted(row,season):
    if row["medium"]!="color":
        return row
    x,y=row["xy"].mean(axis=0)
    if y<391 or season=="summer" and x<410:
        return row
    u=season_offset(season)+x
    role=row.get("color_role") or row["role"]
    if role=="base" and y<510:
        gain=.15
    elif row["origin"]=="reconstruction_v04":
        gain=.77 if role in ("mineral","structural","ground","accent") else .49
    else:
        gain=.52 if season=="winter" else .52*float(easing(u,1065,1200))
    a=sea_palette(season,float(x),role)
    return dict(row,color=mixed(row["color"],a,gain))


def plate_row(path,season,key,depth):
    out=new_row(path,season,key,depth)
    out["origin"]="reconstruction_v04"
    if out["medium"]=="ink":
        role=out["role"]
        emphasis=1.32 if role in MATERIAL_ROLES else 1.12
        if "canopy" in role and season in ("autumn","winter"):
            emphasis*=1.25 if season=="autumn" else 1.23
        fade=np.interp(depth,[510,1800],[1.01,.71])
        out["opacity"]=float(np.clip(out["opacity"]*emphasis*fade,0.,.87))
        out["widths"]*=emphasis*.95
        if role=="winter_twig":
            out["opacity"]=max(out["opacity"],.46*fade)
        if role in ("bank_contour","terrain_fold"):
            out.update(family="A_fine",opacity=.38*fade)
            out["widths"]*=.82
        out["ink_phase"]=3 if out["material"]=="MEDIUM_INK" else 1
    else:
        role=out["role"]
        out["opacity"]*=1.18 if season=="winter" else 1.09
        if role in ("ground","root_ground_band","rock_ground_band"):
            out["widths"]*=1.09
    return painted(out,season)


def depth_at(fields, p):
    return float(np.clip(sample_field(fields["depth"],p)[0],140.,2200.))


def locate(spec,group,season,land,frame,fields,width=0):
    p=np.array(group["center"],float)+np.asarray(spec[:2])
    slope=np.clip(terrain_slope(frame,group["center"]),-.44,.44)
    p[1]+=.17*spec[0]*slope
    p[0]=np.clip(p[0],2.6,596.)
    if not group.get("islet"):
        gx=p[0]+season_offset(season)
        if SHORE[0,0]<gx<SHORE[-1,0]:
            # A small upward seat keeps the entire toe within the planned bank.
            setback=min(gx-SHORE[0,0],SHORE[-1,0]-gx)
            x=np.linspace(gx-min(setback,width*.37),gx+min(setback,width*.37),7)
            p[1]=min(p[1],float(EDGE(x).min())-min(8.,width*.16)-2.6)
    else:
        center=land.representative_point()
        if not land.covers(Point(p)):
            nearest=shapely.ops.nearest_points(land,Point(p))[0]
            p=np.array([nearest.x*.84+center.x*.16,nearest.y*.84+center.y*.16])
    assert land.buffer(.02).covers(Point(p)),(season,group["key"],spec,p)
    return p,depth_at(fields,p)


def rock_layout(season,groups,land,land_islet,frame,fields):
    out=[]
    for j,g in enumerate(groups):
        for i,values in enumerate(g["rocks"]):
            width,h,profile=values[2:]
            foot,d=locate(values,g,season,land_islet if g.get("islet") else land,frame,fields,width)
            key=f'{season}/v04/{g["key"]}/rock-{i:02}'
            ru=family_member(key,tuple(foot),width,0,profile,SEED+113*j+23*i,g["family"])
            bounds=ru.outline.bounds
            yy=np.clip(h/max(1.,bounds[3]-bounds[1]),.32,1.51)
            slope=np.clip(terrain_slope(frame,foot),-.46,.46)*.40
            def warp(q):
                data=np.asarray(q).copy()
                x=data[:,0]-foot[0]
                data[:,1]=foot[1]+(data[:,1]-foot[1])*yy+x*slope+1.7*np.sin(x/width*3.5)
                return data
            form=Polygon(warp(resample(ru.outline.exterior.coords,1.30))).buffer(0)
            if form.geom_type!="Polygon":
                form=max(form.geoms,key=lambda a:a.area)
            paths=[replace(p,xy=warp(p.xy).tolist()) for p in ru.paths]
            record=dict(ru.record,outline=list(form.exterior.coords),reference_projected_depth_m=d,
                         group=g["key"],height=float(yy*(bounds[3]-bounds[1])))
            out.append(replace(ru,record=record,paths=paths,outline=form))
    ordered=sorted(out,key=lambda h:(-h.record["reference_projected_depth_m"],h.record["base"][1],h.record["id"]))
    return [replace(k,depth=i) for i,k in enumerate(ordered)]


def winter_pad_marks(paths,owner,h,seed,season,pads):
    """Carry branch tips into sparse fascicles; keep a visible difference within the grove."""
    out=[]
    brush=rng(SEED,owner,seed)
    twigs=[p for p in paths if p.role in ("branch","secondary")]
    for j,s in enumerate(twigs[1::2]):
        out.extend(winter_twigs(s,owner,h,j))
    if season!="winter":
        return out
    for j,p in enumerate(pads[:12]):
        x,y,w,dep=p
        if j%4==2:
            continue
        pick=brush.uniform(4.5,7.1)
        span=min(w*.88,pick+.039*h)
        for i in range(5 if dep>3 else 3):
            q=np.array([[-1,-.15],[-.6,-.55],[-.22,-.78],[.25,-.67],[.8,-.26]])*[span,max(1.7,dep*.55)]
            q+=[x+brush.uniform(-1.8,1.8),y+1.8*i]
            s=stroke(f"{owner}/needle-cluster/{j}.{i}",q,"canopy_primary",owner,owner)
            out.append(s)
    return out


def groves(season,groups,objects,land,land_islet,frame,fields):
    rows=[]; centers=[]; pockets=[]
    for j,g in enumerate(groups):
        folks=[]; raw=[]; pads=[]
        for i,(x,y,h,family) in enumerate(g["trees"]):
            foot,d=locate((x,y),g,season,land_islet if g.get("islet") else land,frame,fields)
            owner=f'{season}/v04/{g["key"]}/tree-{i:02}'
            random=rng(SEED,owner)
            trait=family_traits(family,random)
            trait=replace(trait,crown=trait.crown*random.uniform(.85,1.18),lean=trait.lean*random.uniform(.81,1.16))
            lod="near" if h>=51 else "mid" if h>=27 else "far"
            observed=season
            if season=="winter" and family=="P":
                observed="autumn"
            paths,pp,rec=specimen(owner,family,h,foot,lod=lod,season=observed,
                     traits=trait,seed=SEED+j*517+i*41,seasonal=True,
                     sparse=.1 if season=="summer" else .21 if season=="autumn" else .31)
            if season=="autumn":
                paths.extend(autumn_leaf_edges(pp,rec,owner,season))
                paths.extend(autumn_leaf_edges(pp[2:7],rec,owner+"/inside",season))
                paths=[replace(p,owner=owner) for p in paths]
            if season=="winter":
                paths.extend(winter_pad_marks(paths,owner,h,j+i,season,pp))
            raw.extend(paths)
            pads.extend((*a,owner) for a in pp)
            folks.append(dict(rec,depth=d,group=g["key"]))
        if not folks:
            continue
        centers.extend(folks)
        key=f'{season}/v04/{g["key"]}'
        cf=CanopyField(pads,folks)
        ink,details=regional_canopy(key,raw,cf,SEED+j*99)
        all_color=localize_color(vegetation_color(key,cf,season,"near",SEED+j*121),cf,details["regions"])
        all_color.extend(p for p in raw if p.medium=="COLOR" and "leaf_tint" in p.id)
        near_depth={a["id"]:a["depth"] for a in folks}
        guess=float(np.median(list(near_depth.values())))
        masks={}
        for p in ink+all_color:
            depth=near_depth.get(p.owner,guess)
            # Nearby rocks define partial occlusion across a shared canopy.
            bucket=int(depth//24)
            if bucket not in masks:
                masks[bucket]=unary_union([r.outline for r in objects if r.record["reference_projected_depth_m"]<bucket*24+10])
            q=plate_row(p,season,g["key"],depth)
            rows.extend(clip_row(q,masks[bucket],3.0,"behind_rock"))
        crowns=[Polygon(v["outer"],v["holes"]) for v in details["regions"]]
        crowns.extend(affinity.scale(Point(x,y).buffer(1.,quad_segs=8),w*.64,h*.53) for x,y,w,h,_ in pads)
        pockets.extend(crowns)
    return rows,centers,unary_union(pockets)


def local_land_mask(groups):
    fields=[]
    for g in groups:
        if g.get("islet"):
            continue
        x,y=g["center"]
        footprint=Point(x,y-31).buffer(1.,quad_segs=18)
        fields.append(affinity.scale(footprint,g["spread"]*.85,62))
    return unary_union(fields)


def keep_old(row,season,water,crown,solids,replace_zone):
    if row["family"]=="water" or row["role"] in ("bank_stem","bank_leaf_color"):
        return []
    is_d=row["family"]=="D"
    if is_d:
        return clip_row(row,water,5.3,"openwater")
    is_object=row["family"] in {"tree","rock"} or row["role"] in ("root_ground_band","rock_ground_band")
    limits=water
    if is_object:
        limits=limits.union(replace_zone)
        if season!="summer":
            # Clear the v03 screen-space object layout under the rebuilt banks.
            limits=limits.union(box(0,514,600 if season=="autumn" else 537,887))
    else:
        limits=limits.union(solids.buffer(.50)).union(crown.buffer(-1.4))
    return clip_row(row,limits,4.40,"openwater")


def bench(season,groups,terrain,avoid):
    """Land hatching tied to a local shoulder, with grouped density and lost edges."""
    rows=[]
    for j,g in enumerate(groups):
        if g.get("islet"):
            continue
        cx,cy=g["center"]
        span=g["spread"]
        r=rng(SEED,season,g["key"],"land contours")
        if season=="summer":
            ys=sorted(r.uniform(-15,51,22))
        else:
            ys=sorted(np.r_[r.uniform(-56,19,28),r.uniform(13,96,33)])
        for i,v in enumerate(ys):
            sample_x=cx+r.uniform(-.47,.45)*span
            xhalf=span*r.uniform(.22,.62)*(1-.28*abs(v)/82.)
            xx=np.linspace(sample_x-xhalf,sample_x+xhalf,max(16,int(xhalf*1.3)))
            slope=np.clip(terrain_slope(terrain,(sample_x,cy+v)),-.65,.65)
            dx=xx-sample_x
            y=cy+v+slope*dx*.63+r.uniform(1.4,6.2)*np.cos(dx/xhalf*2)
            y+=3.5*np.sin(dx/xhalf*1.4)*np.sin(i*.48)
            q=np.c_[xx,y]
            d=float(np.clip(1000-7*v,200,1680))
            name=f'{season}/v04/{g["key"]}/land-contour-{i}'
            s=stroke(name,q,"bank_contour",g["key"],g["key"])
            a=plate_row(s,season,g["key"],d)
            a["opacity"]*=r.uniform(.61,1.15)
            a["widths"]*=np.maximum(.23,np.clip(np.sin(np.linspace(0,np.pi,len(q))),0,1)**.62)
            rows.extend(clip_row(a,avoid,8.7,"land_cluster"))
    return rows


def bank_edges(season,groups,solids,crown,land_islet):
    """Broken land-side contours with dark feet under the near arm of each headland."""
    off=season_offset(season)
    x_a=max(off,SHORE[0,0]); x_b=min(off+600,SHORE[-1,0])
    r=rng(SEED,season,"margin")
    h=6 if season=="summer" else 14
    anchors=np.linspace(x_a+9,x_b-9,h)
    paths=[]
    for i,c in enumerate(anchors):
        delta=r.uniform(-9,9); run=r.uniform(12,29)
        x=np.linspace(max(x_a,c+delta-run),min(x_b,c+delta+run),34)
        if len(x)<3 or x[-1]-x[0]<8:
            continue
        t=np.linspace(0,1,len(x))
        y=EDGE(x)-(1.7+(i%3)*2.2)-np.sin(np.pi*t)*r.uniform(1.3,5.0)
        q=np.c_[x-off,y]
        for j,pts in enumerate(poly_parts(LineString(q).difference(solids.union(crown.buffer(-.65))),7.)):
            key=f"{season}/v04/bank-lip/{i}.{j}"
            s=stroke(key,pts,"bank_contour",season,key,strong=i%3==0)
            w=plate_row(s,season,key,720)
            w["widths"]*=np.maximum(.17,np.sin(np.linspace(0,np.pi,len(pts)))**.81)
            w["opacity"]*=.58 if season=="summer" else .89
            paths.append(w)
    if not land_islet.is_empty:
        for i,p in enumerate(poly_parts(land_islet.boundary.intersection(box(0,832,600,856)),7.)):
            key=f"{season}/v04/islet-toe/{i}"
            q=plate_row(stroke(key,p,"bank_contour",season,key),season,key,600)
            q["opacity"]*=.70
            paths.append(q)
    return paths


def new_ridges(season,rows,support,land):
    if season=="summer":
        windows=[(469,419,52,34),(537,500,48,36)]
    elif season=="autumn":
        windows=[(62,400,57,41),(111,465,64,46),(171,509,53,32),
                 (347,447,51,36),(449,478,60,44),(523,458,64,52)]
    else:
        windows=[(67,415,61,42),(153,450,61,51),(238,405,53,49),
                 (352,488,56,42),(446,469,64,44),(531,535,55,52)]
    points=[LineString(r["xy"]) for r in rows if r["family"]=="D"]
    strokes=[]; used=set()
    for k,(x,y,w,h) in enumerate(windows):
        candidates=[]
        target=Point(x,y)
        win=box(x-w,y-h,x+w,y+h).intersection(land).difference(support.buffer(4.2))
        for r in rows:
            if r["family"]!="A" or r["medium"]!="ink" or r["id"] in used:
                continue
            a=r["xy"]
            if a[:,0].max()<x-w or a[:,0].min()>x+w or a[:,1].max()<y-h or a[:,1].min()>y+h:
                continue
            ln=LineString(a)
            for p in geometry_parts(ln.intersection(win)):
                if not 24<p.length:
                    continue
                l=p.interpolate(.5,normalized=True)
                if min((l.distance(t) for t in points),default=30.)<9.:
                    continue
                dx,dy=np.ptp(np.array(p.coords),axis=0)
                if dy<6.4 or dx<15:
                    continue
                score=.17*min(95,p.length)+.26*min(dy,25)-l.distance(target)*.24
                candidates.append((score,r["id"],p))
        if not candidates:
            continue
        _,parent,p=max(candidates,key=lambda q:(q[0],q[1]))
        used.add(parent); points.append(p)
        q=np.asarray(substring(p,max(0,p.length/2-37),min(p.length,p.length/2+37)).coords)
        q=resample(q,1.05)
        n=np.maximum(.1,np.sin(np.pi*np.linspace(0,1,len(q)))**1.2)
        name=f"{season}/v04/ridge-support/{k}"
        row=plate_row(stroke(name,q,"ridge_support_v04",season,parent,strong=True),season,parent,1380)
        row.update(family="D",widths=.71*n,opacity=.61 if season=="autumn" else .54)
        strokes.append(row)
    return strokes


def compose_pair(season,source):
    if season=="spring":
        return source, {}, (Polygon(),Polygon())
    g=PLAN["dry_sections"][season]
    water,land_islet=geometry(season)
    land=VIEW.difference(water).buffer(0)
    water_guard=water.buffer(WATER_SETBACK_MM)
    dry_interior=VIEW.difference(water_guard)
    frame=ProjectedTerrain(source,field_sample(season))
    fields=field_sample(season)
    rocks=rock_layout(season,g,land,land_islet,frame,fields)
    bodies=unary_union([a.outline for a in rocks])
    sr,_,logrock=compose(rocks)
    stems,root,crowns=groves(season,g,rocks,land,land_islet,frame,fields)
    foreground=local_land_mask(g).intersection(AFFECTS[season])
    result=[]; removed=Counter()
    for r in source:
        if season=="summer" and r["xy"][:,0].max()<410:
            result.append(r)
            continue
        parts=keep_old(r,season,water_guard,crowns,
                       bodies,foreground)
        removed[r["medium"]]+=length(r["xy"])-sum(length(a["xy"]) for a in parts)
        result.extend(painted(p,season) for p in parts)
    lookup={k.record["id"]:k for k in rocks}
    additions=[]
    for r in sr:
        record=lookup[r.owner].record
        additions.append(plate_row(r,season,record["group"],record["reference_projected_depth_m"]))
    additions+=stems
    additions+=bench(season,g,frame,bodies.union(crowns.buffer(-.65)).union(water))
    additions+=bank_edges(season,g,bodies,crowns,land_islet)
    contacts=root_contacts(root,bodies,frame)+rock_contacts(rocks,frame)
    prefix=f"{season}/v04/ground"
    dots,ground_log=enrich(prefix,contacts,frame,bodies.union(water),SEED,
                          "light" if season=="summer" else "checkpoint")
    for s in dots:
        d=depth_at(fields,np.mean(s.xy,axis=0))
        additions.append(plate_row(s,season,s.owner,d))
    ridge=new_ridges(season,result,bodies.union(crowns),land)
    ridge_parents={r["source"]:LineString(r["xy"]).buffer(.27) for r in ridge}
    trimmed=[]
    for r in result:
        rmask=ridge_parents.get(r["id"])
        trimmed.extend(clip_row(r,rmask,5.4,"ridge_replaced") if rmask is not None else [r])
    result=trimmed
    # Exact vector clipping on the bank side. No compositing mask enters the artwork renderer.
    for r in additions+ridge:
        if r["medium"]=="color":
            r["ink_phase"]=0
        result.extend(clip_row(r,dry_interior,3.0,"bank_cut",inside=True))
    stats=dict(rock=logrock,trees=root,ground=ground_log,
              discarded_length_mm={k:round(v,3) for k,v in removed.items()},
              reconstructed_groups=len(g),d_added=len(ridge),
              water_sq_mm=water.area,island_sq_mm=land_islet.area)
    return result,stats,(water,land_islet)
