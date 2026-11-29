"""One continuous screen-space water corridor with seasonal stroke styles."""
import json

import numpy as np
import shapely
from scipy.interpolate import PchipInterpolator
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from freeze_inputs import ROOT, SEASONS
from scene import LIMIT, mixed, new_row
from catalog.geometry import length, rng, stroke

PLAN = json.loads((ROOT/"inputs/water_scene.json").read_text())
KNOTS = np.asarray(PLAN["water_knots"],float)
SEED = PLAN["seed"]
CENTER = PchipInterpolator(KNOTS[:,0],KNOTS[:,1])
WIDTH = PchipInterpolator(KNOTS[:,0],KNOTS[:,2])
PAPER = "#fcf9ef"


def age(x, start, stop):
    t=np.clip((x-start)/(stop-start),0,1)
    return t*t*(3-2*t)


def upper(x):
    x=np.asarray(x)
    return CENTER(x)-WIDTH(x)*(.91+.088*np.sin((x-1000)*.016))


def lower(x):
    x=np.asarray(x)
    return CENTER(x)+WIDTH(x)*(1.035+.09*np.sin((x-1007)*.019))


def section_envelope(x):
    return age(x,1038,1170)*(1-age(x,2178,2255))


def style_at(x):
    warm=age(x,1110,1330)*(1-age(x,1710,1820))
    winter=age(x,1780,2180)
    main=mixed("#819c95","#968975",float(warm))
    main=mixed(main,"#647eaa",float(winter)*.94)
    accent=mixed("#9baaa0","#b1a18a",float(warm))
    accent=mixed(accent,"#8183b0",float(winter)*.94)
    return main,accent


def raw_water():
    x=np.linspace(KNOTS[0,0],KNOTS[-1,0],1600)
    return Polygon(np.r_[np.c_[x,upper(x)],np.c_[x[::-1],lower(x[::-1])]]).buffer(0)


def offset(season):
    return SEASONS.index(season)*600


def section_water(season):
    off=offset(season)
    w=shapely.affinity.translate(raw_water(),-off,0)
    return w.intersection(box(0,0,600,900))


def footprint_pad(body):
    # Feather the toe of the rock to land as a taper. Only its hard face excludes water marks.
    if body.is_empty:
        return body
    return body.union(shapely.affinity.translate(body.buffer(1.0),0,3.7)).buffer(.55)


def domain(raw, rocks, stems=()):
    strong = [footprint_pad(p) for p in rocks if raw.intersects(p)]
    for x,y,h in stems:
        p=Point(x,y)
        if raw.distance(p)>1.0:
            continue
        a=np.clip(h*.3,6.5,15)
        disk=shapely.affinity.scale(p.buffer(1,quad_segs=8),a,a*.31)
        strong.append(disk)
    return raw.difference(unary_union(strong))


def segment(points,shape,minimum):
    line=LineString(points)
    return [np.asarray(g.coords) for g in shapely.get_parts(line.intersection(shape)) if
            g.geom_type=="LineString" and g.length>=minimum]


def mark(season,key,q,style,place,strength):
    center=q.mean(axis=0)
    global_x=offset(season)+center[0]
    primary,accent=style_at(global_x)
    if style in ("water_reflection","water_air"):
        pigment=accent
    elif style=="water_ripple":
        pigment=primary
    else:
        pigment=None
    plot=stroke(key,q,style,season,key,pigment=pigment or "")
    row=new_row(plot,season,place,650,raw_rgb=pigment)
    envelope=section_envelope(global_x)
    x=np.linspace(0,1,len(q))
    taper=np.maximum(.17,np.sin(np.pi*x)**.58)
    if pigment:
        row["opacity"]=float(np.clip(strength*(.14+.86*envelope),.023,.53))
        row["widths"]=(.88 if style=="water_ripple" else 1.22)*taper
        row["color_role"]="winter_blue" if global_x>=1860 else "water"
    else:
        row["opacity"]=float(np.clip(strength*(.21+.79*envelope),.036,.53))
        row["widths"]=(.54 if style=="shore_back" else .37)*taper
        row["color"]=mixed("#455750",primary,.40)
    row["compression_mm"]*=.58
    return dict(row,family="water",origin="reconstruction_v03",placement=place)


def banks(season,bodies):
    off=offset(season)
    panel=LIMIT.difference(bodies.buffer(1.2))
    out=[]
    for facing,intervals in PLAN["shore_fragments"].items():
        boundary=upper if facing=="back" else lower
        for k,(a,b) in enumerate(intervals):
            if b<off or a>off+600:
                continue
            random=rng(SEED,"bank",facing,k)
            x=np.linspace(a,b,max(7,int((b-a)/.87)))
            # Secondary marks sit on shallow land and peter out near the parent edge.
            grad=np.gradient(boundary(x),x)
            y=boundary(x)+1.6*np.sin(x*.074+k*.21)*np.sin(np.linspace(0,np.pi,len(x)))
            for j,q in enumerate(segment(np.c_[x-off,y],panel,9.0)):
                stretch=float(np.mean(np.abs(grad)))
                strength=(.38 if facing=="back" else .26)*min(1,1.38-stretch*.22)
                out.append(mark(season,f"{season}/v03/{facing}-bank/{k}/{j}",q,
                                f"shore_{facing}","land/water margin",strength))
            if facing=="front" and k%4 not in (0,):
                continue
            x=x[int(len(x)*.17):int(len(x)*.79)]
            if len(x)<5: continue
            wavy=boundary(x)+(-1 if facing=="back" else 1)*(2+2.4*random.random())
            for j,q in enumerate(segment(np.c_[x-off,wavy],panel,8.7)):
                out.append(mark(season,f"{season}/v03/{facing}-bank-echo/{k}/{j}",q,
                                 f"shore_{facing}","land/water margin",.24))
    return out


def surface(season,water):
    off=offset(season)
    if water.is_empty: return []
    kept=[]
    # Irregular packets leave clear water between them and across the open middle.
    packets=[(1087,18,4),(1155,33,8),(1215,25,8),(1295,26,8),(1356,32,8),(1410,37,11),
             (1474,44,10),(1545,29,7),(1615,27,6),(1670,23,6),(1726,36,10),
             (1777,43,9),(1830,36,8),(1900,33,8),(1957,34,8),(2010,26,6),
             (2070,29,7),(2125,37,9),(2177,29,8),(2223,23,5)]
    safe=water.buffer(-2.2).intersection(LIMIT)
    for i,(cx,spread,n) in enumerate(packets):
        if not off-70<cx<off+670: continue
        r=rng(SEED,"surface",i)
        for j in range(n):
            x0=cx+r.uniform(-.86,.84)*spread
            if not 1040<x0<2252: continue
            fractional=r.uniform(-.76,.72)
            if j%4==0: fractional*=.56
            center=float(CENTER(x0)+WIDTH(x0)*fractional)
            span=r.uniform(4.8,16.9)*(1+.26*(fractional+.1))
            dx=np.linspace(-span,span,20)
            local=dx/span
            y=center+.54*np.sin(local*2.3+j*.41)+r.uniform(-.057,.057)*dx
            x=x0+dx-off
            if j%5==1 and not (off==1800 and i%3):
                tag="water_reflection"
                y+=.45*np.cos(local*np.pi)
                strength=.23 if off==600 else .26
            else:
                tag="water_ripple"
                strength=(.30 if off==600 else .38 if off==1200 else .43)*r.uniform(.79,1.12)
            for k,part in enumerate(segment(np.c_[x,y],safe,8.0)):
                if any(LineString(p).buffer(1.75).intersection(LineString(part)).length>.48*length(part)
                       for p,prior in kept[-22:] if abs(np.mean(p[:,1])-np.mean(part[:,1]))<3.2):
                    continue
                kept.append((part,mark(season,f"{season}/v03/{tag}/{i}.{j}.{k}",part,tag,"water surface",strength)))
    return [r for _,r in kept]


def shore_growth(season,body,water,fields):
    """A few low stems root on the exposed bank beside a continuous run of open water."""
    from catalog.geometry import curve
    from scene import sample_field
    off=offset(season)
    stations=[
        (1096,-1,5),(1150,1,4),(1180,-1,4),
        (1268,-1,4),(1346,-1,5),(1408,1,4),(1492,-1,5),(1568,1,3),
        (1654,-1,4),(1740,-1,4),(1840,-1,4),(1902,1,4),
        (2021,-1,3),(2078,-1,4),(2169,-1,3)
    ]
    rows=[]
    blocked=body.union(water).buffer(.18)
    available=LIMIT.difference(blocked)
    for i,(center,side,count) in enumerate(stations):
        if not off<=center<off+600:
            continue
        random=rng(SEED,"bank growth",i)
        for j in range(count):
            x=center+random.uniform(-9.3,10.3)
            y=(upper(x) if side<0 else lower(x))+side*random.uniform(2.7,6.7)
            q=np.array([x-off,y])
            if not available.covers(Point(q)) or sample_field(fields["occupied"],q,0)[0]<.5:
                continue
            if body.distance(Point(q))<1.0 or water.distance(Point(q))>11.0:
                continue
            h=random.uniform(6,13)*(1.24 if season=="summer" else .90 if season=="winter" else 1.)
            bend=random.uniform(-.61,.61)*h
            points=curve([q,q+[bend*.22,-h*.45],q+[bend,-h]],step=.95)
            key=f"{season}/v03/bank_growth/{i}.{j}"
            for k,p in enumerate(segment(points,available,4.2)):
                path=stroke(f"{key}/{k}",p,"bank_stem",season,key)
                row=new_row(path,season,key,850)
                row["opacity"]=.39*float(.48+.52*section_envelope(x))
                row["widths"]*=.99
                rows.append(dict(row,origin="reconstruction_v03"))
                if (j+i)%3==0 or season=="summer":
                    a=p[max(0,len(p)//3-1)]
                    et=a+[-bend*.4+2,-h*.30]
                    for m,c in enumerate(segment(curve([a,(a+et)*.5+[0,.8],et]),available,2.8)):
                        col=("#839887" if season=="summer" else "#a59065" if season=="autumn" else "#8498b1")
                        twig=stroke(f"{key}/{k}/leaf-{m}",c,"bank_leaf_color",season,key,pigment=col)
                        q=new_row(twig,season,key,850,raw_rgb=col)
                        q["opacity"]=.33*float(.40+.60*section_envelope(x))
                        q["widths"]*=.73
                        rows.append(dict(q,origin="reconstruction_v03",color_role="structural"))
    return rows
