# -*- coding: utf-8 -*-
"""가계부 · 라이프로그 — 포트폴리오용 샘플 데이터.

**모두 가상의 인물·장소·금액입니다.** 실제 거래·사진·지인 이름은 한 줄도 들어 있지 않습니다.
실제 데이터는 비공개 레포(gagyebu-lifelog-private)의 seed_data.py 에만 있습니다.

이 파일 하나로 앱이 돌아가도록 표를 만들고, 처음 실행할 때 `seed_sql()` 이 돌려주는
SQL 스크립트로 SQLite DB를 채웁니다. 담긴 양:

    거래 64건 (2026-11-24 ~ 2026-12-14, 제외 2건 포함)
    장소 10곳 · 방문 14건 · 사진 6장
    일정 8건 · 하루 기록 10일 · 예산 2개 카테고리 · 사람 4명(가상)

샘플은 앱의 규칙이 화면에서 눈에 보이도록 짰습니다.

- 2026-12-11 00:35 택시 결제 → 만남일이 전날(12-10)인 '새벽 귀가'
- 2026-12-11 00:48 에 올린 사진 → 전날(12-10) 방문에 붙는 '새벽 사진'
- 2026-12-01 쿠팡 결제 한 건 → 주문 품목 3줄로 나눠 카테고리 분해
- 2026-11-28 / 12-10 / 12-12 일정 뒤 0~1일 안의 송금 → 정산 연결 (14일 창)
"""

import json

# ---------------------------------------------------------------------------
# 사람 (가상 인물)
# ---------------------------------------------------------------------------
PEOPLE = [
    {"name": "한지우", "aliases": ["지우", "지우짱"]},
    {"name": "윤도현", "aliases": ["도현", "현이"]},
    {"name": "서하늘", "aliases": ["하늘"]},
    {"name": "정하윤", "aliases": ["하윤", "멘토님"]},
]

# 공동 통장 명세서 — 이 샘플에는 없습니다(기능은 app.py 에 그대로 있습니다).
DATE_ACCOUNT_DEBITS = []

APP_SETTINGS = [{"key": "daysView", "value": "diary"}]

# ---------------------------------------------------------------------------
# 장소
# ---------------------------------------------------------------------------
# place_id, name, name_source, custom_name, visit_count, first_visit, last_visit, city, lat, lng, people
PLACES = [
    ("demo-place-01", "달빛카페 연수점", "결제", None, 4, "2026-11-24", "2026-12-12", "연수", 37.4102, 126.6780, "한지우|서하늘"),
    ("demo-place-02", "한입국수", "결제", None, 5, "2026-11-27", "2026-12-14", "연수", 37.4088, 126.6795, "윤도현"),
    ("demo-place-03", "은하수마트 별내점", "결제", None, 2, "2026-11-25", "2026-12-09", "별내", 37.6412, 127.1190, None),
    ("demo-place-04", "노을공원 산책로", "지역", None, 1, "2026-11-28", "2026-11-28", "연수", 37.4155, 126.6690, "한지우"),
    ("demo-place-05", "별책서점", "결제", None, 2, "2026-11-26", "2026-12-02", "연수", 37.4041, 126.6842, "서하늘|윤도현"),
    ("demo-place-06", "소담국밥", "결제", None, 2, "2026-11-24", "2026-12-10", "연수", 37.4079, 126.6812, "한지우"),
    ("demo-place-07", "초록집 식물가게", "결제", None, 1, "2026-12-13", "2026-12-13", "연수", 37.4020, 126.6888, None),
    ("demo-place-08", "파도횟집", "결제", None, 2, "2026-11-28", "2026-12-06", "파주", 37.7711, 126.7742, "한지우|윤도현"),
    ("demo-place-09", "하늘영화관", "결제", None, 1, "2026-12-12", "2026-12-12", "연수", 37.4065, 126.6712, "서하늘"),
    ("demo-place-10", "구름베이커리", "결제", None, 3, "2026-12-01", "2026-12-07", "연수", 37.4008, 126.6860, "윤도현"),
]

# ---------------------------------------------------------------------------
# 방문 (구글 타임라인에서 온 기록)
# ---------------------------------------------------------------------------
# date, start_time, end_time, place_name, custom_name, user_place_id, source, merchant,
# city, place_id, lat, lng, google_type, stay_minutes, travel
VISITS = [
    ("2026-11-24", "12:10", "12:45", "소담국밥", None, None, "결제", "소담국밥", "연수", "demo-place-06", 37.4079, 126.6812, "UNKNOWN", 35, 0),
    ("2026-11-24", "15:30", "16:20", "달빛카페 연수점", None, None, "결제", "달빛카페 연수점", "연수", "demo-place-01", 37.4102, 126.6780, "UNKNOWN", 50, 0),
    ("2026-11-26", "19:10", "20:05", "별책서점", None, None, "결제", "별책서점", "연수", "demo-place-05", 37.4041, 126.6842, "UNKNOWN", 55, 0),
    ("2026-11-27", "12:20", "13:00", "한입국수", None, None, "결제", "한입국수", "연수", "demo-place-02", 37.4088, 126.6795, "UNKNOWN", 40, 0),
    ("2026-11-28", "14:00", "15:20", "노을공원 산책로", None, None, "지역", None, "연수", "demo-place-04", 37.4155, 126.6690, "UNKNOWN", 80, 0),
    ("2026-11-28", "15:40", "16:30", "달빛카페 연수점", None, None, "결제", "달빛카페 연수점", "연수", "demo-place-01", 37.4102, 126.6780, "UNKNOWN", 50, 0),
    ("2026-11-30", "12:20", "13:00", "소담국밥", None, None, "결제", "소담국밥", "연수", "demo-place-06", 37.4079, 126.6812, "UNKNOWN", 40, 0),
    ("2026-12-02", "19:05", "21:10", "별책서점", None, None, "결제", "별책서점", "연수", "demo-place-05", 37.4041, 126.6842, "UNKNOWN", 125, 0),
    ("2026-12-04", "10:15", "10:40", "구름베이커리", None, None, "결제", "구름베이커리", "연수", "demo-place-10", 37.4008, 126.6860, "UNKNOWN", 25, 0),
    ("2026-12-05", "13:50", "15:30", "달빛카페 연수점", None, None, "결제", "달빛카페 연수점", "연수", "demo-place-01", 37.4102, 126.6780, "UNKNOWN", 100, 0),
    ("2026-12-06", "19:20", "20:40", "파도횟집", None, None, "결제", "파도횟집", "파주", "demo-place-08", 37.7711, 126.7742, "UNKNOWN", 80, 1),
    ("2026-12-07", "09:30", "10:10", "구름베이커리", None, None, "결제", "구름베이커리", "파주", "demo-place-10", 37.4008, 126.6860, "UNKNOWN", 40, 1),
    ("2026-12-10", "18:40", "20:20", "소담국밥", None, None, "결제", "소담국밥", "연수", "demo-place-06", 37.4079, 126.6812, "UNKNOWN", 100, 0),
    ("2026-12-14", "12:05", "13:00", "한입국수", None, None, "결제", "한입국수", "연수", "demo-place-02", 37.4088, 126.6795, "UNKNOWN", 55, 0),
]

# ---------------------------------------------------------------------------
# 사진 기록 (인스타그램 스토리) — 그림은 docs/photos 아틀라스의 가상 일러스트
# ---------------------------------------------------------------------------
# ig_id, kind, posted_at, posted_date, description, permalink, matched_date,
# matched_place_id, matched_place_name, confidence, collection, user_date, user_place_id, detached
PHOTOS = [
    ("demo-photo-1", "story", "2026-11-26 20:20", "2026-11-26", "오늘 읽은 책", "", "2026-11-26", "demo-place-05", "별책서점", "높음", None, None, None, 0),
    ("demo-photo-2", "story", "2026-12-04 10:35", "2026-12-04", "아침 빵", "", "2026-12-04", "demo-place-10", "구름베이커리", "중간", "베이커리 투어", None, None, 0),
    ("demo-photo-3", "story", "2026-12-05 15:40", "2026-12-05", "상담 끝나고 한 잔", "", "2026-12-05", "demo-place-01", "달빛카페 연수점", "높음", None, None, None, 0),
    ("demo-photo-4", "story", "2026-12-07 09:45", "2026-12-07", "여행 둘째 날", "", "2026-12-07", "demo-place-10", "구름베이커리", "높음", None, None, None, 0),
    ("demo-photo-5", "story", "2026-12-11 00:48", "2026-12-11", "자정 넘어 남긴 사진", "", "2026-12-11", "demo-place-06", "소담국밥", "중간", None, None, None, 0),
    ("demo-photo-6", "story", "2026-12-12 22:15", "2026-12-12", "영화 보고 나서", "", "2026-12-12", "demo-place-09", "하늘영화관", "중간", None, None, None, 0),
]

# ---------------------------------------------------------------------------
# 일정 (구글 캘린더에서 온 약속)
# ---------------------------------------------------------------------------
# date, end_date, start_time, title, place_name, people, display_people, basis,
# confidence, tx_keys, place_id, calendar_event, source_key, deleted
PROMISES = [
    ("2026-11-26", None, "19:00", "독서모임 6회 @ 별책서점", "별책서점", "서하늘", "하늘",
     "캘린더/타임라인", "중간", None, "demo-place-05", "독서모임 6회", "2026-11-26|독서모임 6회 @ 별책서점", 0),
    ("2026-11-28", None, "14:00", "노을공원 나들이 with 한지우", "노을공원 산책로", "한지우", "지우",
     "캘린더/타임라인", "중간", None, "demo-place-04", "친구모임", "2026-11-28|노을공원 나들이 with 한지우", 0),
    ("2026-12-02", None, "19:00", "독서모임 7회 @ 별책서점", "별책서점", "서하늘|윤도현", "하늘|도현",
     "캘린더/타임라인", "중간", None, "demo-place-05", "독서모임 7회", "2026-12-02|독서모임 7회 @ 별책서점", 0),
    ("2026-12-05", None, "14:00", "커리어 상담 with 멘토님", "달빛카페 연수점", "정하윤", "멘토님",
     "캘린더/타임라인", "높음", None, "demo-place-01", "커리어 상담", "2026-12-05|커리어 상담 with 멘토님", 0),
    ("2026-12-06", "2026-12-07", None, "1박 2일 여행 with 윤도현", "파도횟집", "윤도현", "도현",
     "캘린더/타임라인", "높음", None, "demo-place-08", "1박 2일 여행", "2026-12-06|1박 2일 여행 with 윤도현", 0),
    ("2026-12-10", None, "18:30", "저녁 약속 with 한지우", "소담국밥", "한지우", "지우",
     "캘린더/타임라인", "중간", None, "demo-place-06", "친구모임", "2026-12-10|저녁 약속 with 한지우", 0),
    ("2026-12-12", None, "20:00", "영화 관람 with 서하늘", "하늘영화관", "서하늘", "하늘",
     "캘린더/타임라인", "중간", None, "demo-place-09", "영화 관람", "2026-12-12|영화 관람 with 서하늘", 0),
    ("2026-12-14", None, "12:00", "점심 with 윤도현", "한입국수", "윤도현", "도현",
     "캘린더/타임라인", "중간", None, "demo-place-02", "데이트", "2026-12-14|점심 with 윤도현", 0),
]

# ---------------------------------------------------------------------------
# 하루 기록 (타임라인 요약 + 그날 일정)
# ---------------------------------------------------------------------------
# date, summary, events, people, cities, travel
DAY_LOGS = [
    ("2026-11-24", "소담국밥 → 달빛카페 연수점", None, None, "연수", 0),
    ("2026-11-26", "별책서점", "독서모임 6회", "서하늘", "연수", 0),
    ("2026-11-27", "한입국수 → 은하수마트 별내점", None, None, "연수 / 별내", 0),
    ("2026-11-28", "노을공원 산책로 → 달빛카페 연수점", "친구모임", "한지우", "연수", 0),
    ("2026-12-02", "별책서점", "독서모임 7회", "서하늘|윤도현", "연수", 0),
    ("2026-12-05", "달빛카페 연수점", "커리어 상담", None, "연수", 0),
    ("2026-12-06", "파도횟집", "1박 2일 여행", "윤도현", "파주", 1),
    ("2026-12-07", "구름베이커리 → 파주 어딘가", "1박 2일 여행", "윤도현", "파주", 1),
    ("2026-12-10", "소담국밥", "친구모임", "한지우", "연수", 0),
    ("2026-12-12", "하늘영화관", "영화 관람", "서하늘", "연수", 0),
]

# ---------------------------------------------------------------------------
# 거래 — 지출은 음수, 수입·받은 돈은 양수
# ---------------------------------------------------------------------------
# date, time, kind, category, subcategory, description, amount, method, travel, reason, memo
T = [
    # 11-24 화
    ("2026-11-24", "08:12", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-11-24", "12:25", "expense", "식비", "점심", "소담국밥", -9000, "프렌즈 체크카드", 0, None, None),
    ("2026-11-24", "15:35", "expense", "카페/간식", "카페", "달빛카페 연수점", -6500, "프렌즈 체크카드", 0, None, None),
    ("2026-11-24", "18:40", "expense", "교통", "대중교통", "(주)티머니_지하철", -1550, "프렌즈 체크카드", 0, None, None),
    # 11-25 수 (월급날)
    ("2026-11-25", "08:05", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-11-25", "09:00", "income", "급여", None, "11월 급여", 2850000, "입출금통장", 0, None, None),
    ("2026-11-25", "12:40", "expense", "식비", "점심", "김밥천국", -5500, "프렌즈 체크카드", 0, None, None),
    ("2026-11-25", "21:10", "expense", "온라인쇼핑", "서비스구독", "넷플릭스", -13500, "프렌즈 체크카드", 0, None, None),
    # 11-26 목 (독서모임)
    ("2026-11-26", "08:09", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-11-26", "19:20", "expense", "카페/간식", "카페", "별책서점 카페", -5800, "프렌즈 체크카드", 0, None, None),
    ("2026-11-26", "19:35", "expense", "문화/여가", "도서", "별책서점", -16800, "프렌즈 체크카드", 0, None, None),
    # 11-27 금
    ("2026-11-27", "08:15", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-11-27", "12:30", "expense", "식비", "점심", "한입국수", -8500, "프렌즈 체크카드", 0, None, None),
    ("2026-11-27", "19:05", "expense", "생활", "편의점", "은하수마트 별내점", -12300, "프렌즈 체크카드", 0, None, None),
    # 11-28 토 (한지우와 나들이)
    ("2026-11-28", "14:05", "expense", "카페/간식", "카페", "달빛카페 연수점", -11000, "프렌즈 체크카드", 0, None, None),
    ("2026-11-28", "16:00", "expense", "교통", "택시", "카카오택시", -14200, "프렌즈 체크카드", 0, None, None),
    ("2026-11-28", "18:30", "expense", "식비", "저녁", "파도횟집", -42000, "프렌즈 체크카드", 0, None, None),
    # 11-29 일 (정산 송금: 전날 약속, 1일 뒤)
    ("2026-11-29", "11:20", "expense", "약속", "한지우", "한지우에게 송금", -18000, "입출금통장", 0, "카카오페이 송금 → 소비", "받는 사람: 한지우 (한지우)"),
    # 11-30 월
    ("2026-11-30", "08:11", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-11-30", "12:22", "expense", "식비", "점심", "소담국밥", -9000, "프렌즈 체크카드", 0, None, None),
    ("2026-11-30", "20:15", "expense", "식비", "배달", "쿠팡이츠", -21900, "프렌즈 체크카드", 0, None, None),
    # 12-01 화 (쿠팡 주문 한 건을 품목 3줄로 분해)
    ("2026-12-01", "08:07", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-01", "11:32", "expense", "온라인쇼핑", "주방", "쿠팡 주문 ① 스테인리스 텀블러", -18900, "프렌즈 체크카드", 0, "쿠팡 결제 46,900원을 주문 품목 3건으로 나눔", None),
    ("2026-12-01", "11:32", "expense", "생활", "생활용품", "쿠팡 주문 ② 세탁 세제", -12400, "프렌즈 체크카드", 0, "쿠팡 결제 46,900원을 주문 품목 3건으로 나눔", None),
    ("2026-12-01", "11:32", "expense", "식비", "식재료", "쿠팡 주문 ③ 원두 커피", -15600, "프렌즈 체크카드", 0, "쿠팡 결제 46,900원을 주문 품목 3건으로 나눔", None),
    ("2026-12-01", "19:40", "expense", "카페/간식", "베이커리", "구름베이커리", -4800, "프렌즈 체크카드", 0, None, None),
    # 12-02 수 (독서모임)
    ("2026-12-02", "08:13", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-02", "19:15", "expense", "카페/간식", "카페", "별책서점 카페", -7200, "프렌즈 체크카드", 0, None, None),
    ("2026-12-02", "21:20", "expense", "교통", "택시", "카카오택시", -12800, "프렌즈 체크카드", 0, None, None),
    # 12-03 목
    ("2026-12-03", "08:06", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-03", "12:35", "expense", "식비", "점심", "김밥천국", -5000, "프렌즈 체크카드", 0, None, None),
    ("2026-12-03", "22:10", "expense", "생활", "편의점", "세븐일레븐", -3200, "프렌즈 체크카드", 0, None, None),
    # 12-04 금
    ("2026-12-04", "08:10", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-04", "10:20", "expense", "카페/간식", "베이커리", "구름베이커리", -8600, "프렌즈 체크카드", 0, None, None),
    ("2026-12-04", "12:50", "expense", "식비", "점심", "한입국수", -8000, "프렌즈 체크카드", 0, None, None),
    # 12-05 토 (멘토 상담)
    ("2026-12-05", "13:45", "expense", "카페/간식", "카페", "달빛카페 연수점", -9400, "프렌즈 체크카드", 0, None, None),
    ("2026-12-05", "17:10", "expense", "생활", "생활용품", "은하수마트 별내점", -23700, "프렌즈 체크카드", 0, None, None),
    # 12-06 일 ~ 12-07 월 (1박 2일 여행)
    ("2026-12-06", "11:20", "expense", "교통", "대중교통", "버스타고", -2800, "프렌즈 체크카드", 1, None, None),
    ("2026-12-06", "19:25", "expense", "식비", "저녁", "파도횟집", -46000, "프렌즈 체크카드", 1, None, None),
    ("2026-12-06", "21:00", "expense", "여행/숙박", "숙박", "파주 펜션", -120000, "프렌즈 체크카드", 1, None, None),
    ("2026-12-07", "09:35", "expense", "카페/간식", "베이커리", "구름베이커리", -7300, "프렌즈 체크카드", 1, None, None),
    ("2026-12-07", "13:10", "expense", "식비", "점심", "파주 손칼국수", -11000, "프렌즈 체크카드", 1, None, None),
    ("2026-12-07", "18:20", "expense", "교통", "대중교통", "버스타고", -2800, "프렌즈 체크카드", 1, None, None),
    # 12-08 화
    ("2026-12-08", "08:12", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-08", "12:40", "expense", "식비", "점심", "소담국밥", -9000, "프렌즈 체크카드", 0, None, None),
    # 12-09 수
    ("2026-12-09", "08:08", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-09", "12:30", "expense", "식비", "점심", "한입국수", -8500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-09", "19:50", "expense", "생활", "생필품", "은하수마트 별내점", -18400, "프렌즈 체크카드", 0, None, None),
    # 12-10 목 (저녁 약속 → 새벽 귀가)
    ("2026-12-10", "08:14", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-10", "12:25", "expense", "식비", "점심", "김밥천국", -5500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-10", "18:45", "expense", "식비", "저녁", "소담국밥", -17000, "프렌즈 체크카드", 0, None, None),
    # 12-11 금 — 00:35 결제는 전날(12-10) 약속의 귀가로 본다
    ("2026-12-11", "00:35", "expense", "교통", "택시", "카카오택시", -13400, "프렌즈 체크카드", 0, "자정 넘은 귀가 택시 → 전날 약속", None),
    ("2026-12-11", "08:09", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-11", "12:18", "expense", "식비", "점심", "한입국수", -8000, "프렌즈 체크카드", 0, None, None),
    ("2026-12-11", "12:20", "expense", "약속", "한지우", "한지우에게 송금", -20000, "입출금통장", 0, "카카오페이 송금 → 소비", "받는 사람: 한지우 (한지우)"),
    # 12-12 토 (영화)
    ("2026-12-12", "19:40", "expense", "카페/간식", "카페", "달빛카페 연수점", -6000, "프렌즈 체크카드", 0, None, None),
    ("2026-12-12", "20:05", "expense", "문화/여가", "영화", "하늘영화관", -28000, "프렌즈 체크카드", 0, None, None),
    # 12-13 일
    ("2026-12-13", "11:10", "expense", "생활", "생활용품", "초록집 식물가게", -15000, "프렌즈 체크카드", 0, None, None),
    ("2026-12-13", "13:00", "expense", "송금/더치", "서하늘", "서하늘에게 송금", -9000, "입출금통장", 0, None, "받는 사람: 서하늘 (서하늘)"),
    # 12-14 월 (점심 약속)
    ("2026-12-14", "08:10", "expense", "교통", "대중교통", "(주)티머니_버스", -1500, "프렌즈 체크카드", 0, None, None),
    ("2026-12-14", "12:10", "expense", "식비", "점심", "한입국수", -16000, "프렌즈 체크카드", 0, None, None),
    ("2026-12-14", "12:15", "expense", "송금/더치", "윤도현", "윤도현에게 송금", -12000, "입출금통장", 0, None, "받는 사람: 윤도현 (윤도현)"),
]

# 제외 거래 — 내 계좌끼리 이동이라 소비로 세지 않는다
EXCLUDED = [
    ("2026-12-01", "09:30", "excluded", "내계좌이체", "미분류", "적금 통장", -300000, "입출금통장", 0, "내 계좌끼리 이동", None),
    ("2026-12-01", "09:30", "excluded", "내계좌이체", "미분류", "적금 통장", 300000, "적금통장", 0, "내 계좌끼리 이동", None),
]

TRANSACTIONS = sorted(T + EXCLUDED, key=lambda r: (r[0], r[1] or ""))

BUDGETS = [("식비", 350000), ("카페/간식", 80000)]

SEED_EXPORT = {
    "people": PEOPLE,
    "dateAccountDebits": DATE_ACCOUNT_DEBITS,
    "appSettings": APP_SETTINGS,
}


def _q(v):
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def _insert(table, cols, rows):
    out = ['INSERT INTO "%s" (%s) VALUES' % (table, ", ".join('"%s"' % c for c in cols))]
    lines = []
    for i, row in enumerate(rows, 1):
        body = ", ".join(_q(v) for v in row)
        lines.append("(%s)%s" % (body, "," if i < len(rows) else ";"))
    return out[0] + "\n" + "\n".join(lines) + "\n"


SCHEMA = """
DROP TABLE IF EXISTS "transactions";
CREATE TABLE transactions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date TEXT NOT NULL,
  time TEXT,
  kind TEXT NOT NULL,
  category TEXT NOT NULL,
  subcategory TEXT,
  description TEXT NOT NULL,
  amount INTEGER NOT NULL,
  method TEXT,
  travel INTEGER NOT NULL DEFAULT 0,
  reason TEXT,
  memo TEXT,
  source TEXT NOT NULL DEFAULT 'manual',
  created_at INTEGER NOT NULL
);

DROP TABLE IF EXISTS "budgets";
CREATE TABLE budgets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  category TEXT NOT NULL UNIQUE,
  monthly_limit INTEGER NOT NULL
);

DROP TABLE IF EXISTS "places";
CREATE TABLE places (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  place_id TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  name_source TEXT NOT NULL,
  custom_name TEXT,
  visit_count INTEGER NOT NULL DEFAULT 0,
  first_visit TEXT NOT NULL,
  last_visit TEXT NOT NULL,
  city TEXT,
  lat REAL,
  lng REAL,
  people TEXT
);

DROP TABLE IF EXISTS "visits";
CREATE TABLE visits (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date TEXT NOT NULL,
  start_time TEXT NOT NULL,
  end_time TEXT NOT NULL,
  place_name TEXT NOT NULL,
  custom_name TEXT,
  user_place_id TEXT,
  source TEXT NOT NULL,
  merchant TEXT,
  city TEXT,
  place_id TEXT NOT NULL,
  lat REAL,
  lng REAL,
  google_type TEXT,
  stay_minutes INTEGER,
  travel INTEGER NOT NULL DEFAULT 0
);

DROP TABLE IF EXISTS "photos";
CREATE TABLE photos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ig_id TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL,
  posted_at TEXT NOT NULL,
  posted_date TEXT NOT NULL,
  description TEXT NOT NULL,
  permalink TEXT NOT NULL,
  matched_date TEXT,
  matched_place_id TEXT,
  matched_place_name TEXT,
  confidence TEXT NOT NULL,
  collection TEXT,
  user_date TEXT,
  user_place_id TEXT,
  detached INTEGER NOT NULL DEFAULT 0
);

DROP TABLE IF EXISTS "promises";
CREATE TABLE promises (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date TEXT NOT NULL,
  end_date TEXT,
  start_time TEXT,
  title TEXT NOT NULL,
  place_name TEXT,
  people TEXT,
  display_people TEXT,
  basis TEXT NOT NULL,
  confidence TEXT NOT NULL,
  tx_keys TEXT,
  place_id TEXT,
  calendar_event TEXT,
  source_key TEXT,
  deleted INTEGER NOT NULL DEFAULT 0
);

DROP TABLE IF EXISTS "day_logs";
CREATE TABLE day_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date TEXT NOT NULL UNIQUE,
  summary TEXT NOT NULL,
  events TEXT,
  people TEXT,
  cities TEXT,
  travel INTEGER NOT NULL DEFAULT 0
);

DROP TABLE IF EXISTS "app_settings";
CREATE TABLE app_settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

DROP TABLE IF EXISTS "settlement_overrides";
CREATE TABLE settlement_overrides (
  tx_id INTEGER PRIMARY KEY,
  promise_id INTEGER NOT NULL,
  detached_at INTEGER NOT NULL
);

CREATE INDEX idx_transactions_date ON transactions (date);
CREATE INDEX idx_visits_date ON visits (date);
CREATE INDEX idx_photos_posted ON photos (posted_date);
"""


def seed_sql() -> str:
    """샘플 데이터로 DB를 채우는 SQL 한 장."""
    base = 1797000000000
    tx_rows = [
        (i, d, t, k, c, s, desc, amt, m, tr, reason, memo, "manual", base + i)
        for i, (d, t, k, c, s, desc, amt, m, tr, reason, memo) in enumerate(TRANSACTIONS, 1)
    ]
    parts = ["-- 가계부 · 라이프로그 — 샘플 데이터 (모두 가상)\n", "BEGIN TRANSACTION;\n"]
    parts.append(SCHEMA)
    parts.append(
        _insert(
            "transactions",
            ["id", "date", "time", "kind", "category", "subcategory", "description",
             "amount", "method", "travel", "reason", "memo", "source", "created_at"],
            tx_rows,
        )
    )
    parts.append(
        _insert("budgets", ["category", "monthly_limit"], list(BUDGETS))
    )
    parts.append(
        _insert(
            "places",
            ["place_id", "name", "name_source", "custom_name", "visit_count",
             "first_visit", "last_visit", "city", "lat", "lng", "people"],
            PLACES,
        )
    )
    parts.append(
        _insert(
            "visits",
            ["date", "start_time", "end_time", "place_name", "custom_name", "user_place_id",
             "source", "merchant", "city", "place_id", "lat", "lng", "google_type",
             "stay_minutes", "travel"],
            VISITS,
        )
    )
    parts.append(
        _insert(
            "photos",
            ["ig_id", "kind", "posted_at", "posted_date", "description", "permalink",
             "matched_date", "matched_place_id", "matched_place_name", "confidence",
             "collection", "user_date", "user_place_id", "detached"],
            PHOTOS,
        )
    )
    parts.append(
        _insert(
            "promises",
            ["date", "end_date", "start_time", "title", "place_name", "people",
             "display_people", "basis", "confidence", "tx_keys", "place_id",
             "calendar_event", "source_key", "deleted"],
            PROMISES,
        )
    )
    parts.append(
        _insert("day_logs", ["date", "summary", "events", "people", "cities", "travel"], DAY_LOGS)
    )
    parts.append(
        _insert("app_settings", ["key", "value"],
                [(s["key"], s["value"]) for s in APP_SETTINGS])
    )
    parts.append("COMMIT;\n")
    return "".join(parts)


if __name__ == "__main__":
    print(json.dumps(SEED_EXPORT, ensure_ascii=False, indent=2)[:400])
    print("SQL:", len(seed_sql()), "bytes")
