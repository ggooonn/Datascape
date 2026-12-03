"""English material / execution handoff from exact source and program audits."""
from run import *
from collections import defaultdict
import csv,html,base64

def csvfile(name,rows):
 with (ROOT/'reports'/name).open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def table(headers,rows):return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+html.escape(str(x))+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def number(x,places=2):return f'{x:,.{places}f}'
def main():
 import matplotlib;matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 from PIL import Image
 audit=read(ROOT/'audits/verification.json');assert audit['passed'];inventory=read(ROOT/'audits/material_inventory.json');pressure=read(ROOT/'audits/pressure_distribution.json');jobs=read(ROOT/'audits/jobs_summary.json');stations=read(ROOT/'audits/stations.json');coupons=read(ROOT/'audits/coupons.json');parts=[]
 def image(title,name):
  p=ROOT/'previews'/name
  with Image.open(p) as im:im.verify()
  parts.append('<h2>'+html.escape(title)+'</h2><img alt="'+html.escape(title)+'" src="data:image/png;base64,'+base64.b64encode(p.read_bytes()).decode()+'">')
 # Artwork views copied byte-for-byte, no execution recoloring.
 parts.append('<p class="status">PROVISIONAL PHYSICAL-EXECUTION CANDIDATES — no physical test or clearance certification.</p><p>Frozen R03h artwork. All original vectors, pigment assignments, layering and artistic pressure samples remain unchanged. Execution mapping, material service and scheduling are separate. Existing FluidNC / MKS DLC32 V2.2 backend primitives and serializer are retained; no controller connection or GitHub PR change.</p>')
 image('Approved R03h — unchanged P1–P8 artwork','R03h_P1_P8_combined.png')
 parts.append('<h2>Execution setup and registration</h2><p>Mounted-paper first touch is G54 Z10, including the existing backing. Drawing Z = 10 − physical compression. No extra 3mm offset. INK uses one medium-strength ink (中墨) in WELL_1 / LIGHT_INK. WELL_2 / DARK_INK is unused. The operator must prepare and record the medium-ink dilution; no dilution, volume consumption or wet stroke width has been invented.</p><p>Every program expects G54 start [0,900,35] and ends at [800,800,35]. Assumed G54-to-machine offset [0,0,0] is inherited and must match the machine. Pair drawing area is X0–600, Y0–900. Individual odd panels retain X0–300; even panels retain X300–600 in that same pair setup. P3P4, P5P6 and P7P8 each remount into the same physical pair position. Individual and pair jobs are alternatives; executing both would duplicate artwork. Global artwork X offset for each pair is 0,600,1200,1800mm respectively, removed only by the approved seasonal vector files. Source traversal is never reversed; no connecting ink segment is added.</p><p>AIR versions retain every planned XY/dwell/station visit and flatten all moves to Z35. AIR verifies placement only after confirming physical Z35 clearance. Clean/condition the appropriate brush before a separate job; no initial or terminal automatic wash. Washes occur only at actual COLOR pigment changes. Inspect and allow INK to dry before running COLOR.</p>')
 parts.append('<h2>Pressure normalization</h2><p>A length-weighted distribution of frozen artistic intent defines monotone PCHIP anchors, then a dense backend lookup table. This is a provisional physical response, not a measured brush calibration. The theoretical 0–8mm capacity is recorded separately. Artwork INK is capped at 6mm (Z≥4); COLOR at 4mm (Z≥6). No density or overlap feature enters the mapping. Only the separate reserved INK coupon reaches 6–8mm. Histogram weights are physical path length, and compression between emitted XYZ vertices is integrated exactly.</p>')
 fig,axs=plt.subplots(2,2,figsize=(12,8),layout='constrained')
 for col,m in enumerate(['ink','color']):
  d=pressure[m]
  for row,key,xlabel in [(0,'original_intent','Original normalized artistic intent'),(1,'emitted_compression_mm','Physical compression (mm)')]:
   bins=d[key]['histogram'];axs[row,col].bar([(b['lower']+b['upper'])/2 for b in bins],[b['length_fraction']*100 for b in bins],width=[(b['upper']-b['lower'])*.94 for b in bins],color='#394c46' if m=='ink' else '#668d85');axs[row,col].set(title=m.upper(),xlabel=xlabel,ylabel='% of drawing length')
 fig.savefig(ROOT/'previews/pressure_histograms.png',dpi=140);plt.close(fig);image('Actual artistic-intent and emitted-compression histograms','pressure_histograms.png')
 qrows=[]
 for m in ['ink','color']:
  d=pressure[m]
  for q in [0,10,25,50,75,90,95,97,99,99.5,100]:qrows.append(dict(medium=m,percentile=q,original_intent=d['original_intent']['percentiles'][str(q)],emitted_compression_mm=d['emitted_compression_mm']['percentiles'][str(q)],paper_Z_mm=10-d['emitted_compression_mm']['percentiles'][str(q)]))
 csvfile('pressure_percentiles.csv',qrows);parts.append(table(['Material','Length percentile','Original intent','Compression mm','Paper Z mm'],[[r['medium'],r['percentile'],number(r['original_intent'],6),number(r['emitted_compression_mm'],4),number(r['paper_Z_mm'],4)] for r in qrows]))
 fig,ax=plt.subplots(figsize=(11,4),layout='constrained');mapping=read(ROOT/'profiles/pressure_mapping.json')
 for m in ['ink','color']:
  k=np.array(mapping[m]['lookup_knots_signed_mm']);ax.plot(k[:,0],-k[:,1],label=m.upper()+' production');ax.plot(k[:,0],-k[:,1]*8/mapping[m]['production_cap_mm'],ls=':',alpha=.5,label=m.upper()+' theoretical 8mm')
 ax.set(xlim=(.12,.38),xlabel='Unchanged normalized artistic intent',ylabel='Compression (mm)',title='Distribution-informed physical response; no overlap-dependent boost');ax.legend(ncol=2);fig.savefig(ROOT/'previews/pressure_curves.png',dpi=140);plt.close(fig);image('Nonlinear execution mapping','pressure_curves.png')
 # Exact physical pigments: all table values come from vector assignments.
 parts.append('<h2>Exact material inventory</h2><p>'+html.escape(inventory['band_definition'])+' Path counts are actual clipped paths, not vertices; atomic sources can contain multiple paths. Band lengths split source segments exactly at Y300/Y600. All percentages below use actual assigned COLOR length, never preview pixels.</p>')
 mrows=[]
 for slot,u in inventory['pigments'].items():mrows.append(dict(slot=slot,physical_palette_name=u['palette_name'],medium=u['medium'],path_count=u['path_count'],atomic_sources=u['atomic_source_count'],length_mm=u['length_mm'],percentage_of_total_COLOR_length=u['percentage_of_all_COLOR_length'],upper_mm=u['bands_mm']['upper'],middle_mm=u['bands_mm']['middle'],lower_mm=u['bands_mm']['lower'],upper_proportion=u['band_proportions']['upper'],middle_proportion=u['band_proportions']['middle'],lower_proportion=u['band_proportions']['lower']))
 csvfile('material_inventory.csv',mrows);parts.append(table(['Slot / material','Physical palette name','Paths','Length m','% COLOR','Upper / middle / lower %'],[[r['slot'],r['physical_palette_name'],r['path_count'],number(r['length_mm']/1000,4),'—' if r['medium']=='ink' else number(r['percentage_of_total_COLOR_length'],3),' / '.join(number(r[k]*100,1) for k in ['upper_proportion','middle_proportion','lower_proportion'])] for r in mrows]))
 regional=[]
 for kind,regions in [('panel',inventory['per_panel']),('seasonal_pair',{k:v['pigments'] for k,v in inventory['per_seasonal_pair'].items()})]:
  for region,slots in regions.items():
   for slot,u in slots.items():regional.append(dict(region_type=kind,region=region,slot=slot,palette_name=u['palette_name'],path_count=u['path_count'],atomic_source_count=u['atomic_source_count'],length_mm=u['length_mm'],percentage_of_region_COLOR_length=u['percentage_of_region_COLOR_length'],upper_mm=u['bands_mm']['upper'],middle_mm=u['bands_mm']['middle'],lower_mm=u['bands_mm']['lower']))
 csvfile('pigments_per_panel_and_pair.csv',regional)
 parts.append('<details><summary>Pigment usage per individual panel and seasonal pair</summary>'+table(['Region','Slot','Paths','Length mm','% regional COLOR','Upper / middle / lower mm'],[[r['region'],r['slot'],r['path_count'],number(r['length_mm'],3),'—' if r['percentage_of_region_COLOR_length'] is None else number(r['percentage_of_region_COLOR_length'],3),' / '.join(number(r[k],2) for k in ['upper_mm','middle_mm','lower_mm'])] for r in regional])+'</details>')
 # Service and runtime alternatives are never summed twice.
 program_rows=[];overruns=[]
 for group in ['P1_P4','P5_P8']:
  parts.append('<h2>'+group.replace('_','–')+' execution candidates</h2><p>Drawing F6000; shallow load/exit F2000; INK lateral/lip F3000. Independent pure-Z and projected-axis limits can reduce an emitted feed. INK service: 1200mm OR 10 actual paper contacts; COLOR: 600mm OR 8 contacts. Reset both counters after every load. Once a limit is reached, finish the indivisible atomic source and service at its next boundary. Distance/contact overruns below are deliberate consequences of preserved source continuity, not hidden compliance.</p>')
  js=sorted([s|dict(name=n) for n,s in jobs.items() if s['group']==group],key=lambda s:(0 if s['panel'] is None else 1,int(s['panels'].split('P')[1]),s['medium']=='color'))
  parts.append(table(['Job','Length m','Sources / paths','Loads','Same-material replenishment','Pigment changes / washes','Max overrun mm / contacts','Min paper Z','Runtime model min'],[[s['panels']+' '+s['medium'].upper(),number(s['drawing_length_mm']/1000,3),str(s['atomic_sources'])+' / '+str(s['paths']),s['loads'],s['same_material_replenishments'],str(s['pigment_changes'])+' / '+str(s['washes']),number(s['maximum_distance_overrun_mm'],2)+' / '+str(s['maximum_contact_overrun']),number(s['paper_minimum_z_mm'],4),number(s['runtime_minutes']['recorded_acceleration_assumed_junction'],1)+' / '+number(s['runtime_minutes']['conservative_sensitivity'],1)] for s in js]))
  for s in js:
   program_rows.append({k:v for k,v in s.items() if k not in ['runtime_minutes']}|dict(model_runtime_min=s['runtime_minutes']['recorded_acceleration_assumed_junction'],conservative_sensitivity_min=s['runtime_minutes']['conservative_sensitivity']))
   for e in audit['all_programs'][s['name']]['material']['overruns']:overruns.append(dict(job=s['name'],atomic_id=e['atomic_id'],source_ids=' | '.join(e['source_ids']),distance_overrun_mm=e['distance_overrun_mm'],contact_overrun=e['contact_overrun'],indivisible_source_length_mm=e['indivisible_source_length_mm'],indivisible_source_contacts=e['indivisible_source_contacts'],terminal_source=e['terminal_source']))
  parts.append('<details><summary>Download individual contact / matching AIR files</summary><ul>'+''.join('<li><a href="'+html.escape(s['program'])+'">'+html.escape(s['name'])+'</a> · <a href="'+html.escape(s['air_program'])+'">matching AIR</a></li>' for s in js)+'</ul></details>')
 csvfile('program_summary.csv',program_rows)
 if overruns:csvfile('source_boundary_overruns.csv',overruns)
 pairjobs=[s for s in jobs.values() if s['panel'] is None];totals={}
 for group in ['P1_P4','P5_P8','P1_P8']:
  selected=[s for s in pairjobs if group=='P1_P8' or s['group']==group];totals[group]={}
  for medium in ['ink','color']:
   ss=[s for s in selected if s['medium']==medium];totals[group][medium]=dict(drawing_length_mm=sum(s['drawing_length_mm'] for s in ss),loads=sum(s['loads'] for s in ss),same_material_replenishments=sum(s['same_material_replenishments'] for s in ss),pigment_changes=sum(s['pigment_changes'] for s in ss),runtime_minutes=sum(s['runtime_minutes']['recorded_acceleration_assumed_junction'] for s in ss),conservative_sensitivity_minutes=sum(s['runtime_minutes']['conservative_sensitivity'] for s in ss))
 save(ROOT/'audits/pair_route_totals.json',totals)
 parts.append('<h2>Pair-route totals — do not add individual alternatives</h2>'+table(['Scope','Material','Length m','All loads','Same-material replenishment','Pigment changes','Modeled minutes / sensitivity'],[[g,m.upper(),number(v['drawing_length_mm']/1000,3),v['loads'],v['same_material_replenishments'],v['pigment_changes'],number(v['runtime_minutes'],1)+' / '+number(v['conservative_sensitivity_minutes'],1)] for g,d in totals.items() for m,v in d.items()]))
 parts.append('<p>Runtime uses emitted motion, station visits and dwell, with the backend Cartesian acceleration/lookahead model. The first value uses recorded acceleration [1500,1500,1000]mm/s² and an explicitly assumed junction deviation 0.01mm; the second is a sensitivity scenario at [100,100,100]mm/s² with the same assumed junction. Actual junction deviation is unrecorded. These are two models, not measured lower/upper bounds. Setup, drying, manual supply maintenance, streaming delays and physical brush recovery are excluded.</p>')
 parts.append('<h2>Absolute station Z audit</h2><p>Operator selected inherited registration for these provisional candidates. WELL_1 liquid Z9 → dip Z8.5; all used palette liquid Z6 → dip Z5.5. These are absolute G54 station references, not derived from paper Z10 or backing thickness. INK and COLOR immersion are 0.5mm, dwell 0.5s, lateral movement 3mm, then vertical exit and the inherited lip sequence. No deep load or compressed solid wipe is added. Nominal floor gap and XY extent pass numerical checks. Actual liquid heights, brush/holder swept clearance, color lips and changed loading motion still require a physical test.</p>')
 station_rows=[]
 for m,d in stations.items():
  for role,s in d['stations'].items():station_rows.append([m,role,s['hardware'],s['liquid_reference_G54_Z'],str(s['dip_G54_xyz']),number(s['nominal_floor_gap_mm'],2),'Unmeasured'])
 parts.append(table(['Material','Role','Hardware','Liquid G54 Z','Dip XYZ','Nominal floor gap mm','Physical status'],station_rows))
 parts.append('<h2>Physical pressure coupons</h2><p>Separate test sheets at G54 X40–100, Y50 upward in 25mm steps. Each line is 60mm at F6000, with a vertical pressure engagement at F2000. INK normal coupon: 0.25–6mm; COLOR: 0.25–4mm in existing A2 light gray. The reserved INK coupon alone tests 6–8mm and reaches Z2. It is excluded from artwork execution folders and must not be appended to a production job. Matching AIR files are included. No width/spread/dilution result is prefilled.</p>')
 parts.append(table(['Coupon','Compression steps mm','Minimum drawing Z','Status'],[[n,', '.join(map(str,d['compression_mm'])),d['drawing_minimum_z_mm'],'Separate calibration only'] for n,d in coupons.items()]))
 image('Unchanged INK-only artwork','R03h_P1_P8_ink.png');image('Unchanged COLOR-only artwork','R03h_P1_P8_color.png')
 parts.append('<h2>Validation and operator record</h2><p>24 artwork contact candidates, 24 matching full AIR files, three pressure coupons and three coupon AIR files pass independent numeric readback. Every emitted artwork vertex, pressure intent and clipping interpolation is checked against frozen sources; protected source edges, source continuity, pigment-change washes, counters, overruns, station axis bounds, start/end and bottom safety are audited. All original R03h files remain byte-identical. This numerical audit does not certify collision-free tool clearance or authorize the machine. The backend physical painting gates remain unsatisfied; their exact missing items are recorded in audits/stations.json.</p><p>Before physical use, record paper-contact check, G54/start registration, pressure coupon response, actual liquid levels, medium-ink dilution, holder/lip clearance and station loading behavior. Enter measured values in reports/operator_material_record.csv and regenerate after any relevant change. All programs are provisional until these tests pass. No routine M0 pauses are inserted.</p>')
 page='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>R03h execution and material audit</title><style>body{font:16px/1.6 system-ui,sans-serif;color:#263d36;background:#f4f4ed;max-width:1500px;margin:32px auto;padding:0 24px}h1{font-size:34px}h2{margin-top:48px}img{display:block;width:100%;height:auto;background:white;border:1px solid #ccd3c8}.status{font-weight:700;color:#805d27}.scroll{overflow:auto}table{border-collapse:collapse;font-size:14px;background:#fff;width:100%;margin:20px 0}th,td{padding:9px 12px;text-align:left;border-bottom:1px solid #dde2d7}th{background:#e5eade;white-space:nowrap}details{margin:22px 0}a{color:#205a48}code{background:#e6eade}</style><h1>Datascape R03h — execution & material audit</h1><p>Frozen artwork · one medium-ink well · provisional FluidNC candidates</p>'+''.join(parts)+'</html>'
 (ROOT/'R03h_Execution_Review.html').write_text(page,encoding='utf-8')
 operator=[dict(item='paper_first_touch_G54_Z',provisional_reference='10',measured_value='',units='mm',operator='',date='',observations='Mounted paper; no extra backing offset'),dict(item='WELL_1_liquid_G54_Z',provisional_reference='9',measured_value='',units='mm',operator='',date='',observations='Medium ink dilution and level uncalibrated')]
 for slot,u in inventory['pigments'].items():
  if u['medium']=='color':operator.append(dict(item=slot+'_liquid_G54_Z',provisional_reference='6',measured_value='',units='mm',operator='',date='',observations=u['palette_name']))
 for item in ['medium_ink_dilution_ratio','brush_width_by_compression','INK_drying_time','COLOR_drying_time','G54_registration_and_start','WELL_1_lip_and_holder_clearance','palette_lips_and_holder_clearance','water_container_and_purge_clearance']:operator.append(dict(item=item,provisional_reference='',measured_value='',units='',operator='',date='',observations='Physical measurement/test required'))
 csvfile('operator_material_record.csv',operator)
 (ROOT/'README.md').write_text('''# Datascape R03h execution candidates

PROVISIONAL PHYSICAL-EXECUTION CANDIDATES. No machine has been operated.
Open R03h_Execution_Review.html. Source artwork is unchanged in inputs/artwork/.
The existing backend is copied without modification in reference/backend/src/.

Use Python 3.12 and requirements.txt, with no network or original folder needed:

    python source/run.py all

Stages: prepare, first (P1–P4), second (P5–P8), coupons, verify, report, package.
Use source/reproduce.py for a separate-directory complete regeneration check.

Paper touch is G54 Z10; no additional backing offset. INK caps at compression
6mm (Z4), COLOR4mm (Z6). The theoretical8mm mapping is separate. Only a reserved
INK calibration coupon reaches8mm (Z2). One medium ink in WELL_1/LIGHT_INK;
WELL_2 is unused. Dwell0.5s, immersion0.5mm, lateral3mm. Inherited absolute liquid
references WELL_1 Z9 and palettes Z6 are UNMEASURED provisional settings.

INK1200mm OR10 actual contacts; COLOR600mm OR8. Service at the next complete
atomic-source boundary. Exact overruns are in reports/source_boundary_overruns.csv.
Same-material loads do not wash. COLOR washes only on an actual pigment change.
No routine M0 or terminal wash. Operator cleanup occurs outside artwork jobs.

Pair and individual-panel programs are ALTERNATIVES. Odd panels use X0–300;
even panels X300–600 in the pair setup. Each seasonal pair remounts at the same
G54 drawing area. Start[0,900,35], park[800,800,35]. AIR keeps all XY at Z35.
Verify clearance before any AIR or contact use. INK and COLOR are separate jobs;
condition brushes and allow drying between materials. All physical gates remain
untested; no clearance, mixture, wet width, volume or runtime measurement invented.

reports/ contains exact vector material CSV, pressure percentiles, per-panel and
seasonal-pair usage, program counts/runtime, source overruns and operator record.
audits/ binds source, order, physical mapping, commands and emitted programs.
No earlier R03h files or existing GitHub PRs were modified.
''',encoding='utf-8')
 # Verify every report image and all embedded PNG payloads before packaging.
 import re,io
 embeds=re.findall(r'src="data:image/png;base64,([^"]+)"',page)
 for data in embeds:
  with Image.open(io.BytesIO(base64.b64decode(data))) as im:im.verify()
 save(ROOT/'audits/review_verification.json',dict(passed=True,embedded_images_verified=len(embeds),CSV_reports=len(list((ROOT/'reports').glob('*.csv'))),English_report=True))
 print('English execution review and exact material CSV reports saved',flush=True)
