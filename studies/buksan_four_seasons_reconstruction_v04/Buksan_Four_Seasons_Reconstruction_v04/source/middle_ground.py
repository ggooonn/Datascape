"""Pictorial middle-ground placement on the frozen v01 screen-space drawing."""
from dataclasses import replace
import gzip
import json

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from freeze_inputs import ROOT
from scene import (FRAME, LIMIT, ProjectedTerrain, clip_row, mixed, new_row, sample_field,
                   tone, visible_parts)
from catalog.canopy_area_v04 import localize_color, regional_canopy
from catalog.canopy_v03 import CanopyField, split_sampled
from catalog.color_v03 import vegetation_color
from catalog.geometry import curve, length, resample, rng, stroke
from catalog.ground_attachment_v07 import rock_contacts, root_contacts
from catalog.ground_enrichment_v08 import enrich
from catalog.refined_vegetation import specimen
from catalog.rock_families_v06 import family_member
from catalog.rock_overlap_v05 import RockObject, compose
from catalog.vegetation import family_traits

CFG = json.loads((ROOT / "inputs/middle_ground.json").read_text())
SEED = CFG["seed"]
PROFILE_FIELDS = ("xy", "compression_mm", "intent", "widths")
WOODY = {"trunk", "trunk_edge", "codominant", "branch", "secondary", "winter_twig"}


def load_gzip(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def before(season):
    reference = ROOT / "reference" / season
    data = load_gzip(reference / f"{season}_full_pair.experimental.json.gz")
    for row in data["rows"]:
        for k in PROFILE_FIELDS:
            row[k] = np.asarray(row[k], dtype=float)
    ledger = load_gzip(reference / f"{season}_object_contact_ledger.json.gz")
    return data["rows"], ledger


def make_terrain(rows, fields):
    # Only the inherited A directions support the placements and tapering bench strokes.
    return ProjectedTerrain(rows, fields)


def terrain_slope(frame, xy):
    x, y = map(float, xy)
    return frame.slope_at(x, frame.contact_xyz(x, y)[1])


def anchor(group, a, fields, terrain):
    x, y = group["center"]
    # The placement drawing gives the gesture. A small tangent adjustment seats its members.
    bias = np.clip(terrain_slope(terrain, (x, y)), -.38, .38)
    p = np.asarray([x+a[0], y+a[1]+a[0]*.24*bias], float)
    if not LIMIT.covers(Point(p)) or sample_field(fields["occupied"], p, 0)[0] < .5:
        raise ValueError(f'Off-terrain placement {group["id"]} at {p}')
    if sample_field(fields["retention"], p)[0] < .11:
        raise ValueError(f'Placement crosses the retained paper reserve {group["id"]} at {p}')
    depth = float(sample_field(fields["depth"], p)[0])
    lo, hi = CFG["ground_depth_band"]
    if not lo <= depth <= hi:
        raise ValueError(f'Placement outside middle ground {group["id"]} at {p}: {depth} m')
    return p, depth


def shape_transform(p, center, width, factor, slope, bend):
    q = np.asarray(p, float).copy()
    x = q[:, 0] - center[0]
    u = x / width
    q[:, 1] = center[1]+(q[:, 1]-center[1])*factor+slope*x+bend*np.sin(u*3.6)
    return q


def rock_members(season, groups, ledger, fields, terrain):
    moved = {a[5] for g in groups for a in g["rocks"] if len(a) > 5}
    old = ledger["rock"]["rocks"]
    assert moved <= {item["id"] for item in old}
    objects = [RockObject([], Polygon(a["outline"]), a, 0) for a in old if a["id"] not in moved]
    generated = {}
    for j, group in enumerate(groups):
        prefix = f'{season}/v03-land/{group["id"]}'
        for i, spec in enumerate(group["rocks"]):
            center, d = anchor(group, spec, fields, terrain)
            width, height, profile = spec[2:5]
            key = f"{prefix}/rock-{i:02}"
            model = family_member(key, tuple(center), width, 0, profile, SEED+67*j+19*i, group["rock_family"])
            low,high = model.outline.bounds[1::2]
            scale_y = np.clip(height/(high-low), .28, 1.38)
            slope = .38*np.clip(terrain_slope(terrain, center), -.55, .55)
            bend = (1.5 if group["rock_family"]=="weathered" else .75)*(-1 if j%2 else 1)

            def warp(points):
                return shape_transform(resample(points,1.2),center,width,scale_y,slope,bend)

            exterior = warp(model.outline.exterior.coords)
            shape = Polygon(exterior)
            assert shape.is_valid and not shape.is_empty
            paths = []
            for path in model.paths:
                q = warp(path.xy)
                p = np.interp(np.linspace(0,1,len(q)),np.linspace(0,1,len(path.xy)),path.pressure_mm)
                paths.append(replace(path,xy=q.tolist(),pressure_mm=p.tolist()))
            notes = dict(model.record,outline=list(shape.exterior.coords),height=float(high-low)*scale_y,
                         reference_projected_depth_m=d, site=group["id"], local_surface_slope=slope)
            if len(spec)>5:
                notes["replaces"]=spec[5]
            obj = RockObject(paths,shape,notes,0)
            objects.append(obj)
            generated[key] = notes
    objects.sort(key=lambda o:(-o.record["reference_projected_depth_m"],o.record["base"][1],o.record["id"]))
    objects = [replace(o,depth=i) for i,o in enumerate(objects)]
    visible,body,depth_audit=compose(objects)
    return objects,visible,body,generated,moved,depth_audit


def winter_twigs(path, key, height, i):
    q = np.asarray(path.xy)
    if length(q) < 7.5:
        return []
    u = q[-1]-q[max(0,len(q)-6)]
    u /= max(1e-9,float(np.linalg.norm(u)))
    n = np.array([-u[1],u[0]])*(1 if i%2 else -1)
    w = np.clip(.19*height, 4.5, 8.8)
    base = q[-max(2,len(q)//5)] 
    p = curve([base,base+u*w*.38+n*w*.15,base+u*w*.72+n*w*.50],.78)
    return [stroke(f"{key}/fork-{i:02}",p,"winter_twig",path.group,path.owner)]


def autumn_leaf_edges(pads, record, key, season):
    """Broken leaf edges rest on selected canopy pads and leave the woody forks open."""
    prng=rng(SEED, key, "autumn leaf edge")
    allowed=sorted(pads, key=lambda p:p[1])[:5]
    strokes=[]
    for i,(x,y,w,d) in enumerate(allowed):
        if w<3 or (i==1 and record["family"]=="W"):
            continue
        reach=np.clip(w*.69,3.0,13.)
        sign=record["growth"]["handedness"]
        for j in range(2 if record["family"] in {"B","P"} else 1):
            span=reach*prng.uniform(.68,.99)
            u=np.linspace(-1,1,12)
            bx=x+prng.uniform(-.24,.24)*w
            by=y+d*(.10+j*.33)+prng.uniform(-.53,.48)
            bend=np.clip(d*.32,.5,1.95)
            q=np.c_[bx+u*span, by+u*sign*.17*span+bend*(u*u-.5)]
            ink=stroke(f"{key}/leaf_edge/{i}.{j}",q,"canopy",key,key)
            strokes.append(ink)
            if (i+j)%3 != 1:
                color=stroke(f"{key}/leaf_tint/{i}.{j}",q+[sign*.28,.92],
                             "vegetation_color",key,key,pigment=tone(season,x,"accent" if i%3==0 else "structural"))
                strokes.append(color)
    return strokes


def render_style(row, season, d, key):
    # Scale the new forms by depth and purpose. Keep cold winter structure legible.
    front = float(np.interp(d, [400,1850],[1.14,.79]))
    role = row["role"]
    if row["medium"]=="ink":
        if role in ("trunk","codominant","silhouette","face_boundary","rock_fracture"):
            contrast = (1.08 if season=="summer" else 1.19)*front
        elif role in WOODY and season=="winter":
            contrast=1.20*front
        else:
            contrast=front
        row["opacity"]=float(np.clip(row["opacity"]*contrast,.03,.86))
        row["widths"]*=float(np.clip(contrast,.83,1.22))
    else:
        row["opacity"]*=front*(1.04 if season=="winter" and role.startswith("rock_") else .91)
        if season=="winter":
            if row["color_role"] in ("mineral","ground","base"):
                row["color"]=mixed(row["color"],"#86929c",.33)
            elif row["color_role"]=="structural":
                row["color"]=mixed(row["color"],"#748884",.43)
        if season=="autumn" and row["color_role"]=="structural":
            row["color"]=mixed(row["color"],"#a96938" if row["xy"][:,0].mean()<300 else "#9d7855",.25)
    return dict(row,origin="reconstruction_v02",placement=key)


def plant_groves(season, groups, rocks, fields, terrain):
    rows=[]; logs=[]; crown_geometry=[]
    for i,group in enumerate(groups):
        key=f'{season}/v03-land/{group["id"]}'
        specimens=[]; parts=[]; pads=[]
        for j,(dx,dy,height,family) in enumerate(group["trees"]):
            xy,dep=anchor(group,(dx,dy),fields,terrain)
            owner=f"{key}/tree-{j:02}"
            random=rng(SEED,owner)
            traits=family_traits(family,random)
            traits=replace(traits,lean=traits.lean*random.uniform(.72,1.32),
                           spread=traits.spread*random.uniform(.77,1.22),
                           crown=traits.crown*random.uniform(.67,1.08))
            lod="near" if height>=38 and dep<=1400 else "mid" if height>=25 else "far"
            work,pa,rec=specimen(owner,family,height,xy,lod=lod,season=season,
                      traits=traits,seed=SEED+i*101+j*17,seasonal=True,
                      sparse={"summer":.09,"autumn":.32,"winter":.54}[season])
            if season=="winter":
                branches=[p for p in work if p.role in ("branch","secondary")]
                work.extend(twig for m,b in enumerate(branches[1::2]) for twig in winter_twigs(b,owner,height,m))
            parts.extend(work)
            pads.extend((*p,owner) for p in pa)
            specimens.append(dict(rec,depth=dep,site=group["id"]))
        field=CanopyField(pads,specimens)
        ink,meta=regional_canopy(key,parts,field,SEED+i*71)
        color=localize_color(vegetation_color(key,field,season,"mid",SEED+i*73),field,meta["regions"])
        if season=="autumn":
            for record in specimens:
                owner=record["id"]
                marks=autumn_leaf_edges([p[:4] for p in pads if p[4]==owner],record,owner,season)
                ink.extend(p for p in marks if p.medium!="COLOR")
                color.extend(p for p in marks if p.medium=="COLOR")
        dep={v["id"]:v["depth"] for v in specimens}
        trunk={v["id"]:v["base_xy"] for v in specimens}
        default=float(np.median(list(dep.values())))
        for path in ink+color:
            d=dep.get(path.owner,default)
            nearer=[r.outline for r in rocks
                    if r.record["reference_projected_depth_m"]<=d+8 or
                    (path.owner in trunk and r.outline.covers(Point(trunk[path.owner])))]
            mask=unary_union(nearer)
            for piece in visible_parts(path,mask,season,fields):
                rows.append(render_style(new_row(piece,season,group["id"],d),season,d,group["id"]))
        cores=[Polygon(k["outer"],k["holes"]) for k in meta["regions"]]
        cores.extend(affinity.scale(Point(x,y).buffer(1,quad_segs=8),w*.51,h*.47) for x,y,w,h,_ in pads)
        crown_geometry.extend(cores)
        logs.extend(specimens)
    return rows,logs,unary_union(crown_geometry)


def ground_support(season, groups, terrain, fields, body, crown):
    """Tapered A-like contour supports follow the nearby drawing direction."""
    output=[]
    cut = body.union(crown.buffer(-.45)).buffer(.32)
    for i,g in enumerate(groups):
        cx,cy=g["center"]
        span=g["ground"]
        key=f'{season}/v03-land/{g["id"]}'
        random=rng(SEED,key,"terrain bench")
        for j in range(14 if season!="summer" else 11):
            # Gaps and uneven spans let these patches dissolve into inherited contours.
            y=cy+j*3.05-6 + random.uniform(-1.15,1.35)
            x=cx+random.uniform(-.24,.24)*span
            reach=span*random.uniform(.39,.91)*(1-.49*(j/15)**2)
            xx=np.linspace(x-reach,x+reach,max(20,int(reach*1.75)))
            slopes=np.array([terrain_slope(terrain,(xx[k], y)) for k in range(0,len(xx),6)])
            tt=np.arange(0,len(xx),6)
            grade=np.interp(np.arange(len(xx)),tt,np.clip(slopes,-.52,.52))
            y_shift=np.r_[0,np.cumsum(grade[:-1]*np.diff(xx))]*.79
            y_shift-=np.interp(x,xx,y_shift)
            yy=y+y_shift+(1.5+random.random())*np.cos((xx-x)/max(10,reach)*2.1)
            q=np.c_[xx,yy]
            keep=(sample_field(fields["retention"],q)>.11)&(sample_field(fields["occupied"],q,0)>.5)
            keep&=shapely.intersects_xy(LIMIT,q[:,0],q[:,1])
            keep&=~shapely.intersects_xy(cut,q[:,0],q[:,1])
            distance=terrain.tree.query(q)[0]
            keep&=(distance>1.65)
            for k,fragment in enumerate(split_sampled(q,keep,10.0)):
                base=stroke(f"{key}/bench/{j:02}.{k}",fragment,"terrain_fine",key,key)
                d=float(sample_field(fields["depth"],np.mean(fragment,axis=0))[0])
                row=render_style(new_row(base,season,g["id"],d),season,d,g["id"])
                row["opacity"]*=.67 if j>8 else .89
                row["widths"]*=np.linspace(.75,1.10,len(fragment))
                row["widths"]*=np.clip(np.sin(np.linspace(0,np.pi,len(fragment)))*1.6,.32,1.)
                output.extend(clip_row(row,cut,7.8,"occupied"))
    return output


def reconstruct(season, original, original_ledger):
    groups=CFG["seasons"][season]
    with np.load(ROOT/f"inputs/{season}_fields.npz") as z:
        fields={k:z[k] for k in z.files}
    terrain=make_terrain(original,fields)
    objects,rock_paths,solid,new_rocks,moved,depth_audit=rock_members(season,groups,original_ledger,fields,terrain)
    plants,logs,crown=plant_groves(season,groups,objects,fields,terrain)
    revised=[]
    for p in rock_paths:
        item=new_rocks[p.owner]
        d=item["reference_projected_depth_m"]
        for part in visible_parts(p,Polygon(),season,fields):
            revised.append(render_style(new_row(part,season,item["site"],d),season,d,item["site"]))
    new_outline=unary_union([o.outline for o in objects if o.record["id"] in new_rocks])
    oid={o.record["id"]:o for o in objects}
    for row in original:
        owner=row.get("owner") or ""
        if owner in moved or any(str(row.get("source","")).startswith(a+"/contact") for a in moved):
            continue
        if row["family"]=="D":
            revised.append(row)
            continue
        if owner in oid:
            # Earlier rocks retain their own face strokes and are masked only from the front.
            depth=oid[owner].depth
            near=unary_union([o.outline for o in objects if o.depth>depth and o.record["id"] in new_rocks])
            revised.extend(clip_row(row,near,3.8,"v02_face"))
        else:
            mask=new_outline
            if row["family"]=="A" or row.get("color_role") in ("base","structural"):
                mask=mask.union(crown.buffer(-.85))
            revised.extend(clip_row(row,mask,4.0,"v02_middle"))
    revised.extend(plants)
    contacts = root_contacts(logs,solid,terrain)+[q for q in rock_contacts(objects,terrain) if q.owner in new_rocks]
    bands,band_audit=enrich(f"{season}/v03-land/contacts",contacts,terrain,solid,SEED)
    endpoints={p.key:p for p in contacts}
    n_ground=0
    for band in bands:
        c=endpoints[band.features["anchors"][0]]
        assert c.visible
        for q in visible_parts(band,solid,season,fields):
            d=float(sample_field(fields["depth"],c.xy)[0])
            r=render_style(new_row(q,season,c.key,d),season,d,c.owner.rsplit("/",1)[0])
            if season=="winter":
                r["opacity"]*=.80
            assert LineString(r["xy"]).intersection(solid).length<1e-6
            revised.append(r)
            n_ground+=1
    revised.extend(ground_support(season,groups,terrain,fields,solid,crown))
    assert len({r["id"] for r in revised})==len(revised)
    assert all(LIMIT.covers(LineString(r["xy"])) for r in revised if r.get("origin")=="reconstruction_v02")
    return revised,dict(groups=groups,rock_system=depth_audit,retired_repositioned_rocks=sorted(moved),
                         vegetation=logs,ground=band_audit,v02_visible_ground_paths=n_ground)
