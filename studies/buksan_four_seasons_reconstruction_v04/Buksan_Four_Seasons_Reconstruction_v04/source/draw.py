"""Matched-resolution artistic previews and exact centerline layer exports."""
from hashlib import sha256
from html import escape
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scene import BASE_PAPER, SEASONS

PAPER="#fcf9ef"
MOUNT="#eae6d9"
TYPE="#263b34"
SERIF="/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"
SANS="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
KOREAN=("봄","여름","가을","겨울")


@lru_cache
def font(size, serif=False):
    path=SERIF if serif else SANS
    if not Path(path).is_file():
        return ImageFont.truetype("DejaVuSans.ttf",size)
    return ImageFont.truetype(path,size,index=1)


def render(rows,crop,scale=2.,mode="combined",phase=None):
    x0,y0,x1,y1=crop
    w,h=round((x1-x0)*scale),round((y1-y0)*scale)
    ss=3 if scale<2 else 2
    canvas=Image.new("RGB",(w*ss,h*ss),PAPER)
    layers=() if not rows else ("color","ink") if mode=="combined" else (mode,)
    sc=scale*ss
    for medium in layers:
        palette=Image.new("RGBA",canvas.size,(0,0,0,0))
        draw=ImageDraw.Draw(palette)
        # Pale support recedes beneath mineral or canopy accents in this paper preview.
        sel=[r for r in rows if r["medium"]==medium and
             (phase is None or medium!="ink" or 0<r.get("ink_phase",0)<=phase)]
        sel.sort(key=lambda r: (r["opacity"], float(r["widths"].mean()),r["id"]))
        for r in sel:
            q=r["xy"]
            if q[:,0].max()<x0 or q[:,0].min()>x1 or q[:,1].max()<y0 or q[:,1].min()>y1:
                continue
            pts=(q-[x0,y0])*sc
            width=max(1,round(float(np.mean(r["widths"]))*sc))
            ratio=min(1.,float(np.mean(r["widths"]))*sc/width)
            rgb=tuple(bytes.fromhex(r["color"].lstrip("#")))
            rgba=(*rgb,max(1,round(255*r["opacity"]*ratio)))
            if r["family"]=="D" or (scale>=3 and r["family"] in {"tree","rock"}):
                indexes=np.linspace(0,len(q)-1,min(len(q),10),dtype=int)
                for i,j in zip(indexes,indexes[1:]):
                    rw=max(1,round(float(np.mean(r["widths"][i:j+1]))*sc))
                    draw.line(list(map(tuple,pts[i:j+1])),fill=rgba,width=rw,joint="curve")
            else:
                draw.line(list(map(tuple,pts)),fill=rgba,width=width,joint="curve")
        canvas=Image.alpha_composite(canvas.convert("RGBA"),palette).convert("RGB")
    return canvas.resize((w,h),Image.Resampling.LANCZOS)


def svg(rows,x0,x1,mode,title):
    s=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{x1-x0}mm" height="900mm" viewBox="{x0} 0 {x1-x0} 900">',
       f'<title>{escape(title)}</title>',
       '<desc>Datascape review centerlines. Full-width and provisional pressure intent are in the accompanying vector records.</desc>']
    for layer in (("color","ink") if mode=="combined" else (mode,)):
        s.append(f'<g id="{layer}" fill="none" stroke-linecap="round" stroke-linejoin="round">')
        for r in sorted(rows,key=lambda r:(r["opacity"],r["id"])):
            if r["medium"]!=layer:
                continue
            xy=" ".join(f"{x:.4f},{y:.4f}" for x,y in r["xy"])
            sid=escape(r["id"],quote=True)
            s.append(f'<polyline data-id="{sid}" data-ink-phase="{r.get("ink_phase",0)}" points="{xy}" stroke="{r["color"]}" stroke-width="{np.mean(r["widths"]):.4f}" opacity="{r["opacity"]:.4f}"/>')
        s.append("</g>")
    return "\n".join([*s,"</svg>",""])


def panorama(images, section, description, height=820):
    inner=round(height/3)
    narrow=8; wide=19; margin=32
    width=2*margin+8*inner+4*narrow+3*wide
    board=Image.new("RGB",(width, height+154),MOUNT)
    d=ImageDraw.Draw(board)
    d.text((margin,13),"북산사계  /  "+section,font=font(35,True),fill=TYPE)
    d.text((margin,66),description,font=font(16),fill="#59685b")
    x=margin; top=128
    for i,im in enumerate(images):
        if i%2==0:
            d.text((x,98),f"{KOREAN[i//2]}   P{i+1}–P{i+2}",font=font(16),fill=TYPE)
        board.paste(im.resize((inner,height),Image.Resampling.LANCZOS),(x,top))
        x+=inner+(wide if i%2 else narrow)
    d.text((margin,height+132),"Datascape · Buksan Four Seasons / Reconstruction v01",font=font(13),fill="#5b695f")
    return board


def pair_sheets(key, before, after, zooms, label, panorama_out):
    """Stack exact-coordinate panels on a single matched before/after sheet."""
    i=SEASONS.index(key)
    w,h=before.size
    board=Image.new("RGB",(w*2+54,h+110),MOUNT)
    d=ImageDraw.Draw(board)
    d.text((16,8),f"{label}  P{i*2+1}–P{i*2+2}",font=font(30,True),fill=TYPE)
    for j,(name,picture) in enumerate((("직전 검토 벡터",before),("재구성 v01",after))):
        x=16+j*(w+22)
        d.text((x,52),name,font=font(16),fill=TYPE)
        board.paste(picture,(x,81))
        d.line((x+w//2,81,x+w//2,h+81), fill="#d7d4c7",width=1)
    board.save(panorama_out/f"{key}_before_after.jpg",quality=92,subsampling=0)


def density_sheet(left,right):
    # Fixed scale for every panel. A white cell contains no additional line length.
    left=np.asarray(left,float);right=np.asarray(right,float)
    scale=5
    def img(data):
        l=np.sqrt(np.clip(np.asarray(data)/130,0,1))
        q=np.rint(np.asarray([250,246,234])[None,None,:]*(1-l[...,None])+
                np.asarray([33,94,88])[None,None,:]*l[...,None]).astype("uint8")
        return Image.fromarray(q).resize((q.shape[1]*scale,q.shape[0]*scale),Image.Resampling.NEAREST)
    result=Image.new("RGB",(174,252),MOUNT)
    d=ImageDraw.Draw(result);d.text((5,2),"전",font=font(13),fill=TYPE);d.text((94,2),"후",font=font(13),fill=TYPE)
    result.paste(img(left),(5,24));result.paste(img(right),(94,24))
    return result
