"""Refine the v02 sequence by adjusting middle ground, ridge marks, and water."""
import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import substring, unary_union

from catalog.geometry import length, resample, rng
from catalog.ground_attachment_v07 import rock_contacts, root_contacts
from catalog.ground_enrichment_v08 import enrich
from freeze_inputs import ROOT
from middle_ground import PROFILE_FIELDS, ground_support, load_gzip, plant_groves, render_style, rock_members
from scene import (LIMIT, ProjectedTerrain, clip_row, mixed, new_row, sample_field, tone, visible_parts)
from water import PLAN, age, banks, domain, offset, section_water, shore_growth, surface


def baseline(season):
    path=ROOT/"reference"/season/f"{season}_full_pair.experimental.json.gz"
    d=load_gzip(path)
    for row in d["rows"]:
        for k in PROFILE_FIELDS:
            row[k]=np.asarray(row[k],dtype=float)
    return d


def paper_mask(season, shapes, rows, data, plant_logs):
    pool=section_water(season)
    historic=data["vegetation"]
    refs={}
    for r in rows:
        if r.get("family")=="tree" and r.get("owner") and r["role"] in ("trunk","trunk_axis"):
            q=r["xy"]
            p=q[np.argmax(q[:,1])]
            refs[r["owner"]]=(*p,32)
    for r in historic+plant_logs:
        refs[r["id"]]=(*r["base_xy"],r["height_mm"])
    # Fully submerged roots without an adjacent bank rock are suppressed;
    # shallow exposed roots make small intrusions into the bank.
    depth=pool.buffer(-10)
    bodies=unary_union(shapes)
    drowned=set()
    shelf=[]
    for k,(x,y,h) in refs.items():
        p=Point(x,y)
        if depth.covers(p) and bodies.distance(p)>8.5:
            drowned.add(k)
        elif pool.covers(p) and (bodies.distance(p)<7 or pool.boundary.distance(p)<6.5):
            shelf.append((x,y,h))
    return domain(pool,shapes,shelf),drowned


def soft_bands(rows):
    """Open two diagonal releases in the straight P3 belt and soften the remains."""
    pos = np.array([[72,471],[174,497],[265,475]])
    radius=np.array([[32,52],[34,53],[23,34]])
    out=[]; removed=0
    for r in rows:
        p=r["xy"]; mid=p.mean(axis=0)
        if mid[0]>313 or p[:,1].min()>566 or p[:,1].max()<403 or r["family"] in {"D","tree","rock","water"}:
            out.append(r)
            continue
        delta=np.diff(p,axis=0)
        norm=np.maximum(np.linalg.norm(delta,axis=1),1e-9)
        side=float(np.mean(np.abs(delta[:,0])/norm))
        if side<.70:
            out.append(r)
            continue
        random=rng(PLAN["seed"],r["id"],"mist spacing")
        if r["medium"]=="ink" and random.random()<.76:
            deformed=[]
            for i,(center,rad) in enumerate(zip(pos,radius)):
                dy=mid[1]-center[1]
                x=center[0]+.32*dy+8*np.sin(dy*.079+i*.51)+random.uniform(-7,7)
                spread=rad[0]*random.uniform(.30,.81)
                # Stroke-specific thresholds and an oblique shift soften the seams.
                shape=affinity.scale(Point(x,center[1]+random.uniform(-6,6)).buffer(1.,quad_segs=16),
                                     spread,rad[1]*random.uniform(.52,.94))
                deformed.append(shape)
            void=unary_union(deformed)
        else:
            void=Polygon()
        before=length(p)
        # Keep varying bank concentrations between the release areas, and keep mid/steep sides.
        parts=clip_row(r,void,4.8,"p3_mist")
        removed+=before-sum(length(q["xy"]) for q in parts)
        for q in parts:
            u=q["xy"]; x,y=u.T
            windows=[]
            for center,rad in zip(pos,radius):
                wx=(x-center[0]-.21*(y-center[1]))/rad[0]
                wy=(y-center[1])/rad[1]
                windows.append(np.exp(-.63*(wx*wx+wy*wy)))
            gap=np.max(windows,axis=0)*age(y,405,434)*(1-age(y,521,563))
            left=1-age(x,285,315)
            width=1-left*gap*(.67 if q["medium"]=="ink" else .40)
            if np.max(gap)<.025:
                out.append(q)
                continue
            out.append(dict(q,widths=q["widths"]*width,opacity=q["opacity"]*(1-.28*float(np.mean(gap)))))
    return out,round(removed,2)


def row_mix(row,season):
    if row["medium"]!="color" or row["family"]=="water":
        return row
    x,y=row["xy"].mean(axis=0); u=x+offset(season)
    role=row.get("color_role") or "base"
    if role not in ("base","structural","accent","mineral","ground"):
        role="structural"
    rgb=row["color"]
    g=0.
    if 1055<u<1370:
        t=float(age(u,1080,1340))
        scheme={
            "base":("#a5b6ad","#bfb197"),
            "ground":("#9dafa0","#bda684"),
            "structural":("#6f9180","#a98557"),
            "accent":("#aaa674","#ba8757"),
            "mineral":("#929e97","#b39e81"),
        }
        cool,warm=scheme[role]
        target=mixed(cool,warm,t)
        g=(.79 if role in ("structural","accent") else .71)*float(age(u,1055,1150)*(1-age(u,1278,1370)))
    elif season=="winter":
        k=float(age(u,1830,2220))
        if role=="structural":
            target=mixed("#979e95","#798f9d",k)
            g=.52*k
        elif role in ("mineral","ground","accent","base"):
            target=mixed("#a8aba5","#8193b9",k) if role!="accent" else mixed("#9ca5a2","#9691bf",k)
            g=(.86 if role in ("mineral","ground") else .71)*k*float(age(y,400,610))
    return dict(row,color=mixed(rgb,target,g)) if g>0 else row


def directional_geometry(row, lower_y, upper_y):
    q=row["xy"]
    mid=q.mean(axis=0)
    if row["family"]!="A" or row["medium"]!="ink" or not lower_y-70<mid[1]<upper_y+70:
        return None
    if length(q)<22:
        return None
    return LineString(q)


def d_ridges(season,original,land,water):
    """Promote selected mid/far A subarcs, leaving original D strokes intact."""
    taken=set(); replacements={}; created=[]
    DS=[LineString(r["xy"]) for r in original if r["family"]=="D"]
    for site,(x,y,w,h) in enumerate(PLAN["ridge_sites"][season]):
        region=box(x-w,y-h,x+w,y+h).difference(land.buffer(1.7)).difference(water.buffer(4))
        candidates=[]
        for r in original:
            if r["id"] in taken:
                continue
            g=directional_geometry(r,y-h,y+h)
            if g is None or not g.intersects(region):
                continue
            for part in shapely.get_parts(g.intersection(region)):
                if part.geom_type!="LineString" or not 21<part.length:
                    continue
                p=part.interpolate(.5,normalized=True)
                d=min(p.distance(l) for l in DS)
                if d<9:
                    continue
                width=np.ptp(np.asarray(part.coords),axis=0)
                if width[1]<5.4 or width[0]<16:
                    continue
                # Reward meaningful vertical structure without inventing an artificial ridge.
                score=min(part.length,92)*.18+min(width[1],29)*.31-.24*p.distance(Point(x,y))
                candidates.append((score,r,g,part))
        if not candidates:
            continue
        _,r,g,part=max(candidates,key=lambda a:(a[0],a[1]["id"]))
        a,b = sorted(g.project(Point(p)) for p in (part.coords[0],part.coords[-1]))
        mid=.5*(a+b); reach=min(.495*(b-a),29 if season=="summer" else 32.)
        path=substring(g,mid-reach,mid+reach)
        if path.length<20:
            continue
        q=resample(path.coords,1.20)
        old=r["id"]
        taken.add(old)
        n=len(q)
        t=np.linspace(0,1,n)
        taper=np.maximum(.085,np.sin(np.pi*t)**1.3)
        xx=q[:,0].mean()
        paint="#395449" if season=="summer" else "#465850" if season=="autumn" else "#4b5b64"
        strength=(.49 if season!="winter" else .44)*(1-.18*age(xx,460,594) if season=="winter" else 1.)
        tag=f"{season}/v03/D-support/{site:02}"
        created.append(dict(id=tag,xy=q,intent=.23+.20*taper,compression_mm=.16+.23*taper,
                    widths=.62*taper,medium="ink",material="MEDIUM_INK",family="D",role="ridge_support",
                    origin="reconstruction_v03",source=old,owner=None,depth=r["depth"],color=paint,
                    color_role=None,opacity=float(strength)))
        protect=path.buffer(.48,cap_style="flat")
        replacements[old]=clip_row(r,protect,5.,"D_ink")
        DS.append(path)
    return created,replacements


def field_sample(season):
    with np.load(ROOT/f"inputs/{season}_fields.npz") as f:
        return {k:f[k] for k in f.files}


def resolve(season,source):
    if season=="spring":
        return source,dict()
    previous=load_gzip(ROOT/"reference"/f"{season}_placements.json.gz")
    fields=field_sample(season); terrain=ProjectedTerrain(source,fields)
    groups=PLAN["land_additions"][season]
    objects,rocks,solid,new_rocks,_m,composed=rock_members(season,groups,{"rock":previous["rock_system"]},fields,terrain)
    plants,logs,crown=plant_groves(season,groups,objects,fields,terrain)
    shapemap={a.record["id"]:a.outline for a in objects}
    new_solid=unary_union([shapemap[k] for k in new_rocks])
    core,drowned=paper_mask(season,list(shapemap.values()),source,previous,logs)
    old_routes,p3_length=soft_bands(source) if season=="summer" else (source,0.)
    result=[]
    depths={a.record["id"]:a.depth for a in objects}
    again,replaceD=d_ridges(season,old_routes,new_solid.union(crown),core)
    for row in old_routes:
        if row["family"]=="D":
            result.append(row)
            continue
        owner=row.get("owner") or ""
        if owner in drowned or row.get("source","") in drowned:
            continue
        domain_cut=core
        if owner in shapemap:
            nearer=unary_union([shapemap[k] for k in new_rocks if depths[k]>depths[owner]])
            domain_cut=nearer
        else:
            domain_cut=domain_cut.union(new_solid)
            if row["family"] in ("A","A_fine") or row["medium"]=="color":
                domain_cut=domain_cut.union(crown.buffer(-.72))
        for q in replaceD.get(row["id"],[row]):
            for r in clip_row(q,domain_cut,4.1,"v03_land"):
                # Fade the field at wet footings and let occasional land texture touch the bank.
                if row["family"] in ("A","A_fine") and not core.is_empty:
                    p=r["xy"]; span=LineString(p)
                    if span.distance(core)<13:
                        gap=shapely.distance(shapely.points(p),core)
                        r=dict(r,widths=r["widths"]*(.52+.48*age(gap,0,13)))
                result.append(row_mix(r,season))
    result.extend(again)
    for s in rocks:
        model=new_rocks[s.owner]
        for part in visible_parts(s,Polygon(),season,fields):
            row=render_style(new_row(part,season,model["site"],model["reference_projected_depth_m"]),
                             season,model["reference_projected_depth_m"],model["site"])
            result.append(row_mix(dict(row,origin="reconstruction_v03"),season))
    for r in plants:
        if r.get("owner") not in drowned:
            result.extend(row_mix(dict(q,origin="reconstruction_v03"),season)
                          for q in clip_row(r,core,3.75,"v03_water"))
    roots=[p for p in logs if p["id"] not in drowned]
    contacts=root_contacts(roots,solid,terrain)
    if new_rocks:
        contacts += [a for a in rock_contacts(objects,terrain) if a.owner in new_rocks]
    accents,contact_meta=enrich(f"{season}/v03/contact",contacts,terrain,solid,PLAN["seed"])
    for p in accents:
        for q in visible_parts(p,solid.union(core),season,fields):
            d=float(sample_field(fields["depth"],np.mean(q.xy,axis=0))[0])
            row=new_row(q,season,p.features["anchors"][0],d)
            result.append(row_mix(dict(row,origin="reconstruction_v03"),season))
    land_paths=ground_support(season,groups,terrain,fields,solid,crown)
    for r in land_paths:
        result.extend(dict(q,origin="reconstruction_v03") for q in clip_row(r,core,8.,"v03_water"))
    water_rows=banks(season,solid)+surface(season,core)
    result.extend(water_rows)
    shore=shore_growth(season,solid,core,fields)
    result.extend(row_mix(p,season) for p in shore)
    meta=dict(added_objects=dict(rocks=len(new_rocks),trees=len(logs),sites=len(groups)),native_D=sum(r["family"]=="D" for r in source),
        D_promoted=[{"id":r["id"],"parent":r["source"],"length_mm":round(length(r["xy"]),3)} for r in again],
        p3_mist_removed_mm=p3_length, drowned_owners=sorted(drowned), land_contacts=contact_meta,
        water=shapely.geometry.mapping(core), new_rock_records=list(new_rocks.values()),
        water_surface_count=sum(r["role"].startswith("water_") for r in water_rows),
        boundary_count=sum(r["role"].startswith("shore") for r in water_rows), shore_growth_paths=len(shore))
    return result, meta
