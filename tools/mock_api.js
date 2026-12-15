/* 가계부 · 라이프로그 — 데모용 목(mock) API
 * ============================================================================
 * GitHub Pages에는 Flask 백엔드가 없습니다. 그래서 이 파일이 app.py 의
 * 읽기 계산·귀속 규칙을 브라우저에서 그대로 다시 계산해 `fetch("api/…")` 에
 * 답합니다. 함수 이름을 app.py 와 같게 두어 서버 코드와 나란히 읽을 수 있게 했어요.
 *
 *   - 만남일(meeting_date)      : 자정 넘은 택시·술·식비·카페(00:00~02:59)는 전날 약속의 귀가
 *   - 새벽 사진(late_night_visit): 00:00~06:00 사진은 전날 같은 장소 방문에 붙임
 *   - 정산(match_settlements)   : 일정 ~ 끝난 뒤 14일 창, 앞쪽으로만
 *   - 예산·분류·통계            : /api/load, /api/month
 *
 * 쓰기(POST)는 메모리에서만 반영됩니다. 새로고침하면 샘플 데이터로 돌아가요.
 * tools/mock_api_test.py 가 이 파일의 답과 app.py 의 답을 모든 화면에 대해 대조합니다.
 * ========================================================================== */
(function () {
  "use strict";

  var DB = window.SAMPLE_DB;
  if (!DB) {
    console.error("sample-data.js 를 먼저 불러와야 해요.");
    return;
  }

  /* ---- 상수 (app.py 와 같음) ---- */
  var PEOPLE = DB.people || [];
  var DATE_ACCOUNT_DEBITS = DB.dateAccountDebits || [];
  var USER_NICKNAMES = ["나", "본인"];
  var PERSON_DAY_EXCLUDED_CATEGORIES = ["가족/용돈", "계비"];
  var SETTLEMENT_WINDOW_DAYS = 14;
  var DATE_PARTNER = "윤도현";
  var MENTOR_NAME = "정하윤";
  var CONFIRMED_GROUP_SPENDS = [];
  var KIND_LABEL = { expense: "소비", income: "수입", received: "받은 돈", excluded: "제외" };

  var CANONICAL_PERSON = {};
  PEOPLE.forEach(function (p) {
    CANONICAL_PERSON[p.name] = p.name;
    (p.aliases || []).forEach(function (a) { CANONICAL_PERSON[a] = p.name; });
  });

  /* ---- 표 (쓰기 가능한 사본) ---- */
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  var T = {
    transactions: clone(DB.transactions || []),
    places: clone(DB.places || []),
    visits: clone(DB.visits || []),
    photos: clone(DB.photos || []),
    promises: clone(DB.promises || []),
    day_logs: clone(DB.day_logs || []),
    budgets: clone(DB.budgets || []),
    app_settings: clone(DB.app_settings || []),
    settlement_overrides: []
  };
  var nextId = (function () {
    var m = 0;
    Object.keys(T).forEach(function (k) {
      T[k].forEach(function (r) { if (typeof r.id === "number" && r.id > m) m = r.id; });
    });
    return function () { return ++m; };
  })();

  /* ---- 날짜·숫자 도우미 (app.py: shift_date / day_diff / minutes_of_day …) ---- */
  function parseDate(s) {
    var p = String(s).split("-");
    return Date.UTC(+p[0], +p[1] - 1, +p[2]);
  }
  function iso(ms) {
    var d = new Date(ms);
    return d.getUTCFullYear() + "-" + String(d.getUTCMonth() + 1).padStart(2, "0") + "-" +
      String(d.getUTCDate()).padStart(2, "0");
  }
  function shift_date(date, delta) { return iso(parseDate(date) + delta * 86400000); }
  function day_diff(a, b) { return Math.round((parseDate(b) - parseDate(a)) / 86400000); }
  function month_range(month) {
    var p = month.split("-").map(Number);
    var nxt = p[1] === 12 ? (p[0] + 1) + "-01-01" : p[0] + "-" + String(p[1] + 1).padStart(2, "0") + "-01";
    return [month + "-01", nxt];
  }
  function minutes_of_day(hhmm) {
    if (!hhmm) return null;
    var p = String(hhmm).slice(0, 5).split(":");
    if (p.length < 2) return null;
    var h = parseInt(p[0], 10), m = parseInt(p[1], 10);
    if (isNaN(h) || isNaN(m)) return null;
    return h * 60 + m;
  }
  function hhmm(t) { return t ? String(t).slice(0, 5) : null; }
  function sum(list, f) { return list.reduce(function (a, x) { return a + f(x); }, 0); }

  /* ---- 사람 · 별명 (app.py: split_people / person_terms …) ---- */
  function split_people(s) {
    if (!s) return [];
    var out = [];
    String(s).split("|").forEach(function (raw) {
      var token = raw.trim();
      if (!token || USER_NICKNAMES.indexOf(token) >= 0) return;
      var name = CANONICAL_PERSON[token] || token;
      if (out.indexOf(name) < 0) out.push(name);
    });
    return out;
  }
  function canonical_person(token) {
    if (!token) return token;
    return CANONICAL_PERSON[String(token).trim()] || String(token).trim();
  }
  function resolve_person(q) {
    if (USER_NICKNAMES.indexOf(q) >= 0) return null;
    var i, p;
    for (i = 0; i < PEOPLE.length; i++) {
      p = PEOPLE[i];
      if (p.name === q || (p.aliases || []).indexOf(q) >= 0) return p;
    }
    if (q.length < 2) return null;
    for (i = 0; i < PEOPLE.length; i++) {
      p = PEOPLE[i];
      if (p.name.indexOf(q) >= 0) return p;
      var aliases = p.aliases || [];
      for (var j = 0; j < aliases.length; j++) {
        var a = aliases[j];
        if (a.length >= 2 && (a.indexOf(q) >= 0 || q.indexOf(a) >= 0)) return p;
      }
    }
    return null;
  }
  function person_terms(person) {
    var terms = [person.name];
    (person.aliases || []).forEach(function (a) { if (a.length >= 2) terms.push(a); });
    return terms;
  }
  function tx_matches_terms(t, terms) {
    var fields = [t.description || "", t.memo || "", t.category || "", t.subcategory || "", t.method || ""];
    return terms.some(function (term) {
      return fields.some(function (f) { return f.indexOf(term) >= 0; });
    });
  }

  /* ---- 만남일 : 자정 넘은 귀가 (app.py: is_late_night_outing / meeting_date) ---- */
  function is_late_night_outing(t) {
    if (t.kind !== "expense" && t.kind !== "excluded") return false;
    if (!t.amount || !t.time) return false;
    if (/^00:00(:00)?$/.test(t.time)) return false;
    var mins = minutes_of_day(t.time);
    if (mins === null || mins >= 180) return false;
    var sub = t.subcategory || "";
    var desc = t.description || "";
    if (desc.indexOf("쿠팡") >= 0 || (t.reason || "").indexOf("쿠팡") >= 0) return false;
    var cat = t.category;
    if (cat === "교통") return sub === "택시" || desc.indexOf("택시") >= 0 || desc.toLowerCase().indexOf("taxi") >= 0;
    if (cat === "술/유흥" || cat === "카페/간식") return true;
    if (cat === "식비") return !/식재료|닭가슴살|반품|배송비|코코아/.test(sub);
    return false;
  }
  function meeting_date(t) { return is_late_night_outing(t) ? shift_date(t.date, -1) : t.date; }
  function meeting_abs_minutes(t) {
    var m = minutes_of_day(t.time);
    if (m === null) return null;
    return m + (meeting_date(t) !== t.date ? 1440 : 0);
  }
  function sort_meeting_time(x) {
    var base = x.meetingDate && x.meetingDate !== x.date ? 1440 : 0;
    var m = minutes_of_day(x.time);
    return base + (m === null ? -1 : m);
  }

  /* ---- 행 → 응답 (app.py: tx_out) ---- */
  function tx_out(r) {
    return {
      id: r.id, date: r.date, meetingDate: meeting_date(r), time: r.time,
      kind: r.kind, category: r.category, subcategory: r.subcategory,
      description: r.description, amount: r.amount, method: r.method,
      travel: !!r.travel, reason: r.reason, memo: r.memo, source: r.source || "manual"
    };
  }

  /* ---- 방문 ↔ 결제 연결 (app.py: link_visit_transactions) ---- */
  function effective_visit_place_id(v) { return v.user_place_id || v.place_id; }
  function net_of(list) { return sum(list, function (t) { return -t.amount; }); }

  function link_visit_transactions(tx_list) {
    if (!tx_list) {
      tx_list = T.transactions.filter(function (t) { return t.kind !== "excluded" && t.kind !== "income"; });
    }
    var by_date = {};
    tx_list.forEach(function (t) {
      var d = meeting_date(t);
      (by_date[d] = by_date[d] || []).push(t);
    });
    var by_visit = {}, by_place = {};
    T.visits.forEach(function (v) {
      var start = minutes_of_day(v.start_time) || 0;
      var end = minutes_of_day(v.end_time) || 0;
      if (end < start) end += 1440;
      end += 30;
      (by_date[v.date] || []).forEach(function (t) {
        var tm = meeting_abs_minutes(t);
        if (tm === null || tm < start || tm > end) return;
        (by_visit[v.id] = by_visit[v.id] || []).push(t);
        var pid = effective_visit_place_id(v);
        by_place[pid] = by_place[pid] || [];
        if (by_place[pid].indexOf(t) < 0) by_place[pid].push(t);
      });
    });
    return { byVisit: by_visit, byPlace: by_place };
  }

  /* ---- 공동 통장 (app.py: load_group_spends) ---- */
  function load_group_spends() {
    var cand = T.transactions.filter(function (t) {
      if (t.kind !== "excluded") return false;
      var m = t.method || "", r = t.reason || "";
      return m.indexOf("모임카드") >= 0 || r.indexOf("공동 통장") >= 0 || r.indexOf("공동통장") >= 0 || r.indexOf("모임통장") >= 0;
    }).sort(function (a, b) {
      return (a.date + (a.time || "")).localeCompare(b.date + (b.time || ""));
    });
    var debits = DATE_ACCOUNT_DEBITS.map(function (d) { return Object.assign({ used: null }, d); });
    var kinds = {}, notes = {};
    cand.forEach(function (row) {
      for (var i = 0; i < debits.length; i++) {
        var d = debits[i];
        if (d.used !== null) continue;
        if (d.date === row.date && d.amount === Math.abs(row.amount)) {
          d.used = row;
          kinds[row.id] = d.advance ? "advance" : "date";
          notes[row.id] = d.note;
          break;
        }
      }
    });
    cand.forEach(function (row) {
      if (kinds[row.id]) return;
      var known = CONFIRMED_GROUP_SPENDS.some(function (s) {
        return s.date === row.date && s.amount === row.amount &&
          (row.description || "").indexOf(s.contains) >= 0;
      });
      kinds[row.id] = known ? "group" : "unknown";
    });
    var by_meeting = {}, advance_dates = {};
    debits.forEach(function (d) {
      if (d.advance) { advance_dates[d.date] = true; return; }
      var day = d.used ? meeting_date(d.used) : d.date;
      by_meeting[day] = (by_meeting[day] || 0) + d.amount;
    });
    return {
      classified: cand.map(function (r) { return { row: r, kind: kinds[r.id] || "unknown", note: notes[r.id] }; }),
      statement_only: debits.filter(function (d) { return d.used === null; }).map(function (d) {
        return { date: d.date, merchant: d.merchant, amount: d.amount, advance: !!d.advance, note: d.note };
      }),
      by_meeting: by_meeting,
      advance_dates: advance_dates
    };
  }

  /* ---- 일정 (app.py: promise_rows … ) ---- */
  function promise_rows() {
    return T.promises.filter(function (p) { return !p.deleted; })
      .sort(function (a, b) {
        if (a.date !== b.date) return a.date < b.date ? -1 : 1;
        var as = a.start_time || "", bs = b.start_time || "";
        if (as !== bs) return as < bs ? -1 : 1;
        return a.id - b.id;
      });
  }
  function promise_dates(p) {
    if (!p.end_date || p.end_date <= p.date) return [p.date];
    var out = [], d = p.date;
    while (d <= p.end_date && out.length < 62) { out.push(d); d = shift_date(d, 1); }
    return out;
  }
  function promise_end(p) { return p.end_date && p.end_date > p.date ? p.end_date : p.date; }
  function is_mentor(p) { return split_people(p.people).indexOf(MENTOR_NAME) >= 0; }
  function promise_out(p) {
    return {
      id: p.id, date: p.date, endDate: p.end_date, startTime: p.start_time,
      title: p.calendar_event || p.title, placeName: p.place_name,
      people: split_people(p.people), placeId: p.place_id,
      mentor: is_mentor(p), basis: p.basis
    };
  }

  /* ---- 정산 (app.py: is_hangout_transfer … match_settlements) ---- */
  function is_hangout_transfer(t) {
    if (PERSON_DAY_EXCLUDED_CATEGORIES.indexOf(t.category) >= 0) return false;
    var text = [t.description || "", t.memo || "", t.category || "", t.subcategory || "", t.reason || ""].join(" ");
    return !/유튜브|youtube/i.test(text);
  }
  function transfer_person(t) {
    var sub = (t.subcategory || "").trim();
    if (sub && ["미분류", "이자/대출", "은행"].indexOf(sub) < 0) return canonical_person(sub);
    var desc = (t.description || "").trim();
    var m = desc.match(/^(.+?)에게 (?:송금|받은 돈)$/);
    if (m) return canonical_person(m[1].trim());
    if (desc.indexOf("카카오페이 송금 ") === 0) return canonical_person(desc.slice("카카오페이 송금 ".length).trim());
    m = (t.memo || "").match(/받는 사람:\s*([^\s(]+)/);
    if (m) return canonical_person(m[1]);
    if (/^[가-힣*]{2,5}$/.test(desc)) return canonical_person(desc);
    return null;
  }
  function is_settlement_transfer(t) {
    if (!t.amount) return false;
    if (t.kind !== "expense" && t.kind !== "received") return false;
    var ok = ["약속", "송금/더치"].indexOf(t.category) >= 0 ||
      (t.kind === "received" && t.category === "이체");
    return ok && is_hangout_transfer(t) && transfer_person(t) !== null;
  }
  function match_settlements(promises, tx_list) {
    var people_by = {};
    promises.forEach(function (p) { people_by[p.id] = split_people(p.people); });
    var out = {};
    tx_list.forEach(function (t) {
      if (!is_settlement_transfer(t)) return;
      var person = transfer_person(t);
      if (!person) return;
      var tx_day = meeting_date(t);
      var best = null;
      promises.forEach(function (p) {
        if (people_by[p.id].indexOf(person) < 0) return;
        var diff = day_diff(p.date, tx_day);
        if (diff < 0) return;
        var after_end = Math.max(0, day_diff(promise_end(p), tx_day));
        if (after_end > SETTLEMENT_WINDOW_DAYS) return;
        var cand = {
          promise: p, tx: t, person: person, dayDiff: diff,
          duringEvent: tx_day <= promise_end(p) && diff > 0, afterEnd: after_end
        };
        if (best === null) { best = cand; return; }
        var better = cand.afterEnd < best.afterEnd;
        if (!better && cand.afterEnd === best.afterEnd) {
          if (cand.dayDiff < best.dayDiff) better = true;
          else if (cand.dayDiff === best.dayDiff) {
            var cs = cand.promise.start_time || "", bs = best.promise.start_time || "";
            if (cs > bs || (cs === bs && p.id > best.promise.id)) better = true;
          }
        }
        if (better) best = cand;
      });
      if (best) (out[best.promise.id] = out[best.promise.id] || []).push(best);
    });
    Object.keys(out).forEach(function (k) {
      out[k].sort(function (a, b) {
        var ka = a.tx.date + (a.tx.time || "") + a.tx.id;
        var kb = b.tx.date + (b.tx.time || "") + b.tx.id;
        return ka < kb ? -1 : ka > kb ? 1 : 0;
      });
    });
    return out;
  }
  function load_settlement_matches() {
    var promises = promise_rows();
    var tx_list = T.transactions.filter(function (t) { return t.kind !== "excluded" && t.kind !== "income"; });
    var detached_ids = {};
    T.settlement_overrides.forEach(function (o) { detached_ids[o.tx_id] = true; });
    var by_promise = {}, detached_by_promise = {};
    var matches = match_settlements(promises, tx_list);
    Object.keys(matches).forEach(function (pid) {
      var lst = matches[pid];
      var attached = lst.filter(function (m) { return !detached_ids[m.tx.id]; });
      var detached = lst.filter(function (m) { return detached_ids[m.tx.id]; });
      if (attached.length) by_promise[pid] = attached;
      if (detached.length) detached_by_promise[pid] = detached;
    });
    return {
      promises: promises, txList: tx_list, byPromise: by_promise, detachedByPromise: detached_by_promise
    };
  }
  function settlement_out(m) {
    var t = m.tx;
    return {
      txId: t.id, person: m.person, date: t.date, meetingDate: meeting_date(t),
      time: t.time, amount: t.amount, kind: t.kind === "received" ? "received" : "expense",
      dayDiff: m.dayDiff, duringEvent: m.duringEvent, description: t.description
    };
  }
  function known_event_titles() {
    var out = [];
    T.promises.forEach(function (p) {
      if (p.calendar_event && out.indexOf(p.calendar_event) < 0) out.push(p.calendar_event);
      if (p.title && out.indexOf(p.title) < 0) out.push(p.title);
    });
    return out;
  }
  function is_replaceable_title(desc, titles) {
    var d = (desc || "").trim();
    return titles.indexOf(d) >= 0 || /^.+에게 (?:송금|받은 돈)$/.test(d) ||
      d === "송금 내역" || d.indexOf("카카오페이 송금 ") === 0 || /^[가-힣*]{2,5}$/.test(d);
  }
  function plain_transfer_title(t, person) {
    return t.kind === "received" ? person + "에게 받은 돈" : person + "에게 송금";
  }
  function strip_promise_memo(memo) {
    if (!memo) return null;
    var parts = memo.split(" · ").filter(function (p) { return !/^약속일 \d{4}-\d{2}-\d{2}$/.test(p.trim()); });
    return parts.length ? parts.join(" · ") : null;
  }
  function with_promise_memo(memo, date) {
    var base = strip_promise_memo(memo);
    var add = "약속일 " + date;
    return base ? base + " · " + add : add;
  }

  /* ---- 새벽 귀가 지출 (app.py: late_night_spends) ---- */
  function late_night_spends() {
    return T.transactions.filter(function (t) { return t.kind !== "income"; })
      .sort(function (a, b) { return (a.date + (a.time || "")).localeCompare(b.date + (b.time || "")); })
      .filter(is_late_night_outing);
  }
  function late_night_for_promise(t, p) {
    var day = meeting_date(t);
    if (!(p.date <= day && day <= promise_end(p))) return false;
    if (/데이트 ?통장/.test(t.reason || "")) return split_people(p.people).indexOf(DATE_PARTNER) >= 0;
    return true;
  }

  /* ---- 사람별 만난 날 (app.py: together_people_by_date / person_day_union) ---- */
  function together_people_by_date(day_rows, promises, group) {
    var out = {};
    day_rows.forEach(function (d) {
      split_people(d.people).forEach(function (name) {
        out[d.date] = out[d.date] || [];
        if (out[d.date].indexOf(name) < 0) out[d.date].push(name);
      });
    });
    promises.forEach(function (p) {
      promise_dates(p).forEach(function (date) {
        split_people(p.people).forEach(function (name) {
          out[date] = out[date] || [];
          if (out[date].indexOf(name) < 0) out[date].push(name);
        });
      });
    });
    Object.keys(group.by_meeting).forEach(function (date) {
      out[date] = out[date] || [];
      if (out[date].indexOf(DATE_PARTNER) < 0) out[date].push(DATE_PARTNER);
    });
    return out;
  }
  function promise_place_ids_by_person(promises) {
    var out = {};
    promises.forEach(function (p) {
      if (!p.place_id) return;
      split_people(p.people).forEach(function (name) {
        out[name] = out[name] || [];
        if (out[name].indexOf(p.place_id) < 0) out[name].push(p.place_id);
      });
    });
    return out;
  }
  function person_day_union(person, day_rows, promises, group) {
    var out = {};
    var day_by_date = {};
    day_rows.forEach(function (d) { day_by_date[d.date] = d; });

    function ensure(date) {
      if (!out[date]) {
        out[date] = {
          date: date, title: null, summary: "", travel: false,
          hasCalendar: false, hasDateAccount: false, dateAccountTotal: 0
        };
      }
      return out[date];
    }

    day_rows.forEach(function (d) {
      if (split_people(d.people).indexOf(person.name) < 0) return;
      var e = ensure(d.date);
      e.hasCalendar = true;
      e.summary = d.summary || "";
      e.travel = !!d.travel;
      var first = null;
      if (d.events) {
        var evs = d.events.split("|").map(function (x) { return x.trim(); }).filter(Boolean);
        first = evs.length ? evs[0] : null;
      }
      if (first && !e.title) e.title = first;
    });

    promises.forEach(function (p) {
      if (split_people(p.people).indexOf(person.name) < 0) return;
      promise_dates(p).forEach(function (date) {
        var e = ensure(date);
        e.hasCalendar = true;
        e.title = p.calendar_event || p.title;
        var digest = day_by_date[date];
        if (digest && !e.summary) {
          e.summary = digest.summary || "";
          e.travel = !!digest.travel;
        }
      });
    });

    if (person.name === DATE_PARTNER) {
      Object.keys(group.by_meeting).forEach(function (date) {
        var e = ensure(date);
        e.hasDateAccount = true;
        e.dateAccountTotal = group.by_meeting[date];
        var digest = day_by_date[date];
        if (digest && !e.summary) {
          e.summary = digest.summary || "";
          e.travel = !!digest.travel;
        }
      });
    }

    return Object.keys(out).map(function (k) { return out[k]; })
      .sort(function (a, b) { return a.date < b.date ? 1 : a.date > b.date ? -1 : 0; });
  }

  /* ---- 공통 컨텍스트 ---- */
  function load_day_context() {
    var day_rows = T.day_logs.slice().sort(function (a, b) { return a.date < b.date ? 1 : -1; });
    return { dayRows: day_rows, promises: promise_rows(), group: load_group_spends() };
  }

  function overview_data() {
    var tx = T.transactions.slice().sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
    var months = {}, cats = [];
    tx.forEach(function (t) {
      var m = t.date.slice(0, 7);
      var agg = months[m] = months[m] || { expense: 0, received: 0, income: 0, count: 0 };
      if (t.kind === "expense") {
        agg.expense += -t.amount; agg.count += 1;
        if (cats.indexOf(t.category) < 0) cats.push(t.category);
      } else if (t.kind === "received") agg.received += t.amount;
      else if (t.kind === "income") agg.income += t.amount;
    });
    var out = Object.keys(months).sort().map(function (m) {
      var a = months[m];
      return { month: m, expense: a.expense, received: a.received, income: a.income, net: a.expense - a.received, count: a.count };
    });
    return {
      months: out,
      categories: cats.sort(),
      firstDate: tx.length ? tx[0].date : null,
      lastDate: tx.length ? tx[tx.length - 1].date : null
    };
  }

  function pref_days_view() {
    var r = T.app_settings.filter(function (s) { return s.key === "daysView"; })[0];
    var v = r ? r.value : "diary";
    return v === "diary" || v === "list" ? v : "diary";
  }
  function budgets_data() {
    return T.budgets.slice().sort(function (a, b) { return a.category.localeCompare(b.category); })
      .map(function (r) { return { category: r.category, monthlyLimit: r.monthly_limit }; });
  }

  /* ---- 장소 (app.py: place_stats / place_out …) ---- */
  function place_stats() {
    var by = {};
    T.visits.forEach(function (v) {
      var pid = effective_visit_place_id(v);
      var st = by[pid] = by[pid] || { count: 0, first: v.date, last: v.date };
      st.count += 1;
      if (v.date < st.first) st.first = v.date;
      if (v.date > st.last) st.last = v.date;
    });
    return by;
  }
  function place_name_map() {
    var out = {};
    T.places.forEach(function (p) { out[p.place_id] = p.custom_name || p.name; });
    return out;
  }
  function photo_counts() {
    var out = {};
    T.photos.forEach(function (p) {
      if (p.detached) return;
      var pid = p.user_place_id || p.matched_place_id;
      if (!pid) return;
      out[pid] = (out[pid] || 0) + 1;
    });
    return out;
  }
  function place_out(p, st, spent, pcount) {
    return {
      placeId: p.place_id, name: p.custom_name || p.name, baseName: p.name,
      customName: p.custom_name, nameSource: p.name_source,
      visitCount: st ? st.count : 0,
      firstVisit: st ? st.first : p.first_visit,
      lastVisit: st ? st.last : p.last_visit,
      city: p.city, lat: p.lat, lng: p.lng, people: split_people(p.people),
      spent: spent, photoCount: pcount
    };
  }

  /* ---- 사진 (app.py: late_night_visit / effective_photo_date) ---- */
  function effective_photo_place_id(p) {
    if (p.detached) return null;
    return p.user_place_id || p.matched_place_id || null;
  }
  function build_photo_visit_index() {
    var index = {};
    T.visits.forEach(function (v) {
      var pid = effective_visit_place_id(v);
      (index[pid] = index[pid] || []).push({ date: v.date, start: v.start_time, end: v.end_time, placeId: pid });
    });
    return index;
  }
  function late_night_visit(p, index) {
    if (!index || p.user_date) return null;
    var pid = effective_photo_place_id(p);
    if (!pid) return null;
    if (p.user_place_id == null && ["높음", "중간", "낮음"].indexOf(p.confidence) < 0) return null;
    var posted_at = p.posted_at || "";
    if (posted_at.length < 16) return null;
    var posted_minutes = minutes_of_day(posted_at.slice(11, 16));
    if (posted_minutes === null || posted_minutes >= 360) return null;
    var prev_date = shift_date(p.posted_date, -1);
    var posted_abs = 1440 + posted_minutes;
    var best = null, best_gap = null;
    (index[pid] || []).forEach(function (v) {
      if (v.date !== prev_date) return;
      var start = minutes_of_day(v.start) || 0;
      var end = minutes_of_day(v.end) || 0;
      if (end < start) end += 1440;
      if (posted_abs < start) return;
      var gap = posted_abs - end;
      if (gap > 360) return;
      if (best_gap === null || Math.abs(gap) < best_gap) {
        best_gap = Math.abs(gap);
        best = { date: v.date, start: v.start, end: v.end };
      }
    });
    return best;
  }
  function effective_photo_date(p, index) {
    if (p.user_date) return p.user_date;
    var visit = late_night_visit(p, index);
    if (visit) return visit.date;
    return p.matched_date || p.posted_date;
  }
  function photo_out(p, index, names) {
    var pid = effective_photo_place_id(p);
    var visit = late_night_visit(p, index);
    var place_name = null;
    if (pid) place_name = (names || {})[pid] || p.matched_place_name;
    return {
      igId: p.ig_id, kind: p.kind, postedAt: p.posted_at, date: effective_photo_date(p, index),
      description: p.description, permalink: p.permalink, placeId: pid, placeName: place_name,
      confidence: p.confidence, collection: p.collection,
      moved: !!(p.user_date || p.user_place_id || p.detached),
      visitDate: visit ? visit.date : null, visitStart: visit ? visit.start : null,
      visitEnd: visit ? visit.end : null
    };
  }
  function photos_by_date(index) {
    if (!index) index = build_photo_visit_index();
    var out = {};
    T.photos.forEach(function (p) {
      var d = effective_photo_date(p, index);
      (out[d] = out[d] || []).push(p);
    });
    return out;
  }

  /* ======================================================================
     화면에 답하는 곳 — app.py 의 @app.get 과 하나씩 맞춥니다.
     ====================================================================== */

  function api_load() {
    var ov = overview_data();
    return {
      months: ov.months, categories: ov.categories, firstDate: ov.firstDate, lastDate: ov.lastDate,
      budgets: budgets_data(), prefs: { daysView: pref_days_view() }, people: PEOPLE,
      counts: { days: T.day_logs.length, places: T.places.length, transactions: T.transactions.length }
    };
  }

  function api_month(q) {
    var month = (q.month || "").trim();
    if (!/^\d{4}-\d{2}$/.test(month)) return { __status: 400, error: "month가 필요해요." };
    var includeExcluded = q.includeExcluded === "1" || q.includeExcluded === "true" || q.includeExcluded === "yes";
    var category = (q.category || "").trim() || null;
    var r = month_range(month);
    var lst = T.transactions.filter(function (t) {
      if (!(t.date >= r[0] && t.date < r[1])) return false;
      if (!includeExcluded && t.kind === "excluded") return false;
      if (category && t.category !== category) return false;
      return true;
    }).sort(function (a, b) {
      var ka = a.date + (a.time || "") + String(a.id).padStart(8, "0");
      var kb = b.date + (b.time || "") + String(b.id).padStart(8, "0");
      return ka < kb ? 1 : ka > kb ? -1 : 0;
    });
    var agg = { expense: 0, received: 0, income: 0, count: 0 }, travel_net = 0, cats = {};
    lst.forEach(function (t) {
      if (t.kind === "expense") { agg.expense += -t.amount; agg.count += 1; }
      else if (t.kind === "received") agg.received += t.amount;
      else if (t.kind === "income") agg.income += t.amount;
      if (t.kind === "expense" || t.kind === "received") {
        var c = cats[t.category] = cats[t.category] || { amount: 0, count: 0 };
        c.amount += -t.amount;
        if (t.kind === "expense") c.count += 1;
        if (t.travel) travel_net += -t.amount;
      }
    });
    var by_category = Object.keys(cats).map(function (k) {
      return { category: k, amount: cats[k].amount, count: cats[k].count };
    }).sort(function (a, b) { return b.amount - a.amount; });
    var excluded_count = T.transactions.filter(function (t) {
      if (!(t.date >= r[0] && t.date < r[1] && t.kind === "excluded")) return false;
      if (category && t.category !== category) return false;
      return true;
    }).length;
    return {
      month: month, expense: agg.expense, received: agg.received, income: agg.income,
      net: agg.expense - agg.received, count: agg.count, travelNet: travel_net,
      excludedCount: excluded_count, byCategory: by_category, transactions: lst.map(tx_out)
    };
  }

  function api_tx(q) {
    var tx_id = parseInt(q.id || 0, 10) || 0;
    var t = T.transactions.filter(function (x) { return x.id === tx_id; })[0];
    if (!t) return { __status: 404, error: "내역을 찾을 수 없어요." };
    var tx_day = meeting_date(t);
    var place = null;
    if (t.kind !== "excluded" && t.kind !== "income" && t.time) {
      var link = link_visit_transactions();
      var hit = null;
      T.visits.filter(function (v) { return v.date === tx_day; }).forEach(function (v) {
        if (hit) return;
        if ((link.byVisit[v.id] || []).some(function (x) { return x.id === t.id; })) hit = v;
      });
      if (hit) {
        var pid = effective_visit_place_id(hit);
        var p = T.places.filter(function (x) { return x.place_id === pid; })[0];
        place = { placeId: pid, name: hit.custom_name || (p && (p.custom_name || p.name)) || hit.place_name };
      }
    }
    var day = T.day_logs.filter(function (d) { return d.date === tx_day; })[0];
    var day_events = day && day.events ? day.events.split("|").map(function (e) { return e.trim(); }).filter(Boolean) : [];
    var promises = promise_rows().filter(function (p) { return p.date <= tx_day && tx_day <= promise_end(p); }).map(promise_out);
    var person = null;
    if (t.subcategory && CANONICAL_PERSON[t.subcategory]) person = CANONICAL_PERSON[t.subcategory];
    var settlement = null;
    if (is_settlement_transfer(t)) {
      var m = load_settlement_matches();
      function find_in(mapping, state) {
        var found = null;
        Object.keys(mapping).forEach(function (k) {
          mapping[k].forEach(function (x) {
            if (found || x.tx.id !== t.id) return;
            found = {
              state: state, promiseId: x.promise.id,
              title: x.promise.calendar_event || x.promise.title,
              date: x.promise.date, dayDiff: x.dayDiff, person: x.person
            };
          });
        });
        return found;
      }
      settlement = find_in(m.byPromise, "linked") || find_in(m.detachedByPromise, "detached");
    }
    return {
      transaction: tx_out(t), place: place, dayEvents: day_events,
      promises: promises, person: person, settlement: settlement
    };
  }

  function api_days() {
    var ctx = load_day_context();
    var day_rows = ctx.dayRows, promises = ctx.promises, group = ctx.group;
    var photos = photos_by_date();
    var place_names = place_name_map();
    var visits = T.visits.slice().sort(function (a, b) {
      return (a.date + a.start_time).localeCompare(b.date + b.start_time);
    });
    var visit_count = {}, places_by_date = {};
    visits.forEach(function (v) {
      visit_count[v.date] = (visit_count[v.date] || 0) + 1;
      var pid = effective_visit_place_id(v);
      var lst = places_by_date[v.date] = places_by_date[v.date] || [];
      if (!lst.some(function (x) { return x.placeId === pid; })) {
        lst.push({ placeId: pid, name: v.custom_name || place_names[pid] || v.place_name });
      }
    });
    var tx = T.transactions.filter(function (t) { return t.kind !== "excluded"; });
    var net_by_date = {}, late_night_dates = {};
    tx.forEach(function (t) {
      var day = meeting_date(t);
      if (day !== t.date) late_night_dates[day] = true;
      if (t.kind === "expense" || t.kind === "received") {
        net_by_date[day] = (net_by_date[day] || 0) - t.amount;
      }
    });
    var together = together_people_by_date(day_rows, promises, group);
    var multi_titles = {};
    promises.forEach(function (p) {
      if (!p.end_date || p.end_date <= p.date) return;
      var title = p.calendar_event || p.title;
      promise_dates(p).forEach(function (d) {
        var l = multi_titles[d] = multi_titles[d] || [];
        if (l.indexOf(title) < 0) l.push(title);
      });
    });

    function photo_list(date) {
      return (photos[date] || []).slice().sort(function (a, b) {
        return (a.posted_at || "").localeCompare(b.posted_at || "");
      });
    }

    var days = [], known = {};
    day_rows.forEach(function (d) {
      var plist = photo_list(d.date);
      var events = (multi_titles[d.date] || []).slice();
      if (d.events) {
        d.events.split("|").forEach(function (e) {
          e = e.trim();
          if (e && events.indexOf(e) < 0) events.push(e);
        });
      }
      days.push({
        date: d.date, summary: d.summary || "", events: events,
        people: together[d.date] || [], cities: d.cities, travel: !!d.travel,
        visitCount: visit_count[d.date] || 0, net: net_by_date[d.date] || 0,
        photoCount: plist.length, photo: plist.length ? plist[0].ig_id : null,
        places: places_by_date[d.date] || []
      });
      known[d.date] = true;
    });

    var extra = {};
    Object.keys(photos).forEach(function (k) { extra[k] = true; });
    Object.keys(late_night_dates).forEach(function (k) { extra[k] = true; });
    Object.keys(group.by_meeting).forEach(function (k) { extra[k] = true; });
    Object.keys(group.advance_dates).forEach(function (k) { extra[k] = true; });
    promises.forEach(function (p) { promise_dates(p).forEach(function (d) { extra[d] = true; }); });
    Object.keys(extra).sort().forEach(function (date) {
      if (known[date]) return;
      var plist = photo_list(date);
      var label = null;
      plist.forEach(function (p) { if (!label && p.collection) label = p.collection; });
      var summary = label;
      if (summary === null) {
        if (plist.length) summary = "인스타그램 사진 " + plist.length + "장";
        else if (group.by_meeting[date]) summary = "데이트통장 쓴 날";
        else if (group.advance_dates[date]) summary = "데이트통장 미리 결제";
        else if (late_night_dates[date]) summary = "새벽 귀가 기록";
        else summary = "";
      }
      var events = [];
      promises.forEach(function (p) {
        if (p.date <= date && date <= promise_end(p)) {
          var title = p.calendar_event || p.title;
          if (events.indexOf(title) < 0) events.push(title);
        }
      });
      days.push({
        date: date, summary: summary, events: events, people: together[date] || [],
        cities: null, travel: false, visitCount: visit_count[date] || 0,
        net: net_by_date[date] || 0, photoCount: plist.length,
        photo: plist.length ? plist[0].ig_id : null, places: places_by_date[date] || []
      });
    });
    days.sort(function (a, b) { return a.date < b.date ? 1 : a.date > b.date ? -1 : 0; });
    return { days: days };
  }

  function api_day(q) {
    var date = (q.date || "").trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return { __status: 400, error: "date가 필요해요." };
    var ctx = load_day_context();
    var day_rows = ctx.dayRows, promises = ctx.promises, group = ctx.group;
    var day = T.day_logs.filter(function (d) { return d.date === date; })[0] || null;
    var place_names = place_name_map();
    var visits = T.visits.filter(function (v) { return v.date === date; })
      .sort(function (a, b) { return a.start_time.localeCompare(b.start_time); });
    var link = link_visit_transactions();
    var next_date = shift_date(date, 1);
    var tx = T.transactions.filter(function (t) {
      return (t.date === date || t.date === next_date) && t.kind !== "excluded";
    }).filter(function (t) { return meeting_date(t) === date; });
    tx.sort(function (a, b) {
      var ma = meeting_abs_minutes(a), mb = meeting_abs_minutes(b);
      ma = ma === null ? -1 : ma; mb = mb === null ? -1 : mb;
      return ma - mb || a.id - b.id;
    });
    var net = sum(tx.filter(function (t) { return t.kind === "expense" || t.kind === "received"; }),
      function (t) { return -t.amount; });

    var day_promises = promises.filter(function (p) { return p.date <= date && date <= promise_end(p); });
    var event_titles = [];
    day_promises.forEach(function (p) {
      if ((p.end_date && p.end_date > p.date) || !day || !day.events || p.basis === "약속의 방") {
        var title = p.calendar_event || p.title;
        if (event_titles.indexOf(title) < 0) event_titles.push(title);
      }
    });
    if (day && day.events) {
      day.events.split("|").forEach(function (e) {
        e = e.trim();
        if (e && event_titles.indexOf(e) < 0) event_titles.push(e);
      });
    }
    var time_by_event = {};
    day_promises.forEach(function (p) {
      var ce = p.calendar_event;
      if (ce && p.start_time && !time_by_event[ce]) time_by_event[ce] = p.start_time;
    });

    var photo_index = build_photo_visit_index();
    var photos = (photos_by_date(photo_index)[date] || [])
      .map(function (p) { return photo_out(p, photo_index, place_names); })
      .sort(function (a, b) { return (a.postedAt || "").localeCompare(b.postedAt || ""); });

    var statement_only = group.statement_only.filter(function (d) { return d.date === date; })
      .map(function (d) { return { merchant: d.merchant, amount: d.amount, advance: d.advance, note: d.note }; });

    var spends_by_visit = {}, loose = [], group_spends = [];
    group.classified.forEach(function (item) {
      var r = item.row, kind = item.kind, note = item.note;
      var shown = kind === "advance" ? r.date : meeting_date(r);
      if (shown !== date) return;
      if (kind === "group" || kind === "unknown") {
        group_spends.push({
          id: r.id, time: r.time, description: r.description, amount: r.amount,
          date: r.date, meetingDate: meeting_date(r), kind: kind
        });
        return;
      }
      if (kind === "advance") {
        loose.push({
          id: r.id, time: r.time, description: r.description, amount: Math.abs(r.amount),
          date: r.date, meetingDate: r.date, advance: true, note: note
        });
        return;
      }
      var entry = {
        description: r.description, amount: Math.abs(r.amount), time: r.time,
        date: r.date, meetingDate: meeting_date(r)
      };
      var attached = null;
      var tm = meeting_abs_minutes(r);
      if (tm !== null) {
        visits.forEach(function (v) {
          if (attached !== null) return;
          var start = minutes_of_day(v.start_time) || 0;
          var end = minutes_of_day(v.end_time) || 0;
          if (end < start) end += 1440;
          if (start <= tm && tm <= end + 30) attached = v.id;
        });
      }
      if (attached !== null) {
        (spends_by_visit[attached] = spends_by_visit[attached] || []).push(entry);
      } else {
        loose.push(Object.assign({}, entry, { id: r.id, advance: false, note: null }));
      }
    });
    function sort_spends(lst) { lst.sort(function (a, b) { return sort_meeting_time(a) - sort_meeting_time(b); }); return lst; }
    sort_spends(loose);
    sort_spends(group_spends);

    var together = together_people_by_date(day_rows, promises, group);
    var day_people = together[date] || [];
    var transfer_people = [];
    PEOPLE.forEach(function (person) {
      if (day_people.indexOf(person.name) >= 0) return;
      var terms = person_terms(person);
      var hit = tx.some(function (t) {
        return (t.kind === "expense" || t.kind === "received") && is_hangout_transfer(t) && tx_matches_terms(t, terms);
      });
      if (hit) transfer_people.push(person.name);
    });

    var neighbor = {};
    day_rows.forEach(function (d) { neighbor[d.date] = true; });
    promises.forEach(function (p) { promise_dates(p).forEach(function (d) { neighbor[d] = true; }); });
    Object.keys(photos_by_date()).forEach(function (d) { neighbor[d] = true; });
    Object.keys(group.by_meeting).forEach(function (d) { neighbor[d] = true; });
    Object.keys(group.advance_dates).forEach(function (d) { neighbor[d] = true; });
    group.classified.forEach(function (item) {
      var r = item.row;
      if (meeting_date(r) !== r.date) neighbor[meeting_date(r)] = true;
    });
    tx.forEach(function (t) { if (meeting_date(t) !== t.date) neighbor[meeting_date(t)] = true; });
    var neighbor_list = Object.keys(neighbor).sort();
    var idx = neighbor_list.indexOf(date);

    var summary = day ? day.summary : null;
    if (!summary) {
      if (group.by_meeting[date]) summary = "데이트통장 쓴 날";
      else if (group.advance_dates[date]) summary = "데이트통장 미리 결제";
      else if (tx.some(function (t) { return meeting_date(t) !== t.date; })) summary = "새벽 귀가 기록";
    }

    var visit_out = visits.map(function (v) {
      var pid = effective_visit_place_id(v);
      return {
        id: v.id, date: v.date, start: hhmm(v.start_time), end: hhmm(v.end_time),
        placeId: pid, placeName: v.custom_name || place_names[pid] || v.place_name,
        customName: v.custom_name, moved: v.user_place_id != null,
        source: v.source, merchant: v.merchant, city: v.city, lat: v.lat, lng: v.lng,
        stayMinutes: v.stay_minutes, travel: !!v.travel,
        spent: net_of(link.byVisit[v.id] || []), dayEvents: event_titles,
        dateSpends: spends_by_visit[v.id] || []
      };
    });

    return {
      date: date, summary: summary, events: event_titles,
      eventItems: event_titles.map(function (t) { return { title: t, time: time_by_event[t] || null }; }),
      people: day_people, transferPeople: transfer_people,
      cities: day ? day.cities : null, travel: day ? !!day.travel : false,
      net: net, visits: visit_out, transactions: tx.map(tx_out), photos: photos,
      dateAccount: statement_only, dateSpends: loose, groupSpends: group_spends,
      prevDate: idx > 0 ? neighbor_list[idx - 1] : null,
      nextDate: idx >= 0 && idx < neighbor_list.length - 1 ? neighbor_list[idx + 1] : null
    };
  }

  function api_places(q) {
    var query = (q.query || "").trim();
    var stats = place_stats();
    var link = link_visit_transactions();
    var counts = photo_counts();
    var out = [];
    T.places.forEach(function (p) {
      var view = place_out(p, stats[p.place_id], net_of(link.byPlace[p.place_id] || []), counts[p.place_id] || 0);
      if (query) {
        var hit = view.name.indexOf(query) >= 0 || (view.city || "").indexOf(query) >= 0 ||
          view.people.some(function (person) { return person.indexOf(query) >= 0; });
        if (!hit) return;
      }
      out.push(view);
    });
    out.sort(function (a, b) {
      if (b.visitCount !== a.visitCount) return b.visitCount - a.visitCount;
      return (a.lastVisit || "").localeCompare(b.lastVisit || "");
    });
    return { places: out };
  }

  function api_place(q) {
    var place_id = (q.placeId || "").trim();
    if (!place_id) return { __status: 400, error: "placeId가 필요해요." };
    var p = T.places.filter(function (x) { return x.place_id === place_id; })[0];
    if (!p) return { __status: 404, error: "장소를 찾을 수 없어요." };
    var stats = place_stats();
    var link = link_visit_transactions();
    var names = place_name_map();
    var counts = photo_counts();
    var visit_rows = T.visits.filter(function (v) { return effective_visit_place_id(v) === place_id; })
      .sort(function (a, b) { return (b.date + b.start_time).localeCompare(a.date + a.start_time); });
    var day_events = {};
    T.day_logs.forEach(function (d) {
      day_events[d.date] = d.events ? d.events.split("|").map(function (e) { return e.trim(); }).filter(Boolean) : [];
    });
    var tx_ids = (link.byPlace[place_id] || []).map(function (t) { return t.id; });
    var tx_list = T.transactions.filter(function (t) { return tx_ids.indexOf(t.id) >= 0; })
      .sort(function (a, b) { return (b.date + (b.time || "")).localeCompare(a.date + (a.time || "")); });
    var photo_index = build_photo_visit_index();
    var photos = T.photos.filter(function (x) { return effective_photo_place_id(x) === place_id; })
      .map(function (x) { return photo_out(x, photo_index, names); })
      .sort(function (a, b) { return (b.postedAt || "").localeCompare(a.postedAt || ""); });
    var people = split_people(p.people);
    promise_rows().forEach(function (pr) {
      if (pr.place_id !== place_id) return;
      split_people(pr.people).forEach(function (n) { if (people.indexOf(n) < 0) people.push(n); });
    });
    return {
      place: Object.assign(
        place_out(p, stats[place_id], net_of(link.byPlace[place_id] || []), counts[place_id] || 0),
        { people: people.sort() }
      ),
      visits: visit_rows.map(function (v) {
        var pid = effective_visit_place_id(v);
        return {
          id: v.id, date: v.date, start: hhmm(v.start_time), end: hhmm(v.end_time),
          placeId: pid, placeName: v.custom_name || names[pid] || v.place_name,
          customName: v.custom_name, moved: v.user_place_id != null,
          source: v.source, merchant: v.merchant, city: v.city, lat: v.lat, lng: v.lng,
          stayMinutes: v.stay_minutes, spent: net_of(link.byVisit[v.id] || []),
          dayEvents: day_events[v.date] || [], dateSpends: []
        };
      }),
      transactions: tx_list.map(tx_out),
      photos: photos
    };
  }

  function api_people() {
    var ctx = load_day_context();
    var promise_places = promise_place_ids_by_person(ctx.promises);
    var out = [];
    PEOPLE.forEach(function (person) {
      var days = person_day_union(person, ctx.dayRows, ctx.promises, ctx.group);
      var ids = (promise_places[person.name] || []).slice();
      T.places.forEach(function (r) {
        if (split_people(r.people).indexOf(person.name) >= 0 && ids.indexOf(r.place_id) < 0) ids.push(r.place_id);
      });
      var last = days.length ? days[0] : null;
      var last_title = null;
      if (last) {
        last_title = last.title || (last.summary ||
          (last.hasDateAccount ? "데이트통장 쓴 날" : null));
      }
      out.push({
        name: person.name, aliases: person.aliases || [], daysTogether: days.length,
        placesTogether: ids.length, lastDate: last ? last.date : null, lastTitle: last_title
      });
    });
    out.sort(function (a, b) {
      if (b.daysTogether !== a.daysTogether) return b.daysTogether - a.daysTogether;
      return (a.lastDate || "").localeCompare(b.lastDate || "");
    });
    return { people: out };
  }

  function api_person(q) {
    var name = (q.name || "").trim();
    if (!name) return { __status: 400, error: "이름이 필요해요." };
    var person = null;
    PEOPLE.forEach(function (p) {
      if (!person && (p.name === name || (p.aliases || []).indexOf(name) >= 0)) person = p;
    });
    if (!person) person = { name: name, aliases: [] };
    var terms = person_terms(person);
    var tx_list = T.transactions.filter(function (t) { return t.kind !== "excluded" && t.kind !== "income"; })
      .sort(function (a, b) { return (b.date + (b.time || "")).localeCompare(a.date + (a.time || "")) || b.id - a.id; })
      .filter(function (t) { return tx_matches_terms(t, terms); })
      .slice(0, 500);
    var link = link_visit_transactions();
    var counts = photo_counts();
    var stats = place_stats();
    var ctx = load_day_context();
    var promise_places = promise_place_ids_by_person(ctx.promises)[person.name] || [];
    var places = [];
    T.places.forEach(function (p) {
      if (split_people(p.people).indexOf(person.name) >= 0 || promise_places.indexOf(p.place_id) >= 0) {
        places.push(place_out(p, stats[p.place_id], net_of(link.byPlace[p.place_id] || []), counts[p.place_id] || 0));
      }
    });
    places.sort(function (a, b) { return b.visitCount - a.visitCount; });
    var days = person_day_union(person, ctx.dayRows, ctx.promises, ctx.group);
    var together_dates = {};
    days.forEach(function (d) { together_dates[d.date] = true; });
    var photo_index = build_photo_visit_index();
    var names = place_name_map();
    var photos = T.photos.filter(function (x) { return !!together_dates[effective_photo_date(x, photo_index)]; })
      .map(function (x) { return photo_out(x, photo_index, names); })
      .sort(function (a, b) { return (b.postedAt || "").localeCompare(a.postedAt || ""); });
    var sent = sum(tx_list.filter(function (t) { return t.amount < 0; }), function (t) { return -t.amount; });
    var received = sum(tx_list.filter(function (t) { return t.amount > 0; }), function (t) { return t.amount; });
    return {
      name: person.name, aliases: person.aliases || [], places: places,
      days: days.slice(0, 200), transactions: tx_list.map(tx_out), photos: photos,
      sent: sent, received: received, daysTogether: days.length
    };
  }

  function api_promises() {
    var m = load_settlement_matches();
    var late = late_night_spends();
    var out = promise_rows().map(function (p) {
      var settlements = m.byPromise[p.id] || [];
      var view = promise_out(p);
      view.settlementCount = settlements.length;
      view.settlementNet = sum(settlements, function (x) { return x.tx.amount; });
      view.lateNightCount = late.filter(function (t) { return late_night_for_promise(t, p); }).length;
      return view;
    });
    out.sort(function (a, b) {
      if (a.date !== b.date) return a.date < b.date ? 1 : -1;
      return (b.startTime || "").localeCompare(a.startTime || "");
    });
    return { promises: out };
  }

  function api_promise(q) {
    var pid = parseInt(q.id || 0, 10) || 0;
    var p = T.promises.filter(function (x) { return x.id === pid && !x.deleted; })[0];
    if (!p) return { __status: 404, error: "일정을 찾을 수 없어요." };
    var m = load_settlement_matches();
    var late = late_night_spends().filter(function (t) { return late_night_for_promise(t, p); });
    return {
      promise: promise_out(p),
      settlements: (m.byPromise[pid] || []).map(settlement_out),
      detachedSettlements: (m.detachedByPromise[pid] || []).map(settlement_out),
      lateNightSpends: late.map(function (t) {
        return {
          txId: t.id, description: t.description, category: t.category,
          subcategory: t.subcategory, amount: t.amount, kind: t.kind,
          dateAccount: /데이트 ?통장/.test(t.reason || ""), date: t.date, time: t.time,
          meetingDate: meeting_date(t)
        };
      })
    };
  }

  function api_search(q) {
    var query = (q.q || "").trim();
    if (!query) return { __status: 400, error: "검색어가 필요해요." };
    var person = resolve_person(query);
    var people_matches = [];
    if (USER_NICKNAMES.indexOf(query) < 0) {
      PEOPLE.forEach(function (p) {
        var hit = p.name.indexOf(query) >= 0 || (p.aliases || []).some(function (a) {
          return a === query || (query.length >= 2 && a.indexOf(query) >= 0);
        });
        if (hit) people_matches.push({ name: p.name, aliases: p.aliases || [] });
      });
    }
    var stats = place_stats();
    var link = link_visit_transactions();
    var counts = photo_counts();
    var places = [];
    T.places.forEach(function (p) {
      var view = place_out(p, stats[p.place_id], net_of(link.byPlace[p.place_id] || []), counts[p.place_id] || 0);
      if (view.name.indexOf(query) >= 0 || (p.name || "").indexOf(query) >= 0 ||
        (view.city || "").indexOf(query) >= 0 ||
        view.people.some(function (n) { return n.indexOf(query) >= 0; }) ||
        (person && view.people.indexOf(person.name) >= 0)) {
        places.push(view);
      }
    });
    places.sort(function (a, b) { return b.visitCount - a.visitCount; });

    var promises_all = promise_rows();
    var promise_hits = [];
    promises_all.forEach(function (p) {
      var people = split_people(p.people);
      var label_hit = USER_NICKNAMES.indexOf(query) < 0 &&
        (p.title.indexOf(query) >= 0 || (p.display_people || "").indexOf(query) >= 0);
      if (label_hit || (p.place_name || "").indexOf(query) >= 0 ||
        (p.calendar_event || "").indexOf(query) >= 0 ||
        people.some(function (n) { return n.indexOf(query) >= 0; }) ||
        (person && people.indexOf(person.name) >= 0)) {
        promise_hits.push(promise_out(p));
      }
    });
    promise_hits.sort(function (a, b) {
      if (a.date !== b.date) return a.date < b.date ? 1 : -1;
      return (b.startTime || "").localeCompare(a.startTime || "");
    });

    var ctx = load_day_context();
    var summary_by_date = {};
    ctx.dayRows.forEach(function (d) { summary_by_date[d.date] = d.summary || ""; });
    var known = {};
    Object.keys(summary_by_date).forEach(function (d) { known[d] = true; });
    Object.keys(photos_by_date()).forEach(function (d) { known[d] = true; });
    T.transactions.forEach(function (r) { known[r.date] = true; });
    late_night_spends().forEach(function (t) { known[meeting_date(t)] = true; });
    promises_all.forEach(function (p) { promise_dates(p).forEach(function (d) { known[d] = true; }); });
    Object.keys(ctx.group.by_meeting).forEach(function (d) { known[d] = true; });
    Object.keys(ctx.group.advance_dates).forEach(function (d) { known[d] = true; });

    var hits = {};
    var m1 = query.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
    var md = query.match(/^(\d{1,2})월\s*(\d{1,2})일?$/) || query.match(/^(\d{1,2})\/(\d{1,2})$/);
    var mo = query.match(/^(\d{1,2})월$/);
    if (m1) {
      var date = m1[1] + "-" + String(+m1[2]).padStart(2, "0") + "-" + String(+m1[3]).padStart(2, "0");
      if (known[date]) hits[date] = "날짜로 찾았어요";
    } else if (md) {
      var mm = String(+md[1]).padStart(2, "0"), dd = String(+md[2]).padStart(2, "0");
      Object.keys(known).forEach(function (d) { if (d.slice(5) === mm + "-" + dd) hits[d] = "날짜로 찾았어요"; });
    } else if (mo) {
      var mo2 = String(+mo[1]).padStart(2, "0");
      ctx.dayRows.forEach(function (d) {
        if (d.date.slice(5, 7) === mo2 && Object.keys(hits).length < 15) hits[d.date] = +mo2 + "월 기록";
      });
    }
    ctx.dayRows.forEach(function (d) {
      var titles = d.events ? d.events.split("|").map(function (e) { return e.trim(); }).filter(Boolean) : [];
      var hit = null;
      titles.forEach(function (t) { if (!hit && t.indexOf(query) >= 0) hit = t; });
      if (hit && !hits[d.date]) hits[d.date] = hit;
      else if (!hit && (d.summary || "").indexOf(query) >= 0 && !hits[d.date]) hits[d.date] = null;
    });
    var days = Object.keys(hits).sort().reverse().slice(0, 20).map(function (date) {
      return { date: date, summary: summary_by_date[date] || "기록이 있는 날", matched: hits[date] };
    });

    var terms = [query];
    if (person) terms = person_terms(person);
    var tx_list = T.transactions.filter(function (t) { return t.kind !== "excluded"; })
      .sort(function (a, b) { return (b.date + (b.time || "")).localeCompare(a.date + (a.time || "")) || b.id - a.id; })
      .filter(function (t) { return tx_matches_terms(t, terms); })
      .slice(0, 30);

    return {
      people: people_matches, places: places.slice(0, 20), promises: promise_hits.slice(0, 30),
      days: days, transactions: tx_list.map(tx_out),
      person: person ? { name: person.name, aliases: person.aliases || [] } : null
    };
  }

  /* ---- 쓰기 (메모리에서만) ---- */
  function post_tx_add(b) {
    if (["expense", "income", "received"].indexOf(b.kind) < 0) return { __status: 400, error: "구분이 올바르지 않아요." };
    var date = (b.date || "").trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return { __status: 400, error: "날짜를 골라 주세요." };
    var category = (b.category || "").trim(), description = (b.description || "").trim();
    var amount = parseInt(String(b.amount || 0).replace(/[^0-9]/g, ""), 10) || 0;
    if (!category || !description || amount <= 0) return { __status: 400, error: "카테고리·내용·금액을 확인해 주세요." };
    var id = nextId();
    T.transactions.push({
      id: id, date: date, time: null, kind: b.kind, category: category,
      subcategory: (b.subcategory || "").trim() || null, description: description,
      amount: b.kind === "expense" ? -amount : amount, method: (b.method || "").trim() || null,
      travel: 0, reason: null, memo: (b.memo || "").trim() || null, source: "manual",
      created_at: Date.now()
    });
    return { ok: true, id: id };
  }
  function post_tx_update(b) {
    var id = parseInt(b.id || 0, 10) || 0;
    var t = T.transactions.filter(function (x) { return x.id === id; })[0];
    if (!t) return { __status: 404, error: "내역을 찾을 수 없어요." };
    var amount = parseInt(String(b.amount || 0).replace(/[^0-9]/g, ""), 10) || 0;
    if (["expense", "income", "received", "excluded"].indexOf(b.kind) < 0) return { __status: 400, error: "구분이 올바르지 않아요." };
    if (!(b.category || "").trim() || !(b.description || "").trim() || amount <= 0) {
      return { __status: 400, error: "카테고리·내용·금액을 확인해 주세요." };
    }
    t.kind = b.kind; t.date = b.date; t.category = b.category.trim();
    t.description = b.description.trim();
    t.amount = b.kind === "expense" || b.kind === "excluded" ? -amount : amount;
    t.method = (b.method || "").trim() || null;
    t.travel = b.travel ? 1 : 0;
    t.memo = (b.memo || "").trim() || null;
    return { ok: true };
  }
  function post_tx_delete(b) {
    var id = parseInt(b.id || 0, 10) || 0;
    T.transactions = T.transactions.filter(function (x) { return x.id !== id; });
    T.settlement_overrides = T.settlement_overrides.filter(function (o) { return o.tx_id !== id; });
    return { ok: true };
  }
  function post_budget(b) {
    var category = (b.category || "").trim(), limit = b.monthlyLimit;
    if (!category || typeof limit !== "number" || limit < 0) return { __status: 400, error: "카테고리와 예산이 필요해요." };
    T.budgets = T.budgets.filter(function (x) { return x.category !== category; });
    if (limit > 0) T.budgets.push({ id: nextId(), category: category, monthly_limit: limit });
    return { ok: true };
  }
  function post_pref(b) {
    if (["diary", "list"].indexOf(b.daysView) < 0) return { __status: 400, error: "값이 올바르지 않아요." };
    T.app_settings = T.app_settings.filter(function (s) { return s.key !== "daysView"; });
    T.app_settings.push({ key: "daysView", value: b.daysView });
    return { ok: true };
  }
  function post_place_rename(b) {
    var p = T.places.filter(function (x) { return x.place_id === b.placeId; })[0];
    if (!p) return { __status: 404, error: "장소를 찾을 수 없어요." };
    var name = (b.name || "").trim();
    if (name.length > 60) return { __status: 400, error: "이름이 너무 길어요." };
    p.custom_name = name || null;
    return { ok: true, name: name || p.name };
  }
  function post_visit_rename(b) {
    var id = parseInt(b.visitId || 0, 10) || 0;
    var v = T.visits.filter(function (x) { return x.id === id; })[0];
    if (!v) return { __status: 404, error: "방문을 찾을 수 없어요." };
    var name = (b.name || "").trim();
    if (name.length > 60) return { __status: 400, error: "이름이 너무 길어요." };
    v.custom_name = name || null;
    return { ok: true };
  }
  function post_visit_move(b) {
    var id = parseInt(b.visitId || 0, 10) || 0;
    var v = T.visits.filter(function (x) { return x.id === id; })[0];
    if (!v) return { __status: 404, error: "방문을 찾을 수 없어요." };
    var target = (b.placeId || "").trim() || null;
    if (target === null || target === v.place_id) {
      v.user_place_id = null;
      target = v.place_id;
    } else {
      var p = T.places.filter(function (x) { return x.place_id === target; })[0];
      if (!p) return { __status: 404, error: "옮길 장소를 찾을 수 없어요." };
      v.user_place_id = target;
    }
    var t = T.places.filter(function (x) { return x.place_id === target; })[0];
    return { ok: true, placeId: target, placeName: t ? (t.custom_name || t.name) : target };
  }
  function post_settlement_detach(b) {
    var tx_id = parseInt(b.txId || 0, 10) || 0;
    var m = load_settlement_matches();
    var match = null;
    [m.byPromise, m.detachedByPromise].forEach(function (mapping) {
      Object.keys(mapping).forEach(function (k) {
        mapping[k].forEach(function (x) { if (!match && x.tx.id === tx_id) match = x; });
      });
    });
    if (!match) return { __status: 404, error: "연결된 약속 정산을 찾지 못했어요." };
    T.settlement_overrides.push({ tx_id: tx_id, promise_id: match.promise.id, detached_at: Date.now() });
    var titles = known_event_titles();
    var tx = T.transactions.filter(function (x) { return x.id === tx_id; })[0];
    tx.description = titles.indexOf(match.tx.description) >= 0
      ? plain_transfer_title(match.tx, match.person)
      : match.tx.description;
    tx.memo = strip_promise_memo(match.tx.memo);
    return { ok: true, promiseId: match.promise.id };
  }
  function post_settlement_relink(b) {
    var tx_id = parseInt(b.txId || 0, 10) || 0;
    T.settlement_overrides = T.settlement_overrides.filter(function (o) { return o.tx_id !== tx_id; });
    var m = load_settlement_matches();
    var match = null;
    Object.keys(m.byPromise).forEach(function (k) {
      m.byPromise[k].forEach(function (x) { if (!match && x.tx.id === tx_id) match = x; });
    });
    if (match) {
      var titles = known_event_titles();
      var tx = T.transactions.filter(function (x) { return x.id === tx_id; })[0];
      if (is_replaceable_title(tx.description, titles)) {
        tx.description = match.promise.calendar_event || match.promise.title;
      }
      tx.category = "약속";
      tx.subcategory = match.person;
      tx.memo = with_promise_memo(tx.memo, match.promise.date);
    }
    return { ok: true, linked: !!match, promiseId: match ? match.promise.id : null };
  }
  function post_promise_delete(b) {
    var id = parseInt(b.id || 0, 10) || 0;
    T.promises.forEach(function (p) { if (p.id === id) p.deleted = 1; });
    return { ok: true };
  }

  /* ---- fetch 가로채기 ---- */
  function queryOf(url) {
    var i = url.indexOf("?");
    var out = {};
    if (i < 0) return out;
    url.slice(i + 1).split("&").forEach(function (pair) {
      if (!pair) return;
      var kv = pair.split("=");
      try {
        out[decodeURIComponent(kv[0])] = decodeURIComponent((kv[1] || "").replace(/\+/g, " "));
      } catch (e) {
        out[kv[0]] = kv[1] || "";
      }
    });
    return out;
  }

  function handle(url, body) {
    var path = String(url).replace(/^\.?\//, "");
    var q = queryOf(path);
    var base = path.split("?")[0].replace(/^api\//, "");
    var getters = {
      load: api_load,
      days: api_days,
      day: api_day,
      month: api_month,
      places: api_places,
      place: api_place,
      people: api_people,
      person: api_person,
      promises: api_promises,
      promise: api_promise,
      tx: api_tx,
      search: api_search,
      budgets: function () { return { budgets: budgets_data() }; }
    };
    var posts = {
      "tx/add": post_tx_add,
      "tx/update": post_tx_update,
      "tx/delete": post_tx_delete,
      budget: post_budget,
      pref: post_pref,
      "place/rename": post_place_rename,
      "visit/rename": post_visit_rename,
      "visit/move": post_visit_move,
      "settlement/detach": post_settlement_detach,
      "settlement/relink": post_settlement_relink,
      "promise/delete": post_promise_delete
    };
    var isPost = body != null;
    var handler = isPost ? posts[base] : getters[base.split("?")[0]];
    if (!handler) {
      return { __status: 404, error: "데모에서는 지원하지 않는 기능이에요." };
    }
    return handler(isPost ? body : q);
  }

  var realFetch = window.fetch ? window.fetch.bind(window) : null;
  window.fetch = function (url, opts) {
    var u = String(url);
    if (u.indexOf("api/") !== 0 && u.indexOf("./api/") !== 0 && u.indexOf("/api/") !== 0) {
      return realFetch ? realFetch(url, opts) : Promise.reject(new Error("불러오지 못했어요."));
    }
    var body = null;
    if (opts && opts.body) {
      try { body = JSON.parse(opts.body); } catch (e) { body = {}; }
    }
    var out = handle(u, body);
    var status = out && out.__status ? out.__status : 200;
    var payload = out || {};
    if (out && out.__status) {
      delete payload.__status;
    }
    return Promise.resolve(new Response(JSON.stringify(payload), {
      status: status,
      headers: { "Content-Type": "application/json; charset=utf-8" }
    }));
  };

  /* 검증 도구가 같은 계산을 부를 수 있게 열어 둡니다. */
  window.__demoApi = { handle: handle, tables: T };
})();
