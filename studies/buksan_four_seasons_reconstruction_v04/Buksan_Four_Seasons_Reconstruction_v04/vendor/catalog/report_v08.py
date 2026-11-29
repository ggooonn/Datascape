"""Build the standalone Korean artistic review for the v08 distribution."""
from base64 import b64encode
from html import escape
import json

from .atlas_v08 import INDEX
from .geometry import ROOT

CHAPTERS = {
    "vegetation": ("식생의 형태와 수관",
        "P/B/U/W의 줄기와 가지를 관찰한 뒤, 같은 계열의 크기 변화와 근·중·원경을 비교한다. 겹친 B/W는 개체 골격을 남기고 잎의 공유 영역에 짧은 획을 나누어 넣는다."),
    "rocks": ("암괴의 형태·표면과 거리",
        "실루엣에서 먼저 면의 성격을 정하고, 표면선을 암괴마다 정한 국소 면 방향으로 놓는다. 층상·절리·풍화형은 같은 군 안에서 면 결을 공유한다. 앞 암괴 경계에서 뒤층의 표면선이 멈추는 배치를 권한다."),
    "color": ("채색과 접지",
        "식생은 겹친 수관의 밀도, 암괴는 보이는 면과 발치의 방향을 따라 색을 받는다. 색선과 먹선을 분리한 판에서 실제 선의 범위와 경계 가림을 비교할 수 있다."),
    "seasons": ("계절 변화",
        "고정된 장소에서 봄·여름·가을·겨울을 나란히 보고, 다른 군집의 계절 구성도 비교한다. 겨울은 여름 수관을 희석하는 대신 가지의 구조와 드러나는 지면을 중심으로 읽힌다."),
}

NEW = [
    ("01_GROUND", "같은 접지에서 지면색 3안 비교",
     "왼쪽과 오른쪽 수관의 뿌리, 중앙 암괴의 발치에서 선이 서로 다른 높이를 유지한다. 체크포인트안은 발치의 연속감이 강하고, 절제안은 가까운 발치 사이의 여백이 더 넓다."),
    ("02_COMPOSITIONS_A", "봄·여름 조합",
     "봄은 양옆 식생 사이의 열린 둔덕과 층상암이 대비된다. 여름은 공유 수관의 밀도가 높고 둥근 중형 암괴가 시선을 낮춰 준다."),
    ("03_COMPOSITIONS_B", "가을·겨울 조합",
     "가을의 절리암은 한쪽에 무게를 두고 가운데를 비운다. 겨울은 열한 암괴가 여러 깊이를 만들고, 성긴 가지와 접지색이 드러난 암반을 보조한다."),
]

CSS = """
:root {color:#24312b;background:#f6f3e9;font-family:"Noto Sans CJK KR","Apple SD Gothic Neo",system-ui,sans-serif}
* {box-sizing:border-box} body {max-width:1120px;margin:auto;padding:clamp(18px,5vw,82px);line-height:1.65}
header {border-top:2px solid #67806e;padding-top:1.1em;margin-bottom:2.5em}
h1 {font-size:clamp(2rem,5vw,3.5rem);letter-spacing:-.065em;line-height:1.16;margin:.2em 0}
h2 {letter-spacing:-.04em;line-height:1.3;margin-top:0} h3 {margin:1.1em 0 .2em}
p {max-width:76ch} section {margin-top:3.8em;padding-top:1.6em;border-top:1px solid #c1c7b9}
nav {display:flex;flex-wrap:wrap;gap:.65em 1.5em;border-block:1px solid #c1c7b9;padding-block:.8em}
a {color:#325449;text-underline-offset:.22em} .date {color:#5d6b60;font-size:.92rem} .figure-note {font-size:.95rem}
table {border-collapse:collapse;width:100%;font-size:.94rem;font-variant-numeric:tabular-nums}
th,td {padding:.55em .65em;text-align:left;border-bottom:1px solid #d6d8ce}
th {background:#e9e9df} .table {overflow-x:auto} figure {margin:1.8rem 0}
figure img {width:100%;height:auto;display:block;border:1px solid #d0d1c4;border-radius:7px}
figcaption {margin-top:.38rem;color:#516357;font-size:.92rem}
details {margin:1em 0;border:1px solid #d0d1c4;border-radius:7px;padding:.5em .85em;background:#f9f7f0}
summary {cursor:pointer;font-weight:650} footer {margin-top:4rem;font-size:.9rem;color:#52645b}
"""


def figure(path, label, detail=False):
    encoded = b64encode(path.read_bytes()).decode("ascii")
    caption = escape(label)
    block = f'<figure><img src="data:image/png;base64,{encoded}" alt="{caption}"><figcaption>{caption}</figcaption></figure>'
    return f"<details><summary>{caption}</summary>{block}</details>" if detail else block


def table(headers, rows):
    titles = "".join(f"<th scope=col>{escape(h)}</th>" for h in headers)
    content = "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows)
    return f'<div class="table"><table><thead><tr>{titles}</tr></thead><tbody>{content}</tbody></table></div>'


def build():
    audit = json.loads((ROOT / "audit/verification.json").read_text())
    vals = audit["ground_patch_comparison"]
    check = vals["checkpoint"]
    ground_table = table(("시편", "지면색 획", "총 길이", "평균 길이", "기준 대비 평균"),
                        ((name, q["strokes"], f'{q["length_mm"]:.2f} mm', f'{q["mean_mm"]:.2f} mm',
                         f'+{(q["mean_ratio"] - 1)*100:.1f}%' if "mean_ratio" in q else "기준")
                        for name, q in (("v07", vals["v07"]), ("v08 절제안", vals["light"]), ("v08 체크포인트안", check))))
    names = {"spring": "봄", "summer": "여름", "autumn": "가을", "winter": "겨울"}
    scenes = table(("조합", "개체", "암괴", "먹선", "색선", "총 선 길이", "시드"),
                   ((names[q["key"]], q["specimens"], q["rocks"], q["ink_paths"], q["color_paths"],
                     f'{q["all_path_mm"]:,.1f} mm', q["seed"]) for q in audit["combinations"]))
    out = [f"""<!doctype html><html lang="ko"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Datascape 절차형 식생·암괴 카탈로그 v08</title><style>{CSS}</style><body>
    <header><p class="date">Datascape · 2026.11.19</p><h1>절차형 식생·암괴 카탈로그 v08</h1>
    <p>접지색의 길이와 밀도만 조정하고, 식생·암괴·채색·계절 변형을 26개 도판으로 정리했다.
    새 조합 네 장면은 서로 다른 공간에서 이 생성 규칙을 함께 쓸 수 있는지 검토한 연구 시편이다.</p></header>
    <nav aria-label="목차"><a href="#ground">지면색</a><a href="#scenes">계절별 조합</a>
    <a href="#vegetation">식생</a><a href="#rocks">암괴</a><a href="#color">채색</a>
    <a href="#seasons">계절 변환</a><a href="#validation">검증과 이후 적용</a></nav>
    <main><section id="ground"><h2>뿌리와 발치의 지면색</h2>
    <p>v07의 뿌리점과 가시 암괴 발치를 중심으로 획을 가로로 늘린다. 기존 획 사이에 옅은 획을 끼우고,
    암괴로 가린 선분과 가까이에서 길게 중복되는 후보를 걷어낸다. A선 영향, 팔레트, 압력 범위는 이전 규칙을 유지했다.</p>
    {ground_table}
    <p>같은 시편에서 체크포인트안은 획 수 {check["count_ratio"]:.2f}배와 평균 길이 +{(check["mean_ratio"]-1)*100:.1f}%를 보였다.
    작은 축척이나 발치가 밀집한 장면은 절제안의 여백이 더 잘 남으므로 두 설정을 함께 보존했다.</p>"""]
    for seq, (key, title, note) in enumerate(NEW):
        if seq == 1:
            out.append(f'</section><section id="scenes"><h2>계절별 독립 조합</h2>{scenes}')
        out.append(f"<h3>{title}</h3><p class=figure-note>{note}</p>")
        out.append(figure(ROOT / "review" / f"{key}.png", title))
    out.append("</section>")
    for key, (title, description) in CHAPTERS.items():
        out.append(f'<section id="{key}"><h2>{title}</h2><p>{description}</p>')
        for chapter, v, code, label in INDEX:
            if chapter == key:
                out.append(figure(ROOT / "atlas" / f"v{v:02}_{code}.png", f"{label} · v{v:02}", True))
        out.append("</section>")
    out.append(f"""<section id="validation"><h2>재현 검증과 이후 적용</h2>
    <p>같은 배치의 접지색 이외 {audit["unchanged_nonground_paths"]}개 경로가 일치했다.
    비교 시편과 네 조합 모두에서 숨은 접점의 채색과 암괴 내부 침범은 0건이었다.
    같은 환경에서 다시 생성한 SVG·벡터·감사 출력 {audit["regenerated_exports_byte_identical"]}개는 바이트 단위로 일치했다.</p>
    <p>평균 길이와 획 수는 시편 크기, 깊이, 가림에 따라 달라진다. 선이 가장 가까운 구간에서
    안료 농도와 종이 흡수가 겹침을 얼마나 허용하는지는 작은 실물 시편에서 판단한다.
    카탈로그 선택 경로는 개별 식생과 암괴 정리, 같은 장소의 계절 변환, 독립 조합, 작품별 적용 검토 순이다.
    기계 실행과 원작에 적용할 설정은 실물 검증 이후 확정한다.</p></section></main>
    <footer>Datascape 연구 체크포인트 · v08</footer></body></html>""")
    file = ROOT / "docs/Datascape_Procedural_Catalog_Refinement_v08_REVIEW_KO.html"
    file.write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    build()
