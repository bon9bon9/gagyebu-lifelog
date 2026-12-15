# -*- coding: utf-8 -*-
"""정적 데모 빌더 — Flask 없이 GitHub Pages에서 도는 docs/index.html 을 만듭니다.

하는 일
  1) sample_data.py 로 샘플 SQLite 를 만들고, 표 내용을 docs/sample-data.js 로 내보냅니다.
  2) 최상위 index.html(서버용 프론트)을 읽어 docs/index.html 을 만듭니다.
     - sample-data.js · mock-api.js 를 먼저 불러오게 <script> 두 줄을 넣고
     - 사진 아틀라스 좌표(PHOTO_ATLAS)를 데모용 일러스트 아틀라스로 바꾸고
     - '포트폴리오 데모' 안내 띠를 붙입니다.

사용
    python tools/make_sample_photos.py      # 데모 사진 아틀라스 (한 번만)
    python tools/build_static.py            # docs/index.html + docs/sample-data.js
"""

import json
import os
import re
import sqlite3
import sys

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import sample_data  # noqa: E402
import make_sample_photos  # noqa: E402

TABLES = {
    "transactions": ["id", "date", "time", "kind", "category", "subcategory", "description",
                     "amount", "method", "travel", "reason", "memo", "source"],
    "places": ["place_id", "name", "name_source", "custom_name", "first_visit", "last_visit",
               "city", "lat", "lng", "people"],
    "visits": ["id", "date", "start_time", "end_time", "place_name", "custom_name",
               "user_place_id", "source", "merchant", "city", "place_id", "lat", "lng",
               "stay_minutes", "travel"],
    "photos": ["ig_id", "kind", "posted_at", "posted_date", "description", "permalink",
               "matched_date", "matched_place_id", "matched_place_name", "confidence",
               "collection", "user_date", "user_place_id", "detached"],
    "promises": ["id", "date", "end_date", "start_time", "title", "place_name", "people",
                 "display_people", "basis", "confidence", "place_id", "calendar_event", "deleted"],
    "day_logs": ["date", "summary", "events", "people", "cities", "travel"],
    "budgets": ["id", "category", "monthly_limit"],
    "app_settings": ["key", "value"],
}

NOTICE = (
    '<div style="margin:10px 14px 0;padding:9px 12px;border:1px dashed var(--border);'
    'border-radius:12px;background:var(--surface-2);font-size:12px;line-height:1.6;'
    'color:var(--dim)">'
    '<b style="color:var(--text)">포트폴리오 데모</b> — 모두 가상의 샘플 데이터입니다. '
    '화면 안에서 추가·수정한 내용은 이 페이지에서만 반영되고 새로고침하면 사라져요.'
    '</div>\n<main>'
)


def dump_tables():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(sample_data.seed_sql())
    out = {}
    for table, cols in TABLES.items():
        rows = con.execute('SELECT %s FROM "%s"' % (", ".join('"%s"' % c for c in cols), table)).fetchall()
        out[table] = [dict(r) for r in rows]
    out["people"] = sample_data.PEOPLE
    out["dateAccountDebits"] = sample_data.DATE_ACCOUNT_DEBITS
    return out


def atlas_mapping():
    """데모 사진 아틀라스의 칸 좌표. 그림이 없으면 먼저 그립니다."""
    f_path = os.path.join(ROOT, "docs", "photos", "atlas-f-00.jpg")
    t_path = os.path.join(ROOT, "docs", "photos", "atlas-t-00.jpg")
    if not (os.path.exists(f_path) and os.path.exists(t_path)):
        make_sample_photos.main()
    ids = make_sample_photos.IDS
    tw, th = Image.open(t_path).size
    fw, fh = Image.open(f_path).size
    tc, fw_cell, fh_cell = make_sample_photos.T_CELL, make_sample_photos.F_W, make_sample_photos.F_H
    t = {}
    for i, ig in enumerate(ids):
        col, row = i % make_sample_photos.T_COLS, i // make_sample_photos.T_COLS
        t[ig] = [0, col * tc, row * tc, tc, tc]
    f = {}
    for i, ig in enumerate(ids):
        col, row = i % make_sample_photos.F_COLS, i // make_sample_photos.F_COLS
        f[ig] = [1, col * fw_cell, row * fh_cell, fw_cell, fh_cell, fw_cell, fh_cell]
    return {
        "n": [["atlas-t-00.jpg", tw, th], ["atlas-f-00.jpg", fw, fh]],
        "t": t,
        "f": f,
    }


def build():
    data = dump_tables()
    js = ("/* 가계부 · 라이프로그 — 데모용 샘플 데이터 (모두 가상)\n"
          " * sample_data.py 에서 tools/build_static.py 가 그대로 뽑아냈습니다. 직접 고치지 마세요.\n"
          " */\nwindow.SAMPLE_DB = "
          + json.dumps(data, ensure_ascii=False, indent=0)
          + ";\n")
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    with open(os.path.join(ROOT, "docs", "sample-data.js"), "w", encoding="utf-8") as fh:
        fh.write(js)

    # 목 API 도 docs 로 복사 (브라우저가 그대로 불러 씁니다)
    with open(os.path.join(ROOT, "tools", "mock_api.js"), encoding="utf-8") as fh:
        mock_src = fh.read()
    with open(os.path.join(ROOT, "docs", "mock-api.js"), "w", encoding="utf-8") as fh:
        fh.write(mock_src)

    # 사진 아틀라스를 루트(Flask용)와 docs(GitHub Pages용) 양쪽에서 쓸 수 있게 맞춥니다.
    make_sample_photos.main() if not os.path.exists(
        os.path.join(ROOT, "docs", "photos", "atlas-f-00.jpg")) else None
    root_photos = os.path.join(ROOT, "photos")
    os.makedirs(root_photos, exist_ok=True)
    for name in ("atlas-t-00.jpg", "atlas-f-00.jpg"):
        with open(os.path.join(ROOT, "docs", "photos", name), "rb") as src:
            with open(os.path.join(root_photos, name), "wb") as dst:
                dst.write(src.read())

    src_html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()

    # 1) 사진 아틀라스 좌표 교체 (개인 사진 자리에 데모 일러스트가 들어가도록)
    mapping = atlas_mapping()
    new_atlas = "const PHOTO_ATLAS = " + json.dumps(mapping, ensure_ascii=False) + ";"
    src_html, n = re.subn(r"^const PHOTO_ATLAS = .*;$", new_atlas, src_html, count=1, flags=re.M)
    if n != 1:
        raise SystemExit("PHOTO_ATLAS 줄을 찾지 못했어요.")

    # 1-1) 글꼴은 docs/ 에만 두고, 서버용(index.html)은 그쪽을 본다
    src_html = src_html.replace('url("IBMPlexSansKR-', 'url("docs/IBMPlexSansKR-')

    # 1-2) 서버용(index.html) 되쓰기 → 루트에서 python app.py 로 열면 이 파일이 쓰인다
    with open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(src_html)

    # docs/ 안에서는 글꼴이 같은 폴더에 있으므로 경로를 되돌린다
    html = src_html.replace('url("docs/IBMPlexSansKR-', 'url("IBMPlexSansKR-')

    # 2) 데모 스크립트 두 개를 본 스크립트 앞에 넣기
    marker = html.rindex("<script>\n\"use strict\";")
    inject = ('<script src="sample-data.js"></script>\n'
              '<script src="mock-api.js"></script>\n')
    html = html[:marker] + inject + html[marker:]

    # 3) 안내 띠
    html = html.replace("<main>", NOTICE, 1)

    out_path = os.path.join(ROOT, "docs", "index.html")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    print("docs/sample-data.js", round(os.path.getsize(os.path.join(ROOT, "docs", "sample-data.js")) / 1024), "KB",
          "| 거래", len(data["transactions"]), "· 방문", len(data["visits"]),
          "· 사진", len(data["photos"]), "· 일정", len(data["promises"]))
    print("index.html / docs/index.html", round(os.path.getsize(out_path) / 1024), "KB")


if __name__ == "__main__":
    build()
