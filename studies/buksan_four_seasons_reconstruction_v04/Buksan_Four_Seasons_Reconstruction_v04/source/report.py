"""Create a self-contained Korean visual checkpoint from the audited review plates."""
from base64 import b64encode
from io import BytesIO
import json

from PIL import Image

from freeze_inputs import ROOT, SEASONS

TITLE="Datascape_Buksan_Four_Seasons_v04_REVIEW_KO.html"
REVIEW=ROOT/"review"
COLORS={"A":"지형 A","INK":"기타 먹선","COLOR":"색선"}


def figure(path, caption, limit=(2150,1800)):
    with Image.open(path) as src:
        im=src.convert("RGB")
        im.thumbnail(limit,Image.Resampling.LANCZOS)
        mem=BytesIO()
        im.save(mem,format="WEBP",quality=88,method=5)
    src=b64encode(mem.getvalue()).decode("ascii")
    return f'<figure><img src="data:image/webp;base64,{src}" alt="{caption}" loading="lazy"><figcaption>{caption}</figcaption></figure>'


def km(value):
    return f"{value/1000:.2f}"


def table(panels):
    head='<thead><tr><th>패널</th><th>비운 수면</th><th>전체 먹선<br>v03 → v04</th><th>중경 식생·암석 먹선<br>v03 → v04</th><th>전체 색선<br>v03 → v04</th><th>재배치한 수목 / 암괴</th></tr></thead>'
    lines=[]
    for row in panels:
        p=row["panel"]
        b,a=row["before"],row["after"]
        cells=[f"P{p}",f'{row["water_percent"]:.1f}%',
               f'{km(b["ink_mm"])} → {km(a["ink_mm"])} m',
               f'{km(b["middle_ground_object_ink_mm"])} → {km(a["middle_ground_object_ink_mm"])} m',
               f'{km(b["color_mm"])} → {km(a["color_mm"])} m',
               f'{row["new_trees"]} / {row["new_rocks"]}' if p>=4 else "기준 유지"]
        lines.append("<tr>"+"".join(f"<td>{v}</td>" for v in cells)+"</tr>")
    return '<div class="scroll"><table>'+head+'<tbody>'+"".join(lines)+'</tbody></table></div>'


def report():
    data=json.loads((ROOT/"audit/panel_comparison.json").read_text())
    p=data["panels"]
    exit_percent=100*data["P8_reserved_horizontal_fraction"]
    omitted={k:sum(r["removed_v03_terrain_and_objects_mm"][k] for r in p) for k in COLORS}
    removed=", ".join(f"{COLORS[k]} {km(omitted[k])}m" for k in COLORS)
    plates=[figure(REVIEW/SEASONS[(n-1)//2]/f"P{n}_detail.jpg",f"P{n} 중경과 물가 · 왼쪽 v03, 오른쪽 v04",limit=(1780,1400)) for n in range(5,9)]
    all_panels=[]
    for n in range(1,9):
        path=REVIEW/SEASONS[(n-1)//2]/f"P{n}_v04.png"
        all_panels.append(figure(path,f"P{n}",limit=(460,1380)))
    html=f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Datascape · 북산사계 재구성 v04</title>
<style>
:root{{--paper:#f9f6ee;--ink:#263730;--line:#cbc7ba;--quiet:#5d6d63}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font:16px/1.72 'Noto Sans KR','Malgun Gothic','Apple SD Gothic Neo',sans-serif}}
main{{max-width:1420px;margin:auto;padding:clamp(18px,3.5vw,58px)}}
header{{padding:12px 0 24px;border-bottom:1px solid var(--line)}}h1,h2{{font-family:'Noto Serif KR','Batang',serif}}h1{{font-size:clamp(29px,5.2vw,57px);line-height:1.15;margin:10px 0 16px}}h2{{font-size:clamp(21px,2.7vw,32px);margin:0 0 13px}}p{{max-width:82ch;margin:9px 0 13px}}.date,figcaption{{color:var(--quiet);font-size:.88rem}}
nav{{display:flex;gap:10px 24px;flex-wrap:wrap;padding:14px 0}}a{{color:#315c50;text-underline-offset:4px}}
section{{margin-top:43px}}figure{{margin:13px 0 19px}}img{{display:block;width:100%;height:auto}}figcaption{{padding-top:6px}}
table{{border-collapse:collapse;width:100%;font-size:.95em;font-variant-numeric:tabular-nums}}th,td{{padding:9px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}}th:first-child,td:first-child{{text-align:left}}th{{background:#eeeadf;vertical-align:bottom}}.scroll{{overflow:auto}}
.panels{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}}.panels figure{{margin:0}}dl{{display:grid;grid-template-columns:80px 1fr;gap:7px 18px;max-width:91ch}}dt{{font-weight:700}}dd{{margin:0}}
@media(max-width:640px){{.panels{{grid-template-columns:repeat(2,minmax(0,1fr))}}dl{{grid-template-columns:56px 1fr;gap:7px 10px}}}}
</style></head>
<body><main><header><div class="date">Datascape · 2026년 11월 24일 · 시각 검토 후보</div><h1>북산사계 재구성 v04</h1>
<p>P4 후반부터 하단의 종이를 수면으로 열고, P5–P8의 중경을 큰 수관과 암군 중심으로 다시 배치했다. P1–P2의 봄과 P3의 v03 구도를 이어 한 가지 전 구간 후보로 비교했다.</p></header>
<nav><a href="#overview">전체 비교</a><a href="#map">뭍과 수면</a><a href="#detail">중경 확대</a><a href="#layers">INK · COLOR</a><a href="#audit">검증</a></nav>
<section id="overview"><h2>P1–P8 전체 비교</h2>
{figure(REVIEW/"P1_P8_v04.png","v04 전체 · INK + COLOR")}
{figure(REVIEW/"P1_P8_v03_v04.jpg","위 v03 · 아래 v04 · 같은 축척")}
<dl>
<dt>봄</dt><dd>P1–P2의 개방부, 밀도, 색과 겹침을 비교 기준으로 삼았다. P1–P3 개별 합성 이미지와 레이어 벡터를 바이트 단위로 대조했다.</dd>
<dt>여름</dt><dd>P3의 중경 호흡을 유지했다. P4 후반에서 낮은 수면이 들어오고, 푸른 수관과 돌 턱을 함께 묶어 가을의 첫 물가로 넘겼다.</dd>
<dt>가을</dt><dd>P5에 큰 절리 암군과 수관을 모으고 P6에 이어지는 층리 암군과 높은 사면을 두었다. 물 가운데는 낮은 암초 하나만 남겼다. 청록에서 황갈색으로 넘어가는 색을 식생과 물가의 땅에 걸쳤다.</dd>
<dt>겨울</dt><dd>P7의 암반 턱과 P8의 맞은편 사면을 중경의 두 축으로 삼았다. 자란 가지와 노출 암면을 서로 다른 높이로 배치했다. P7에서 시작한 하늘빛과 푸른 색, 보라 계열을 P8의 암면·가지 주변과 지면색에서 서서히 드러냈다. 수면은 P8 화면의 약 {exit_percent:.0f}% 지점에서 닫힌다.</dd>
</dl></section>
<section id="map"><h2>뭍과 열린 수면, 제외한 지형</h2>
{figure(REVIEW/"P4_P8_LAND_OPEN_WATER_MASK.png","위쪽은 수면과 뭍의 투영 범위다. 아래쪽은 v03의 선 중 새 수면과 겹쳐 제외된 구간이다.")}
<p>제공된 첫 도판의 한쪽 암벽과 낮은 섬, 두 번째 도판의 겹친 물가와 넓게 열린 종이를 구도의 참고점으로 삼았다. P5–P7에서는 뭍을 비대칭으로 모아 물이 늘 아래로 열리게 했다. 물가에서는 바위 발치와 수목 뿌리에 짧은 색선을 붙이고, 선의 간격을 풀어 중경과 먼 지형이 이어지게 했다.</p>
<p>수면은 하단과 접한 하나의 투영 영역으로 정의했다. 섬은 그 영역에서 제외했다. 기존 A·INK·COLOR와 새 오브젝트 선을 벡터 단계에서 자르고, v03의 물결선과 물가에 맞춰 배치했던 줄기를 걷어냈다.</p>
</section>
<section id="detail"><h2>P5–P8 중경과 물가</h2>
<p>P5–P8에서 큰 수관과 암군은 주 덩어리를 이루고, 중간 크기 군집은 높은 사면과 물가 사이를 받친다. 작은 돌과 발치색은 지면이 꺾이거나 물가와 만나는 곳에 놓았다. 바위마다 독립된 외곽과 면 방향을 두고, 앞쪽 암괴가 뒤쪽 선을 가리도록 했다. 겹친 수관은 하나의 군집 영역 안에서 정리했다.</p>
{"".join(plates)}
<div class="panels">{"".join(all_panels)}</div>
</section>
<section id="layers"><h2>INK와 COLOR</h2>
{figure(REVIEW/"P1_P8_ink.png","INK만 표시 · 물가 윤곽, 중경 군집과 D 구조")}
{figure(REVIEW/"P1_P8_color.png","COLOR만 표시 · 황갈색과 청회색의 연결, 암면과 뿌리 주변의 색")}
<p>D선은 중경의 굴곡을 이미 설명하는 A선 일부를 부드럽게 강조했다. 강조 구간의 원래 A 중심선은 중복을 줄이기 위해 들어냈다. 색은 수면을 가로지르지 않고 바깥쪽 식생, 암면과 뿌리 부근에 머문다.</p>
</section>
<section id="audit"><h2>밀도와 벡터 검증</h2>
{table(p)}
<p>먹선과 색선의 수치는 패널별 중심선 길이이며, 중경은 모든 패널에 동일하게 상단에서 425–750mm 구간을 적용했다. 수면 비율은 각 패널 전체 면적 기준이다. 수목과 암괴는 이번에 배치한 개수다. P5–P8의 패널별 주 수목 높이는 약 88–117mm, 주 암괴 폭은 약 105–133mm다.</p>
<p>v03 중심선 중 새 수면에 들어가는 구간은 {removed}였다. 기존 물결선은 이 집계에서 제외했다. P4–P8의 새 JSON과 SVG 출력에서 수면 내부로 들어가는 최종 중심선 길이는 검증 허용 오차 0.000001mm 이내에서 0이었다. 수치는 물리적 붓 자국의 폭이나 번짐을 가정하지 않는다.</p>
<p>화면상 가장 크게 달라진 부분은 하단 여백의 연결과 중경 오브젝트의 크기 차이다. P5–P8의 중경은 서로 비교해도 암괴와 수관의 높이 차이가 분명하다. 물가에서 남긴 종이가 실제로도 충분히 깨끗한지, 큰 수관과 암면의 먹이 지나치게 합쳐지는지는 이후 소규모 출력으로 확인할 항목이다.</p>
</section></main></body></html>"""
    (ROOT/TITLE).write_text(html,encoding="utf-8")


if __name__=="__main__":
    report()
