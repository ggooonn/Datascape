# Datascape · 북산사계 재구성 v04

2026년 11월 24일 시각 검토 후보. 정리된 결과는 `Datascape_Buksan_Four_Seasons_v04_REVIEW_KO.html`에서 볼 수 있다.

| 위치 | 내용 |
|---|---|
| `review/` | 전체 합성, INK, COLOR, v03 대비, 동일 좌표 확대와 P4–P8 수면 도판 |
| `vectors/` | 패널별 SVG 레이어와 계절쌍 벡터 기록 |
| `source/` · `inputs/` | 구도 생성, 벡터 제외, 시각화 및 검증 코드와 고정 시드·입력 |
| `vendor/catalog/` | Datascape Procedural Vegetation & Rock Catalog v08의 재사용 모듈 |
| `reference/` | v03의 비교 이미지와 고정 벡터 입력, 원본 SHA-256 목록 |
| `audit/` | 면적, 경로 길이, 오브젝트 및 마스킹 검증 |

P1–P3의 승인·검토 이미지와 SVG 레이어는 v03 기준을 그대로 사용했다. P4–P8의 기존 배경을 넓은 수면에서 벡터 단위로 제외하고, 남은 뭍의 중경 지형과 수목·암군을 재구성했다. 개별 SVG는 `.svg.gz`이며 압축을 풀면 브라우저나 벡터 편집기에서 열 수 있다.

## 재현

Python 3.12 이상과 `requirements.txt`에 고정된 패키지를 사용한다. 도판의 한국어 머리글에는 Noto CJK 글꼴을 사용한다.

```sh
python -m pip install -r requirements.txt
PYTHONPATH=vendor python source/build.py
PYTHONPATH=vendor python source/report.py
```

기준 벡터는 v03 보존본에서 가져왔다. 중경 오브젝트의 수평 및 수직 위치, 규모, 암군 계열, 수면 경계 제어점과 난수 시드는 `inputs/open_water.json`에 있다. 기준 도판과 비교 방식, 화면 검토 및 물리 검증 항목은 한국어 보고서에 정리했다.
