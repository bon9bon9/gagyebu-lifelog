# -*- coding: utf-8 -*-
"""데모 검증 — 목 API(docs)의 답이 진짜 백엔드(app.py)의 답과 같은지 대조합니다.

이 파일이 확인하는 것
  1) 모든 화면의 답: app.py(Flask test client) vs tools/mock_api.js(브라우저에서 계산)
     — 하루/일정/장소/사람/돈 화면과 검색까지, 샘플 데이터의 모든 날짜·장소·사람·내역에 대해 비교
  2) 화면 동작: docs/index.html 을 브라우저로 열어 다섯 탭·상세 화면·검색·사진이 뜨는지,
     콘솔 오류가 없는지 (Playwright)

사용
    python tools/verify_demo.py            # 답 대조 + 화면 확인
    python tools/verify_demo.py --api-only # 답 대조만
"""

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DOCS_INDEX = "file://" + os.path.join(ROOT, "docs", "index.html")


# ---------------------------------------------------------------------------
# 1) 답 대조용 URL 목록
# ---------------------------------------------------------------------------
def urls_to_check():
    import app  # noqa: WPS433

    client = app.app.test_client()
    load = client.get("/api/load").get_json()
    days = client.get("/api/days").get_json()["days"]
    places = client.get("/api/places").get_json()["places"]
    people = client.get("/api/people").get_json()["people"]
    promises = client.get("/api/promises").get_json()["promises"]

    urls = ["api/load", "api/days", "api/places", "api/people", "api/promises", "api/budgets"]
    for d in days:
        urls.append("api/day?date=" + d["date"])
    for p in promises:
        urls.append("api/promise?id=%d" % p["id"])
    for p in places:
        urls.append("api/place?placeId=" + p["placeId"])
    for person in people:
        urls.append("api/person?name=" + person["name"])
        for alias in (person.get("aliases") or [])[:2]:
            urls.append("api/person?name=" + alias)
    for m in load["months"]:
        urls.append("api/month?month=%s&includeExcluded=0" % m["month"])
        urls.append("api/month?month=%s&includeExcluded=1" % m["month"])
    for cat in load["categories"]:
        urls.append("api/month?month=%s&includeExcluded=0&category=%s" % (load["months"][-1]["month"], cat))
    for t in client.get("/api/month?month=%s&includeExcluded=1" % load["months"][-1]["month"]).get_json()["transactions"]:
        urls.append("api/tx?id=%d" % t["id"])
    queries = ["한지우", "지우", "윤도현", "도현", "서하늘", "정하윤", "멘토님",
               "달빛카페", "별책서점", "소담국밥", "연수", "독서모임", "커리어 상담",
               "2026-12-10", "12/10", "12월 10일", "2026-12", "없는검색어"]
    for q in queries:
        urls.append("api/search?q=" + q)
    return urls


# ---------------------------------------------------------------------------
# 2) 목 API 불러오기 (Playwright로 브라우저에서 실행)
# ---------------------------------------------------------------------------
def collect_mock(urls, shot_dir=None):
    from playwright.sync_api import sync_playwright

    out = {}
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: errors.append(m.type + ": " + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.goto(DOCS_INDEX, wait_until="load")
        page.wait_for_timeout(800)
        for u in urls:
            out[u] = page.evaluate("u => window.__demoApi.handle(u, null)", u)
        browser.close()
    return out, errors


def run_ui_check(shot_dir=None):
    from playwright.sync_api import sync_playwright

    report = {"tabs": {}, "errors": [], "details": {}}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for w, h, tag in ((390, 844, "m"), (1280, 900, "d")):
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=2)
            errs = []
            page.on("console", lambda m: errs.append(m.type + ": " + m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
            page.goto(DOCS_INDEX, wait_until="load")
            page.wait_for_timeout(1200)
            if shot_dir:
                page.screenshot(path=os.path.join(shot_dir, "docs-%s-01-days.png" % tag))

            for tab in ["days", "promises", "places", "people", "money"]:
                sel = '[data-act="tab"][data-tab="%s"]' % tab
                if page.query_selector(sel):
                    page.click(sel)
                else:
                    page.evaluate("t => window.S && (window.S.tab = t)", tab)
                    page.evaluate("window.render && window.render()")
                page.wait_for_timeout(700)
                info = page.evaluate("""() => {
                  const v = document.querySelector('#view');
                  return { text: (v ? v.innerText : '').replace(/\\s+/g,' ').trim().slice(0, 160),
                           nodes: v ? v.querySelectorAll('*').length : 0 };
                }""")
                report["tabs"][tab + "-" + tag] = info
                if shot_dir:
                    page.screenshot(path=os.path.join(shot_dir, "docs-%s-tab-%s.png" % (tag, tab)))

            # 달력: 날짜 칸을 골라 '이 날 자세히 보기'까지 눌러 본다
            tab_btn = page.query_selector('[data-act="tab"][data-tab="days"]')
            if tab_btn:
                tab_btn.click()
                page.wait_for_timeout(500)
            cell = page.query_selector(".grid7 .cell[data-act=\"daypick\"]:not(.empty)")
            if cell:
                date = cell.get_attribute("data-date")
                cell.click()
                page.wait_for_timeout(400)
                more = page.query_selector('[data-act="day"][data-date="%s"].btn.wide' % date)
                if more:
                    more.click()
                    page.wait_for_timeout(1000)
                report["details"]["day-" + tag] = {
                    "date": date,
                    "text": page.evaluate(
                        "() => (document.querySelector('#layer')||document.body)"
                        ".innerText.replace(/\\s+/g,' ').trim().slice(0,160)"),
                    "photos": page.evaluate("() => document.querySelectorAll('#layer .phimg').length"),
                }
                if shot_dir:
                    page.screenshot(path=os.path.join(shot_dir, "docs-%s-daydetail.png" % tag))
                back = page.query_selector('#layer [data-act="back"]')
                if back:
                    back.click()
                    page.wait_for_timeout(500)

            # 사진이 실제로 그려졌는지 (아틀라스 칸 잘라 그리기)
            report["photos-" + tag] = page.evaluate(
                """() => { const els = [...document.querySelectorAll('.phimg')];
                           return { count: els.length,
                                    painted: els.filter(e => { const i = e.querySelector('img');
                                      return i && i.complete && i.naturalWidth > 0; }).length }; }""")
            report["errors"] += errs
            page.close()
        browser.close()
    return report


# ---------------------------------------------------------------------------
# 3) 비교
# ---------------------------------------------------------------------------
def diff(a, b, path="", out=None):
    if out is None:
        out = []
    if len(out) > 40:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append("%s.%s: 서버에 없음(데모만)" % (path, k))
            elif k not in b:
                out.append("%s.%s: 데모에 없음" % (path, k))
            else:
                diff(a[k], b[k], path + "." + k, out)
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append("%s: 목록 길이 %d != %d" % (path, len(a), len(b)))
        for i in range(min(len(a), len(b))):
            diff(a[i], b[i], "%s[%d]" % (path, i), out)
        return out
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        if abs(a - b) > 1e-9:
            out.append("%s: %r != %r" % (path, a, b))
        return out
    if a != b:
        out.append("%s: %r != %r" % (path, a, b))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api-only", action="store_true")
    ap.add_argument("--shots", default="")
    args = ap.parse_args()

    import app  # noqa: WPS433
    client = app.app.test_client()

    urls = urls_to_check()
    mock, js_errors = collect_mock(urls)
    bad = 0
    for u in urls:
        served = client.get("/" + u)
        if served.status_code != 200:
            print("서버 오류", u, served.status_code)
            bad += 1
            continue
        want = served.get_json()
        d = diff(want, mock[u], u)
        if d:
            bad += 1
            print("\n[불일치]", u)
            for line in d[:8]:
                print("   ", line)
    print("\n답 대조: %d/%d 일치" % (len(urls) - bad, len(urls)))
    if js_errors:
        print("자바스크립트 오류:", js_errors[:5])

    if not args.api_only:
        ui = run_ui_check(args.shots or None)
        print("\n화면 확인")
        for k, v in ui["tabs"].items():
            print("  탭", k, "→", (v.get("text") or "")[:70], "| 요소", v.get("nodes"))
        for k, v in ui.items():
            if k.startswith("photos-"):
                print("  사진", k, v)
        print("  상세", {k: (v.get("text") or "")[:70] for k, v in ui["details"].items()})
        if ui["errors"]:
            print("  콘솔 오류:", ui["errors"][:10])
        else:
            print("  콘솔 오류: 없음")

    raise SystemExit(0 if bad == 0 else 1)


if __name__ == "__main__":
    main()
