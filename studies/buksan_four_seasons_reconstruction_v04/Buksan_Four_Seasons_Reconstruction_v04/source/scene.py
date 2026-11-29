"""Adapt v08 objects to the preserved Buksan projected drawing coordinates."""
from collections import defaultdict
from dataclasses import replace
import gzip
import json

import numpy as np
from scipy.ndimage import map_coordinates, gaussian_filter
from scipy.spatial import cKDTree
import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

from freeze_inputs import ROOT, SEASONS, save_gzip
from catalog.canopy_v03 import CanopyField, split_sampled
from catalog.canopy_area_v04 import regional_canopy, localize_color
from catalog.color_v03 import vegetation_color, project_clip
from catalog.geometry import rng, resample, length, stroke, poly_parts
from catalog.ground_attachment_v07 import rock_contacts, root_contacts
from catalog.ground_enrichment_v08 import enrich
from catalog.refined_vegetation import specimen, WOODY
from catalog.rock_families_v06 import family_member
from catalog.rock_overlap_v05 import compose
from catalog.rock_mass_v04 import vertical_slice
from catalog.vegetation import family_traits

LIMIT = box(.5, 0, 599.5, 885.)
FAMILIES = {"hero-pine":"P", "broadleaf":"B", "understory":"U", "willow":"W"}
FRAME = json.loads((ROOT/"inputs/reconstruction.json").read_text())
SEED = FRAME["seed"]
TONES = json.loads((ROOT/"inputs/seasonal_tone_PR40.json").read_text())["panels"]
BASE_PALETTE = json.loads((ROOT/"inputs/original_palette.json").read_text())["slots"]
BASE_PAPER = "#fbf8ef"
DARK = "#20312b"
FOIL = {"canopy","canopy_area","canopy_color","vegetation_color","winter_needle"}
EDGE = {"silhouette","face_boundary","rock_fracture","foot","trunk","trunk_edge","codominant"}


def sample_field(field, points, order=1):
    a = np.atleast_2d(points)
    return map_coordinates(field, [a[:,1]-.5,a[:,0]-.5], order=order, mode="nearest")


def mixed(a,b,t):
    ma = np.array(list(bytes.fromhex(a.lstrip("#"))))
    mb = np.array(list(bytes.fromhex(b.lstrip("#"))))
    return "#" + bytes(np.rint((1-t)*ma+t*mb).astype(np.uint8)).hex()


def tone(season, x, role):
    # Follow the PR40 panel-center anchor direction throughout the painted sequence.
    u = np.clip((600*SEASONS.index(season)+x-150)/300,0,7)
    i = min(6,int(u))
    v = u-i
    v = v*v*(3-2*v)
    return mixed(TONES[i][role], TONES[i+1][role], v)


def family_role(raw):
    if raw["family"] == "vegetation" or "vegetation" in raw["role"]:
        return "structural"
    if raw["family"] == "mineral" or "mineral" in raw["role"]:
        return "mineral"
    if str(raw["source"].get("color_role", "")).lower() == "accent":
        return "accent"
    return "base"


def original_rows(season):
    source = ROOT/f"inputs/{season}_baseline.json.gz"
    return json.loads(gzip.decompress(source.read_bytes()))


def arc_xy(q):
    return np.r_[0,np.cumsum(np.linalg.norm(np.diff(q,axis=0),axis=1))]


def make_base(raw, season, stage, fields):
    q=np.asarray(raw["xy"],float)
    family,role = raw["family"],raw["role"]
    medium,material=raw["medium"],raw["material"]
    col=medium=="color"
    comp=np.array(raw["old_compression_mm"])
    intent=np.array(raw["intent"])
    depth=float(np.median(sample_field(fields["depth"],q)))
    x,y=np.mean(q,axis=0)
    right_amount=float(np.clip((x-300)/240,0,1)) if season=="winter" else 0.
    if col:
        color_class=family_role(raw)
        pigment=BASE_PALETTE.get(material,{}).get("preview_hex","#8c9a86")
        color = pigment if stage=="before" else mixed(pigment,tone(season,x,color_class),
                  .58 if color_class in ("mineral","structural") else .70)
        opacity=.46 if color_class in ("mineral","structural") else .40
        width=(.68 if color_class=="base" and depth>2000 else .84)
        if stage!="before":
            opacity*=FRAME["seasons"][season]["color_gain"]*(1-.22*right_amount)
    else:
        color_class=None; color=DARK
        medium_ink=material=="MEDIUM_INK"
        authored_light= .32 if depth>2300 else .43
        opacity=(.76 if medium_ink else authored_light)
        width=.46 if medium_ink else .30
        if family=="D":
            opacity=.91; width=.68
        elif family in {"rock","tree"}:
            width*=1.31 if "outline" in role or "trunk" in role else 1.12
        if stage!="before":
            # This mapping records uncalibrated compression intent only.
            comp=np.minimum(comp*.73, .34+1.18*np.clip(comp/5.8,0,1)**.80) if season!="spring" else comp*.91
            intent*=.78 if season!="spring" else .94
            if family=="D":
                opacity*=.91; width*=.91
            else:
                opacity *= (.86 if medium_ink else .91)*(1-.15*right_amount)
                width *= .84 if depth>1500 else .88
    u=np.linspace(0,1,len(q))
    taper=np.clip(np.minimum(u,1-u)*7,.38,1)
    if family!="D":
        taper=.65+.35*taper
    return dict(id=raw["id"], xy=q, intent=intent, compression_mm=comp,
                medium=medium, material=material, family=family, role=role, origin="baseline",
                source=raw["id"], sequence=raw.get("sequence",0), owner=raw["source"].get("owner_id"),
                depth=depth, color=color, color_role=color_class,
                opacity=float(np.clip(opacity,.02,.91)), widths=width*taper)


def new_row(s, season, source, depth, raw_rgb=None):
    q=np.asarray(s.xy,float)
    col=s.medium=="COLOR"; role=s.role
    family="rock" if role in EDGE-{"trunk","codominant","trunk_edge"} or role.startswith("rock_") else "tree"
    if role=="terrain_fine":
        family="A_fine"
    if role in {"terrain_pigment_support","root_ground_band","rock_ground_band"}:
        family="ground"
    comp = np.asarray(s.pressure_mm)
    comp = comp*(.57 if col else .68)
    intent = np.minimum(.62, comp/1.65)
    u=np.linspace(0,1,len(q))
    taper=np.clip(np.minimum(u,1-u)*9,.35,1)
    x,y=np.mean(q,axis=0)
    gain=FRAME["seasons"][season]["color_gain"]
    light_end=(1-.31*np.clip((x-365)/195,0,1)) if season=="winter" else 1.
    if col:
        role_group=("structural" if "vegetation" in role or role=="canopy_color"
                    else "mineral" if role.startswith("rock_face")
                    else "base")
        if role_group=="structural" and s.features.get("tone")==2 and season!="winter":
            role_group="accent"
        if role in {"root_ground_band","rock_ground_band"}:
            role_group="ground"
        primary=tone(season,x,"base" if role_group=="ground" else role_group)
        color=mixed(s.pigment,primary, .72 if role_group in ("structural","accent") else .58)
        if role_group=="ground" and season=="winter":
            color=mixed(color,primary,.40)
        if raw_rgb: color=raw_rgb
        width=.84 if role_group in ("ground","base") else .98
        opacity=(.57 if role_group in ("structural","accent") else .48)*gain*light_end
        if season=="autumn" and role_group in ("structural","accent"):
            warm_strength=.32*np.clip((420-x)/240,0,1)
            color=mixed(color,"#a96a32",warm_strength)
        if season=="summer" and role_group=="mineral":
            color=mixed(color,"#758f93",.22)
        if s.features.get("secondary"):
            opacity*=.72
    else:
        role_group=None; color=DARK
        strong=s.medium=="MEDIUM_INK"
        width=(.58 if strong else .34) if role in EDGE else (.39 if strong else .265)
        if role in {"silhouette","trunk","face_boundary"} and depth<1350:
            width*=1.10
        opacity=(.72 if strong else .48) if role in EDGE else (.54 if strong else .40)
        if role=="terrain_fine":
            width=.235; opacity=.36 if depth>1600 else .43
        if role=="canopy_area":
            opacity=.49 if season=="summer" else .40
        opacity*=light_end
    return dict(id=s.id, xy=q, intent=intent, compression_mm=comp,
                medium="color" if col else "ink", material="UNASSIGNED_REVIEW_COLOR" if col else s.medium,
                family=family, role=role, origin="reconstruction", source=source,
                owner=s.owner, depth=depth,color=color,color_role=role_group,
                opacity=float(np.clip(opacity,.02,.90)), widths=width*(.55+.45*taper))


def clip_row(row, mask, minimum, reason, inside=False):
    if mask.is_empty:
        return [] if inside else [row]
    line=LineString(row["xy"])
    if inside and mask.covers(line) or not inside and not mask.intersects(line):
        return [row]
    result=[]
    dist=arc_xy(row["xy"])
    shape=line.intersection(mask) if inside else line.difference(mask)
    for i, q in enumerate(poly_parts(shape,minimum)):
        along=shapely.line_locate_point(line,shapely.points(q))
        if along[0]>along[-1]:
            q=q[::-1]; along=along[::-1]
        opt={k:np.interp(along,dist,row[k]) for k in ("widths","intent","compression_mm")}
        result.append(dict(row, id=f'{row["id"]}/{reason}{i}',xy=q,**opt))
    return result


def get_owner(raw):
    return raw["source"].get("owner_id")


def clusters(points, season):
    n=len(points)
    parent=list(range(n))
    def root(i):
        while parent[i]!=i:
            i=parent[i]
        return i
    for i, a in enumerate(points):
        for j in range(i):
            b=points[j]
            reach=.25*(a["h"]+b["h"])+(22 if season=="summer" else 14)
            if np.linalg.norm((a["root"]-b["root"])*[1,1.28])<reach and abs(a["depth"]-b["depth"])<220:
                parent[root(i)]=root(j)
    groups=defaultdict(list)
    for i,p in enumerate(points): groups[root(i)].append(p)
    return list(groups.values())


def tree_sites(raw, fields, season, cfg):
    owners=defaultdict(list)
    for row in raw:
        if row["family"]=="tree" and get_owner(row) and row["source"].get("source_root_xy_mm"):
            owners[get_owner(row)].append(row)
    sites=[]
    for owner, rows in sorted(owners.items()):
        src=rows[0]["source"]
        root=np.array(src["source_root_xy_mm"],float)
        x,y=root
        if y<cfg["tree_min_y"] or not LIMIT.covers(Point(root)):
            continue
        if season=="spring" and x<280 and y>690:
            continue
        depth=float(src.get("source_object_depth_m") or src.get("depth_m") or sample_field(fields["depth"],root)[0])
        if depth>3600:
            continue
        cloud=np.vstack([r["xy"] for r in rows])
        hint=float(src.get("source_height_mm",0) or (y-cloud[:,1].min()))
        fitted=min(hint*.99, max(16., (y-cloud[:,1].min())*.95+7.))
        if season=="spring" and ("behind-main" in owner or "emerging-crown" in owner):
            fitted=min(hint, 1.05*(y-cloud[:,1].min()))
        h=np.clip(fitted*cfg["height_scale"], 10.5, cfg["tree_limit_mm"])
        form=FAMILIES.get(src.get("catalog_family"),src.get("catalog_form","B"))
        if form not in {"P","B","U","W"}:
            form="B"
        if season=="winter" and h>37 and x<340:
            form="W"
        if season=="autumn" and form=="P" and 285<x<490:
            form="W"
        sites.append(dict(id=owner,root=root,h=float(h),form=form,depth=depth,kind="registered"))
    for i,(x,y,h,form) in enumerate(cfg["companions"]):
        root=np.array([x,y],float)
        if not bool(sample_field(fields["occupied"],root,order=0)[0]):
            continue
        if sample_field(fields["retention"],root)[0] < .08:
            continue
        depth=float(sample_field(fields["depth"],root)[0])
        sites.append(dict(id=f'{season}/companion-{i:02}', root=root,h=float(h),form=form,depth=depth,kind="support"))
    return sites, len(owners)


def rock_sites(raw, fields, season, cfg):
    owners=defaultdict(list)
    for row in raw:
        if row["family"]=="rock" and get_owner(row):
            owners[get_owner(row)].append(row)
    specs=[]
    for owner,rows in sorted(owners.items()):
        q=np.vstack([r["xy"] for r in rows])
        source=rows[0]["source"]
        lo,hi=q.min(axis=0),q.max(axis=0)
        w,h=hi-lo
        if w<12 or h<4 or hi[1]<cfg["tree_min_y"]+8:
            continue
        lower=q[q[:,1]>=hi[1]-max(2,.18*h)]
        root=np.array([.63*(lo[0]+hi[0])*.5+.37*np.median(lower[:,0]),hi[1]-.12*h])
        root[0]=np.clip(root[0],1.5,598.5)
        depth=source.get("depth_m",source.get("source_object_depth_m")) or float(sample_field(fields["depth"], root)[0])
        specs.append((owner,root,float(w),float(h),float(depth),tuple(lo),tuple(hi)))
    objects=[]
    for rank,(owner,root,w,h,depth,lo,hi) in enumerate(sorted(specs,key=lambda v:(-v[4],v[1][1],v[0]))):
        family=cfg["rock_families"][int(root[0]>=cfg["rock_switch"])]
        if season=="winter" and root[0]>=430:
            family="weathered" if w<50 else "jointed"
        profile=0 if w>=66 else 1 if h>w*.39 else 2
        key=f'{season}/v08/rock/{rank:02}'
        width=min(w*(1.05 if season=="winter" else 1.02),166.)
        obj=family_member(key,tuple(root),width,rank,profile,SEED+rank*17,family)
        xmin,ymin,xmax,ymax=obj.outline.bounds
        final_h=np.clip(h*(1.02 if w>=38 else .94),3.7,76)
        fy=float(np.clip(final_h/(ymax-ymin),.47,1.55))
        transf=[1,0,0,fy,0,(1-fy)*root[1]]
        polygon=shapely.affinity.affine_transform(obj.outline,transf)
        paths=[replace(p,xy=(np.asarray(p.xy)*[1,fy]+[0,transf[-1]]).tolist()) for p in obj.paths]
        record=dict(obj.record, outline=list(polygon.exterior.coords), height=float(obj.record["height"]*fy),
                    native_id=owner,native_visible_bounds=[list(lo),list(hi)], reference_projected_depth_m=depth,
                    projected_height_factor=fy)
        objects.append(replace(obj,paths=paths,outline=polygon,record=record))
    return objects, len(owners)


def visible_parts(p,mask,season,fields):
    """Clip exact vector boundaries, then enforce the inherited projected aperture."""
    out=[]
    for q in project_clip(p,LIMIT,3.1,"canvas",inside=True):
        for r in project_clip(q,mask,3.7 if p.role in ("canopy_area","vegetation_color") else 2.7,"depth"):
            pts=np.asarray(r.xy)
            test=resample(pts,1.15)
            ok=sample_field(fields["occupied"],test,order=0)>.5
            if np.all(ok):
                out.append(r)
                continue
            for j,data in enumerate(split_sampled(test,ok,4.0)):
                ll=LineString(r.xy)
                pos=shapely.line_locate_point(ll,shapely.points(data))
                comp=np.interp(pos,arc_xy(pts),r.pressure_mm)
                out.append(replace(r,id=f'{r.id}/aperture{j}',xy=data.tolist(),pressure_mm=comp.tolist()))
    return out


def vegetation(sites, rock_objects, fields, season):
    plants=[]; log=[]; areas=[]
    for i, group in enumerate(clusters(sites,season)):
        key=f"{season}/v08/grove/{i:02}"
        raw=[]; pads=[]; stems=[]; lookup={}
        for j,site in enumerate(group):
            owner=f'{key}/tree-{j:02}'
            h=site["h"]
            stage = "near" if h>41 and site["depth"]<1600 else ("mid" if h>20 else "far")
            random=rng(SEED,season,site["id"],"growth")
            tr=family_traits(site["form"],random)
            tr=replace(tr, crown=tr.crown*random.uniform(.70,1.16),
                       lean=tr.lean*random.uniform(.52,1.42),
                       spread=tr.spread*random.uniform(.81,1.22),vigor=random.uniform(.76,1.15))
            paths,pp,record=specimen(owner,site["form"],h,site["root"],lod=stage,
                    season=season,traits=tr,seed=SEED+i*143+j*11,seasonal=True,
                    sparse=.50 if season=="autumn" else .24 if season=="spring" else .14)
            raw.extend(paths)
            pads.extend((*pad,owner) for pad in pp)
            stems.append(dict(record, reference_id=site["id"], depth_m=site["depth"],
                              kind=site["kind"]))
            lookup[owner]=site["depth"]
        field=CanopyField(pads,stems)
        ink, detail=regional_canopy(key,raw,field,SEED+i*43)
        lod="mid" if np.median([x["h"] for x in group])>17. else "far"
        color=localize_color(vegetation_color(key,field,season,lod,SEED+i*43),field,detail["regions"])
        shared=detail["regions"]
        common=unary_union([Polygon(p["outer"],p["holes"]) for p in shared])
        areas.append(common)
        shared_depth=float(np.median(list(lookup.values())))
        for path in ink+color:
            dep=lookup.get(path.owner)
            if dep is None and field.owners:
                pts=np.asarray(path.xy)
                influence=np.asarray([field.read(field.owner_fields[field.index[o]],pts).mean() for o in field.owners])
                total=influence.sum()
                dep=float(influence@np.array([lookup[o] for o in field.owners])/total) if total>0 else shared_depth
            dep=shared_depth if dep is None else dep
            near=unary_union([r.outline for r in rock_objects if r.record["reference_projected_depth_m"]<dep+8])
            # Treat a base lying inside projected rock as rock-attached, even with small depth ties.
            if path.owner in lookup:
                root=next(r["base_xy"] for r in stems if r["id"]==path.owner)
                near=near.union(unary_union([r.outline for r in rock_objects if r.outline.covers(Point(root))]))
            ancestry=next((r["reference_id"] for r in stems if r["id"]==path.owner),key)
            for part in visible_parts(path,near,season,fields):
                plants.append(new_row(part,season,ancestry,dep))
        log.append(dict(group=key, specimens=stems, canopy_area_mm2=round(common.area,2),
                        regional_canopy_paths=detail["regional_count"],
                        ground_projection="preserved root geometry with local depth ordering"))
        # Soft foliage envelopes remain confined to actual lobes, with a dense shared core.
        visual_pads = [shapely.affinity.scale(Point(x,y).buffer(1,quad_segs=8),w*.62,d*.48)
                       for x,y,w,d,o in pads]
        periphery = unary_union(visual_pads)
        areas.append(periphery)
        log[-1]["pad_count"]=len(pads)
    # Shared regions and dense small crowns both affect the terrain, with only light passage in cores.
    foliage=unary_union(areas)
    return plants,log,foliage


class ProjectedTerrain:
    """Attach v08 rows to the existing screen-space contact; borrow nearby A tangents."""
    def __init__(self, rows, fields):
        xy=[]; directions=[]
        for row in rows:
            if row["family"]!="A":
                continue
            q=resample(row["xy"],3.)
            dr=np.diff(q,axis=0)
            tm=(q[:-1]+q[1:])*.5
            ok=np.abs(dr[:,0])>.55
            xy.extend(tm[ok])
            directions.extend((dr[ok,1]/dr[ok,0]).clip(-.6,.6))
        self.depth=fields["depth"]
        self.cache={}
        self.tree=cKDTree(xy)
        self.directions=np.asarray(directions)

    def contact_xyz(self,x,y):
        geographic=float(sample_field(self.depth,[[x,y]])[0])
        projected=float(y-.012*np.clip(geographic,0.,5000.))
        self.cache[(x,projected)]=y
        return float(x),projected,projected-float(y)

    def slope_at(self,x,depth):
        y=self.cache[(x,depth)]
        dist,index=self.tree.query([x,y],k=7)
        good=dist<26
        if not good.any():
            return 0.
        return float(np.average(self.directions[index[good]],weights=1/(1+dist[good])))


def source_mask(row,rock,crown,removed_owners,season):
    """Limit edits to the foreground layer and selected object silhouettes."""
    raw_owner=row["owner"]
    if raw_owner in removed_owners and row["family"] in {"rock","tree"}:
        return []
    if row["family"]=="D" or (row["family"]=="A" and row["xy"][:,1].max()<410):
        return [row]
    if row["family"]=="tree" and (not raw_owner or raw_owner in removed_owners):
        if LineString(row["xy"]).intersection(crown).length>.45*length(row["xy"]):
            return []
    if row["family"]=="rock" and not raw_owner:
        return clip_row(row,rock,4.5,"behind_exposure")
    shapes = rock
    if row["family"]=="A" or row["medium"]=="color":
        halo = crown if row["color_role"]=="structural" or row["material"]=="MEDIUM_INK" else crown.buffer(-.65)
        shapes=shapes.union(halo)
    parts=clip_row(row,shapes,4.6,"foreground")
    if row["family"]=="A" and (not shapes.is_empty):
        for p in parts:
            dist=shapely.distance(shapes,shapely.points(p["xy"]))
            zone=np.clip(dist/5.,0,1)
            p["widths"]=p["widths"]*(.57+.43*zone*zone*(3-2*zone))
    return parts


def fine_field(rows, mask, fields, season, cfg):
    """Insert offset subarcs from well-supported A rows, with local spacing and budgets."""
    originals=[r for r in rows if r["family"] in {"A","D"} and r["medium"]=="ink"]
    normalized=[]
    for row in originals:
        v=resample(row["xy"],1.15)
        normalized.extend(v)
    tree=cKDTree(normalized)
    length_bins=np.zeros((45,30))
    v=np.asarray(normalized)
    ij=np.clip((v/20.).astype(int),[0,0],[29,44])
    np.add.at(length_bins,(ij[:,1],ij[:,0]),1.15)
    score=gaussian_filter(length_bins,1.0)
    avoid=mask.buffer(3.2)
    accepted=[]; additions=[]; reserves=np.zeros_like(score)
    budget=list(cfg["fine_budget"])
    proposal=[]
    dep_bounds={"spring":(280,2500),"summer":(180,2500),"autumn":(180,2640),"winter":(270,1990)}
    for row in originals:
        if row["family"]!="A" or length(row["xy"])<18:
            continue
        if row["xy"][:,1].max()<405 or row["xy"][:,1].min()>837:
            continue
        random=rng(SEED,season,row["id"],"fine subarc")
        q=resample(row["xy"],1.28)
        j=int(random.uniform(.14,.72)*len(q))
        span=int(random.uniform(8,23))
        lo=max(1,min(len(q)-7,j-span//2));hi=min(len(q)-1,lo+span)
        p=q[lo:hi]
        if len(p)<7 or length(p)<10.0:
            continue
        center=np.mean(p,axis=0)
        x,y=center
        if not 406<y<850 or (season=="spring" and x<255 and y>694) or (season=="winter" and x>524 and y>673):
            continue
        bounds=dep_bounds[season]
        depth=float(sample_field(fields["depth"],center)[0])
        if not bounds[0]<depth<bounds[1]:
            continue
        col,band=np.clip((center/20).astype(int),[0,0],[29,44])
        density=score[band,col]
        if not (16 if season=="winter" else 19)<density<150:
            continue
        if shapely.distance(avoid,Point(center))<4.:
            continue
        d=np.gradient(p,axis=0)
        u=d/np.maximum(np.linalg.norm(d,axis=1)[:,None],1e-9)
        n=np.c_[u[:,1],-u[:,0]]
        norm=np.linspace(0,1,len(p))
        best=None
        for sgn in random.permutation([1,-1]):
            offset=random.uniform(2.40,4.90) + np.sin(2*np.pi*(norm+.15))*.52
            path=p+n*(offset*sgn)[:,None]
            clear=tree.query(path,k=1)[0]
            keep=(clear>cfg["fine_clearance"]) & shapely.intersects_xy(LIMIT,path[:,0],path[:,1])
            keep&=sample_field(fields["retention"],path)>.23
            keep&=sample_field(fields["occupied"],path,0)>.5
            keep&=~shapely.intersects_xy(avoid,path[:,0],path[:,1])
            good_parts=split_sampled(path,keep,9.0)
            if good_parts:
                best=max(good_parts,key=length)
                break
        if best is not None:
            proposal.append((random.random()+np.clip(density/130,0,.6),row["source"],best,depth,band,col))
    # Run an independent local cap. A second reserve keeps short strokes away from other new strokes.
    for _, old, q, depth, iy,ix in sorted(proposal,key=lambda v:(-v[0],v[1])):
        p=q[len(q)//2]
        side=int(p[0]>=300)
        if budget[side]<=0 or reserves[iy,ix]+length(q)>min(39.,score[iy,ix]*.46):
            continue
        geom=LineString(q)
        if any(geom.intersection(line.buffer(1.4)).length > geom.length*.24
               for a,line in accepted if np.linalg.norm(p-a)<36):
            continue
        accepted.append((p,geom));reserves[iy,ix]+=geom.length;budget[side]-=1
        path=stroke(f'{season}/fine/{len(accepted):03}',q,"terrain_fine",season,old,features={"source":old})
        additions.append(new_row(path,season,old,depth))
        if (len(accepted)+iy+ix)%4==0 and season!="winter" and y_supported(q, fields, mask):
            qi=q[1:-1].copy()
            qi[:,1]+=1.16
            pth=stroke(f'{path.id}/soft_color',qi,"terrain_pigment_support",season,old,
                       pigment=tone(season,p[0],"base"),features={"source":old})
            color=new_row(pth,season,old,depth)
            color["opacity"]*=.70
            additions.extend(clip_row(color,mask,5.8,"pigment_edge"))
    return additions, {"candidate_subarcs":len(proposal),"budget":cfg["fine_budget"],"remaining":budget}


def y_supported(q,fields,mask):
    line=np.asarray(q)+[0,1.16]
    geom=LineString(line)
    return LIMIT.covers(geom) and float(sample_field(fields["retention"],line).min())>.37 and not mask.intersects(geom)


def reconstruct(season):
    cfg=FRAME["seasons"][season]
    raw=original_rows(season)
    fields_np=np.load(ROOT/f"inputs/{season}_fields.npz")
    fields={k:fields_np[k] for k in fields_np.files}
    before=[make_base(row,season,"before",fields) for row in raw]
    base=[make_base(row,season,"after",fields) for row in raw]
    objects,native_rocks=rock_sites(raw,fields,season,cfg)
    rock_paths,solid,rock_audit=compose(objects)
    by_object={r.record["id"]:r for r in objects}
    rocks=[]
    for path in rock_paths:
        target=by_object[path.owner]
        for p in visible_parts(path,Polygon(),season,fields):
            rocks.append(new_row(p,season,target.record["native_id"],target.record["reference_projected_depth_m"]))
    sites,native_veg=tree_sites(raw,fields,season,cfg)
    plants,groups,crown=vegetation(sites,objects,fields,season)
    trunks=[trunk for group in groups for trunk in group["specimens"]]
    terrain=ProjectedTerrain(base,fields)
    feet=root_contacts(trunks,solid,terrain)+rock_contacts(objects,terrain)
    palette_ground,audit_ground=enrich(f"{season}/v08/contact",feet,terrain,solid,SEED,cfg["ground_preset"])
    contact_by_id={c.key:c for c in feet}
    for path in palette_ground:
        key=path.features["anchors"][0]
        assert contact_by_id[key].visible
        assert LineString(path.xy).intersection(solid).length<1e-6
    ground=[]
    for path in palette_ground:
        for p in visible_parts(path,solid,season,fields):
            root=np.asarray(path.features["projected_contact"])
            row=new_row(p,season,path.features["anchors"][0],float(sample_field(fields["depth"],root)[0]))
            row["contact_xy_mm"]=root
            ground.append(row)
    owner_set={site["id"] for site in sites if site["kind"]=="registered"}
    owner_set.update(r.record["native_id"] for r in objects)
    keep=[]
    for r in base:
        keep.extend(source_mask(r,solid,crown,owner_set,season))
    fine,fine_meta=fine_field(keep,solid.union(crown),fields,season,cfg)
    after=keep+rocks+plants+ground+fine
    return before,after,dict(rock=rock_audit,vegetation=groups,ground=audit_ground,fine=fine_meta,
                             inherited_counts=dict(known_tree_owners=native_veg,known_rock_owners=native_rocks),
                             replaced_owners=sorted(owner_set),new_objects=dict(tree_specimens=len(sites),
                             regional_crown_clusters=sum(r["canopy_area_mm2"]>0 for r in groups),
                             vegetation_groups=len(groups),rocks=len(objects),
                             supporting_trees=sum(s["kind"]=="support" for s in sites)),
                             actual_ground_paths=len(ground))
