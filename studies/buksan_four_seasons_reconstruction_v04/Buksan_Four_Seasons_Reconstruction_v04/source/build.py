"""Render and audit the single broad-water reconstruction candidate."""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import gzip
import json
from shutil import copyfile
from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw
from shapely.geometry import LineString, Point, box, mapping

from draw import KOREAN, MOUNT, TYPE, font, render, svg
from freeze_inputs import ROOT, SEASONS, json_value, save_gzip
from open_scene import PLAN, WATER_SETBACK_MM, compose_pair, geometry, geometry_parts, island, outline
from revision import PROFILE_FIELDS, baseline, load_gzip
from schedule import pane

REVIEW=ROOT/"review"
WATER="#ccdde4"
DRY="#fbf6e8"
ISLAND="#e4d2ab"
REMOVED={"A":"#ae5236","INK":"#774e5d","COLOR":"#4f795a"}
DETAILS={5:(4,438,297,851),6:(304,438,598,866),
         7:(4,411,298,857),8:(301,453,596,865)}
V03=json.loads((ROOT/"reference/V03_MANIFEST_SHA256.json").read_text())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_source(season, index):
    archive=f"{season}_full_pair.experimental.json.gz"
    source=ROOT/"reference"/season/archive
    assert digest(source)==V03[f"vectors/{season}/{archive}"]
    for n in range(index*2+1,index*2+3):
        name=f"P{n}_v03.png"
        assert digest(ROOT/"reference"/season/name)==V03[f"review/{season}/{name}"]
        if n<=3:
            for layer in ("ink","color","combined"):
                svg_name=f"P{n}_{layer}.svg.gz"
                path=ROOT/"vectors"/season/svg_name
                assert digest(path)==V03[f"vectors/{season}/{svg_name}"]


def removal_layer(row):
    return "COLOR" if row["medium"]=="color" else "A" if row["family"] in ("A","A_fine") else "INK"


def path_total(rows,predicate,region):
    total=0.
    for r in rows:
        if predicate(r):
            total+=LineString(r["xy"]).intersection(region).length
    return total


def panel_measure(rows,side):
    selected=pane(rows,side)
    period=box(300*side,425,300*(side+1),750)
    ink=[r for r in selected if r["medium"]=="ink"]
    color=[r for r in selected if r["medium"]=="color"]
    objects=[r for r in ink if r["family"] in ("tree","rock")]
    mm=lambda rr:sum(LineString(r["xy"]).length for r in rr)
    d=[r for r in ink if r["family"]=="D"]
    return {
        "ink_paths":len(ink),"color_paths":len(color),
        "ink_mm":round(mm(ink),2),"color_mm":round(mm(color),2),
        "middle_ground_object_ink_mm":round(path_total(objects,lambda r:True,period),2),
        "middle_ground_terrain_ink_mm":round(path_total(ink,lambda r:r["family"] in ("A","A_fine","D"),period),2),
        "D_paths":len(d),"D_mm":round(mm(d),2)
    }


def paired_figure(before,after,label,path,vertical=False):
    w,h=before.size
    if vertical:
        board=Image.new("RGB",(w+36,2*h+134),MOUNT)
        slots=[(18,75),(18,h+112)]
    else:
        board=Image.new("RGB",(2*w+60,h+100),MOUNT)
        slots=[(18,74),(w+42,74)]
    pen=ImageDraw.Draw(board)
    pen.text((18,7),label,font=font(25,True),fill=TYPE)
    for (x,y),name,img in zip(slots,("v03 기준","v04 후보"),(before,after)):
        pen.text((x,y-25),name,font=font(15),fill=TYPE)
        board.paste(img,(x,y))
    board.save(path,quality=94,subsampling=0,optimize=True)


def verify_svg(path,water):
    safe=water.buffer(-1e-7)
    root=ET.fromstring(gzip.decompress(path.read_bytes()))
    for p in root.iter("{http://www.w3.org/2000/svg}polyline"):
        q=[tuple(map(float,x.split(","))) for x in p.attrib["points"].split()]
        assert len(q)>=2 and LineString(q).intersection(safe).length<1e-6, (path.name,p.attrib["data-id"])


def run_season(season):
    index=SEASONS.index(season)
    check_source(season,index)
    check=REVIEW/season
    check.mkdir(parents=True,exist_ok=True)
    directory=ROOT/"vectors"/season
    directory.mkdir(parents=True,exist_ok=True)
    src=baseline(season)["rows"]
    after,log,(water,islet)=compose_pair(season,src)
    assert len(after)==len({r["id"] for r in after})
    assert all(len(r["xy"])>=2 and all(len(r[k])==len(r["xy"]) and np.isfinite(r[k]).all()
                      for k in PROFILE_FIELDS) for r in after)
    strict=water.buffer(-1e-7)
    if not strict.is_empty:
        for r in after:
            line=LineString(r["xy"])
            assert line.intersection(strict).length<1e-6, r["id"]
            assert line.distance(water)+.0001>=float(max(r["widths"]))/2, r["id"]
    if season=="summer":
        forward=pane(after,0)
        previous=pane(src,0)
        assert len(forward)==len(previous)
        for x,y in zip(forward,previous):
            assert x["id"]==y["id"] and all(np.array_equal(x[k],y[k]) for k in PROFILE_FIELDS)
            assert all(x[k]==y[k] for k in ("color","opacity","family","medium","material","ink_phase"))
        assert water.bounds[0]>300
    if season!="spring":
        save_gzip(directory/f"{season}_full_pair.experimental.json.gz",dict(
            scene=season,coordinate_system="600 × 900 mm · top-down",machine_ready=False,
            status="v04_broad_water_visual_candidate",rows=after))
        save_gzip(ROOT/"audit"/f"{season}_object_depth_and_contact.json.gz",log)
    else:
        assert after is src
    table=[]
    for side in range(2):
        panel=index*2+side+1
        crop=(300*side,0,300*(side+1),900)
        cut=box(*crop)
        water_here=water.intersection(cut)
        png=check/f"P{panel}_v04.png"
        if panel<=3:
            copyfile(ROOT/"reference"/season/f"P{panel}_v03.png",png)
        else:
            render(after,crop,1.57).save(png,optimize=True)
            selected=pane(after,side)
            for layer in ("ink","color","combined"):
                path=directory/f"P{panel}_{layer}.svg.gz"
                path.write_bytes(gzip.compress(svg(selected,*crop[::2],layer,f"P{panel} v04 {layer}").encode(),mtime=0))
                verify_svg(path,water_here)
        for layer in ("ink","color"):
            render(after,crop,1.57,mode=layer).save(check/f"P{panel}_{layer}.png",optimize=True)
        if panel in DETAILS:
            d=DETAILS[panel]
            paired_figure(render(src,d,2.45),render(after,d,2.45),
                          f"P{panel} · 중경과 물가 · 동일 좌표",check/f"P{panel}_detail.jpg")
        removed={k:round(path_total(src,lambda r:removal_layer(r)==k and r["family"]!="water",water_here),3) for k in REMOVED}
        groups=[g for g in PLAN["dry_sections"].get(season,[]) if cut.covers(Point(g["center"]))]
        table.append(dict(panel=panel,
            before=panel_measure(src,side),after=panel_measure(after,side),
            water_mm2=round(water_here.area,2),water_percent=round(water_here.area/cut.area*100,2),
            removed_v03_terrain_and_objects_mm=removed,
            new_groves=sum(bool(g["trees"]) for g in groups),
            new_trees=sum(len(g["trees"]) for g in groups),new_rocks=sum(len(g["rocks"]) for g in groups),
            planned_max_crown_height_mm=max((a[2] for g in groups for a in g["trees"]),default=0),
            planned_max_rock_width_mm=max((a[2] for g in groups for a in g["rocks"]),default=0),
            inside_water_length_mm=0.0))
    return table


def panorama(panels,title,description,height=768):
    panel_w=height//3
    board=Image.new("RGB",(60+8*panel_w+4*8+3*22,height+145),MOUNT)
    pen=ImageDraw.Draw(board)
    pen.text((30,9),title,font=font(29,True),fill=TYPE)
    pen.text((30,54),description,font=font(15),fill="#56675d")
    x=30
    for n,im in enumerate(panels):
        if n%2==0:
            pen.text((x,89),f"{KOREAN[n//2]}  P{n+1}–P{n+2}",font=font(16),fill=TYPE)
        board.paste(im.resize((panel_w,height),Image.Resampling.LANCZOS),(x,116))
        x+=panel_w+(22 if n%2 else 8)
    return board


def panel_images(version):
    out=[]
    for index,season in enumerate(SEASONS):
        for n in range(index*2+1,index*2+3):
            folder=ROOT/"reference" if version=="v03" else REVIEW
            with Image.open(folder/season/f"P{n}_{version}.png") as im:
                out.append(im.copy())
    return out


def polygons(shape):
    if shape.is_empty:
        return []
    return [shape] if shape.geom_type=="Polygon" else [q for q in shape.geoms if q.geom_type=="Polygon"]


def water_map(items):
    scale=1.32
    height=round((900-456)*scale)
    w=round(1500*scale)
    board=Image.new("RGB",(w+48,2*height+203),MOUNT)
    pen=ImageDraw.Draw(board)
    pen.text((24,10),"P4–P8 · 뭍과 비워 둔 수면",font=font(31,True),fill=TYPE)
    pen.text((25,55),"청회색  종이를 비워 둔 수면      미색  뭍      황토색  낮은 여      하단  수면에서 제외한 v03 벡터",font=font(16),fill=TYPE)
    domains=Image.new("RGB",(w,height),DRY)
    mask_view=Image.new("RGB",(w,height),DRY)
    dtop=ImageDraw.Draw(domains)
    dbot=ImageDraw.Draw(mask_view)
    for i,s in enumerate(SEASONS[1:],1):
        water,islet=geometry(s)
        view=box(300 if i==1 else 0,456,600,900)
        def xy(seq):
            return [((x+i*600-900)*scale,(y-456)*scale) for x,y in seq]
        for drawr in (dtop,dbot):
            for p in polygons(water.intersection(view)):
                drawr.polygon(xy(p.exterior.coords),fill=WATER)
                for hole in p.interiors:
                    drawr.polygon(xy(hole.coords),fill=ISLAND)
            for p in polygons(islet.intersection(view)):
                drawr.polygon(xy(p.exterior.coords),fill=ISLAND,outline="#9f865c")
        vectors=ROOT/"vectors"/s/f"{s}_full_pair.experimental.json.gz"
        for r in load_gzip(vectors)["rows"]:
            if r["medium"]!="ink":
                continue
            line=LineString(r["xy"])
            x0,y0,x1,y1=line.bounds
            if y1<456 or x1<view.bounds[0]:
                continue
            style="#a9997e" if r["family"] in ("tree","rock","D") else "#dcd3bf"
            for p in geometry_parts(line.intersection(view)):
                dtop.line(xy(p.coords),fill=style,width=1)
        # The artwork carries none of these diagnostic fills or removed stroke fragments.
        for r in baseline(s)["rows"]:
            q=r["xy"]
            if q[:,1].max()<456 or q[:,0].max()<view.bounds[0] or r["family"]=="water":
                continue
            line=LineString(q).intersection(view)
            for p in geometry_parts(line.intersection(water)):
                dbot.line(xy(p.coords),fill=REMOVED[removal_layer(r)],width=1)
    for i,p in enumerate(items[3:]):
        a=round(i*300*scale)
        if i:
            for pen_layer in (dtop,dbot):
                pen_layer.line((a,0,a,height),fill="#9eacac",width=1)
        pen.text((a+29,86),f"P{i+4}   수면 {p['water_percent']:.1f}%",font=font(16),fill=TYPE)
    board.paste(domains,(24,114))
    pen.text((25,height+123),"수면 내부에서 제외한 기존 중심선",font=font(20,True),fill=TYPE)
    for j,(text,color) in enumerate(zip(("A 지형선","기타 INK","COLOR"),REMOVED.values())):
        x=430+155*j
        pen.line((x,height+141,x+28,height+141),fill=color,width=3)
        pen.text((x+36,height+129),text,font=font(14),fill=TYPE)
    board.paste(mask_view,(24,height+165))
    board.save(REVIEW/"P4_P8_LAND_OPEN_WATER_MASK.png",optimize=True)


def build():
    with ProcessPoolExecutor(max_workers=3) as ex:
        items=[item for seq in ex.map(run_season,SEASONS) for item in seq]
    geometries={s:dict(open_water=mapping(geometry(s)[0]),islet=mapping(geometry(s)[1])) for s in SEASONS[1:]}
    global_start=PLAN["shore"][0][0]
    global_stop=PLAN["shore"][-1][0]
    assert 1040<global_start<1060 and 2250<=global_stop<=2270
    connected=outline().difference(island())
    assert connected.geom_type=="Polygon"
    lower_edge=connected.intersection(LineString([(900,900),(2400,900)]))
    assert abs(lower_edge.length-(global_stop-global_start))<.001
    assert all(connected.intersection(LineString([(x,0),(x,900)])).length>=75
               for x in (1200,1500,1800,2100))
    assert all(12<p["water_percent"]<30 for p in items[4:7])
    (ROOT/"audit/panel_comparison.json").write_text(json.dumps(dict(panels=items,
        P8_reserved_horizontal_fraction=(global_stop-2100)/300,open_water_shapes=geometries,
        water_overlap_tolerance_mm=1e-6,painted_preview_clearance_mm=WATER_SETBACK_MM,
        open_to_lower_edge_across_four_seams=True,reference_manifest_verified=True),default=json_value,indent=2)+"\n")
    after=panorama(panel_images("v04"),"북산사계 / 재구성 v04",
        "P1–P8  ·  INK + COLOR  ·  P4에서 열리고 P8 중간에서 잦아드는 수면")
    after.save(REVIEW/"P1_P8_v04.png",optimize=True)
    before=panorama(panel_images("v03"),"북산사계 / 재구성 v03",
        "P1–P8  ·  INK + COLOR")
    paired_figure(before,after,"P1–P8 전체 비교 · 동일 축척",REVIEW/"P1_P8_v03_v04.jpg",vertical=True)
    for layer,title,tag in (
            ("ink","북산사계 / INK","물의 여백과 중경 구조"),
            ("color","북산사계 / COLOR","물가와 식생, 암면에 남긴 색")):
        panorama(panel_images(layer),title,tag).save(REVIEW/f"P1_P8_{layer}.png",optimize=True)
    water_map(items)


if __name__=="__main__":
    build()
