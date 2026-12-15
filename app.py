# -*- coding: utf-8 -*-
"""가계부 · 라이프로그 — 백엔드.

일정·방문·결제·사진 네 가지 데이터를 '만남일' 기준으로 엮는 서버 코드.

- 하루: 캘린더 일정 + 방문 + 결제를 '만남일' 기준으로 묶는다.
  자정 넘어 결제한 택시·술·식비·카페(00:00~02:59)는 전날 약속의 귀가로 본다.
- 정산: 일정에 그 사람이 있고, 만남일이 일정 기간~끝난 뒤 14일 안일 때만 연결한다.
  (앞쪽으로만. 나중 일정에는 붙이지 않는다. 수동 해제는 settlement_overrides)
- 공동 통장: 명세서(dateAccountDebits)와 날짜·금액이 맞는 행만 인정한다.
  미리 결제한 것은 그 사람과 만난 날로 세지 않는다.
- 금액은 지출 음수, 수입·받은 돈 양수. 실소비 = -(expense + received).

이 파일은 공개 포트폴리오용이라 사람 이름은 모두 가상 인물(sample_data.PEOPLE)로 바뀌어 있다.
"""

import csv
import io
import json
import os
import re
import sqlite3
import sys

from flask import Flask, Response, jsonify, request, send_from_directory

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE)
DB_PATH = os.path.join(DATA_DIR, "gagyebu.db")
SEED_SQL = os.path.join(BASE, "seed_dump.sql")
SEED_EXPORT = os.path.join(BASE, "seed_export.json")

MAX_BYTES = 192 * 1024

app = Flask(__name__)
try:
    app.json.ensure_ascii = False
except Exception:
    pass

if BASE not in sys.path:
    sys.path.insert(0, BASE)

try:  # 씨앗 데이터는 sample_data.py 안에 함께 들어 있어요(레포에는 .sql·.json을 싣지 않아요).
    import sample_data as _seedmod

    _SEED = _seedmod.SEED_EXPORT
except Exception:  # 파일로 두고 돌려 볼 때
    _seedmod = None
    with open(SEED_EXPORT, encoding="utf-8") as _f:
        _SEED = json.load(_f)

PEOPLE = _SEED.get("people", [])
DATE_ACCOUNT_DEBITS = _SEED.get("dateAccountDebits", [])
SEED_SETTINGS = {s["key"]: s["value"] for s in _SEED.get("appSettings", [])}

CANONICAL_PERSON = {}
for _p in PEOPLE:
    CANONICAL_PERSON[_p["name"]] = _p["name"]
    for _a in _p.get("aliases", []):
        CANONICAL_PERSON[_a] = _p["name"]

# 내 별명 — 사람 목록에서 빼고 싶은 토큰.
USER_NICKNAMES = {"나", "본인"}
# 공동 통장을 함께 쓰는 사람 · 멘토로 표시할 사람 (모두 가상 인물)
DATE_PARTNER = "윤도현"
MENTOR_NAME = "정하윤"
PERSON_DAY_EXCLUDED_CATEGORIES = {"가족/용돈", "계비"}
SETTLEMENT_WINDOW_DAYS = 14

# 명세서에 없이 모임통장으로 나간 것으로 이미 확인된 지출 (샘플에서는 비어 있음)
CONFIRMED_GROUP_SPENDS = []

KIND_LABEL = {"expense": "소비", "income": "수입", "received": "받은 돈", "excluded": "제외"}

# --------------------------------------------------------------------------
# DB
# --------------------------------------------------------------------------


def init_db(con):
    if _seedmod is not None:
        con.executescript(_seedmod.seed_sql())
    else:
        with open(SEED_SQL, encoding="utf-8") as f:
            con.executescript(f.read())
    con.execute(
        "CREATE TABLE IF NOT EXISTS settlement_overrides ("
        "tx_id INTEGER PRIMARY KEY, promise_id INTEGER NOT NULL, detached_at INTEGER NOT NULL)"
    )
    con.commit()


def db():
    os.makedirs(DATA_DIR, exist_ok=True)
    fresh = not os.path.exists(DB_PATH)
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    if fresh:
        init_db(con)
    return con


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def one(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


# --------------------------------------------------------------------------
# 날짜 · 금액 helpers
# --------------------------------------------------------------------------


def shift_date(date, delta):
    y, m, d = (int(x) for x in date.split("-"))
    import datetime

    dt = datetime.date(y, m, d) + datetime.timedelta(days=delta)
    return dt.isoformat()


def day_diff(a, b):
    import datetime

    def parse(s):
        y, m, d = (int(x) for x in s.split("-"))
        return datetime.date(y, m, d)

    return (parse(b) - parse(a)).days


def month_range(month):
    y, m = (int(x) for x in month.split("-"))
    if m == 12:
        nxt = f"{y + 1}-01-01"
    else:
        nxt = f"{y}-{m + 1:02d}-01"
    return f"{month}-01", nxt


def minutes_of_day(hhmm):
    if not hhmm:
        return None
    try:
        h, m = (int(x) for x in hhmm[:5].split(":"))
    except Exception:
        return None
    return h * 60 + m


def hhmm(t):
    return t[:5] if t else None


def won(n):
    return f"{int(n):,}원"


# --------------------------------------------------------------------------
# 사람 · 별명
# --------------------------------------------------------------------------


def split_people(s):
    if not s:
        return []
    out = []
    for raw in s.split("|"):
        token = raw.strip()
        if not token or token in USER_NICKNAMES:
            continue
        name = CANONICAL_PERSON.get(token, token)
        if name not in out:
            out.append(name)
    return out


def canonical_person(token):
    if not token:
        return token
    return CANONICAL_PERSON.get(token.strip(), token.strip())


def resolve_person(q):
    if q in USER_NICKNAMES:
        return None
    for p in PEOPLE:
        if p["name"] == q or q in p.get("aliases", []):
            return p
    if len(q) < 2:
        return None
    for p in PEOPLE:
        if q in p["name"]:
            return p
        for a in p.get("aliases", []):
            if len(a) >= 2 and (q in a or a in q):
                return p
    return None


def person_terms(person):
    terms = [person["name"]]
    for a in person.get("aliases", []):
        if len(a) >= 2:
            terms.append(a)
    return terms


def tx_matches_terms(t, terms):
    fields = [
        t.get("description") or "",
        t.get("memo") or "",
        t.get("category") or "",
        t.get("subcategory") or "",
        t.get("method") or "",
    ]
    return any(term in f for term in terms for f in fields)


# --------------------------------------------------------------------------
# 만남일 (자정 넘은 귀가)
# --------------------------------------------------------------------------


def is_late_night_outing(t):
    if t["kind"] not in ("expense", "excluded"):
        return False
    if not t.get("amount") or not t.get("time"):
        return False
    if re.fullmatch(r"00:00(?::00)?", t["time"]):
        return False
    mins = minutes_of_day(t["time"])
    if mins is None or mins >= 180:
        return False
    sub = t.get("subcategory") or ""
    desc = t.get("description") or ""
    if "쿠팡" in desc or "쿠팡" in (t.get("reason") or ""):
        return False
    cat = t["category"]
    if cat == "교통":
        return sub == "택시" or "택시" in desc or "taxi" in desc.lower()
    if cat in ("술/유흥", "카페/간식"):
        return True
    if cat == "식비":
        return not re.search(r"식재료|닭가슴살|반품|배송비|코코아", sub)
    return False


def meeting_date(t):
    return shift_date(t["date"], -1) if is_late_night_outing(t) else t["date"]


def meeting_abs_minutes(t):
    m = minutes_of_day(t.get("time"))
    if m is None:
        return None
    return m + (24 * 60 if meeting_date(t) != t["date"] else 0)


def sort_meeting_time(x):
    base = 24 * 60 if x.get("meetingDate") and x["meetingDate"] != x.get("date") else 0
    m = minutes_of_day(x.get("time"))
    return base + (m if m is not None else -1)


# --------------------------------------------------------------------------
# 행 → 응답
# --------------------------------------------------------------------------


def tx_out(r):
    return {
        "id": r["id"],
        "date": r["date"],
        "meetingDate": meeting_date(r),
        "time": r.get("time"),
        "kind": r["kind"],
        "category": r["category"],
        "subcategory": r.get("subcategory"),
        "description": r["description"],
        "amount": r["amount"],
        "method": r.get("method"),
        "travel": bool(r.get("travel")),
        "reason": r.get("reason"),
        "memo": r.get("memo"),
        "source": r.get("source") or "manual",
    }


def effective_visit_place_id(v):
    return v.get("user_place_id") or v["place_id"]


# --------------------------------------------------------------------------
# 방문 ↔ 결제 연결
# --------------------------------------------------------------------------


def load_tx_all(con):
    return rows(con, "SELECT * FROM transactions")


def link_visit_transactions(con, tx_list=None):
    visits = rows(con, "SELECT * FROM visits")
    if tx_list is None:
        tx_list = rows(
            con,
            "SELECT * FROM transactions WHERE kind NOT IN ('excluded','income')",
        )
    by_date = {}
    for t in tx_list:
        by_date.setdefault(meeting_date(t), []).append(t)
    by_visit = {}
    by_place = {}
    for v in visits:
        start = minutes_of_day(v["start_time"]) or 0
        end = minutes_of_day(v["end_time"]) or 0
        if end < start:
            end += 24 * 60
        end += 30
        for t in by_date.get(v["date"], []):
            tm = meeting_abs_minutes(t)
            if tm is None or tm < start or tm > end:
                continue
            by_visit.setdefault(v["id"], []).append(t)
            by_place.setdefault(effective_visit_place_id(v), [])
            if t not in by_place[effective_visit_place_id(v)]:
                by_place[effective_visit_place_id(v)].append(t)
    return by_visit, by_place, {t["id"]: t for t in tx_list}


def net_of(list_):
    return sum(-t["amount"] for t in list_)


# --------------------------------------------------------------------------
# 데이트통장 / 모임통장
# --------------------------------------------------------------------------


def load_group_spends(con):
    cand = rows(
        con,
        "SELECT * FROM transactions WHERE kind='excluded' AND ("
        "method LIKE '%모임카드%' OR reason LIKE '%공동 통장%' "
        "OR reason LIKE '%공동통장%' OR reason LIKE '%모임통장%') "
        "ORDER BY date, time",
    )
    debits = [dict(d, used=None) for d in DATE_ACCOUNT_DEBITS]
    kinds, notes = {}, {}
    for row in cand:
        for d in debits:
            if d["used"] is not None:
                continue
            if d["date"] == row["date"] and d["amount"] == abs(row["amount"]):
                d["used"] = row
                kinds[row["id"]] = "advance" if d.get("advance") else "date"
                notes[row["id"]] = d.get("note")
                break
    for row in cand:
        if row["id"] in kinds:
            continue
        known = any(
            s["date"] == row["date"]
            and s["amount"] == row["amount"]
            and s["contains"] in (row["description"] or "")
            for s in CONFIRMED_GROUP_SPENDS
        )
        kinds[row["id"]] = "group" if known else "unknown"

    by_meeting = {}
    advance_dates = set()
    for d in debits:
        if d.get("advance"):
            advance_dates.add(d["date"])
            continue
        day = meeting_date(d["used"]) if d["used"] else d["date"]
        by_meeting[day] = by_meeting.get(day, 0) + d["amount"]

    return {
        "classified": [
            {"row": r, "kind": kinds.get(r["id"], "unknown"), "note": notes.get(r["id"])}
            for r in cand
        ],
        "statement_only": [
            {
                "date": d["date"],
                "merchant": d["merchant"],
                "amount": d["amount"],
                "advance": bool(d.get("advance")),
                "note": d.get("note"),
            }
            for d in debits
            if d["used"] is None
        ],
        "by_meeting": by_meeting,
        "advance_dates": advance_dates,
    }


# --------------------------------------------------------------------------
# 일정
# --------------------------------------------------------------------------


def promise_rows(con):
    return rows(
        con,
        "SELECT * FROM promises WHERE deleted=0 ORDER BY date ASC, start_time ASC, id ASC",
    )


def promise_dates(p):
    if not p.get("end_date") or p["end_date"] <= p["date"]:
        return [p["date"]]
    out, d = [], p["date"]
    while d <= p["end_date"] and len(out) < 62:
        out.append(d)
        d = shift_date(d, 1)
    return out


def promise_end(p):
    return p["end_date"] if p.get("end_date") and p["end_date"] > p["date"] else p["date"]


def is_mentor(p):
    return MENTOR_NAME in split_people(p.get("people"))


def promise_out(p):
    return {
        "id": p["id"],
        "date": p["date"],
        "endDate": p.get("end_date"),
        "startTime": p.get("start_time"),
        "title": p.get("calendar_event") or p["title"],
        "placeName": p.get("place_name"),
        "people": split_people(p.get("people")),
        "placeId": p.get("place_id"),
        "mentor": is_mentor(p),
        "basis": p.get("basis"),
    }


# --------------------------------------------------------------------------
# 정산 (일정 → 멤버 송금, 앞쪽 0~14일)
# --------------------------------------------------------------------------


def is_hangout_transfer(t):
    if t.get("category") in PERSON_DAY_EXCLUDED_CATEGORIES:
        return False
    text = " ".join(
        [
            t.get("description") or "",
            t.get("memo") or "",
            t.get("category") or "",
            t.get("subcategory") or "",
            t.get("reason") or "",
        ]
    )
    return not re.search(r"유튜브|youtube", text, re.I)


def transfer_person(t):
    sub = (t.get("subcategory") or "").strip()
    if sub and sub not in ("미분류", "이자/대출", "은행"):
        return canonical_person(sub)
    desc = (t.get("description") or "").strip()
    m = re.match(r"^(.+?)에게 (?:송금|받은 돈)$", desc)
    if m:
        return canonical_person(m.group(1).strip())
    if desc.startswith("카카오페이 송금 "):
        return canonical_person(desc[len("카카오페이 송금 "):].strip())
    m = re.search(r"받는 사람:\s*([^\s(]+)", t.get("memo") or "")
    if m:
        return canonical_person(m.group(1))
    if re.fullmatch(r"[가-힣*]{2,5}", desc):
        return canonical_person(desc)
    return None


def is_settlement_transfer(t):
    if not t.get("amount"):
        return False
    if t["kind"] not in ("expense", "received"):
        return False
    ok = (
        t["category"] in ("약속", "송금/더치")
        or (t["kind"] == "received" and t["category"] == "이체")
    )
    return ok and is_hangout_transfer(t) and transfer_person(t) is not None


def match_settlements(promises, tx_list):
    people_by = {p["id"]: split_people(p.get("people")) for p in promises}
    out = {}
    for t in tx_list:
        if not is_settlement_transfer(t):
            continue
        person = transfer_person(t)
        if not person:
            continue
        tx_day = meeting_date(t)
        best = None
        for p in promises:
            if person not in people_by[p["id"]]:
                continue
            diff = day_diff(p["date"], tx_day)
            if diff < 0:
                continue
            after_end = max(0, day_diff(promise_end(p), tx_day))
            if after_end > SETTLEMENT_WINDOW_DAYS:
                continue
            cand = {
                "promise": p,
                "tx": t,
                "person": person,
                "dayDiff": diff,
                "duringEvent": tx_day <= promise_end(p) and diff > 0,
                "afterEnd": after_end,
            }
            if best is None:
                best = cand
                continue
            better = cand["afterEnd"] < best["afterEnd"]
            if not better and cand["afterEnd"] == best["afterEnd"]:
                if cand["dayDiff"] < best["dayDiff"]:
                    better = True
                elif cand["dayDiff"] == best["dayDiff"]:
                    cs = cand["promise"].get("start_time") or ""
                    bs = best["promise"].get("start_time") or ""
                    if cs > bs or (cs == bs and p["id"] > best["promise"]["id"]):
                        better = True
            if better:
                best = cand
        if best:
            out.setdefault(best["promise"]["id"], []).append(best)
    for lst in out.values():
        lst.sort(key=lambda m: (m["tx"]["date"], m["tx"].get("time") or "", m["tx"]["id"]))
    return out


def load_settlement_matches(con):
    promises = promise_rows(con)
    tx_list = rows(
        con, "SELECT * FROM transactions WHERE kind NOT IN ('excluded','income')"
    )
    overrides = rows(con, "SELECT * FROM settlement_overrides")
    detached_ids = {o["tx_id"] for o in overrides}
    by_promise, detached_by_promise = {}, {}
    for pid, lst in match_settlements(promises, tx_list).items():
        attached = [m for m in lst if m["tx"]["id"] not in detached_ids]
        detached = [m for m in lst if m["tx"]["id"] in detached_ids]
        if attached:
            by_promise[pid] = attached
        if detached:
            detached_by_promise[pid] = detached
    return promises, tx_list, by_promise, detached_by_promise


def settlement_out(m):
    t = m["tx"]
    return {
        "txId": t["id"],
        "person": m["person"],
        "date": t["date"],
        "meetingDate": meeting_date(t),
        "time": t.get("time"),
        "amount": t["amount"],
        "kind": "received" if t["kind"] == "received" else "expense",
        "dayDiff": m["dayDiff"],
        "duringEvent": m["duringEvent"],
        "description": t["description"],
    }


def known_event_titles(con):
    out = set()
    for p in rows(con, "SELECT title, calendar_event FROM promises"):
        if p.get("calendar_event"):
            out.add(p["calendar_event"])
        if p.get("title"):
            out.add(p["title"])
    return out


def is_replaceable_title(desc, titles):
    d = (desc or "").strip()
    return (
        d in titles
        or re.match(r"^.+에게 (?:송금|받은 돈)$", d) is not None
        or d == "송금 내역"
        or d.startswith("카카오페이 송금 ")
        or re.fullmatch(r"[가-힣*]{2,5}", d) is not None
    )


def plain_transfer_title(t, person):
    return f"{person}에게 받은 돈" if t["kind"] == "received" else f"{person}에게 송금"


def strip_promise_memo(memo):
    if not memo:
        return None
    parts = [
        p for p in memo.split(" · ") if not re.fullmatch(r"약속일 \d{4}-\d{2}-\d{2}", p.strip())
    ]
    return " · ".join(parts) if parts else None


def with_promise_memo(memo, date):
    base = strip_promise_memo(memo)
    add = f"약속일 {date}"
    return f"{base} · {add}" if base else add


# --------------------------------------------------------------------------
# 새벽 귀가 지출
# --------------------------------------------------------------------------


def late_night_spends(con):
    lst = rows(
        con,
        "SELECT * FROM transactions WHERE kind != 'income' ORDER BY date, time",
    )
    return [t for t in lst if is_late_night_outing(t)]


def late_night_for_promise(t, p):
    day = meeting_date(t)
    if not (p["date"] <= day <= promise_end(p)):
        return False
    if re.search(r"공동 ?통장|데이트 ?통장", t.get("reason") or ""):
        return DATE_PARTNER in split_people(p.get("people"))
    return True


# --------------------------------------------------------------------------
# 사람별 만난 날
# --------------------------------------------------------------------------


def together_people_by_date(con, day_rows, promises, group):
    out = {}
    for d in day_rows:
        for name in split_people(d.get("people")):
            out.setdefault(d["date"], [])
            if name not in out[d["date"]]:
                out[d["date"]].append(name)
    for p in promises:
        for date in promise_dates(p):
            for name in split_people(p.get("people")):
                out.setdefault(date, [])
                if name not in out[date]:
                    out[date].append(name)
    for date in group["by_meeting"].keys():
        out.setdefault(date, [])
        if DATE_PARTNER not in out[date]:
            out[date].append(DATE_PARTNER)
    return out


def promise_place_ids_by_person(promises):
    out = {}
    for p in promises:
        if not p.get("place_id"):
            continue
        for name in split_people(p.get("people")):
            out.setdefault(name, set()).add(p["place_id"])
    return out


def person_day_union(person, day_rows, promises, group):
    out = {}
    day_by_date = {d["date"]: d for d in day_rows}

    def ensure(date):
        if date not in out:
            out[date] = {
                "date": date,
                "title": None,
                "summary": "",
                "travel": False,
                "hasCalendar": False,
                "hasDateAccount": False,
                "dateAccountTotal": 0,
            }
        return out[date]

    for d in day_rows:
        if person["name"] not in split_people(d.get("people")):
            continue
        e = ensure(d["date"])
        e["hasCalendar"] = True
        e["summary"] = d.get("summary") or ""
        e["travel"] = bool(d.get("travel"))
        first = None
        if d.get("events"):
            evs = [x.strip() for x in d["events"].split("|") if x.strip()]
            first = evs[0] if evs else None
        if first and not e["title"]:
            e["title"] = first

    for p in promises:
        if person["name"] not in split_people(p.get("people")):
            continue
        for date in promise_dates(p):
            e = ensure(date)
            e["hasCalendar"] = True
            e["title"] = p.get("calendar_event") or p["title"]
            digest = day_by_date.get(date)
            if digest and not e["summary"]:
                e["summary"] = digest.get("summary") or ""
                e["travel"] = bool(digest.get("travel"))

    if person["name"] == DATE_PARTNER:
        for date, total in group["by_meeting"].items():
            e = ensure(date)
            e["hasDateAccount"] = True
            e["dateAccountTotal"] = total
            digest = day_by_date.get(date)
            if digest and not e["summary"]:
                e["summary"] = digest.get("summary") or ""
                e["travel"] = bool(digest.get("travel"))

    return sorted(out.values(), key=lambda x: x["date"], reverse=True)


# --------------------------------------------------------------------------
# 공통 컨텍스트
# --------------------------------------------------------------------------


def load_day_context(con):
    day_rows = rows(con, "SELECT * FROM day_logs ORDER BY date DESC")
    promises = promise_rows(con)
    group = load_group_spends(con)
    return day_rows, promises, group


def overview_data(con):
    tx = rows(con, "SELECT date, kind, amount, category FROM transactions ORDER BY date")
    months = {}
    cats = set()
    for t in tx:
        m = t["date"][:7]
        agg = months.setdefault(m, {"expense": 0, "received": 0, "income": 0, "count": 0})
        if t["kind"] == "expense":
            agg["expense"] += -t["amount"]
            agg["count"] += 1
            cats.add(t["category"])
        elif t["kind"] == "received":
            agg["received"] += t["amount"]
        elif t["kind"] == "income":
            agg["income"] += t["amount"]
    out = []
    for m in sorted(months):
        a = months[m]
        out.append(
            {
                "month": m,
                "expense": a["expense"],
                "received": a["received"],
                "income": a["income"],
                "net": a["expense"] - a["received"],
                "count": a["count"],
            }
        )
    return {
        "months": out,
        "categories": sorted(cats),
        "firstDate": tx[0]["date"] if tx else None,
        "lastDate": tx[-1]["date"] if tx else None,
    }


def pref_days_view(con):
    r = one(con, "SELECT value FROM app_settings WHERE key='daysView'")
    v = r["value"] if r else SEED_SETTINGS.get("daysView", "diary")
    return v if v in ("diary", "list") else "diary"


def budgets_data(con):
    return [
        {"category": r["category"], "monthlyLimit": r["monthly_limit"]}
        for r in rows(con, "SELECT * FROM budgets ORDER BY category")
    ]


# --------------------------------------------------------------------------
# places helpers
# --------------------------------------------------------------------------


def place_stats(con):
    visits = rows(con, "SELECT * FROM visits")
    by_place = {}
    for v in visits:
        pid = effective_visit_place_id(v)
        st = by_place.setdefault(pid, {"count": 0, "first": v["date"], "last": v["date"]})
        st["count"] += 1
        st["first"] = min(st["first"], v["date"])
        st["last"] = max(st["last"], v["date"])
    return by_place


def place_name_map(con):
    return {p["place_id"]: p.get("custom_name") or p["name"] for p in rows(con, "SELECT * FROM places")}


def photo_counts(con):
    out = {}
    for p in rows(con, "SELECT matched_place_id, user_place_id, detached FROM photos"):
        if p.get("detached"):
            continue
        pid = p.get("user_place_id") or p.get("matched_place_id")
        if not pid:
            continue
        out[pid] = out.get(pid, 0) + 1
    return out


def place_out(p, st, spent, pcount):
    return {
        "placeId": p["place_id"],
        "name": p.get("custom_name") or p["name"],
        "baseName": p["name"],
        "customName": p.get("custom_name"),
        "nameSource": p.get("name_source"),
        "visitCount": st["count"] if st else 0,
        "firstVisit": st["first"] if st else p.get("first_visit"),
        "lastVisit": st["last"] if st else p.get("last_visit"),
        "city": p.get("city"),
        "lat": p.get("lat"),
        "lng": p.get("lng"),
        "people": split_people(p.get("people")),
        "spent": spent,
        "photoCount": pcount,
    }


# --------------------------------------------------------------------------
# 사진
# --------------------------------------------------------------------------
# 새벽에 올린 사진은 전날 방문으로 (원본 actions.ts 의 lateNightVisit /
# effectivePhotoDate 그대로): 자정 넘어 06:00 전에 올린 이야기가, 올린 날의
# **전날** 같은 장소 방문에 해당하면 — 자정을 넘겨 이어졌거나 끝난 뒤 6시간
# 안이면 — 그 방문의 날짜에 붙인다. 예: 12/10 00:15 에 올린 사진, 12/9
# 22:11~22:28 엑성프로방스 방문 → 12/9 에 보인다(올린 시각은 그대로 보여 준다).
# 사용자가 사진 날짜를 직접 정했으면(user_date) 그 날짜가 먼저다.


def effective_photo_place_id(p):
    if p.get("detached"):
        return None
    return p.get("user_place_id") or p.get("matched_place_id") or None


def build_photo_visit_index(visit_list):
    """장소 id → 그 장소 방문들(날짜·시작·끝). 새벽 사진 날짜를 정할 때 쓴다."""
    index = {}
    for v in visit_list:
        pid = effective_visit_place_id(v)
        index.setdefault(pid, []).append(
            {
                "date": v["date"],
                "start": v["start_time"],
                "end": v["end_time"],
                "placeId": pid,
            }
        )
    return index


def photo_visit_index(con):
    return build_photo_visit_index(rows(con, "SELECT * FROM visits"))


def late_night_visit(p, index=None):
    """새벽에 올린 사진이 붙을 전날 방문. 없으면 None."""
    if not index or p.get("user_date"):
        return None
    pid = effective_photo_place_id(p)
    if not pid:
        return None
    if p.get("user_place_id") is None and p.get("confidence") not in ("높음", "중간", "낮음"):
        return None
    posted_at = p.get("posted_at") or ""
    if len(posted_at) < 16:
        return None
    posted_minutes = minutes_of_day(posted_at[11:16])
    if posted_minutes is None or posted_minutes >= 6 * 60:
        return None
    prev_date = shift_date(p["posted_date"], -1)
    # 전날 00:00 부터 센 분. 자정을 넘긴 방문의 끝(22:38~00:16)은 1440 을 넘는다.
    posted_abs = 24 * 60 + posted_minutes
    best, best_gap = None, None
    for v in index.get(pid) or []:
        if v["date"] != prev_date:
            continue
        start = minutes_of_day(v["start"]) or 0
        end = minutes_of_day(v["end"]) or 0
        if end < start:
            end += 24 * 60
        if posted_abs < start:
            continue
        gap = posted_abs - end  # 아직 그 자리에 있는 동안은 음수
        if gap > 6 * 60:
            continue
        if best_gap is None or abs(gap) < best_gap:
            best_gap = abs(gap)
            best = {"date": v["date"], "start": v["start"], "end": v["end"]}
    return best


def effective_photo_date(p, index=None):
    """사진이 보일 날짜: 사용자 지정 > 새벽 전날 방문 > 매칭 날짜 > 올린 날짜."""
    if p.get("user_date"):
        return p["user_date"]
    visit = late_night_visit(p, index)
    if visit:
        return visit["date"]
    return p.get("matched_date") or p.get("posted_date")


def photo_out(p, index=None, names=None):
    pid = effective_photo_place_id(p)
    visit = late_night_visit(p, index)
    place_name = None
    if pid:
        place_name = (names or {}).get(pid) or p.get("matched_place_name")
    return {
        "igId": p["ig_id"],
        "kind": p.get("kind"),
        "postedAt": p.get("posted_at"),
        "date": effective_photo_date(p, index),
        "description": p.get("description"),
        "permalink": p.get("permalink"),
        "placeId": pid,
        "placeName": place_name,
        "confidence": p.get("confidence"),
        "collection": p.get("collection"),
        "moved": bool(p.get("user_date") or p.get("user_place_id") or p.get("detached")),
        "visitDate": visit["date"] if visit else None,
        "visitStart": visit["start"] if visit else None,
        "visitEnd": visit["end"] if visit else None,
    }


def photos_by_date(con, index=None):
    if index is None:
        index = photo_visit_index(con)
    out = {}
    for p in rows(con, "SELECT * FROM photos"):
        out.setdefault(effective_photo_date(p, index), []).append(p)
    return out


# --------------------------------------------------------------------------
# /api/load — 가볍고 늘 같은 답 (여러 달 요약 · 설정 · 예산 · 사람 별명표)
# --------------------------------------------------------------------------


@app.get("/api/load")
def api_load():
    con = db()
    try:
        ov = overview_data(con)
        day_count = one(con, "SELECT COUNT(*) AS n FROM day_logs")["n"]
        place_count = one(con, "SELECT COUNT(*) AS n FROM places")["n"]
        tx_count = one(con, "SELECT COUNT(*) AS n FROM transactions")["n"]
        return jsonify(
            months=ov["months"],
            categories=ov["categories"],
            firstDate=ov["firstDate"],
            lastDate=ov["lastDate"],
            budgets=budgets_data(con),
            prefs={"daysView": pref_days_view(con)},
            people=PEOPLE,
            counts={"days": day_count, "places": place_count, "transactions": tx_count},
        )
    finally:
        con.close()


# --------------------------------------------------------------------------
# 돈
# --------------------------------------------------------------------------


@app.get("/api/month")
def api_month():
    month = (request.args.get("month") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        return jsonify(error="month가 필요해요."), 400
    include_excluded = request.args.get("includeExcluded") in ("1", "true", "yes")
    category = (request.args.get("category") or "").strip() or None
    con = db()
    try:
        start, end = month_range(month)
        where = ["date >= ?", "date < ?"]
        args = [start, end]
        if not include_excluded:
            where.append("kind != 'excluded'")
        if category:
            where.append("category = ?")
            args.append(category)
        lst = rows(
            con,
            "SELECT * FROM transactions WHERE "
            + " AND ".join(where)
            + " ORDER BY date DESC, time DESC, id DESC",
            args,
        )
        agg = {"expense": 0, "received": 0, "income": 0, "count": 0}
        travel_net = 0
        cats = {}
        for t in lst:
            if t["kind"] == "expense":
                agg["expense"] += -t["amount"]
                agg["count"] += 1
            elif t["kind"] == "received":
                agg["received"] += t["amount"]
            elif t["kind"] == "income":
                agg["income"] += t["amount"]
            if t["kind"] in ("expense", "received"):
                c = cats.setdefault(t["category"], {"amount": 0, "count": 0})
                c["amount"] += -t["amount"]
                if t["kind"] == "expense":
                    c["count"] += 1
                if t.get("travel"):
                    travel_net += -t["amount"]
        by_category = sorted(
            [{"category": k, "amount": v["amount"], "count": v["count"]} for k, v in cats.items()],
            key=lambda x: x["amount"],
            reverse=True,
        )
        excl_where = "date >= ? AND date < ? AND kind = 'excluded'"
        excl_args = [start, end]
        if category:
            excl_where += " AND category = ?"
            excl_args.append(category)
        excluded_count = one(con, f"SELECT COUNT(*) AS n FROM transactions WHERE {excl_where}", excl_args)["n"]
        return jsonify(
            month=month,
            expense=agg["expense"],
            received=agg["received"],
            income=agg["income"],
            net=agg["expense"] - agg["received"],
            count=agg["count"],
            travelNet=travel_net,
            excludedCount=excluded_count,
            byCategory=by_category,
            transactions=[tx_out(t) for t in lst],
        )
    finally:
        con.close()


@app.get("/api/budgets")
def api_budgets():
    con = db()
    try:
        return jsonify(budgets=budgets_data(con))
    finally:
        con.close()


@app.post("/api/budget")
def api_set_budget():
    body = request.get_json(silent=True) or {}
    category = (body.get("category") or "").strip()
    limit = body.get("monthlyLimit")
    if not category or not isinstance(limit, int) or limit < 0:
        return jsonify(error="카테고리와 예산이 필요해요."), 400
    con = db()
    try:
        if limit == 0:
            con.execute("DELETE FROM budgets WHERE category = ?", (category,))
        else:
            con.execute(
                "INSERT INTO budgets (category, monthly_limit) VALUES (?, ?) "
                "ON CONFLICT(category) DO UPDATE SET monthly_limit = excluded.monthly_limit",
                (category, limit),
            )
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.get("/api/tx")
def api_tx_detail():
    try:
        tx_id = int(request.args.get("id") or 0)
    except ValueError:
        return jsonify(error="id가 필요해요."), 400
    con = db()
    try:
        t = one(con, "SELECT * FROM transactions WHERE id = ?", (tx_id,))
        if not t:
            return jsonify(error="내역을 찾을 수 없어요."), 404
        tx_day = meeting_date(t)
        place = None
        if t["kind"] not in ("excluded", "income") and t.get("time"):
            by_visit, _, _ = link_visit_transactions(con)
            hit = None
            for v in rows(con, "SELECT * FROM visits WHERE date = ?", (tx_day,)):
                if t["id"] in [x["id"] for x in by_visit.get(v["id"], [])]:
                    hit = v
                    break
            if hit:
                pid = effective_visit_place_id(hit)
                p = one(con, "SELECT * FROM places WHERE place_id = ?", (pid,))
                place = {
                    "placeId": pid,
                    "name": hit.get("custom_name")
                    or (p and (p.get("custom_name") or p["name"]))
                    or hit["place_name"],
                }
        day = one(con, "SELECT * FROM day_logs WHERE date = ?", (tx_day,))
        day_events = (
            [e.strip() for e in day["events"].split("|") if e.strip()]
            if day and day.get("events")
            else []
        )
        promises = [
            promise_out(p)
            for p in promise_rows(con)
            if p["date"] <= tx_day <= promise_end(p)
        ]
        person = None
        if t.get("subcategory") and t["subcategory"] in CANONICAL_PERSON:
            person = CANONICAL_PERSON[t["subcategory"]]
        settlement = None
        if is_settlement_transfer(t):
            _, _, by_promise, detached_by_promise = load_settlement_matches(con)

            def find_in(mapping, state):
                for lst in mapping.values():
                    for m in lst:
                        if m["tx"]["id"] == t["id"]:
                            return {
                                "state": state,
                                "promiseId": m["promise"]["id"],
                                "title": m["promise"].get("calendar_event")
                                or m["promise"]["title"],
                                "date": m["promise"]["date"],
                                "dayDiff": m["dayDiff"],
                                "person": m["person"],
                            }
                return None

            settlement = find_in(by_promise, "linked") or find_in(
                detached_by_promise, "detached"
            )
        return jsonify(
            transaction=tx_out(t),
            place=place,
            dayEvents=day_events,
            promises=promises,
            person=person,
            settlement=settlement,
        )
    finally:
        con.close()


@app.post("/api/tx/add")
def api_tx_add():
    b = request.get_json(silent=True) or {}
    kind = b.get("kind")
    if kind not in ("expense", "income", "received"):
        return jsonify(error="구분이 올바르지 않아요."), 400
    date = (b.get("date") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return jsonify(error="날짜를 골라 주세요."), 400
    category = (b.get("category") or "").strip()
    description = (b.get("description") or "").strip()
    try:
        amount = int(b.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0
    if not category or not description or amount <= 0:
        return jsonify(error="카테고리·내용·금액을 확인해 주세요."), 400
    signed = -amount if kind == "expense" else amount
    con = db()
    try:
        cur = con.execute(
            "INSERT INTO transactions (date, time, kind, category, subcategory, description,"
            " amount, method, travel, reason, memo, source, created_at)"
            " VALUES (?, NULL, ?, ?, ?, ?, ?, ?, 0, NULL, ?, 'manual', ?)",
            (
                date,
                kind,
                category,
                (b.get("subcategory") or "").strip() or None,
                description,
                signed,
                (b.get("method") or "").strip() or None,
                (b.get("memo") or "").strip() or None,
                int(__import__("time").time() * 1000),
            ),
        )
        con.commit()
        return jsonify(ok=True, id=cur.lastrowid)
    finally:
        con.close()


@app.post("/api/tx/update")
def api_tx_update():
    b = request.get_json(silent=True) or {}
    try:
        tx_id = int(b.get("id") or 0)
        amount = int(b.get("amount") or 0)
    except (TypeError, ValueError):
        return jsonify(error="값을 확인해 주세요."), 400
    kind = b.get("kind")
    if kind not in ("expense", "income", "received", "excluded"):
        return jsonify(error="구분이 올바르지 않아요."), 400
    date = (b.get("date") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return jsonify(error="날짜를 골라 주세요."), 400
    category = (b.get("category") or "").strip()
    description = (b.get("description") or "").strip()
    if not category or not description or amount <= 0:
        return jsonify(error="카테고리·내용·금액을 확인해 주세요."), 400
    signed = -amount if kind in ("expense", "excluded") else amount
    con = db()
    try:
        con.execute(
            "UPDATE transactions SET date=?, kind=?, category=?, description=?, amount=?,"
            " method=?, travel=?, memo=? WHERE id=?",
            (
                date,
                kind,
                category,
                description,
                signed,
                (b.get("method") or "").strip() or None,
                1 if b.get("travel") else 0,
                (b.get("memo") or "").strip() or None,
                tx_id,
            ),
        )
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.post("/api/tx/delete")
def api_tx_delete():
    b = request.get_json(silent=True) or {}
    try:
        tx_id = int(b.get("id") or 0)
    except (TypeError, ValueError):
        return jsonify(error="id가 필요해요."), 400
    con = db()
    try:
        con.execute("DELETE FROM transactions WHERE id=?", (tx_id,))
        con.execute("DELETE FROM settlement_overrides WHERE tx_id=?", (tx_id,))
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.get("/api/export.csv")
def api_export_csv():
    """CSV는 한 달씩 받아요. 한 응답이 192KB를 넘지 않게 나눠 내려주고,
    페이지가 이어 붙여 한 파일로 내려받아요."""
    month = (request.args.get("month") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        return jsonify(error="month가 필요해요."), 400
    with_header = request.args.get("header") in ("1", "true", "yes")
    con = db()
    try:
        start, end = month_range(month)
        lst = rows(
            con,
            "SELECT * FROM transactions WHERE date >= ? AND date < ?"
            " ORDER BY date ASC, time ASC, id ASC",
            (start, end),
        )
        buf = io.StringIO()
        w = csv.writer(buf)
        if with_header:
            w.writerow(
                [
                    "날짜",
                    "시간",
                    "만남일",
                    "구분",
                    "카테고리",
                    "소분류",
                    "내용",
                    "금액",
                    "결제수단",
                    "여행",
                    "메모",
                    "처리",
                ]
            )
        for t in lst:
            w.writerow(
                [
                    t["date"],
                    hhmm(t.get("time")) or "",
                    meeting_date(t),
                    KIND_LABEL.get(t["kind"], t["kind"]),
                    t["category"],
                    t.get("subcategory") or "",
                    t["description"],
                    t["amount"],
                    t.get("method") or "",
                    "여행" if t.get("travel") else "",
                    t.get("memo") or "",
                    t.get("reason") or "",
                ]
            )
        data = buf.getvalue().encode("utf-8-sig")
        return Response(
            data,
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="gagyebu-{month}.csv"',
                "Content-Length": str(len(data)),
            },
        )
    finally:
        con.close()


# --------------------------------------------------------------------------
# 하루
# --------------------------------------------------------------------------


@app.get("/api/days")
def api_days():
    con = db()
    try:
        day_rows, promises, group = load_day_context(con)
        photos = photos_by_date(con)
        place_names = place_name_map(con)
        visits = rows(con, "SELECT * FROM visits ORDER BY date, start_time")
        visit_count, places_by_date = {}, {}
        for v in visits:
            visit_count[v["date"]] = visit_count.get(v["date"], 0) + 1
            pid = effective_visit_place_id(v)
            lst = places_by_date.setdefault(v["date"], [])
            if not any(x["placeId"] == pid for x in lst):
                lst.append(
                    {
                        "placeId": pid,
                        "name": v.get("custom_name") or place_names.get(pid) or v["place_name"],
                    }
                )
        tx = rows(con, "SELECT * FROM transactions WHERE kind != 'excluded'")
        net_by_date = {}
        late_night_dates = set()
        for t in tx:
            day = meeting_date(t)
            if day != t["date"]:
                late_night_dates.add(day)
            if t["kind"] in ("expense", "received"):
                net_by_date[day] = net_by_date.get(day, 0) - t["amount"]
        together = together_people_by_date(con, day_rows, promises, group)
        multi_titles = {}
        for p in promises:
            if not p.get("end_date") or p["end_date"] <= p["date"]:
                continue
            title = p.get("calendar_event") or p["title"]
            for d in promise_dates(p):
                multi_titles.setdefault(d, [])
                if title not in multi_titles[d]:
                    multi_titles[d].append(title)

        def photo_list(date):
            return sorted(photos.get(date, []), key=lambda p: p.get("posted_at") or "")

        days = []
        known = set()
        for d in day_rows:
            plist = photo_list(d["date"])
            events = list(multi_titles.get(d["date"], []))
            if d.get("events"):
                for e in d["events"].split("|"):
                    e = e.strip()
                    if e and e not in events:
                        events.append(e)
            days.append(
                {
                    "date": d["date"],
                    "summary": d.get("summary") or "",
                    "events": events,
                    "people": together.get(d["date"], []),
                    "cities": d.get("cities"),
                    "travel": bool(d.get("travel")),
                    "visitCount": visit_count.get(d["date"], 0),
                    "net": net_by_date.get(d["date"], 0),
                    "photoCount": len(plist),
                    "photo": plist[0]["ig_id"] if plist else None,
                    "places": places_by_date.get(d["date"], []),
                }
            )
            known.add(d["date"])

        extra = set()
        extra |= set(photos.keys())
        extra |= late_night_dates
        extra |= set(group["by_meeting"].keys())
        extra |= group["advance_dates"]
        for p in promises:
            extra |= set(promise_dates(p))
        for date in sorted(extra - known):
            plist = photo_list(date)
            label = None
            for p in plist:
                if p.get("collection"):
                    label = p["collection"]
                    break
            summary = label
            if summary is None:
                if plist:
                    summary = f"인스타그램 사진 {len(plist)}장"
                elif date in group["by_meeting"]:
                    summary = "데이트통장 쓴 날"
                elif date in group["advance_dates"]:
                    summary = "데이트통장 미리 결제"
                elif date in late_night_dates:
                    summary = "새벽 귀가 기록"
                else:
                    summary = ""
            events = []
            for p in promises:
                if p["date"] <= date <= promise_end(p):
                    title = p.get("calendar_event") or p["title"]
                    if title not in events:
                        events.append(title)
            days.append(
                {
                    "date": date,
                    "summary": summary,
                    "events": events,
                    "people": together.get(date, []),
                    "cities": None,
                    "travel": False,
                    "visitCount": visit_count.get(date, 0),
                    "net": net_by_date.get(date, 0),
                    "photoCount": len(plist),
                    "photo": plist[0]["ig_id"] if plist else None,
                    "places": places_by_date.get(date, []),
                }
            )
        days.sort(key=lambda d: d["date"], reverse=True)
        return jsonify(days=days)
    finally:
        con.close()


@app.get("/api/day")
def api_day():
    date = (request.args.get("date") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return jsonify(error="date가 필요해요."), 400
    con = db()
    try:
        day_rows, promises, group = load_day_context(con)
        day = one(con, "SELECT * FROM day_logs WHERE date = ?", (date,))
        place_names = place_name_map(con)
        visits = rows(
            con, "SELECT * FROM visits WHERE date = ? ORDER BY start_time", (date,)
        )
        by_visit, _, _ = link_visit_transactions(con)
        next_date = shift_date(date, 1)
        tx = [
            t
            for t in rows(
                con,
                "SELECT * FROM transactions WHERE date IN (?, ?) AND kind != 'excluded'",
                (date, next_date),
            )
            if meeting_date(t) == date
        ]
        tx.sort(key=lambda t: (meeting_abs_minutes(t) if meeting_abs_minutes(t) is not None else -1, t["id"]))
        net = sum(-t["amount"] for t in tx if t["kind"] in ("expense", "received"))

        day_promises = [p for p in promises if p["date"] <= date <= promise_end(p)]
        event_titles = []
        for p in day_promises:
            if (
                (p.get("end_date") and p["end_date"] > p["date"])
                or not day
                or not day.get("events")
                or p.get("basis") == "약속의 방"
            ):
                title = p.get("calendar_event") or p["title"]
                if title not in event_titles:
                    event_titles.append(title)
        if day and day.get("events"):
            for e in day["events"].split("|"):
                e = e.strip()
                if e and e not in event_titles:
                    event_titles.append(e)
        time_by_event = {}
        for p in day_promises:
            ce = p.get("calendar_event")
            if ce and p.get("start_time") and ce not in time_by_event:
                time_by_event[ce] = p["start_time"]

        photo_index = photo_visit_index(con)
        photos = [
            photo_out(p, photo_index, place_names)
            for p in photos_by_date(con, photo_index).get(date, [])
        ]
        photos.sort(key=lambda p: p.get("postedAt") or "")

        statement_only = [
            {
                "merchant": d["merchant"],
                "amount": d["amount"],
                "advance": d["advance"],
                "note": d["note"],
            }
            for d in group["statement_only"]
            if d["date"] == date
        ]

        spends_by_visit, loose, group_spends = {}, [], []
        for item in group["classified"]:
            r, kind, note = item["row"], item["kind"], item["note"]
            shown = r["date"] if kind == "advance" else meeting_date(r)
            if shown != date:
                continue
            if kind in ("group", "unknown"):
                group_spends.append(
                    {
                        "id": r["id"],
                        "time": r.get("time"),
                        "description": r["description"],
                        "amount": r["amount"],
                        "date": r["date"],
                        "meetingDate": meeting_date(r),
                        "kind": kind,
                    }
                )
                continue
            if kind == "advance":
                loose.append(
                    {
                        "id": r["id"],
                        "time": r.get("time"),
                        "description": r["description"],
                        "amount": abs(r["amount"]),
                        "date": r["date"],
                        "meetingDate": r["date"],
                        "advance": True,
                        "note": note,
                    }
                )
                continue
            entry = {
                "description": r["description"],
                "amount": abs(r["amount"]),
                "time": r.get("time"),
                "date": r["date"],
                "meetingDate": meeting_date(r),
            }
            attached = None
            tm = meeting_abs_minutes(r)
            if tm is not None:
                for v in visits:
                    start = minutes_of_day(v["start_time"]) or 0
                    end = minutes_of_day(v["end_time"]) or 0
                    if end < start:
                        end += 24 * 60
                    if start <= tm <= end + 30:
                        attached = v["id"]
                        break
            if attached is not None:
                spends_by_visit.setdefault(attached, []).append(entry)
            else:
                loose.append(dict(entry, id=r["id"], advance=False, note=None))

        def sort_spends(lst):
            lst.sort(key=sort_meeting_time)
            return lst

        sort_spends(loose)
        sort_spends(group_spends)

        together = together_people_by_date(con, day_rows, promises, group)
        day_people = together.get(date, [])
        transfer_people = []
        for person in PEOPLE:
            if person["name"] in day_people:
                continue
            terms = person_terms(person)
            if any(
                t["kind"] in ("expense", "received")
                and is_hangout_transfer(t)
                and tx_matches_terms(t, terms)
                for t in tx
            ):
                transfer_people.append(person["name"])

        neighbor = set()
        neighbor |= {d["date"] for d in day_rows}
        for p in promises:
            neighbor |= set(promise_dates(p))
        neighbor |= set(photos_by_date(con).keys())
        neighbor |= set(group["by_meeting"].keys())
        neighbor |= group["advance_dates"]
        for item in group["classified"]:
            r = item["row"]
            if meeting_date(r) != r["date"]:
                neighbor.add(meeting_date(r))
        for t in tx:
            if meeting_date(t) != t["date"]:
                neighbor.add(meeting_date(t))
        neighbor = sorted(neighbor)
        idx = neighbor.index(date) if date in neighbor else -1

        summary = day.get("summary") if day else None
        if not summary:
            if date in group["by_meeting"]:
                summary = "데이트통장 쓴 날"
            elif date in group["advance_dates"]:
                summary = "데이트통장 미리 결제"
            elif any(meeting_date(t) != t["date"] for t in tx):
                summary = "새벽 귀가 기록"

        visit_out = []
        for v in visits:
            pid = effective_visit_place_id(v)
            visit_out.append(
                {
                    "id": v["id"],
                    "date": v["date"],
                    "start": hhmm(v["start_time"]),
                    "end": hhmm(v["end_time"]),
                    "placeId": pid,
                    "placeName": v.get("custom_name")
                    or place_names.get(pid)
                    or v["place_name"],
                    "customName": v.get("custom_name"),
                    "moved": v.get("user_place_id") is not None,
                    "source": v.get("source"),
                    "merchant": v.get("merchant"),
                    "city": v.get("city"),
                    "lat": v.get("lat"),
                    "lng": v.get("lng"),
                    "stayMinutes": v.get("stay_minutes"),
                    "travel": bool(v.get("travel")),
                    "spent": net_of(by_visit.get(v["id"], [])),
                    "dayEvents": event_titles,
                    "dateSpends": spends_by_visit.get(v["id"], []),
                }
            )

        return jsonify(
            date=date,
            summary=summary,
            events=event_titles,
            eventItems=[
                {"title": t, "time": time_by_event.get(t)} for t in event_titles
            ],
            people=day_people,
            transferPeople=transfer_people,
            cities=day.get("cities") if day else None,
            travel=bool(day.get("travel")) if day else False,
            net=net,
            visits=visit_out,
            transactions=[tx_out(t) for t in tx],
            photos=photos,
            dateAccount=statement_only,
            dateSpends=loose,
            groupSpends=group_spends,
            prevDate=neighbor[idx - 1] if idx > 0 else None,
            nextDate=neighbor[idx + 1] if 0 <= idx < len(neighbor) - 1 else None,
        )
    finally:
        con.close()


# --------------------------------------------------------------------------
# 장소
# --------------------------------------------------------------------------


@app.get("/api/places")
def api_places():
    q = (request.args.get("query") or "").strip()
    con = db()
    try:
        stats = place_stats(con)
        _, by_place, _ = link_visit_transactions(con)
        counts = photo_counts(con)
        out = []
        for p in rows(con, "SELECT * FROM places"):
            st = stats.get(p["place_id"])
            view = place_out(
                p, st, net_of(by_place.get(p["place_id"], [])), counts.get(p["place_id"], 0)
            )
            if q and not (
                q in view["name"]
                or q in (view.get("city") or "")
                or any(q in person for person in view["people"])
            ):
                continue
            out.append(view)
        out.sort(key=lambda p: (-p["visitCount"], "" if p["lastVisit"] is None else p["lastVisit"]), reverse=False)
        out.sort(key=lambda p: -p["visitCount"])
        return jsonify(places=out)
    finally:
        con.close()


@app.get("/api/place")
def api_place():
    place_id = (request.args.get("placeId") or "").strip()
    if not place_id:
        return jsonify(error="placeId가 필요해요."), 400
    con = db()
    try:
        p = one(con, "SELECT * FROM places WHERE place_id = ?", (place_id,))
        if not p:
            return jsonify(error="장소를 찾을 수 없어요."), 404
        stats = place_stats(con)
        by_visit, by_place, _ = link_visit_transactions(con)
        names = place_name_map(con)
        counts = photo_counts(con)
        visit_rows = sorted(
            [v for v in rows(con, "SELECT * FROM visits") if effective_visit_place_id(v) == place_id],
            key=lambda v: (v["date"], v["start_time"]),
            reverse=True,
        )
        day_events = {}
        for d in rows(con, "SELECT date, events FROM day_logs"):
            day_events[d["date"]] = (
                [e.strip() for e in d["events"].split("|") if e.strip()]
                if d.get("events")
                else []
            )
        tx_ids = {t["id"] for t in by_place.get(place_id, [])}
        tx_list = sorted(
            [t for t in rows(con, "SELECT * FROM transactions") if t["id"] in tx_ids],
            key=lambda t: (t["date"], t.get("time") or ""),
            reverse=True,
        )
        photo_index = photo_visit_index(con)
        photos = [
            photo_out(x, photo_index, names)
            for x in rows(con, "SELECT * FROM photos")
            if effective_photo_place_id(x) == place_id
        ]
        photos.sort(key=lambda x: x.get("postedAt") or "", reverse=True)
        people = set(split_people(p.get("people")))
        for pr in promise_rows(con):
            if pr.get("place_id") == place_id:
                for n in split_people(pr.get("people")):
                    people.add(n)
        return jsonify(
            place=dict(
                place_out(p, stats.get(place_id), net_of(by_place.get(place_id, [])), counts.get(place_id, 0)),
                people=sorted(people),
            ),
            visits=[
                {
                    "id": v["id"],
                    "date": v["date"],
                    "start": hhmm(v["start_time"]),
                    "end": hhmm(v["end_time"]),
                    "placeId": effective_visit_place_id(v),
                    "placeName": v.get("custom_name")
                    or names.get(effective_visit_place_id(v))
                    or v["place_name"],
                    "customName": v.get("custom_name"),
                    "moved": v.get("user_place_id") is not None,
                    "source": v.get("source"),
                    "merchant": v.get("merchant"),
                    "city": v.get("city"),
                    "lat": v.get("lat"),
                    "lng": v.get("lng"),
                    "stayMinutes": v.get("stay_minutes"),
                    "spent": net_of(by_visit.get(v["id"], [])),
                    "dayEvents": day_events.get(v["date"], []),
                    "dateSpends": [],
                }
                for v in visit_rows
            ],
            transactions=[tx_out(t) for t in tx_list],
            photos=photos,
        )
    finally:
        con.close()


@app.post("/api/place/rename")
def api_place_rename():
    b = request.get_json(silent=True) or {}
    place_id = (b.get("placeId") or "").strip()
    name = (b.get("name") or "").strip()
    if not place_id:
        return jsonify(error="장소를 찾을 수 없어요."), 400
    if len(name) > 60:
        return jsonify(error="이름이 너무 길어요."), 400
    con = db()
    try:
        p = one(con, "SELECT * FROM places WHERE place_id = ?", (place_id,))
        if not p:
            return jsonify(error="장소를 찾을 수 없어요."), 404
        con.execute(
            "UPDATE places SET custom_name = ? WHERE place_id = ?",
            (name or None, place_id),
        )
        con.commit()
        return jsonify(ok=True, name=name or p["name"])
    finally:
        con.close()


@app.post("/api/visit/rename")
def api_visit_rename():
    b = request.get_json(silent=True) or {}
    try:
        visit_id = int(b.get("visitId") or 0)
    except (TypeError, ValueError):
        return jsonify(error="방문을 찾을 수 없어요."), 400
    name = (b.get("name") or "").strip()
    if len(name) > 60:
        return jsonify(error="이름이 너무 길어요."), 400
    con = db()
    try:
        con.execute("UPDATE visits SET custom_name = ? WHERE id = ?", (name or None, visit_id))
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.post("/api/visit/move")
def api_visit_move():
    b = request.get_json(silent=True) or {}
    try:
        visit_id = int(b.get("visitId") or 0)
    except (TypeError, ValueError):
        return jsonify(error="방문을 찾을 수 없어요."), 400
    target = (b.get("placeId") or "").strip() or None
    con = db()
    try:
        v = one(con, "SELECT * FROM visits WHERE id = ?", (visit_id,))
        if not v:
            return jsonify(error="방문을 찾을 수 없어요."), 404
        if target is None or target == v["place_id"]:
            con.execute("UPDATE visits SET user_place_id = NULL WHERE id = ?", (visit_id,))
            target = v["place_id"]
        else:
            p = one(con, "SELECT * FROM places WHERE place_id = ?", (target,))
            if not p:
                return jsonify(error="옮길 장소를 찾을 수 없어요."), 404
            con.execute("UPDATE visits SET user_place_id = ? WHERE id = ?", (target, visit_id))
        con.commit()
        p = one(con, "SELECT * FROM places WHERE place_id = ?", (target,))
        return jsonify(ok=True, placeId=target, placeName=(p.get("custom_name") or p["name"]) if p else target)
    finally:
        con.close()


# --------------------------------------------------------------------------
# 사람
# --------------------------------------------------------------------------


@app.get("/api/people")
def api_people():
    con = db()
    try:
        day_rows, promises, group = load_day_context(con)
        place_rows = rows(con, "SELECT place_id, people FROM places")
        promise_places = promise_place_ids_by_person(promises)
        out = []
        for person in PEOPLE:
            days = person_day_union(person, day_rows, promises, group)
            ids = set(promise_places.get(person["name"], set()))
            for r in place_rows:
                if person["name"] in split_people(r.get("people")):
                    ids.add(r["place_id"])
            last = days[0] if days else None
            last_title = None
            if last:
                last_title = last["title"] or (
                    last["summary"] or ("데이트통장 쓴 날" if last["hasDateAccount"] else None)
                )
            out.append(
                {
                    "name": person["name"],
                    "aliases": person.get("aliases", []),
                    "daysTogether": len(days),
                    "placesTogether": len(ids),
                    "lastDate": last["date"] if last else None,
                    "lastTitle": last_title,
                }
            )
        out.sort(key=lambda p: (-p["daysTogether"], p["lastDate"] or ""))
        return jsonify(people=out)
    finally:
        con.close()


@app.get("/api/person")
def api_person():
    name = (request.args.get("name") or "").strip()
    if not name:
        return jsonify(error="이름이 필요해요."), 400
    con = db()
    try:
        person = None
        for p in PEOPLE:
            if p["name"] == name or name in p.get("aliases", []):
                person = p
                break
        if person is None:
            person = {"name": name, "aliases": []}
        terms = person_terms(person)
        tx_list = [
            t
            for t in rows(
                con,
                "SELECT * FROM transactions WHERE kind NOT IN ('excluded','income')"
                " ORDER BY date DESC, time DESC, id DESC",
            )
            if tx_matches_terms(t, terms)
        ][:500]
        by_visit, by_place, _ = link_visit_transactions(con)
        counts = photo_counts(con)
        stats = place_stats(con)
        day_rows, promises, group = load_day_context(con)
        promise_places = promise_place_ids_by_person(promises).get(person["name"], set())
        places = []
        for p in rows(con, "SELECT * FROM places"):
            if (
                person["name"] in split_people(p.get("people"))
                or p["place_id"] in promise_places
            ):
                places.append(
                    place_out(
                        p,
                        stats.get(p["place_id"]),
                        net_of(by_place.get(p["place_id"], [])),
                        counts.get(p["place_id"], 0),
                    )
                )
        places.sort(key=lambda x: -x["visitCount"])
        days = person_day_union(person, day_rows, promises, group)
        together_dates = {d["date"] for d in days}
        photo_index = photo_visit_index(con)
        photos = [
            photo_out(x, photo_index, place_name_map(con))
            for x in rows(con, "SELECT * FROM photos")
            if effective_photo_date(x, photo_index) in together_dates
        ]
        photos.sort(key=lambda x: x.get("postedAt") or "", reverse=True)
        sent = sum(-t["amount"] for t in tx_list if t["amount"] < 0)
        received = sum(t["amount"] for t in tx_list if t["amount"] > 0)
        return jsonify(
            name=person["name"],
            aliases=person.get("aliases", []),
            places=places,
            days=days[:200],
            transactions=[tx_out(t) for t in tx_list],
            photos=photos,
            sent=sent,
            received=received,
            daysTogether=len(days),
        )
    finally:
        con.close()


# --------------------------------------------------------------------------
# 일정
# --------------------------------------------------------------------------


@app.get("/api/promises")
def api_promises():
    con = db()
    try:
        _, _, by_promise, _ = load_settlement_matches(con)
        late = late_night_spends(con)
        out = []
        for p in promise_rows(con):
            settlements = by_promise.get(p["id"], [])
            view = promise_out(p)
            view["settlementCount"] = len(settlements)
            view["settlementNet"] = sum(m["tx"]["amount"] for m in settlements)
            view["lateNightCount"] = len([t for t in late if late_night_for_promise(t, p)])
            out.append(view)
        out.sort(key=lambda x: (x["date"], x["startTime"] or ""), reverse=True)
        return jsonify(promises=out)
    finally:
        con.close()


@app.get("/api/promise")
def api_promise():
    try:
        pid = int(request.args.get("id") or 0)
    except ValueError:
        return jsonify(error="id가 필요해요."), 400
    con = db()
    try:
        p = one(con, "SELECT * FROM promises WHERE id = ? AND deleted = 0", (pid,))
        if not p:
            return jsonify(error="일정을 찾을 수 없어요."), 404
        _, _, by_promise, detached_by_promise = load_settlement_matches(con)
        late = [t for t in late_night_spends(con) if late_night_for_promise(t, p)]
        return jsonify(
            promise=promise_out(p),
            settlements=[settlement_out(m) for m in by_promise.get(pid, [])],
            detachedSettlements=[settlement_out(m) for m in detached_by_promise.get(pid, [])],
            lateNightSpends=[
                {
                    "txId": t["id"],
                    "description": t["description"],
                    "category": t["category"],
                    "subcategory": t.get("subcategory"),
                    "amount": t["amount"],
                    "kind": t["kind"],
                    "dateAccount": bool(re.search(r"데이트 ?통장", t.get("reason") or "")),
                    "date": t["date"],
                    "time": t.get("time"),
                    "meetingDate": meeting_date(t),
                }
                for t in late
            ],
        )
    finally:
        con.close()


@app.post("/api/promise/delete")
def api_promise_delete():
    b = request.get_json(silent=True) or {}
    try:
        pid = int(b.get("id") or 0)
    except (TypeError, ValueError):
        return jsonify(error="id가 필요해요."), 400
    con = db()
    try:
        con.execute("UPDATE promises SET deleted = 1 WHERE id = ?", (pid,))
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.post("/api/settlement/detach")
def api_settlement_detach():
    b = request.get_json(silent=True) or {}
    try:
        tx_id = int(b.get("txId") or 0)
    except (TypeError, ValueError):
        return jsonify(error="txId가 필요해요."), 400
    con = db()
    try:
        _, _, by_promise, detached_by_promise = load_settlement_matches(con)
        match = None
        for mapping in (by_promise, detached_by_promise):
            for lst in mapping.values():
                for m in lst:
                    if m["tx"]["id"] == tx_id:
                        match = m
                        break
                if match:
                    break
            if match:
                break
        if not match:
            return jsonify(error="연결된 약속 정산을 찾지 못했어요."), 404
        con.execute(
            "INSERT OR IGNORE INTO settlement_overrides (tx_id, promise_id, detached_at)"
            " VALUES (?, ?, ?)",
            (tx_id, match["promise"]["id"], int(__import__("time").time() * 1000)),
        )
        titles = known_event_titles(con)
        new_desc = (
            plain_transfer_title(match["tx"], match["person"])
            if match["tx"]["description"] in titles
            else match["tx"]["description"]
        )
        con.execute(
            "UPDATE transactions SET description = ?, memo = ? WHERE id = ?",
            (new_desc, strip_promise_memo(match["tx"].get("memo")), tx_id),
        )
        con.commit()
        return jsonify(ok=True, promiseId=match["promise"]["id"])
    finally:
        con.close()


@app.post("/api/settlement/relink")
def api_settlement_relink():
    b = request.get_json(silent=True) or {}
    try:
        tx_id = int(b.get("txId") or 0)
    except (TypeError, ValueError):
        return jsonify(error="txId가 필요해요."), 400
    con = db()
    try:
        con.execute("DELETE FROM settlement_overrides WHERE tx_id = ?", (tx_id,))
        con.commit()
        _, _, by_promise, _ = load_settlement_matches(con)
        match = None
        for lst in by_promise.values():
            for m in lst:
                if m["tx"]["id"] == tx_id:
                    match = m
                    break
            if match:
                break
        if match:
            titles = known_event_titles(con)
            desc = match["tx"]["description"]
            new_desc = (
                match["promise"].get("calendar_event") or match["promise"]["title"]
                if is_replaceable_title(desc, titles)
                else desc
            )
            con.execute(
                "UPDATE transactions SET category = '약속', description = ?, subcategory = ?,"
                " memo = ? WHERE id = ?",
                (
                    new_desc,
                    match["person"],
                    with_promise_memo(match["tx"].get("memo"), match["promise"]["date"]),
                    tx_id,
                ),
            )
            con.commit()
        return jsonify(
            ok=True,
            linked=match is not None,
            promiseId=match["promise"]["id"] if match else None,
        )
    finally:
        con.close()


# --------------------------------------------------------------------------
# 설정
# --------------------------------------------------------------------------


@app.post("/api/pref")
def api_pref():
    b = request.get_json(silent=True) or {}
    view = b.get("daysView")
    if view not in ("diary", "list"):
        return jsonify(error="값이 올바르지 않아요."), 400
    con = db()
    try:
        con.execute(
            "INSERT INTO app_settings (key, value) VALUES ('daysView', ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (view,),
        )
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


# --------------------------------------------------------------------------
# 새 사진 넣기 (새 인스타그램 사진 자동 반영 · 이미 있는 ig_id 는 건드리지 않는다)
# --------------------------------------------------------------------------


@app.post("/api/photo/import")
def api_photo_import():
    b = request.get_json(silent=True) or {}
    items = b.get("photos") or []
    upsert = b.get("mode") == "upsert"
    if not isinstance(items, list):
        return jsonify(error="photos 는 목록이어야 해요."), 400
    con = db()
    added, updated, skipped = [], [], []
    try:
        for it in items:
            if not isinstance(it, dict):
                continue
            ig = str(it.get("igId") or "").strip()
            posted = str(it.get("postedAt") or "").strip()
            if not ig or len(posted) < 10:
                skipped.append(ig or None)
                continue
            exists = one(con, "SELECT 1 AS x FROM photos WHERE ig_id = ?", (ig,))
            if exists and not upsert:
                skipped.append(ig)
                continue
            if exists:
                con.execute(
                    "UPDATE photos SET kind=?, posted_at=?, posted_date=?, description=?,"
                    " matched_date=?, matched_place_id=?, matched_place_name=?, confidence=?"
                    " WHERE ig_id=?",
                    (
                        str(it.get("kind") or "story"),
                        posted,
                        posted[:10],
                        str(it.get("description") or ""),
                        str(it.get("matchedDate") or posted[:10]),
                        it.get("placeId") or None,
                        it.get("placeName") or None,
                        str(it.get("confidence") or "없음"),
                        ig,
                    ),
                )
                updated.append(ig)
                continue
            con.execute(
                "INSERT INTO photos (ig_id, kind, posted_at, posted_date, description,"
                " permalink, matched_date, matched_place_id, matched_place_name,"
                " confidence, collection, user_date, user_place_id, detached)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,0)",
                (
                    ig,
                    str(it.get("kind") or "story"),
                    posted,
                    posted[:10],
                    str(it.get("description") or ""),
                    str(it.get("permalink") or ""),
                    str(it.get("matchedDate") or posted[:10]),
                    it.get("placeId") or None,
                    it.get("placeName") or None,
                    str(it.get("confidence") or "없음"),
                    it.get("collection") or None,
                ),
            )
            added.append(ig)
        con.commit()
        total = one(con, "SELECT COUNT(*) AS n FROM photos")["n"]
        return jsonify(added=added, updated=updated, skipped=skipped, total=total)
    finally:
        con.close()


# --------------------------------------------------------------------------
# 종합검색
# --------------------------------------------------------------------------


@app.get("/api/search")
def api_search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify(error="검색어가 필요해요."), 400
    con = db()
    try:
        person = resolve_person(q)
        people_matches = []
        if q not in USER_NICKNAMES:
            for p in PEOPLE:
                if q in p["name"] or any(
                    a == q or (len(q) >= 2 and q in a) for a in p.get("aliases", [])
                ):
                    people_matches.append({"name": p["name"], "aliases": p.get("aliases", [])})

        stats = place_stats(con)
        _, by_place, _ = link_visit_transactions(con)
        counts = photo_counts(con)
        places = []
        for p in rows(con, "SELECT * FROM places"):
            view = place_out(
                p, stats.get(p["place_id"]), net_of(by_place.get(p["place_id"], [])), counts.get(p["place_id"], 0)
            )
            if (
                q in view["name"]
                or q in (p.get("name") or "")
                or q in (view.get("city") or "")
                or any(q in n for n in view["people"])
                or (person is not None and person["name"] in view["people"])
            ):
                places.append(view)
        places.sort(key=lambda x: -x["visitCount"])

        promises_all = promise_rows(con)
        promise_hits = []
        for p in promises_all:
            people = split_people(p.get("people"))
            label_hit = q not in USER_NICKNAMES and (
                q in p["title"] or q in (p.get("display_people") or "")
            )
            if (
                label_hit
                or q in (p.get("place_name") or "")
                or q in (p.get("calendar_event") or "")
                or any(q in n for n in people)
                or (person is not None and person["name"] in people)
            ):
                promise_hits.append(promise_out(p))
        promise_hits.sort(key=lambda x: (x["date"], x["startTime"] or ""), reverse=True)

        day_rows, _, group = load_day_context(con)
        summary_by_date = {d["date"]: d.get("summary") or "" for d in day_rows}
        known = set(summary_by_date)
        known |= set(photos_by_date(con).keys())
        for r in rows(con, "SELECT DISTINCT date FROM transactions"):
            known.add(r["date"])
        for t in late_night_spends(con):
            known.add(meeting_date(t))
        for p in promises_all:
            for d in promise_dates(p):
                known.add(d)
        known |= set(group["by_meeting"].keys())
        known |= group["advance_dates"]

        hits = {}
        m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", q)
        md = re.match(r"^(\d{1,2})월\s*(\d{1,2})일?$", q) or re.match(r"^(\d{1,2})/(\d{1,2})$", q)
        mo = re.match(r"^(\d{1,2})월$", q)
        if m:
            date = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            if date in known:
                hits[date] = "날짜로 찾았어요"
        elif md:
            mm, dd = f"{int(md.group(1)):02d}", f"{int(md.group(2)):02d}"
            for date in known:
                if date[5:] == f"{mm}-{dd}":
                    hits[date] = "날짜로 찾았어요"
        elif mo:
            mm = f"{int(mo.group(1)):02d}"
            for d in day_rows:
                if d["date"][5:7] == mm and len(hits) < 15:
                    hits[d["date"]] = f"{int(mm)}월 기록"
        for d in day_rows:
            titles = (
                [e.strip() for e in d["events"].split("|") if e.strip()]
                if d.get("events")
                else []
            )
            hit = next((t for t in titles if q in t), None)
            if hit and d["date"] not in hits:
                hits[d["date"]] = hit
            elif not hit and (d.get("summary") or "").find(q) >= 0 and d["date"] not in hits:
                hits[d["date"]] = None
        days = [
            {
                "date": date,
                "summary": summary_by_date.get(date) or "기록이 있는 날",
                "matched": matched,
            }
            for date, matched in sorted(hits.items(), reverse=True)[:20]
        ]

        terms = [q]
        if person is not None:
            terms = person_terms(person)
        tx_list = [
            t
            for t in rows(
                con,
                "SELECT * FROM transactions WHERE kind != 'excluded'"
                " ORDER BY date DESC, time DESC, id DESC",
            )
            if tx_matches_terms(t, terms)
        ][:30]

        return jsonify(
            people=people_matches,
            places=places[:20],
            promises=promise_hits[:30],
            days=days,
            transactions=[tx_out(t) for t in tx_list],
            person={"name": person["name"], "aliases": person.get("aliases", [])}
            if person
            else None,
        )
    finally:
        con.close()


@app.get("/")
@app.get("/index.html")
def index():
    return send_from_directory(BASE, "index.html")


@app.get("/<path:name>")
def static_asset(name):
    """로컬에서 app.py 만 띄워 볼 때도 페이지 폴더의 글꼴·사진을 그대로 서빙한다.
    (앱 안에서는 번들이 같은 파일을 직접 내보내므로 이 라우트는 쓰이지 않는다.)"""
    if not name or ".." in name or not re.match(r"^[A-Za-z0-9_./-]{1,160}$", name):
        return ("not found", 404)
    try:
        return send_from_directory(BASE, name, max_age=86400)
    except Exception:
        return ("not found", 404)


if __name__ == "__main__":
    app.run(port=5057, debug=False)
