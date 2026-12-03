"""Frozen source-arc panel clipping only; no machine-program generator."""
from run import *
from copy import deepcopy
from dataclasses import asdict
from datascape.gcode.models import Point,Stroke,Panel
from datascape.gcode.clipping import clip_stroke

def clip_rows(rows,lo,hi,translate=0):
 out=[]
 for r in rows:
  p=np.array(r['xy_mm'])
  if p[:,0].max()<lo or p[:,0].min()>hi:continue
  source=Stroke(r['id'],tuple(Point(float(x),float(y),float(v)) for (x,y),v in zip(p,r['pressure_intent'])),'A',r['material'],r['medium'])
  for part in clip_stroke(source,Panel(f'{lo:g}-{hi:g}',lo,hi,excluded_boundary_x=lo if lo else None)):
   z=deepcopy(r);z['id']=part.stroke_id;z['global_source_id']=r.get('global_source_id',r['id']);z['xy_mm']=[[v.x-translate,v.y] for v in part.points];z['pressure_intent']=[v.pressure for v in part.points]
   z['clip_source_locations']=[asdict(v) for v in part.source_locations]
   for key in ['width_profile_mm','spacing_target_mm','density_intent','prominence','visibility','concentration_intent','terrain_phase_profile_v_mm']:
    if key not in r:continue
    a=r[key];z[key]=[float(a[v.segment]+(a[v.segment+1]-a[v.segment])*v.t) for v in part.source_locations] if part.source_locations else a
   z['clip_global_x_interval_mm']=[lo,hi];z['clip_x_translation_mm']=translate;out.append(z)
 return out
