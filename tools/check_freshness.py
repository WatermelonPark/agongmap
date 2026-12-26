# -*- coding: utf-8 -*-
"""라이브 데이터가 원천보다 뒤처졌는지 검사 — 배치 실패·소스 단절 감시.

왜 '나이'만으로는 안 되나 (2026-07-30 실사고):
  주간은 월요일 기준일을 목요일에 발표한다. 그래서 목요일 아침엔 정상일 때도
  직전 데이터가 10일 됐고, 한 회차를 통째로 놓친 날도 똑같이 10일이다.
  둘이 구별되지 않으니 임계를 어떻게 잡아도 그날은 못 잡는다(10 이하로 내리면
  매주 목요일 오탐). 월간·연간은 발표일이 고정도 아니라 더 심하다.
  → 원천의 최신 시점을 직접 조회해 라이브와 대조한다.

grace가 봐주는 것:
  '원천이 더 최신'이 정상인 유일한 구간은 발표 직후~다음 배치 전이다. 배치는
  하루 한 번 돌고 이 검사는 그 뒤에 도니 그 창은 사실상 없다 — 그때도
  뒤처져 있으면 그날 배치가 못 받은 것이다. (감시의 실제 시작 시각은 GitHub 큐
  지연 탓에 예약보다 몇 시간씩 늦을 수 있다. 늦는 쪽은 안전하지만, 목요일
  12:00~17:00 KST 사이로 당겨지면 주간 오탐이 나므로 GRACE_WEEKLY(정의는 weekly_release.py)를 10으로
  되돌려야 한다 — watchdog.yml의 schedule 주석에 실측 확인법이 있다.) 그래서 grace는 대부분 형식적이고(월간·기본통계는
  발표일 나이보다 낮게 잡아 사실상 즉시 실패), 주간만 '수요일 밤 9일'을 넘겼는지로
  목요일 당일 판정에 쓴다. 연간은 grace 없음.

사용: KOSIS_API_KEY=... RONE_API_KEY=... python tools/check_freshness.py
      실패(뒤처짐) 시 exit 1 — 감시 워크플로의 notify 잡이 경보 이슈 코멘트로 메일 한 통을 보낸다.
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

try:  # 윈도우 콘솔(cp949)에서 —·← 때문에 죽지 않게
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import update_adv_data as U  # noqa: E402  (표 설정을 배치와 공유 — 단일 출처)
import sido_zones as SZ      # noqa: E402  (지역 정의의 정본 — 손 목록 금지)
import make_indicator_pages as I  # noqa: E402  (/moveins/ 시점 문구 공유)
import make_weekly_page as MW  # noqa: E402  (주간 공유 카드 주소·PNG 메타 읽기 공유)
import adv_io as AIO  # noqa: E402  (data.js ADV 읽기 정본 — 백로그 61-A)
import split_data as S       # noqa: E402  (지연 로드 분리 규칙을 공유 — 부작용 없는 import)
import home_src as HS  # noqa: E402  (홈 스크립트 읽기 입구 — 백로그 10)
import kst as KST      # noqa: E402  (오늘(KST))

SITE = 'https://www.agongmap.co.kr'
UA = {'User-Agent': 'agongmap-watchdog'}
# 오늘은 한국 날짜다(tools/kst.py). 감시는 18:07~23:15 KST(09~14 UTC)에 돌아 UTC 날짜와 같지만, 수동 실행이
# 00~09 KST 에 들면 UTC 는 전날이다 — 나이 상한(MAX_AGE_*)이 하루 늦게 걸리지 않게 KST 로 잰다.
TODAY = KST.today()
# 감시를 실패시키지 않는 알림(확인된 원천 정지·목록 조회 끊김 등). fails 와 따로 둔다 — _emit_warnings 참고.
WARN = []
# 잡 요약 파일(GITHUB_STEP_SUMMARY). 스크립트로 돌 때만 채운다(맨 아래 __main__) — 시험이 main() 을 불러도
# 배치 게이트의 실행 요약에 쓰지 않게 한다.
SUMMARY = None
SKIPPED = []           # 원천 조회 실패로 판정하지 못한 계열(재시도까지 실패)
RETRYQ = []            # 1차 조회 실패 — 한 텀 쉬고 다시 볼 (label, ours, getter, grace)
# 조회 **자체**가 실패한 것. SKIPPED가 대부분을 덮지만 SKIPPED는 'SKIPPED×2 >
# len(fails)' 게이트의 분자로도 쓰이므로, 그 산수를 건드리지 않으려고 별도로 둔다.
# 이 목록이 비어 있다는 건 "네트워크는 멀쩡했고 판정은 순수히 데이터로 났다"는 뜻이고,
# 그때는 새 IP로 다시 봐도 답이 같다(아래 EXIT_DETERMINISTIC).
FETCH_FAIL = []

# 개수 게이트('SKIPPED×2 > len(fails)')로는 표현할 수 없는 것: 계열마다 값어치가
# 다르다. 연간 4계열이 빠지는 건 무해하지만(1년에 한 번 바뀐다) 주간이 빠지는 건
# 아니다 — 이 감시를 만든 이유가 주간이고, 2026-07-30 실사고가 난 계열도 주간이다.
# 그런데 R-ONE 하나가 죽으면 주간·월간·분양·미분양이 **함께** 빠지면서도 17계열 중
# 4개라 임계 아래에 머문다. 그래서 그날 밤 주간이 미검증인 채로 초록불이 떴다
# (2026-08-15 주입 시험으로 재현). 여기 있는 계열은 개수와 무관하게 실패시킨다.
#
# 늘릴 때 주의: 이건 민감도를 올리는 목록이라 오경보 빈도와 직결된다. '못 봤다'가
# 곧 '경보'가 될 만큼 중요한 계열만 넣을 것 — 판정은 retry로 나가므로 recheck가
# 새 IP로 한 번 더 보고, 거기서도 실패해야 최종 red다.
CRITICAL_SERIES = ('주간',)

RETRY_WAIT = 75        # 초. 순간 장애는 넘기고, 잡 타임아웃(30분) 예산 안에 든다.
FETCH_TIMEOUT = 25     # 원천 호출 타임아웃. 재시도 패스에서는 20으로 줄인다 —
                       # 광역 장애면 어차피 다 실패하는데 같은 시간을 또 쓸 이유가 없다.
# ⚠️ 60초였는데 25로 내렸다(2026-08-15 리뷰). 산수가 예산을 넘겼다: 원천 대조는
# 17계열 = HTTP 21회를 **직렬**로 돌고(R-ONE은 계열당 head+본문 2회), 광역 장애면
# 전부 타임아웃을 꽉 채운다. 60초면 1차만 21×60 = 21분이고, 여기에 대기 75초와
# 재시도 패스(~7분)를 더하면 28~31분 — watchdog.yml의 `timeout-minutes: 30`을
# 넘긴다. 넘기는 순간 `steps.check.outputs.verdict`가 안 찍혀 판정 없이 잡이 죽고,
# recheck가 빈 verdict를 받아 같은 30분을 또 쓴다. **하필 재시도 층을 넣은
# 이유(어느 계열이 문제인지 말해주기)가 그때 사라진다.**
# (verdict가 비면 recheck로 떨어지는 건 의도된 안전 방향이다 — watchdog.yml의
#  `!= 'ok' && != 'final'` 참고. 여기서 말하는 건 '예산을 넘기면 안 된다'는 쪽이다.)
# 25초 근거: 정상 응답은 2~3초다(update-cloud.yml 머리 주석의 실측). 10배 여유다.
# ⚠️ 예산 재계산(2026-08-26, 지역명 충돌 검사 추가): 원천 호출이 21 → 25회가 됐다
# (충돌 검사가 표 2개 × head+본문 = 4회). 그때 직렬 최악 1차 25×25 + 사이트 5×20 = 12.1분,
# 대기 75초와 재시도 패스를 더해 21.7분이었다(여유 8.3분).
# 여기에 호출을 더 얹을 땐 **곱해서 다시 확인할 것**. 이 파일의 '최악 N분' 주석은
# 과거 두 번 다 과소평가였다.
# → 2026-09-23(백로그 25) 원천 조회를 병렬로 바꿨다. 아래 SOURCE_WORKERS와 예산 참고.

# 우리 사이트(GitHub Pages) 조회 타임아웃. 원천과 달리 여기는 우리가 띄운 정적
# 파일이라 훨씬 빠르다 — 2026-08-15 실측으로 data.js(2.1MB) 0.46초, 나머지는 전부
# 0.3초대다. 그런데 6곳에 60초가 박혀 있었다(실측의 120배). 예산 계산에서 이게
# 5×60 = 5분을 차지해, FETCH_TIMEOUT만 내려서는 산수가 안 맞았다.
# 20초면 실측의 40배 여유이고 1차 최악에서 200초를 덜어낸다.
SITE_TIMEOUT = 20

# 원천 조회 병렬도(백로그 25, 2026-09-23). 원천 대조는 조회를 먼저 한꺼번에 병렬로
# 받아 두고(prefetch), 판정·출력은 예전과 같은 순서로 직렬로 한다. 그래서 출력 순서,
# 실패 분류(SKIPPED·RETRYQ·FETCH_FAIL), 종료 코드는 직렬 때와 같다(시험으로 고정).
#
# 왜 4인가: 원천 조회 19건 중 12건이 KOSIS다. KOSIS는 해외 IP를 간헐 차단하는 원천이라
# 한 IP에서 한꺼번에 많이 붙는 모양을 만들고 싶지 않다. 4면 어느 원천에도 동시 요청이
# 최대 4개이고(브라우저가 한 호스트에 여는 연결 수 6보다 적다), 정상일 때 KOSIS 12건이
# 3파(波)로 끝난다. 6이나 8로 올려도 아래 식의 최악 합계는 약 1.7분·2.5분 줄어드는 데
# 그친다('가장 긴 한 건 75초'와 재시도 대기 75초는 병렬도와 무관하다). 4로도 30분 예산에서
# 12분 남짓 남는데(아래 2026-10-19 실측), 동시 요청을 늘렸을 때의 차단 위험은 원천 쪽 사정이라 우리가 잴 수 없다.
# 그래서 작게 잡았다. 파생 페이지 감시(8)는 우리 사이트(GitHub Pages)라 사정이 다르다.
SOURCE_WORKERS = 4

# 전체 예산(광역 장애로 전부 타임아웃을 꽉 채우는 최악). 타임아웃은 urllib의 소켓
# 단위라 '느리게 조금씩 오는' 응답은 이보다 길 수 있다 — 예전 산수와 같은 전제다.
#   원천 조회 = 작업 19건(R-ONE 6건은 head+본문 2회, KOSIS 12건·ECOS 1건은 1회) = 호출 25회.
#       분양·미분양은 since 창이 비면 전량으로 되돌려 한 번 더 부르므로(rone_latest_complete)
#       작업 하나가 최대 3회다 — 그걸 넣으면 호출 27회, 가장 긴 한 건 3×25s = 75초.
#       병렬 W개의 목록 스케줄링 상한은 Σ/W + 가장 긴 한 건이다:
#       1차   27×25s / 4 + 75s = 169 + 75 ≈ 244초 (직렬이면 675초)
#             (첫 호출에서 전부 끊기는 흔한 광역 장애는 ⌈19/4⌉ = 5파 × 25s = 125초)
#   사이트 = 직렬 7회×20s = 140초 (data.js·data-rest·data-size·공유카드·data-core·
#            전세가율·입주물량. 예전 '5회'는 전세가율·입주물량 2회를 빠뜨린 값이다)
#          + 지역 페이지(지금 19장) 병렬 8 = ⌈19/8⌉ = 3파 × 15s = 45초
#   1차 합계 ≈ 244 + 140 + 45 = 429초 ≈ 7.2분
#   → 대기 75초 → 재시도(같은 병렬 4, 타임아웃 20s) 27×20/4 + 3×20 = 195초
#   합계 ≈ 699초 ≈ 11.7분 (같은 셈으로 직렬이면 1차 860초 + 75 + 540 ≈ 24.6분).
# ⚠️ 재계산(2026-09-30, 전수리뷰 #35·#36·#109): 버블밴드 조회 2건(KOSIS 1·ECOS 1)이 붙어 작업 21건이 됐고,
#   R-ONE 창 조회가 마지막 쪽 하나가 아니라 창의 모든 쪽을 읽는다(공급 head+1~2쪽, 주간 지역 head+2쪽,
#   월간 지역 head+1쪽). 정상 최악 호출 ≈ 30회, 가장 긴 한 건은 창이 비어 전량으로 되돌리는 공급·지역 조회
#   (head 2회 + 뒤에서 3쪽 = 5회 × 25s = 125초).
#   1차   30×25s / 4 + 125s ≈ 188 + 125 = 313초, 사이트 140 + 45 = 185초 → 약 8.3분
#   재시도 30×20/4 + 5×20 = 250초 → 합계 ≈ 313 + 185 + 75 + 250 = 823초 ≈ 13.7분(30분 예산 안).
#   (2026-10-19 전수리뷰 A-2: 규모별을 표 넷으로 따로 조회해 KOSIS 1회짜리 작업이 3건 늘었다 — 1차 +3×25/4 ≈ 19초,
#    재시도 +3×20/4 = 15초. 합계 ≈ 857초 ≈ 14.3분.)
#   watchdog.yml의 timeout-minutes: 30은 그대로 둔다 — 잡 시간은 체크아웃·파이썬
#   설치·프리플라이트(최대 15초)도 먹고, 산수가 또 틀렸을 때 판정 없이 죽는 쪽을 막는
#   여유다. 줄여서 얻는 것은 장애 밤에 알림이 몇 분 빨라지는 것뿐이다.
# ⚠️ 위 13.7분도 낡았다(전수리뷰 F-9): 그 뒤 R-ONE 쪽 재시도(_rone_get, 3회·쉼 2·4초 — 쪽 하나 최대 3×25+6 = 81초,
#   재시도 패스 66초), 지역 목록 재시도(REGION_RETRY_WAITS 10·30초, 두 표 직렬로 두 번 더 — 최대 2×(10+81+30+81) ≈ 404초,
#   check_region_rows 는 retry_failed 앞이라 25초 타임아웃), '주간'·'월간' 조회의 쪽 재시도(F-4)가 붙었다. 손셈을 그만두고
#   tools/tests/test_freshness_budget.py 가 main() 을 잠·응답 대기를 같은 비율로 줄인 시계로 실제로 돌려 잰다(원천 전부
#   타임아웃·사이트는 타임아웃 직전 응답 / R-ONE 머리만 받히고 본문 쪽이 끊김). 2026-10-19 실측 둘 다 약 1,040초(17.4분).
#   그 시험이 잡 상한(watchdog.yml freshness timeout-minutes)에서 준비 몫 5분을 뺀 값과 견준다. 손셈으로 '쪽마다 두 번
#   타임아웃 뒤 성공'하는 드문 조합까지 곱하면 30분을 넘길 수 있다 — 넘기면 잡 시간 초과 → 재확인 잡이라 조용한 통과는 아니다.
# 이 숫자들을 바꿀 땐 **곱해서** 다시 확인할 것 — 주석의 "최악 N분"은 세 번 다
# 과소평가였다(원래 "~15분"이라고 적혀 있었으나 실제로는 30분을 넘겼다).

# 계열별 정상 최대 나이(일). 이 안쪽이면 '발표 직후 배치 전'일 수 있어 봐준다.
# 주간 9는 감시가 그날 배치 뒤에 돈다는 전제에 기댄다. 기준일은 월요일이고
# 발표는 그 주 목요일이라 정상 최대는 수요일 밤의 9일. 목요일 밤에 10일이면
# 그날 배치가 회차를 놓친 것이므로 당일 잡힌다. 감시를 배치 앞으로 옮기면
# 매주 목요일 오탐이 나니, cron을 바꿀 땐 이 값도 10으로 되돌려야 한다.
# ⚠️ 값은 weekly_release 에 둔다(2026-09-27, 홈 마케팅 검수 A2). 홈 주간 격자가 같은 상수로 '반영 대기'를
#    판정한다(split_data 가 ADV.weekly.grace 로 싣는다). 여기서 따로 숫자를 적으면 감시와 화면이 갈린다 —
#    test_weekly_release 가 둘의 일치를 본다.
from weekly_release import GRACE_WEEKLY  # noqa: E402
import weekly_release as WR  # noqa: E402  (주간 나이 상한의 연휴 주 판정 — weekly_max_age)
GRACE_MONTHLY = 50     # 매월 15일경 전월분 발표
GRACE_BASIC = 100      # 인허가·착공·준공이 약 2개월 지연(정상 최대 ~95일)
# 공급 두 계열(분양 R-ONE·미분양 KOSIS)은 GRACE_MONTHLY 로 보았는데, 원천에 새 달이 올라온 날 우리 값(전달)의 나이가 이미
# 그보다 길다 — 실측(2026, data.js 커밋 이력): 분양 2026.09 가 올라온 날(10-22) 우리 2026.08 은 82일, 2026.10(11-20 새벽)은
# 80일, 미분양 2026.09(11-05)는 97일. 감시(실제 시작 03시 KST 무렵)가 발표 뒤·배치 반영 전에 돌면 그날 곧바로 실패 메일이었다
# (11-05 미분양 97일·11-20 분양 80일 — 둘 다 같은 날 밤 배치가 받았다). 실측 최대 97일 위로 배치 두 주 남짓을 둔다.
GRACE_SUPPLY = 110
# 버블밴드 두 계열은 발표가 더 늦다 — 새 달이 원천에 올라온 날 우리 값(전달)의 나이가 이미 GRACE_MONTHLY(50)를
# 넘어, 감시가 발표 뒤·배치 반영 전에 한 번만 돌아도(감시 예약 18:07 KST 는 배치보다 앞선다) 그날 실패 메일이 났다
# (전수 리뷰 통합 검토). 실측(2026): 전월세전환율 새 달이 올라온 날 우리 값 나이 132일(09-10, 2026.05)·119일
# (09-28, 2026.06), 주담대 금리 86일(08-26, 2026.06). 정상 최대에 여유를 둔다 — 배치가 그 달을 놓친 것은 이만큼 늦게 잡힌다.
GRACE_BUBBLE_CONV = 150
GRACE_BUBBLE_LOAN = 100

# 계열별 나이 **상한**(일) — 원천 대조(check)와 따로, 우리 최신 시점이 **끝난 날**부터 오늘(KST)까지가 이보다 길면
# 원천과 같은 시점이어도 실패시킨다(2026-10 리뷰 C2, 대표 결정). 대조만으로는 원천 표 자체가 멈추면(갱신 중단·표 폐지
# 뒤 옛 표가 그대로 응답) '원천과 같은 시점'이라 영원히 초록이다. 나이를 시점 **시작일**로 재는 grace(age_days)와
# 달리 끝날(주간=조사기준일, 월=그 달 말일, 연=12월 31일, period_end)로 잰다 — 발표 주기와 바로 견줄 수 있다.
# 근거는 2026-07-30~10-05 배치 커밋 61회의 data.js 를 커밋 날짜에서 잰 최대 나이(정상 운영의 실측)와 발표 주기다.
# 상한은 '정상 최대 + 한 회차 이상'으로 잡았다 — 발표가 한 번 늦는 것은 넘기고, 두 회차째 멈추면 잡는다.
#   주간 16 : 월요일 조사·목요일 발표. 정상 최대 9일(GRACE_WEEKLY, 실측 최대 9일 — 09-30 추석 주). 원천이 연휴 주에
#             조사를 한 주 거르면(data.js 실측: 2025-01-20→02-03, 2025-09-29→10-13) 다음 발표 전날 수요일이 14+2=16일이다.
#             그래서 16 이고, 다음 발표 주에 공휴일이 끼면(weekly_release.status 의 hedge) 한 주(7일)를 더 봐준다 —
#             건너뛴 주에 발표마저 하루 밀리면 목요일 밤 17일이 되기 때문이다.
#   월간 75 : R-ONE 월간 시세는 이듬달 15일 무렵 발표 — 정상 최대 약 45일(실측 44일). 한 달 남짓 여유.
#   금리 75 : 한국은행 CD 금리(월)는 이듬달 초 공표 — 실측 최대 34일. 월간과 같은 상한.
#   기본통계·공급 130 : 인허가·착공·준공·매매/전세지수·규모별·분양·미분양은 이듬달 말 발표 — 정상 최대 약 65일.
#             실측 최대 97일(미분양 2026.06 — 원천의 광주·전남 행이 덜 차 완비 달을 보류 중, 10-05 기준)·89일(전세지수·
#             규모별 2026.06, 09-27). 130 은 그 위로 한 달 남짓이고 두 달째 멈추면 잡힌다.
#   전월세전환율 160 : KOSIS 전월세전환율은 석 달 가까이 늦게 나온다 — 새 달이 올라온 날 우리 값 나이(끝날 기준)
#             102일(09-10, 2026.05)·90일(09-28, 2026.06), 실측 최대 97일. 정상 위로 두 달.
#   주담대 금리 100 : ECOS 예금은행 주담대 금리는 이듬달 말 공표 — 새 달이 올라온 날 우리 값 나이 56일(08-26, 2026.06),
#             실측 최대 59일. 한 달 남짓 여유.
#   연간 1100 : 보급률·멸실·아파트건설·노후주택은 한 해 치를 이듬해 중반~이태 초에 낸다 — 정상 최대 약 2년(실측 643일,
#             2024 계열의 10-05 나이). 짧게 잡으면 매년 정상 지연에 오경보가 나므로 약 3년(한 회차를 통째로 놓친 뒤)으로 둔다.
#   시도 지표 200 : 라이브 ADV.sido.L(준공 전국 마지막 완결 분기, 나이는 그 분기 끝날부터)은 분기 마지막 달 준공이 이듬달 말에
#             나와야 다음 분기로 넘어간다 — 정상 최대 약 125일(9월분이 나오는 10월 말에 6/30 부터 123일). 그 위로 두 달 남짓.
#             수집 도장 검사(check_age)지만 날짜에 기대는 판정이라 다른 상한과 같은 고리(MAX_AGE_)에 둔다 — 숫자를 main() 에
#             박아 두었을 때 하니스가 끄지 못해, 준공이 멈춰 L 끝 + 201일이 되는 날 게이트 시험 둘이 빨개졌다(전수리뷰 F-1).
# 시험(main 하니스)은 날짜가 앞으로 가도 초록이어야 해서, 상한은 TODAY 를 고정한 시험에서만 켠다(test_freshness_ceiling).
MAX_AGE_WEEKLY = 16
MAX_AGE_MONTHLY = 75
MAX_AGE_RATE = 75
MAX_AGE_BASIC = 130
MAX_AGE_BUBBLE_CONV = 160
MAX_AGE_BUBBLE_LOAN = 100
MAX_AGE_ANNUAL = 1100
MAX_AGE_SIDO_Q = 200


def get_json(url):
    return json.loads(urllib.request.urlopen(
        urllib.request.Request(url, headers=UA), timeout=FETCH_TIMEOUT
    ).read().decode('utf-8', 'replace'))


def _hard_http(e):
    """HTTP 4xx 인가 — 주소에 파일이 **없다**는 결정론적 답이다(전수리뷰 #38).

    404 는 배포에서 파일이 빠진 사고라 새 IP 로 다시 봐도 같다 → 실패(fails)로 올린다.
    그 밖(타임아웃·연결 끊김·5xx)은 망 사정이라 '못 봤다'로 분류한다(SKIPPED·FETCH_FAIL → 재확인).
    예전엔 거꾸로였다: 지역 페이지 타임아웃 한 번이 즉시 결정론 red 가 되고, 공유 카드·전세가율·
    입주물량 404 는 SKIPPED '참고' 한 줄로 초록 통과했다.
    """
    return isinstance(e, urllib.error.HTTPError) and 400 <= e.code < 500


# R-ONE 쪽 나눔. 한 쪽은 1000행이고 과거부터 쌓이므로 최신은 뒤쪽에 있다.
RONE_PAGE = 1000
# 기간 창(START_WRTTIME)이 비어 전량으로 되돌릴 때 뒤에서부터 읽는 행 수. 배치 공급 조회의 하한
# (update_adv_data._fetch_supply_one 의 max(..., 3000))과 같은 크기 — 한 시점이 여러 쪽에 걸쳐도
# 최신 시점을 온전히 담는다(주간 한 주 ~236행, 미분양 한 달 ~246행).
RONE_FALLBACK_ROWS = 3000


def _rone_base(tbl, cycle, since=None):
    base = ('https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do'
            '?KEY=%s&Type=json&STATBL_ID=%s&DTACYCLE_CD=%s'
            % (os.environ.get('RONE_API_KEY', ''), tbl, cycle))
    if since:
        base += '&START_WRTTIME=%s' % since
    return base


RONE_TRIES = 3          # 쪽 하나를 받는 시도 수 — 배치 http_json(tries=3)과 같다
RONE_PAGE_PAUSE = 0.15  # 쪽 사이 쉼 — 배치 _rone_recent_rows 와 같다


def _rone_get(url):
    """R-ONE 한 쪽. 연결이 응답 없이 끊기면(RemoteDisconnected·타임아웃) 잠시 쉬고 다시 받는다.

    R-ONE 은 요청이 몰리면 연결을 응답 없이 끊는다(update_adv_data._rone_recent_rows 주석, 2026-08-11·14 실측).
    배치는 http_json 이 세 번까지 다시 받고 쪽 사이를 쉰다. 감시는 예전에 두 번만 불러 괜찮았는데, 전수 리뷰
    #35 로 창의 모든 쪽을 읽게 되면서 쉬지도 다시 받지도 않고 여러 쪽을 연달아 불러, 첫 실행(2026-10-01 00:52 KST)에
    두 러너 모두 지역 계층 조회가 끊겨 감시가 빨갛게 끝났다. HTTP 4xx 는 결정론적 답이라 다시 받지 않는다.
    """
    last = None
    for i in range(RONE_TRIES):
        try:
            return get_json(url)
        except Exception as e:
            if _hard_http(e):
                raise
            last = e
            if i + 1 < RONE_TRIES:
                time.sleep(2 * (i + 1))
    raise last


def _rone_total(base):
    total = None
    for blk in _rone_get(base + '&pIndex=1&pSize=1').get('SttsApiTblData', []):
        for h in blk.get('head', []) or []:
            if 'list_total_count' in h:
                total = h['list_total_count']
    return total


def _rone_rows(tbl, cycle, since=None):
    """R-ONE 표의 최근 행 — 쪽 나눔을 지켜 **여러 쪽을** 읽는다(전수리뷰 #35·#36).

    since(START_WRTTIME)가 있으면 그 창의 **모든 쪽**을 읽는다. 창은 몇 쪽뿐이다. 창이 비면
    전량으로 되돌려 뒤에서부터 RONE_FALLBACK_ROWS 행까지 읽는다(배치 _rone_recent_rows 와 같은 방식).
    ⚠️ 예전엔 마지막 쪽 하나(total % 1000 행의 꼬리)만 읽었다. 최신 시점이 쪽 경계에 걸리면 그 시점의
    앞부분이 빠지고(→ 지역 결측 오탐, 완비 달 판정 붕괴), 쪽이 넉넉하면 앞선 시점들이 섞였다(→ 개칭을
    놓치고 서울 구 충돌 오탐). 배치는 이미 여러 쪽을 읽고 있었다 — 감시만 다른 대상을 쟀다.
    """
    base = _rone_base(tbl, cycle, since)
    total = _rone_total(base)
    if not total:
        if since:
            # 창이 통째로 비면 {'RESULT':{'CODE':'INFO-200'}}가 온다 — 예외를 던지면 '원천 조회
            # 실패'로 읽혀 오경보가 된다. 필터를 풀고 다시 본다.
            return _rone_rows(tbl, cycle)
        raise RuntimeError('list_total_count 없음')
    rows = []
    # ⚠️ 마지막 페이지 번호는 **올림**이다. `total // 1000 + 1`로 쓰면 total이 1000의 배수일 때
    #    존재하지 않는 다음 페이지를 집어 rows가 빈다.
    p = -(-total // RONE_PAGE)
    while p >= 1 and (since or len(rows) < RONE_FALLBACK_ROWS):
        page = []
        for blk in _rone_get(base + '&pIndex=%d&pSize=%d' % (p, RONE_PAGE)).get('SttsApiTblData', []):
            if 'row' in blk:
                page = blk['row'] or []
        rows = page + rows
        p -= 1
        if p >= 1:
            time.sleep(RONE_PAGE_PAUSE)
    return rows


def _rone_time(r, cycle):
    """행의 시점 키 — 주간 WRTTIME_DESC(YYYY-MM-DD), 월간 WRTTIME_IDTFR_ID(YYYYMM). 못 읽으면 None."""
    if cycle == 'WK':
        t = (r.get('WRTTIME_DESC') or '').strip()
        return t if len(t) == 10 else None
    t = str(r.get('WRTTIME_IDTFR_ID') or '').strip()
    return t if len(t) == 6 and t.isdigit() else None


class _Fetched:
    """병렬로 미리 받아 둔 원천 조회 한 건. check()가 부르는 getter 자리에 그대로 들어간다.

    부르면 받아 둔 값을 돌려주거나, 조회 때 난 예외를 **그대로** 다시 던진다. 그래서
    check()의 성공·실패 분기와 실패 문구가 직렬로 부를 때와 똑같다.
    `fresh`는 원래 getter다. 재시도 패스는 이것을 다시 불러야 한다 — 받아 둔 결과를
    재시도에 넘기면 1차에서 죽은 계열이 재시도에서도 같은 예외를 되풀이해, 재시도 층이
    소리 없이 꺼진다.
    """

    def __init__(self, fresh, ok, val):
        self.fresh = fresh
        self._ok, self._val = ok, val

    def __call__(self):
        if self._ok:
            return self._val
        raise self._val


def prefetch(getters, workers=None):
    """getter 목록을 병렬(SOURCE_WORKERS)로 불러, **같은 순서의** _Fetched 목록을 돌려준다.

    ex.map은 입력 순서대로 결과를 내므로 끝난 순서가 달라도 계열과 값이 엇갈리지 않는다.
    예외는 여기서 삼키지 않고 _Fetched 안에 보관한다 — 분류는 check()가 직렬로 한다.
    그래서 SKIPPED·RETRYQ·FETCH_FAIL은 전부 주 스레드에서만 바뀐다.
    """
    from concurrent.futures import ThreadPoolExecutor

    def run(g):
        try:
            return _Fetched(g, True, g())
        except Exception as e:     # check()가 잡던 범위와 같다
            return _Fetched(g, False, e)
    getters = list(getters)
    if not getters:
        return []
    with ThreadPoolExecutor(workers or SOURCE_WORKERS) as ex:
        return list(ex.map(run, getters))


def live_adv_stats():
    """라이브 data.js(ADV) + data-rest.json·data-size.json(STATS)."""
    txt = urllib.request.urlopen(
        urllib.request.Request(SITE + '/data.js', headers=UA), timeout=SITE_TIMEOUT
    ).read().decode('utf-8', 'replace')
    try:
        adv = AIO.adv_of(txt)
    except ValueError:
        print('FAIL: data.js에서 ADV 블록을 찾지 못했습니다 (배포가 깨졌을 수 있음)')
        sys.exit(1)
    stats = (get_json(SITE + '/data-rest.json') or {}).get('STATS') or {}
    # 2026-08-01 split_data가 '규모별'(186KB)을 data-size.json으로 분리하면서
    # rest에서 빠졌다. 여기서 합치지 않으면 아래 `if '규모별' in stats` 게이트가
    # 영영 안 걸려 감시가 조용히 꺼진다(2026-08-04 감사에서 실제로 꺼져 있었음).
    # 지연 로드 파일 목록은 split_data가 실제로 쓰는 경로에서 뽑는다 — 손으로
    # 옮겨 적으면 분리 파일이 하나 늘 때 감시만 조용히 뒤처진다.
    # ⚠️ 조회에 실패하면 **반드시 신호를 남긴다**. 예전엔 print만 하고 넘어가서
    # 그 계열이 아래 `if '규모별' in stats` 게이트에 안 걸려 감시가 조용히 꺼졌고,
    # 커버리지 가드는 '초과 계열'만 보므로 원리적으로 못 잡았다(2026-08-07 감사).
    # SKIPPED에 넣어야 main()의 '절반 넘게 못 봤으면 OK는 근거가 없다' 게이트에도 걸린다.
    for lazy in ('/' + f for f in S.LAZY_FILES):
        try:
            got = (get_json(SITE + lazy) or {}).get('STATS') or {}
            if not got:
                SKIPPED.append(lazy + '(빈 응답)')
                print('  경고: %s 응답에 STATS가 없다 — 그 계열 감시가 꺼진다' % lazy)
            stats.update(got)
        except Exception as e:
            SKIPPED.append(lazy)
            print('  경고: %s 조회 실패 (%s) — 그 계열 감시가 이번 회차 꺼진다'
                  % (lazy, str(e)[:40]))
    return adv, stats


def live_card_basis():
    """라이브 공유 카드(share/weekly-map.png)에 심긴 조사기준일.

    카드는 /weekly/의 og:image다 — 카카오·트위터 미리보기가 이걸 쓴다. 데이터가
    아니라 그림이라 감시 밖에 있었고, 2026-07-13 카드가 3주 넘게 '이번 주 아파트
    시세 지도'로 걸려 있었는데 아무 신호도 없었다(2026-08-06 발견). 원인은 클라우드
    배치에 pillow가 없어 생성 스텝이 매 회차 조용히 죽은 것.

    PIL 없이 PNG tEXt 청크를 읽는다 — 감시 잡에 이미지 라이브러리를 들이지 않으려는 것이다.
    카드 주소(SHARE_REL)와 읽기(png_text_bytes)는 /weekly/ 생성기의 것을 그대로 쓴다(두 벌이면 한쪽만 바뀐다).
    """
    raw = urllib.request.urlopen(
        urllib.request.Request(SITE + '/' + MW.SHARE_REL, headers=UA), timeout=SITE_TIMEOUT).read()
    return MW.png_text_bytes(raw).get('agongmap-basis') or None


def _q_to_date(q):
    """'2026Q2' → 그 분기 마지막 날. 통계가 분기 단위라 '며칠 지났나'를 재려면 필요."""
    y, n = int(q[:4]), int(q[5])
    m = n * 3
    d = 31 if m in (3, 12) else 30
    return '%04d-%02d-%02d' % (y, m, d)


# ⚠️ 여기 16곳은 **실제 행정구역만**이다. 저장분에는 집계 행이 섞여 있어
# (STATS·ADV.sido = 16시도 + 전국·수도권·지방 — 원천 집계 행 기타광역시·기타지방은 2026-10-18 D2 로 수집에서 뺐다,
#  update_adv_data.drop_raw_aggregates) 전부 더하면 전국의 세 배가 나온다.
# ⚠️ 이름은 SIDO17이지만 2026-09-10 광주·전남 통합으로 실제 길이는 16이다.
#    sido_zones.ORDER 에서 파생하므로 값은 늘 맞는다 — 이름만 옛것이다.
# 손으로 옮겨 적으면 정본(개칭·구성 변경)에서 갈라져 합계 검사가 행을 조용히
# 건너뛴다 — 이 파일이 LAZY_STATS에서 겪은 그 패턴이라 sido_zones에서 유도한다.
SIDO17 = [z for z in SZ.ORDER if z not in SZ.AGG]
CAPITAL3 = [z for z in SIDO17 if SZ.REGION[z] == '수도권']
LOCAL14 = [r for r in SIDO17 if r not in CAPITAL3]

# 검사할 (부분들, 전체) 쌍. 시도합=전국 하나만 보면 '어딘가 틀렸다'까지만 알지만,
# 집계 관계를 함께 보면 수도권/지방 중 어느 쪽인지 갈려 범위가 1/3로 줄어든다.
# 넷 다 2026-08-08 실측으로 전 구간 성립을 확인하고 넣었다.
SUM_RULES = (
    (SIDO17, '전국', '시도합=전국'),
    (CAPITAL3, '수도권', '수도권=서울+경기+인천'),
    (LOCAL14, '지방', '지방=나머지%d' % len(LOCAL14)),
    (['수도권', '지방'], '전국', '전국=수도권+지방'),
)

# 이 검사가 도는 계열 — 원천이 시도별과 독립 '전국' 행을 함께 주는 것들.
SUM_SERIES = ('준공', '착공', '인허가', '분양', '미분양')


def check_sido_sum(stats):
    """시도 합(null→0) == 저장된 '전국' 행. **전 구간**을 본다.

    왜 필요한가: 나이·원천 대조는 **최신 시점 하나**만 본다. 그런데 모든 수집이
    '최근 N개'만 다시 받으므로 그 창 밖 과거는 최초 시딩 판본이 영구히 굳는다
    (BASIC_MONTHS 8 / ANNUAL_YEARS 3 / RECENT_WEEKS 20 …). 2026-08-08 감사에서
    전세가율 2,593셀·매매지수 6,041셀·주간 시세 360행(제주도가 아니라 제주시)이
    그렇게 굳어 있던 게 드러났는데, 그 전까지 감시는 매일 OK였다.

    이 불변식은 **API를 한 번도 부르지 않는다** — 저장분 안에서 시도 합과 전국
    행을 맞춰보는 것이라 공짜이고, 과거 어느 칸이 오염돼도 그 시점에서 깨진다.
    2026-08-08 실측으로 준공 191/191·착공 186/186·인허가 234/234·분양 129/129·
    미분양 241/241 전부 정확히 성립함을 확인하고 넣었다.

    ⚠️ null은 결측이 아니라 0으로 센다(KOSIS 규약, 위 실측이 그 증거다). 다만
    계열이 **시작되기 전**의 null은 0이 아니므로, 집계 칸(전국·수도권·지방)의 **선행** None 은
    건너뛴다(세종 2012.07 출범 같은 경우가 여기 걸린다).

    ⚠️ 집계 칸·행의 결측은 따로 실패로 올린다(전수리뷰 #39). 예전엔 None 칸을 위치와 상관없이
    건너뛰고, 전국 행이 없는 계열은 줄도 남기지 않고 빼고, 수도권·지방 행이 없으면 '(축없음)'만
    적어서 셋 다 초록이었다. merge_basic 은 새 달을 전 지역 None 열로 만든 뒤 원천이 준 지역만
    채우므로, 원천이 '총계' 행을 빼거나 이름을 바꾸면 **최신 달 전국만 None** 으로 저장된다 —
    기본 탭인 전국의 최신 달이 빈 채로 감시와 게이트를 통과한다.
    """
    out = []
    print('[저장분 정합 — 합계 관계 4종 (API 호출 없음)]')
    for k in SUM_SERIES:
        d = stats.get(k)
        if not d or not d.get('dates'):
            continue
        ser, dates = d.get('series') or {}, d['dates']
        # 시도 행이 통째로 사라진 것 자체가 사고다(2026-08-06 세종 36110이 존
        # 매핑에서 소거된 전례). 그 경우 아래 합계는 자연히 어긋나지만, 원인이
        # '값이 틀렸다'가 아니라 '행이 없다'라는 걸 따로 말해줘야 헤매지 않는다.
        gone = [r for r in SIDO17 if r not in ser]
        if gone:
            out.append('%s 시도 행 결측: %s — 수집이 그 지역을 통째로 흘렸다'
                       % (k, ', '.join(gone)))
        agg_gone = [r for r in ('전국', '수도권', '지방') if not ser.get(r)]
        if agg_gone:
            out.append('%s 집계 행 결측: %s — 원천 합계 행의 이름·구성이 바뀌었는지 확인'
                       % (k, ', '.join(agg_gone)))
        # 집계 칸 구멍: 계열이 시작된 뒤(첫 유효값 뒤)의 None — 끝에 칸이 모자란 것도 구멍이다.
        for whole in ('전국', '수도권', '지방'):
            col = ser.get(whole) or []
            first = next((i for i, x in enumerate(col) if x is not None), None)
            if first is None:
                continue
            holes = [dt for i, dt in enumerate(dates)
                     if i > first and (i >= len(col) or col[i] is None)]
            if holes:
                out.append('%s %s 칸 결측 %d건: %s%s — 원천이 그 달 %s 행을 주지 않았다'
                           % (k, whole, len(holes), ', '.join(holes[-3:]),
                              ' 외' if len(holes) > 3 else '', whole))
        marks = []
        for parts, whole, label in SUM_RULES:
            # 행이 빠졌으면 합을 **검증할 수 없다**. 없는 걸 0으로 세고 비교하면
            # '값이 틀렸다'는 오탐이 되고, 진짜 원인(행 결측)은 위 `gone`이 말한다.
            if whole not in ser or any(p not in ser for p in parts):
                marks.append('%s(축없음)' % label)
                continue
            bad, n = [], 0
            for i, dt in enumerate(dates):
                v = ser[whole][i] if i < len(ser[whole]) else None
                if v is None:
                    continue
                n += 1
                # 없는 행은 0으로 센다 — 행 자체의 결측은 위 `gone`이 따로 보고한다.
                tot = sum((ser[p][i] or 0) for p in parts
                          if p in ser and i < len(ser[p]))
                if abs(tot - v) > 1:           # 소수 계열의 반올림 여유
                    bad.append('%s(%s %s vs 합 %s)' % (dt, whole, v, tot))
            if bad:
                marks.append('%s ❌%d' % (label, len(bad)))
                # ⚠️ 교정 명령은 계열 소속대로. 분양·미분양은 SUPPLY_CONF 소속이라
                # --heal-basic이 assert로 죽는다 — R-ONE 전량 재시딩(--seed-supply)이 경로다.
                heal = ('--seed-supply' if k in U.SUPPLY_CONF else '--heal-basic %s' % k)
                out.append('%s %s 어긋남 %d건: %s%s — 과거 칸이 굳었을 수 있다'
                           ' (tools/update_adv_data.py %s 로 교정)'
                           % (k, label, len(bad), ', '.join(bad[:3]),
                              ' 외' if len(bad) > 3 else '', heal))
            else:
                marks.append('%s %d/%d' % (label, n, n))
        print('  %-5s %s' % (k, ' · '.join(marks)))
    return out


# /moveins/ 화면의 데이터 시점 문구는 생성기의 것을 그대로 쓴다 — 사본은 한쪽만 바뀌는 순간 매일 '표기 없음'이다.
MOVEINS_BASIS = I.MOVEINS_BASIS
MOVEINS_BASIS_RE = re.escape(MOVEINS_BASIS).replace('%s', r'(\d{4})', 1).replace('%s', '([1-4])', 1)


def check_derived_pages(adv, stats):
    """라이브 정적 페이지가 **실제로 지금 데이터로 구워졌는지**.

    지금까지 감시는 data.js만 봤다. 그런데 배포되는 건 그걸로 구운 페이지들이고,
    생성기가 실패해도 데이터 커밋은 진행되던 시절이 있었다(2026-08-07에 exit 1로
    바뀌기 전). 그러면 **데이터는 새 시점, 화면은 옛 시점**인 채로 배포된다 —
    data.js만 보는 감시로는 원리적으로 못 잡는다. 사람이 20장을 열어볼 수도 없다.

    각 페이지가 이미 화면에 찍고 있는 시점 표기를 읽어 데이터와 맞춰본다.
    표기가 아예 없으면 그것도 실패다 — 페이지 구조가 바뀌었는데 감시가 옛 자리를
    보고 있다는 뜻이라, 조용히 통과시키면 감시가 꺼진 채로 남는다.
    """
    out = []
    print('[파생 페이지 — 화면이 데이터와 같은 시점인가]')
    try:
        # zones는 이름 목록이 아니라 지역 딕셔너리 리스트다({'z':'서울', ...}).
        # ⚠️ 집계 셋(전국·수도권·지방)도 페이지가 **있다**(zone/전국/ 등, 같은
        # 생성기가 굽는다). 예전엔 '없다'는 틀린 전제로 빼서, 유입이 가장 많은
        # 전국 페이지의 스테일을 원리적으로 못 잡았다(2026-08-10 리뷰).
        zones = (adv.get('sido') or {}).get('zones') or []
        names = [z.get('z') for z in zones if isinstance(z, dict) and z.get('z')]
        # ⚠️ 기대 시점은 페이지가 실제로 찍는 그 값이어야 한다. 정규식이 잡는
        # '기준 · 분기 적정물량' 문자열의 날짜는 **미분양 기준월**(ADV.sido.unsold_prd)
        # 이다 — 준공 최신월과 비교하면 두 표의 발표 시점이 어긋나는 회차(별개
        # 표라 매년 가능)에 정상 페이지 17곳이 전부 오탐, 반대 조합이면 진짜
        # 스테일을 놓친다(2026-08-10 리뷰).
        exp = (adv.get('sido') or {}).get('unsold_prd')
        if not names or not exp:
            SKIPPED.append('파생 페이지')
            print('  판정 못 함 — sido.zones 또는 sido.unsold_prd가 비었다')
            return out
        # 20페이지를 직렬로 돌면 CDN이 느릴 때 최대 20×60s — 잡 타임아웃을 스스로
        # 넘겨 진짜 신호가 가려진다(2026-08-10 리뷰). 병렬 8 + 15s면 정상시 2 RTT.
        from concurrent.futures import ThreadPoolExecutor

        def _get(n):
            try:
                return n, urllib.request.urlopen(urllib.request.Request(
                    SITE + '/zone/' + urllib.parse.quote(n) + '/', headers=UA),
                    timeout=15).read().decode('utf-8', 'replace')
            except Exception as e:
                return n, e
        with ThreadPoolExecutor(8) as ex:
            got = list(ex.map(_get, names))
        bad = []
        for n, h in got:
            if isinstance(h, Exception):
                if _hard_http(h):      # 404 — 페이지가 배포에 없다(결정론)
                    bad.append('%s(HTTP %d — 배포에 없음)' % (n, h.code))
                else:                  # 타임아웃·끊김·5xx — 못 봤다(새 IP 재확인)
                    FETCH_FAIL.append('파생 페이지(지역:%s)' % n)
                    print('  지역 %s 조회 실패 (%s) — 재확인 대상' % (n, str(h)[:40]))
                continue
            got_m = SZ.basis_month(h, ' 기준 · 분기 적정물량')   # '2026년 6월'·옛 '2026.06' 둘 다(백로그 36-1)
            if not got_m:
                bad.append('%s(시점 표기 없음)' % n)
            elif got_m != exp:
                bad.append('%s(%s)' % (n, got_m))
        if bad:
            print('  지역 %d/%d 일치 — 어긋남: %s' % (len(names) - len(bad), len(names),
                                                 ', '.join(bad[:5])))
            out.append('지역 페이지 %d곳이 데이터(%s)와 다른 시점: %s%s'
                       ' — 생성기가 실패했거나 배포가 안 된 것'
                       % (len(bad), exp, ', '.join(bad[:5]),
                          ' 외' if len(bad) > 5 else ''))
        else:
            print('  지역 %d/%d 일치 (%s)' % (len(names), len(names), exp))
    except Exception as e:
        SKIPPED.append('파생 페이지(지역)')
        print('  지역 판정 못 함 — %s' % str(e)[:60])

    # 지표 페이지 둘 다 **화면의 데이터 시점 문구**를 읽는다. 전세가율은 'YYYY년 M월 기준'(옛 꼴 'YYYY.MM 기준'도 읽는다), 입주물량은 표 아래 주석의
    # 'YYYY년 N분기까지 준공 실적'. 입주물량은 예전에 JSON-LD dateModified 를 읽었는데(화면에 시점 문구가 없었다),
    # 전수 리뷰 #18(2026-09-30)로 두 지표 페이지의 dateModified 가 '내용이 바뀐 날(keep_dates·KST)'이 되어 데이터
    # 시점을 말하지 않는다 — 그대로 두면 본문이 처음 바뀌는 날부터 매일 오탐이다. 문구는 생성기 시험
    # (test_indicator_page_fixes.test_moveins_keeps_the_data_basis_on_screen)이 지킨다.
    try:
        jr = (stats.get('전세가율') or {}).get('dates', [None])[-1]
        h = urllib.request.urlopen(urllib.request.Request(
            SITE + '/jeonse-ratio/', headers=UA), timeout=SITE_TIMEOUT).read().decode('utf-8', 'replace')
        got_j = SZ.basis_month(h)       # '2026년 8월 기준'·옛 '2026.08 기준' 둘 다(백로그 36-1)
        if not got_j:
            out.append('/jeonse-ratio/에 시점 표기가 없다 — 페이지 구조가 바뀌었는지 확인')
            print('  전세가율  시점 표기 없음')
        elif jr and got_j != jr:
            out.append('/jeonse-ratio/가 %s인데 데이터는 %s' % (got_j, jr))
            print('  전세가율  %s (데이터 %s) — 어긋남' % (got_j, jr))
        elif not jr:
            # 데이터에 전세가율 달이 없으면 견줄 것이 없다 — '일치'라고 찍지 않는다(값이 빈 것은 check('전세가율')이 실패로 올린다).
            print('  전세가율  %s — 데이터에 달이 없어 대조하지 않음' % got_j)
        else:
            print('  전세가율  %s 일치' % got_j)
    except Exception as e:
        if _hard_http(e):
            out.append('/jeonse-ratio/ HTTP %d — 페이지가 배포에 없다' % e.code)
            print('  전세가율  HTTP %d — 배포에 없음' % e.code)
        else:
            FETCH_FAIL.append('파생 페이지(전세가율)')
            print('  전세가율  판정 못 함 — %s (새 IP로 재확인)' % str(e)[:60])

    try:
        o = adv.get('occupancy') or {}
        act = [r['p'] for r in (o.get('rows') or []) if not r.get('e')]
        want = None
        if act:
            m = re.match(r'^(\d{4})Q([1-4])$', act[-1])
            if m:
                want = MOVEINS_BASIS % (m.group(1), m.group(2))
        h = urllib.request.urlopen(urllib.request.Request(
            SITE + '/moveins/', headers=UA), timeout=SITE_TIMEOUT).read().decode('utf-8', 'replace')
        m = re.search(MOVEINS_BASIS_RE, h)
        if not m:
            out.append('/moveins/에 시점 표기(…분기까지 준공 실적)가 없다 — 페이지 구조가 바뀌었는지 확인')
            print('  입주물량  시점 표기 없음')
        elif not want:
            # 라이브 데이터에 준공 실적 분기가 없다(ADV.occupancy 가 비었거나 모양이 바뀌었다). 예전엔 이 갈래가 '일치'로
            # 통과했다 — occupancy 를 지키는 감시가 이 대조 하나뿐이라, 데이터가 비는 사고에서 감시가 스스로 꺼졌다
            # (2026-11-13 전수 리뷰).
            out.append('/moveins/ 를 대조할 수 없다 — 라이브 데이터(ADV.occupancy)에 준공 실적 분기가 없다')
            print('  입주물량  판정 못 함 — 데이터에 실적 분기 없음')
        elif m.group(0) != want:
            out.append('/moveins/가 %s인데 데이터는 %s' % (m.group(0), want))
            print('  입주물량  %s (데이터 %s) — 어긋남' % (m.group(0), want))
        else:
            print('  입주물량  %s 일치' % m.group(0))
    except Exception as e:
        if _hard_http(e):
            out.append('/moveins/ HTTP %d — 페이지가 배포에 없다' % e.code)
            print('  입주물량  HTTP %d — 배포에 없음' % e.code)
        else:
            FETCH_FAIL.append('파생 페이지(입주물량)')
            print('  입주물량  판정 못 함 — %s (새 IP로 재확인)' % str(e)[:60])
    return out


# 지역 행 찾기는 배치 함수 **그 자체**다(전수리뷰 A-7). 예전엔 여기 거울을 따로 적고 일치를 원문 문자열 포함으로만 봐서,
# 배치 쪽 한 벌만 바뀌어도 감시는 옛 규칙으로 '전부 집힘'을 찍었다. 규칙은 update_adv_data.rone_sido_key 에서 고친다.
_sido_lookup = U.rone_sido_key


# 지역 계층을 보는 표 둘. main()의 병렬 조회와 check_region_rows()가 같은 목록을 쓴다.
REGION_TABLES = (('주간 시세', U.RONE_TBL['maega'], 'WK'),
                 ('월간 시세', U.RONE_MONTHLY_TBL['maega'], 'MM'))


# 지역 목록 조회가 끊겼을 때(2026-10-03·04 감시 실패 — R-ONE 이 여러 쪽 조회를 응답 없이 끊었다. 대조는 전부 일치)
# 직렬로 다시 부르기 전 쉬는 초. 새 러너(새 IP)는 KOSIS 차단을 피하려는 장치라 R-ONE 끊김에는 소용이 없어, 같은 러너에서
# 간격을 두고 다시 부른다.
REGION_RETRY_WAITS = (10, 30)
# 감시 워크플로가 실행 사이에 이어 주는 상태 폴더(actions/cache). 있으면 지역 목록 조회 실패를 **첫날은 경고**로 두고
# **이틀 연속이면 실패**로 올린다(2026-10-06 대표 결정). 없으면(로컬·시험 기본) 예전처럼 곧바로 '못 봤다'(FETCH_FAIL)다.
REGION_STATE_ENV = 'WATCH_STATE_DIR'
REGION_STATE_FILE = 'region_fetch_fail.json'


# 같은 회차·다음 회차를 가르는 경과 시간(시간). 달력 날짜로 가르면 자정을 걸친다 — 감시는 예약 18:07 KST 에
# 실측 +0~10시간 늦게 시작해 KST 20시~다음 날 04시 사이에 돌고(2026-10 실측: 예약 실행 89회 중 37회가 자정 뒤),
# 같은 실행의 1차(23:50)와 재확인(00:10)이 '어제·오늘'로, 이웃 예약 실행(01:54 → 23:28)이 '같은 날'로 읽혔다
# (전수리뷰 F-2). 예약은 하루 한 번이라 이웃 회차 간격은 24±10시간(14~34시간)이다.
#   같은 실행 id → 그 결정을 따른다. 실행 id 가 다르거나 모르면 직전 실패와의 경과 시간으로:
#   REGION_SAME_ROUND_H(12) 안 → 같은 회차(수동 재실행)로 보고 그 결정을 따른다.
#   REGION_NEXT_ROUND_H(40) 안 → 이틀 연속(다음 예약 회차)이라 올린다. 그보다 길면 첫날로 본다.
REGION_SAME_ROUND_H = 12
REGION_NEXT_ROUND_H = 40


def region_fail_tolerated(now, state_dir, run_id=None):
    """이번 지역 목록 조회 실패를 경고로 둘 수 있나(True) — 아니면 실패로 올린다(False).

    now 는 UTC epoch 초, run_id 는 GITHUB_RUN_ID(없으면 None). 상태 파일은 마지막 실패의 시각·실행 id·그때의 결정이다.
    같은 실행이면(1차 뒤 재확인 잡) 같은 결정을 따른다 — 재확인이 경고를 실패로, 실패를 경고로 뒤집지 않게.
    다른 실행이면 경과 시간으로 같은 회차·다음 회차를 가른다(REGION_SAME_ROUND_H·REGION_NEXT_ROUND_H 주석).
    ⚠️ '조용히 통과' 분기가 아니다: 경고는 실행 화면 주석·잡 요약에 남고, 다음 회차도 끊기면 실패 메일이 간다.
    """
    path = os.path.join(state_dir, REGION_STATE_FILE)
    try:
        with open(path, encoding='utf-8') as f:
            prev = json.load(f)
        prev_ts = float(prev['ts'])
    except Exception:
        prev, prev_ts = None, None
    if prev is not None:
        gap_h = (now - prev_ts) / 3600.0
        same_run = run_id is not None and prev.get('run') == run_id
        if same_run or 0 <= gap_h < REGION_SAME_ROUND_H:
            return not prev.get('escalated')
        escalate = REGION_SAME_ROUND_H <= gap_h <= REGION_NEXT_ROUND_H
    else:
        escalate = False
    os.makedirs(state_dir, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'ts': now, 'run': run_id, 'escalated': escalate}, f)
    return not escalate


# 계열별 원천 조회 실패의 연속 기록(2026-11-13 대표 결정 '이틀 연속이면 메일'). 예전엔 주간 계열(핵심 계열)과 지역 목록만
# 실패로 올렸고, 월간·분기 계열은 반 넘게 못 보지 않는 한 '참고' 한 줄로 끝나 며칠째 끊겨도 아무도 몰랐다.
SERIES_STATE_FILE = 'series_fetch_fail.json'


def series_fail_escalated(labels, now, state_dir, run_id=None, today=None):
    """이번 회차에 재시도까지 원천을 못 본 계열(labels) 가운데 **이틀(이웃 예약 회차) 연속**인 이름들 → 실패로 올린다.

    회차 가르기는 지역 목록(region_fail_tolerated)과 같다: 같은 실행 id 이거나 12시간 안이면 같은 회차(그때의 결정을 따른다),
    12~40시간이면 다음 회차라 올린다, 그보다 길면 첫날로 본다. 이번에 받은 계열은 기록에서 빠진다(파일을 다시 쓴다).
    확인된 원천 정지(SOURCE_PAUSED, 기한 안)는 올리지 않는다 — 기한까지는 경고로만 둔다는 결정을 따른다.
    """
    path = os.path.join(state_dir, SERIES_STATE_FILE)
    try:
        with open(path, encoding='utf-8') as f:
            prev = json.load(f)
        if not isinstance(prev, dict):
            prev = {}
    except Exception:
        prev = {}
    out, keep = [], {}
    for label in labels:
        p = prev.get(label)
        rec = {'ts': now, 'run': run_id, 'escalated': False}
        try:
            gap_h = (now - float(p['ts'])) / 3600.0
        except Exception:
            gap_h = None
        if gap_h is not None:
            same_run = run_id is not None and p.get('run') == run_id
            if same_run or 0 <= gap_h < REGION_SAME_ROUND_H:
                rec = p
            else:
                rec['escalated'] = REGION_SAME_ROUND_H <= gap_h <= REGION_NEXT_ROUND_H
        keep[label] = rec
        if rec.get('escalated') and not paused_until(label, today):
            out.append(label)
    os.makedirs(state_dir, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(keep, f, ensure_ascii=False)
    return out


def region_fail_clear(state_dir):
    """지역 목록을 끝까지 받았으면 연속 실패 기록을 지운다."""
    try:
        os.remove(os.path.join(state_dir, REGION_STATE_FILE))
    except OSError:
        pass


def _region_names_retry(fetch, tbl, cycle, waits=None, direct=None, sleep=None):
    """미리 받아 둔 결과가 실패면 간격을 두고 직접 다시 부른다(REGION_RETRY_WAITS). 끝까지 실패면 마지막 예외를 던진다."""
    try:
        return fetch(tbl, cycle)
    except Exception as e:
        last = e
    for w in (REGION_RETRY_WAITS if waits is None else waits):
        (sleep or time.sleep)(w)
        try:
            return (direct or rone_region_names)(tbl, cycle)
        except Exception as e:
            last = e
    raise last


def check_region_rows(fetch=None, now=None, state_dir=None, retry=None, run_id=None):
    """원천 계층에서 **우리 지역을 실제로 집을 수 있는가**를 본다.

    왜 이걸 보는가(2026-08-26 리뷰):
    시세 계열의 진짜 실패 모드는 이름 충돌이 아니라 **결측**이다. R-ONE은 시도를
    상위 묶음 밑으로 옮기곤 하는데(2026-07에 '전남광주'가 새로 생겼다), 배치가
    그 경로를 못 찾으면 해당 지역이 통째로 None이 된다. 그런데 이 상태는
    **기존 검사를 전부 통과한다** — 시점은 최신이고(check '주간'), 시세는
    SUM_SERIES에 없어 합계 검사 대상이 아니며, 파생 페이지는 날짜만 본다.
    아무 경보 없이 광주 시세만 사라지는 것이다. 실제로 광주·전남이 이 경로로
    15개월 결측이었다(2026-08-07 감사).

    `fetch(tbl, cycle)`를 주면 원천 대신 그것을 부른다(main()이 병렬 조회 결과를 넘긴다).

    같이 보는 것 하나 더: 서울 구 추출은 계층 마지막 조각을 키로 쓰므로
    (`full.rsplit('>', 1)[-1]`) 같은 구 이름이 두 경로에 있으면 뒤엣것이 앞엣것을
    덮어 **한 구가 조용히 유실된다.** rsplit이 실제로 쓰이는 유일한 자리다.
    """
    fetch = fetch or rone_region_names     # main()은 병렬로 받아 둔 것을 넘긴다
    state_dir = os.environ.get(REGION_STATE_ENV) if state_dir is None else state_dir
    retry = retry or _region_names_retry
    fails, lost = [], []
    for label, tbl, cycle in REGION_TABLES:
        try:
            names = retry(fetch, tbl, cycle)
        except Exception as e:
            lost.append(label)
            print('  %-10s 지역 목록 조회 실패 (%s)' % (label, str(e)[:40]))
            continue

        # 통합 마디 없이 광주·전남 조각만 오는 회차는 배치가 가중평균으로 집는다(U.rone_sido_value) — 결측이 아니다
        missing = [z for z in U.WEEKLY_REGIONS if _sido_lookup(names, z) is None
                   and not (z == U._GJ_NEW and all(_sido_lookup(names, g) is not None for g in U._GJ_OLD))]
        if missing:
            fails.append('%s 지역 결측: %s — 원천 계층이 바뀌어 배치가 못 집는다'
                         % (label, ', '.join(missing)))

        # 서울 구: 마지막 조각이 겹치면 덮어쓰기로 유실된다.
        gu = {}
        for full in names:
            if full.startswith('서울>') and full.endswith('구'):
                gu.setdefault(full.rsplit('>', 1)[-1], []).append(full)
        dup = {k: v for k, v in gu.items() if len(v) > 1}
        if dup:
            for k, v in sorted(dup.items()):
                fails.append('%s 서울 구 이름 충돌: %r가 %d개 경로 — %s (덮어써서 유실)'
                             % (label, k, len(v), ', '.join(sorted(v))))

        state = '결측 %d · 구충돌 %d' % (len(missing), len(dup))
        print('  %-10s 행 %d개 · 지역 %d곳 %s · 서울구 %d개%s'
              % (label, len(names), len(U.WEEKLY_REGIONS),
                 '전부 집힘' if not missing else '결측 있음',
                 len(gu), '' if not (missing or dup) else '  실패 (%s)' % state))
    if lost:
        # 조회 실패는 '이상 없음'이 아니라 '못 봤다'다. 상태 폴더가 없으면 FETCH_FAIL(새 IP 재확인 → 실패)로,
        # 있으면 첫 회차는 경고, 이틀(이웃 예약 회차) 연속이면 FETCH_FAIL 로 올린다(region_fail_tolerated). SKIPPED 는 게이트 분자라 안 쓴다.
        if state_dir and region_fail_tolerated(time.time() if now is None else now, state_dir,
                                               run_id if run_id is not None else os.environ.get('GITHUB_RUN_ID')):
            WARN.append('지역 계층(%s) 목록 조회가 끊겨 이번 회차는 보지 못했다 — 다음 회차(내일)도 끊기면 실패로 올린다' % ', '.join(lost))
        else:
            FETCH_FAIL.extend('지역 계층(%s)' % label for label in lost)
    elif state_dir:
        region_fail_clear(state_dir)
    return fails


_COMPLETE_CACHE = {}


def rone_latest_complete(tbl, since=None, want_total=False):
    """R-ONE 월간표에서 **우리 시도가 모두 들어찬** 가장 최신 시점.

    want_total이면 (시점, 그 달 시도 합)을 돌려준다. 같은 조회를 두 번 하지
    않도록 결과를 캐시하므로, 값 대조를 붙여도 API 호출은 늘지 않는다.

    배치(_drop_incomplete)가 불완전한 달을 버리므로, 감시도 같은 기준으로 봐야
    한다. 기준이 갈리면 배치는 일부러 안 받고 감시는 그걸 뒤처짐이라 하는
    엇갈림이 생긴다(2026-09-11 실측: 미분양이 이 상태로 매일 빨개졌다).

    완비된 달이 하나도 없으면 그냥 최신 시점을 돌려준다 — 판정을 못 하게 되는
    것보다는 낫고, 그 경우는 뒤처짐으로 잡히는 게 맞다.
    """
    key = (tbl, since)
    if key in _COMPLETE_CACHE:
        t, total = _COMPLETE_CACHE[key]
        return (t, total) if want_total else t
    # 완비 기준(배치 _drop_incomplete 와 같은 기준)은 창 안의 행을 **다** 볼 때만 성립한다. 미분양은 달마다
    # ~246행이라, 보류 중(since 고정)에 원천이 앞서 나가면 창이 1000행을 넘는다 — 마지막 쪽만 읽으면
    # 미완비 최신 달의 꼬리만 남아 의도된 보류가 매일 결정론 red 가 된다(전수리뷰 #36).
    rows = _rone_rows(tbl, 'MM', since)
    want = set(U.SUPPLY_SIDO)   # 배치 _drop_incomplete·kosis_supply_latest 와 같은 정본 집합 — 식을 따로 적지 않는다
    by, vals = {}, {}
    for r in rows:
        t = (r.get('WRTTIME_IDTFR_ID') or '').strip()
        reg = U._supply_region(r.get('CLS_FULLNM'))
        if not (t and reg):
            continue
        # 숫자로 읽히는 값만 '있음'으로 센다 — 배치 _fetch_supply_one 은 float 이 실패한 지역('-' 등)을 빼고 그 달을 보류한다.
        # 예전엔 비어 있지 않으면 셌다: 원천이 한 지역을 '-'로 주면 배치는 보류, 감시는 완비로 읽어 뒤처짐 헛경보(전수리뷰 F overflow).
        try:
            v = float(r['DTA_VAL'])
        except (TypeError, ValueError, KeyError):
            continue
        by.setdefault(t, set()).add(reg)
        vals.setdefault(t, {})[reg] = v
    if not by:
        raise RuntimeError('시점 파싱 실패')
    # 원천이 아직 옛 이름(광주·전남)으로 주는 계열이 있다. 배치가 조회 뒤 접으므로 감시도 **같은 함수**
    # (U._fold_gj)로 접는다 — 원천 통합 행이 있으면 그 값, 없으면 두 조각이 다 있을 때만 합. 예전엔 여기
    # 인라인 규칙이 따로 있어, 통합 행과 두 조각이 함께 오면 배치는 통합 행을, 감시는 두 조각 합을 써서
    # 값 대조가 갈렸다(2026-09-26 데이터 감사 #7 잔여).
    full = []
    for t, regs in by.items():
        if not (want - set(U._fold_gj(dict.fromkeys(regs, 0)))):
            full.append(t)
    t = max(full) if full else max(by)
    # 시도 합. 원천이 '전국' 행을 주는 계열과 안 주는 계열이 섞여 있어, 양쪽에서
    # 같은 방식으로 셀 수 있는 시도 합으로 잰다.
    v = U._fold_gj(dict(vals.get(t) or {}))
    total_val = sum(x for r, x in v.items() if r in want)
    _COMPLETE_CACHE[key] = (t, total_val)
    return (t, total_val) if want_total else t


def kosis_supply_latest(cfg, since=None, want_total=False):
    """KOSIS 로 옮긴 공급 계열(미분양 — 2026-10-07)의 **우리 시도가 모두 들어찬** 가장 최신 시점(rone_latest_complete 의 짝).

    배치와 **같은 조회 함수**(U.fetch_supply)와 같은 접기(U._merge_gj)를 쓴다 — 기준이 갈리면 배치는 일부러 안 받고 감시는
    뒤처짐이라 하는 엇갈림이 생긴다(2026-09-11). since 는 캐시 키로만 쓴다(KOSIS 는 최근 몇 달을 바로 준다) — 값 대조
    (supply_value_fail)가 R-ONE 계열과 같은 키 모양으로 캐시를 읽는다. 완비된 달이 없으면 최신 달을 돌려준다.
    """
    key = (cfg['tbl'], since)
    if key in _COMPLETE_CACHE:
        t, total = _COMPLETE_CACHE[key]
        return (t, total) if want_total else t
    want = set(U.SUPPLY_SIDO)
    # 조회는 감시의 get_json(FETCH_TIMEOUT, 한 번)으로 한다 — 배치의 http_json(60초·3번·쉼)을 쓰면 원천이 막힌 날 이 한 계열이
    # 최악 3분 넘게 붙잡아 위 예산 산수가 깨진다(2026-10-07 리뷰). 재시도는 감시의 재시도 층(RETRYQ)이 맡는다.
    got = U._merge_gj(U.fetch_supply(cfg, want | set(U._GJ_OLD), 4, get=lambda url: get_json(url)))
    if not got:
        raise RuntimeError('시점 없음')
    full = [ym for ym, v in got.items() if not (want - set(v))]
    ym = max(full) if full else max(got)
    t = '%d%02d' % ym
    total_val = sum(x for r, x in got[ym].items() if r in want)
    _COMPLETE_CACHE[key] = (t, total_val)
    return (t, total_val) if want_total else t


def supply_latest_complete(cfg, since=None, want_total=False):
    """공급 계열 원천의 완비 최신 시점 — cfg['via'] 로 KOSIS·R-ONE 을 가른다(배치 U.fetch_supply 와 같은 갈래)."""
    if cfg.get('via') == 'kosis':
        return kosis_supply_latest(cfg, since, want_total)
    return rone_latest_complete(cfg['tbl'], since, want_total)


def check_supply_value(label, D, tbl, since):
    """시점이 같아도 값이 같은가. 갱신이 멈춘 것을 시점만으로는 못 잡는다.

    2026-09-08~12 실사고: 배치의 완비 기준이 원천에 없는 이름을 요구해 받은 달을
    **전부** 버렸다. 저장분은 멈춘 채 남았고 원천도 새 달을 내지 않아 시점은 계속
    같았다 — 감시가 닷새 내내 초록이었다. 시점이 같을 때 그 달의 시도 합을 견주면
    그 사이 들어왔어야 할 소급 정정까지 함께 드러난다.

    시점이 다르면 여기서는 아무 말도 하지 않는다. 그건 위의 나이 검사 몫이다.
    """
    cfg = next((c for c in U.SUPPLY_CONF.values() if c['tbl'] == tbl), {'tbl': tbl})
    try:
        src_t, src_total = supply_latest_complete(cfg, since, want_total=True)
    except Exception:
        return None          # 조회 실패는 위의 check()가 이미 분류했다
    dates = D.get('dates') or []
    tag = None
    for d in dates:
        if digits(d)[:6] == digits(src_t)[:6]:
            tag = d
            break
    if tag is None or not src_total:
        return None
    i = dates.index(tag)
    sido = [r for r in U.SUPPLY_SIDO]
    mine = 0.0
    for r in sido:
        ser = D['series'].get(r) or []
        if i < len(ser) and ser[i] is not None:
            mine += ser[i]
    if round(mine) == round(src_total):
        print('  %-12s %-12s 값 일치 (시도합 %s)'
              % (label + ' 값', tag, format(int(mine), ',')))
        return None
    print('  %-12s %-12s 원천 %s / 라이브 %s  실패'
          % (label + ' 값', tag, format(int(src_total), ','), format(int(mine), ',')))
    return ('%s 값(%s 시도합 라이브 %s ≠ 원천 %s) — 시점은 같은데 값이 다르다. '
            '갱신이 멈췄거나 소급 정정을 못 받았다'
            % (label, tag, format(int(mine), ','), format(int(src_total), ',')))


def supply_value_fail(label, D, tbl, since):
    """main()이 쓰는 값 대조의 입구. 실패 문자열 또는 None.

    main 안에 두면 원천을 스무 번 부르지 않고는 시험할 수 없어서 떼어 냈다. 호출하는 쪽은
    **참일 때만** fails 에 넣는다(통과 None 을 넣으면 개수 게이트의 분모가 부푼다).
    나이 검사 조회가 실패해 캐시가 비어 있으면 원천을 다시 부르지 않고 넘어간다.
    """
    if not D or (tbl, since) not in _COMPLETE_CACHE:
        return None
    return check_supply_value(label, D, tbl, since)


# 지역 계층 조회의 기간 창(개월). 주간은 지난달 1일부터(4~9주 · 2쪽 안팎), 월간은 석 달 전부터(3~4달 · 1쪽).
# 창은 **최신 시점을 온전히 담기만** 하면 된다 — 이름은 최신 시점 행에서만 뽑는다.
REGION_WINDOW = {'WK': 1, 'MM': 3}


def _region_since(cycle):
    """지역 계층 조회의 START_WRTTIME — 배치와 같은 함수(U._rone_since)로 만든다."""
    return U._rone_since(cycle, REGION_WINDOW[cycle])


def rone_region_names(tbl, cycle):
    """R-ONE 표의 지역 계층 이름 집합 — **최신 한 시점**의 행만.

    배치(fetch_weekly_rone 의 sido()·seoul_gu())는 한 시점씩 집는다. 감시도 같은 대상을 봐야 한다
    (전수리뷰 #35). 예전엔 마지막 쪽 하나의 모든 행을 시점 구분 없이 모아 (a) 최신 시점에서만 이름이
    바뀌면 앞 시점의 옛 이름이 결측을 가렸고, (b) 서울 중간 계층이 바뀌면 옛 경로·새 경로가 한데 섞여
    구 충돌 오탐을 냈고, (c) 쪽 경계가 최신 시점을 자르면 앞 행(전국·수도권…)이 빠져 결측 오탐을 냈다.
    """
    by = {}
    for r in _rone_rows(tbl, cycle, _region_since(cycle)):
        t = _rone_time(r, cycle)
        nm = (r.get('CLS_FULLNM') or '').strip()
        if t and nm:
            by.setdefault(t, set()).add(nm)
    if not by:
        raise RuntimeError('지역 행 없음')
    return by[max(by)]


def check_age(label, stamp, grace, what='마지막 수집'):
    """수집 시점 도장(YYYY-MM-DD)이 grace일보다 오래됐으면 실패 사유를 반환.

    원천 대조(check)와 달리 '언제 마지막으로 받아왔나'만 본다 — 원천에 '최신 시점'
    질의가 없거나, 있어도 일일 쿼터를 감시가 축내면 안 되는 소스에 쓴다.
    what 은 도장이 무엇인지다 — 시도 지표는 수집 날이 아니라 판정 기준 분기의 끝날이다(전수리뷰 F overflow).
    """
    if not stamp:
        return '%s: 수집 시점 도장이 없음' % label
    age = age_days(stamp)
    if age is None:
        return '%s: 수집 시점 해석 불가(%s)' % (label, stamp)
    if age > grace:
        print('  %-12s %-12s %s일  실패 (grace %d일)' % (label, stamp, age, grace))
        return '%s(%s %s, 경과 %s일 > %d일)' % (label, what, stamp, age, grace)
    print('  %-12s %-12s %s일' % (label, stamp, age))
    return None


def rone_latest(tbl, cycle, since=None):
    """R-ONE은 과거부터 페이징된다 — 마지막 페이지가 최신이다.

    ⚠️ since(START_WRTTIME)를 주면 서버측에서 기간을 잘라 받는다. 큰 표는 마지막
    페이지 번호가 깊어지고(미분양 55,987행=56쪽), R-ONE이 그 요청을 간헐적으로
    응답 없이 끊는다 — 2026-08-11·14 감시가 미분양에서 실제로 이걸로 실패했다
    (브라우저 UA를 쓰는 배치도 같은 오류로 실패해, UA나 재시도 문제가 아니다).
    감시는 '원천이 우리보다 최신인가'만 보므로 **우리 시점을 하한**으로 잡으면
    된다 — 더 최신이면 반드시 창 안에 들어오니 탐지 능력은 그대로다.
    """
    base = ('https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do'
            '?KEY=%s&Type=json&STATBL_ID=%s&DTACYCLE_CD=%s'
            % (os.environ.get('RONE_API_KEY', ''), tbl, cycle))
    if since:
        base += '&START_WRTTIME=%s' % since
    # 쪽마다 _rone_get(3회·쉼) — 지역 계층·공급 조회와 같다(전수리뷰 F-4: 예전엔 get_json 한 번이라 깊은 쪽 끊김이 그대로
    # 핵심 계열 '주간' 미검증·재확인으로 갔다).
    head = _rone_get(base + '&pIndex=1&pSize=1')
    total = None
    for blk in head.get('SttsApiTblData', []):
        for h in blk.get('head', []) or []:
            if 'list_total_count' in h:
                total = h['list_total_count']
    if not total and since:
        # 창이 통째로 비면 {'RESULT':{'CODE':'INFO-200'}}가 온다. 여기서 예외를
        # 던지면 '원천 조회 실패'로 읽혀 오경보가 된다 — 필터를 풀고 다시 본다.
        print('  (%s START_WRTTIME=%s 구간이 비어 전량 조회로 되돌림)' % (tbl, since))
        return rone_latest(tbl, cycle)
    if not total:
        raise RuntimeError('list_total_count 없음')
    rows = []
    for blk in _rone_get(base + '&pIndex=%d&pSize=1000' % (-(-total // 1000))).get('SttsApiTblData', []):
        if 'row' in blk:
            rows = blk['row']
    if cycle == 'WK':
        vals = [(r.get('WRTTIME_DESC') or '').strip() for r in rows]
        vals = [v for v in vals if len(v) == 10]
    else:
        vals = [str(r.get('WRTTIME_IDTFR_ID') or '') for r in rows]
        vals = [v for v in vals if len(v) == 6 and v.isdigit()]
    if not vals:
        raise RuntimeError('시점 파싱 실패')
    return max(vals)


# 원천 조회 인자 중 배치(update_adv_data)가 표 설정 상수 없이 **호출 자리에 문자로** 적어 둔 것들.
# 감시는 여기 한 곳에 모으고, 배치가 실제로 부르는 인자와 같은지는 test_freshness_sources 가 배치 함수를
# 가짜 원천으로 돌려 본다(전수리뷰 #40·#109). 배치가 계열을 바꾸면 그 시험이 빨개진다 — 이 값을 함께 바꿀 것.
RATE_ECOS = ('721Y001', 'M', '2010000')          # CD(91일) — update_rate
SIZE_KOSIS = ('408', {'objL1': '01'})             # 규모별 — update_size(네 표 U.SIZE_TBLS 모두 같은 인자)
# 규모별은 표 넷(매매 B014·전세 B015·월세 B005·전환율 N0009)을 **표마다** 원천과 견주고, 우리 최신은 그 지표에 값이 있는 마지막 달
# (update_adv_data.size_last)이다(전수리뷰 A-2). 예전엔 매매 표 하나만 조회하고 우리 최신을 축 끝(dates[-1] — 네 표 시점의 합집합)
# 으로 읽어, 전환율 하나가 앞서 나가자 매매·전세·월세가 석 달째 멈춘 것을 감시도 나이 상한도 못 봤다.
SIZE_LABEL = '규모별 %s'
BUBBLE_KOSIS = ('408', 'DT_30404_N0010')          # 전월세전환율 — fetch_bubble
BUBBLE_ECOS = ('121Y006', 'M', 'BECBLA0302')      # 주담대 신규취급 금리 — fetch_bubble


def size_checks(D, pre):
    """규모별(STATS['규모별'] = D) 표 넷을 표마다 원천과 견준 check 결과 목록(표 순서 — fails 에 넣을 항목 넷).

    우리 최신은 축 끝(dates[-1])이 아니라 그 지표에 값이 있는 마지막 달(update_adv_data.size_last)이다 — 축은 네 표 시점의
    합집합이라 전환율 하나가 앞서 나가면 매매·전세·월세의 정지가 가려졌다(전수리뷰 A-2). pre 는 source_jobs 의 받아 둔 조회."""
    last = U.size_last(D)
    return [check(SIZE_LABEL % name, last.get(name), pre[('규모별', name)], GRACE_BASIC, max_age=MAX_AGE_BASIC)
            for name, _, _ in U.SIZE_TBLS]


def kosis_latest(org, tbl, objn, prd, extra=None):
    p = {'method': 'getList', 'apiKey': os.environ.get('KOSIS_API_KEY', ''),
         'format': 'json', 'jsonVD': 'Y', 'orgId': org, 'tblId': tbl,
         'itmId': 'ALL', 'prdSe': prd, 'newEstPrdCnt': '1'}
    for i in range(1, objn + 1):
        p['objL%d' % i] = 'ALL'
    p.update(extra or {})
    d = get_json('https://kosis.kr/openapi/Param/statisticsParameterData.do?'
                 + urllib.parse.urlencode(p))
    if isinstance(d, dict) and d.get('err'):
        raise RuntimeError('KOSIS err %s' % d.get('err'))
    prds = sorted({r.get('PRD_DE') for r in d if r.get('PRD_DE')})
    if not prds:
        raise RuntimeError('시점 없음')
    return prds[-1]


def ecos_url(code, start, end):
    """ECOS StatisticSearch 주소 — code 는 (통계표, 주기, 항목)."""
    stat, cycle, item = code
    return ('https://ecos.bok.or.kr/api/StatisticSearch/%s/json/kr/1/50/%s/%s/%s/%s/%s'
            % (os.environ.get('ECOS_API_KEY', ''), stat, cycle, start, end, item))


def ecos_latest(code=None):
    """한국은행 ECOS 월 계열의 최신 시점(기본은 CD금리 RATE_ECOS). 최근 1년만 받아 본다."""
    url = ecos_url(code or RATE_ECOS, '%d%02d' % (TODAY.year - 1, TODAY.month),
                   '%d%02d' % (TODAY.year, TODAY.month))
    rows = (get_json(url).get('StatisticSearch') or {}).get('row') or []
    times = [str(r.get('TIME') or '') for r in rows]
    times = [t for t in times if len(t) == 6 and t.isdigit()]
    if not times:
        raise RuntimeError('시점 없음')
    return max(times)


def bubble_conv_latest():
    """전월세전환율(KOSIS 408/DT_30404_N0010)의 **배치가 쓸 수 있는** 가장 최신 달(YYYYMM).

    배치 fetch_bubble 과 같은 조회(아파트·시도, 최근 3개월)를 **배치의 함수 그대로** 읽는다 — 응답 해석은
    U.bubble_conv_by_prd(시군구 동명 행은 짧은 코드, 광주·전남은 두 조각이 다 있거나 통합 행일 때만 전남광주),
    완비 판정은 U.bubble_full_months(모델 지역 전부). 예전엔 옛 배치 규칙('10곳 이상', 한 조각만 와도 전남광주)을
    여기 따로 적어, 원천이 최신 달을 일부 지역만 낸 회차에 배치는 그 달을 보류하는데 감시는 원천 최신으로 읽고
    매일 뒤처짐 경보를 냈다(전수 리뷰 통합 검토).
    """
    org, tbl = BUBBLE_KOSIS
    p = {'method': 'getList', 'apiKey': os.environ.get('KOSIS_API_KEY', ''),
         'format': 'json', 'jsonVD': 'Y', 'orgId': org, 'tblId': tbl, 'itmId': 'ALL',
         'objL1': 'ALL', 'objL2': 'ALL', 'prdSe': 'M', 'newEstPrdCnt': '3'}
    d = get_json('https://kosis.kr/openapi/Param/statisticsParameterData.do?'
                 + urllib.parse.urlencode(p))
    if isinstance(d, dict) and d.get('err'):
        raise RuntimeError('KOSIS err %s' % d.get('err'))
    full = U.bubble_full_months(U.bubble_conv_by_prd(d or []))
    if not full:
        raise RuntimeError('전월세전환율 완비 달 없음')
    return full[-1]


def digits(s):
    return re.sub(r'\D', '', str(s))


def age_days(period):
    """'20260727'/'202606'/'2026' → 그 시점 시작일로부터의 경과일."""
    n = digits(period)
    try:
        if len(n) >= 8:
            d = datetime.date(int(n[:4]), int(n[4:6]), int(n[6:8]))
        elif len(n) == 6:
            d = datetime.date(int(n[:4]), int(n[4:6]), 1)
        elif len(n) == 4:
            d = datetime.date(int(n), 1, 1)
        else:
            return None
    except ValueError:
        return None
    return (TODAY - d).days


def period_end(period):
    """'20260727'/'202606'/'2026' → 그 시점이 끝나는 날(주간=그 조사기준일, 월=말일, 연=12월 31일). 못 읽으면 None."""
    n = digits(period)
    try:
        if len(n) >= 8:
            return datetime.date(int(n[:4]), int(n[4:6]), int(n[6:8]))
        if len(n) == 6:
            y, m = int(n[:4]), int(n[4:6])
            datetime.date(y, m, 1)              # 달이 1~12 인지 확인(아니면 ValueError)
            nxt = datetime.date(y + (m == 12), m % 12 + 1, 1)
            return nxt - datetime.timedelta(days=1)
        if len(n) == 4:
            return datetime.date(int(n), 12, 31)
    except ValueError:
        return None
    return None


def too_old(label, ours, max_age):
    """우리 최신 시점이 끝난 지 max_age 일을 넘었으면 실패 사유(MAX_AGE_* 주석). 원천과 같은 시점이어도 실패다 —
    원천 표가 멈춘 것을 잡는 장치라서다. max_age 가 None 이면 보지 않는다."""
    if max_age is None or not ours:
        return None
    end = period_end(ours)
    if end is None:
        return '%s: 최신 시점 해석 불가(%s) — 나이 상한을 잴 수 없다' % (label, ours)
    age = (TODAY - end).days
    if age <= max_age:
        return None
    print('  %-12s %-12s 끝난 지 %d일  실패 (상한 %d일)' % (label, ours, age, max_age))
    return ('%s: 최신 시점 %s 이(가) 끝난 지 %d일 — 상한 %d일 초과(원천 표가 멈췄거나 배치가 새 시점을 못 받는다)'
            % (label, ours, age, max_age))


# 원천 표가 멈춘 것을 사람이 이미 확인한 계열 → (확인한 날, 다시 볼 날, 사유). 다시 볼 날까지는 '원천과 같은 시점에
# 멈춘 채 나이 상한을 넘음'을 실패가 아니라 경고(WARN)로 둔다 — 같은 원천 정지로 매일 경보 메일이 가지 않게
# (2026-11-10 대표 결정 '연말까지 경고로'). 원천이 새 달을 내는데 우리가 못 받으면(behind) 그대로 실패고, 원천 조회가
# 실패해 원천 시점을 모르는 회차도 그대로 실패다. 다시 볼 날이 지나면 저절로 실패로 돌아간다 — 그날까지 원천이
# 살아나지 않으면 판정 단위·원천을 바꿀지 사람이 정한다(R-ONE 규모별 표로 옮기기 — 키가 있는 세션 몫).
SOURCE_PAUSED = {
    # ⚠️ 멎은 것은 **가격지수 계열 셋**(B014 매매·B015 전세·B005 월세)이지 묶음 전체가 아니다. 같은
    #    「전국주택가격동향조사」의 전환율(N0009)은 2026.09 까지 있고 2026-11-19 에 갱신됐다. 그래서 이
    #    정지를 '묶음이 멎었다'로 읽으면 안 된다 — 되살아났는지 볼 때 전환율만 보고 풀었다가는 가격지수가
    #    빈 채로 지나간다(2026-11-27 KOSIS 화면 재확인: 가격지수 셋은 여전히 2026.06·갱신일 2026-07-30).
    '규모별 %s' % n: ('2026-11-10', '2026-12-31',
                    'KOSIS 전국주택가격동향(기준월 2026.01)의 가격지수 계열(B014·B015·B005)이 2026.06 에서 '
                    '멈춤(자료갱신일 2026-07-30, 2026-11-27 재확인). 같은 묶음의 전환율 N0009 는 2026.09 까지 정상')
    for n in ('매매', '전세', '월세')
}


def paused_until(label, today=None):
    """label 이 확인된 원천 정지 기간 안이면 그 사유, 아니면 None."""
    p = SOURCE_PAUSED.get(label)
    if not p:
        return None
    try:
        until = datetime.date.fromisoformat(p[1])
    except ValueError:
        return None
    return p[2] if (today or TODAY) <= until else None


def check(label, ours, getter, grace, _retry=True, max_age=None):
    """원천이 더 최신이고 grace를 넘겨 뒤처졌으면 실패 사유를 반환.

    max_age(일)를 주면 원천과 같은 시점이어도 우리 최신 시점이 끝난 지 그보다 오래면 실패다(too_old, MAX_AGE_*).
    상한은 계열당 한 번만 판정한다 — 1차 조회가 실패해 재시도 큐로 넘긴 계열은 재시도 쪽(이 함수를 _retry=False 로
    다시 부른다)에서 본다. 그래야 계열당 fails 항목이 하나로 남아 개수 게이트의 분모가 부풀지 않는다.
    """
    if not ours:
        return '%s: 라이브 값이 비어 있음' % label
    try:
        src = getter()
    except Exception as e:
        if _retry:
            # 바로 '건너뜀'으로 확정하지 않는다 — 2026-08-12 원천(KOSIS·R-ONE)
            # 광역 타임아웃 때 잡 2개(=IP 2개)가 다 죽어 오경보가 났다. 실패분을
            # 모아 한 텀 쉬고 retry_failed()가 다시 본다. 그래도 실패하면 그때
            # SKIPPED에 들어가 아래 게이트가 잡는다.
            # 미리 받아 둔 결과(_Fetched)가 아니라 원래 getter를 넣는다 — 재시도는 새로 불러야 한다.
            RETRYQ.append((label, ours, getattr(getter, 'fresh', getter), grace, max_age))
            print('  %-12s %-12s 원천 조회 실패 (%s) — 막판에 재시도'
                  % (label, ours, str(e)[:40]))
            return None
        # 재시도까지 실패 — 한둘은 넘기고, 대량 건너뜀만 아래에서 잡는다.
        SKIPPED.append(label)
        print('  %-12s %-12s 원천 조회 건너뜀 (%s)' % (label, ours, str(e)[:40]))
        # 원천을 못 봐도 우리 값의 나이는 잴 수 있다 — 상한을 넘었으면 그것만으로 실패다.
        return too_old(label, ours, max_age)
    o, s = digits(ours), digits(src)
    age = age_days(ours)
    behind = len(o) == len(s) and s > o
    mark = ''
    if behind:
        mark = '  ← 원천 %s' % src
        if grace is None or (age is not None and age > grace):
            print('  %-12s %-12s %s일%s  실패' % (label, ours, age, mark))
            return '%s(라이브 %s < 원천 %s, 경과 %s일)' % (label, ours, src, age)
        mark += ' (발표 직후 가능 — grace %d일 내)' % grace
    print('  %-12s %-12s %s일%s' % (label, ours, age, mark))
    old = too_old(label, ours, max_age)
    why = paused_until(label) if (old and not behind) else None
    if why:
        WARN.append('%s — 확인된 원천 정지(%s, %s까지 경고로만): %s'
                    % (old, why, SOURCE_PAUSED[label][1], label))
        return None
    return old


def retry_failed(fails, wait=None):
    """1차에서 원천 조회에 실패한 계열만 한 텀 쉬고 다시 대조한다.

    잡 단위 재시도(새 IP)는 KOSIS의 IP 차단용이고, 이건 **원천 자체가 잠깐
    죽는** 경우용이다(2026-08-12: 양쪽 IP 모두 타임아웃 → 다음 날 자연 회복).
    판정 게이트를 무디게 하는 게 아니다 — 재시도까지 실패하면 SKIPPED에 들어가
    기존 게이트가 그대로 잡고, 성공하면 뒤처짐 검사도 그대로 받는다.
    """
    global FETCH_TIMEOUT
    if not RETRYQ:
        return
    w = RETRY_WAIT if wait is None else wait
    print('')
    print('[재시도 — 원천 조회 실패 %d계열, %d초 쉬고 다시]' % (len(RETRYQ), w))
    time.sleep(w)
    FETCH_TIMEOUT = 20
    # 재시도도 1차와 같이 병렬로 받아 두고 판정은 순서대로 한다(백로그 25).
    items = list(RETRYQ)
    got = prefetch([g for _, _, g, _, _ in items])
    for (label, ours, _, grace, max_age), getter in zip(items, got):
        # ⚠️ 뒤처짐(진짜 사유)만 fails에 넣는다. None까지 넣으면 계열당 항목이
        # 두 개가 되어 'SKIPPED×2 > len(fails)' 게이트의 분모가 부풀고, 지속
        # 광역 장애(14/18)가 28>32 거짓으로 **OK를 찍는다** — 감시가 켜진 채
        # 아무것도 안 보는 상태다(2026-08-13 리뷰에서 재현·확정한 회귀).
        r = check(label, ours, getter, grace, _retry=False, max_age=max_age)
        if r:
            fails.append(r)
    del RETRYQ[:]


EXIT_RETRYABLE = 1      # 조회가 한 군데라도 실패했다 — 새 IP로 다시 볼 가치가 있다
EXIT_DETERMINISTIC = 2  # 네트워크는 멀쩡했다 — 다시 봐도 답이 같다


def _verdict_exit():
    """실패를 '다시 볼 값어치가 있는가'로 갈라 종료 코드를 정한다.

    왜: watchdog.yml은 1차(freshness)를 '의심'으로만 쓰고 판정을 recheck에
    넘긴다 — 새 러너=새 IP라 KOSIS IP 차단을 걸러내려는 설계다. 그런데 실패가
    **순수 뒤처짐**(조회는 다 성공했고 우리 데이터가 늦은 것)일 때는 IP와
    아무 상관이 없다. 그 경우 recheck는 결정론적인 답을 확인하려고 21회 호출과
    최대 30분을 다시 쓴다. 장애 밤에는 두 층이 곱해져 84회가 된다.

    ⚠️ 안전 방향: **애매하면 EXIT_RETRYABLE**이다. 잘못 분류해도 양쪽 다
    빨간불은 뜬다(재시도로 잘못 보내면 오늘과 똑같고, 결정론으로 잘못 보내면
    즉시 red다) — 어느 쪽도 감시가 조용해지지 않는다. 이 성질이 이 변경의
    전제이므로, 여기에 '조용히 통과' 분기를 추가하지 말 것.
    """
    trouble = list(SKIPPED) + list(FETCH_FAIL)
    if trouble:
        print('VERDICT=retry  (조회 실패 %d건: %s — 새 IP로 재확인할 값어치가 있다)'
              % (len(trouble), ', '.join(trouble[:6])))
        sys.exit(EXIT_RETRYABLE)
    print('VERDICT=final  (조회는 전부 성공 — 데이터 자체의 문제라 재확인해도 답이 같다)')
    sys.exit(EXIT_DETERMINISTIC)


def _supply_since(last):
    """공급 계열(분양·미분양) 원천 조회의 하한 — 우리 시점 한 달 전.

    원천이 더 최신이면 반드시 이 창에 들어온다. 값이 이상하면(파싱 실패) None을
    돌려 예전처럼 전량을 훑는다. 병렬 조회와 값 대조가 같은 창을 봐야 캐시가 맞으므로
    한 곳에서 계산한다.
    """
    if not (last and len(digits(last)) >= 6):
        return None
    since = digits(last)[:6]
    y, m = int(since[:4]), int(since[4:6]) - 1
    if m <= 0:
        y, m = y - 1, 12
    return '%04d%02d' % (y, m)


def weekly_max_age(p, holidays=()):
    """주간의 나이 상한 — MAX_AGE_WEEKLY 에, 다음 발표 주에 공휴일이 끼면(weekly_release.status 의 hedge) 한 주를 더한다.
    원천이 연휴 주에 조사를 거르면 다음 발표가 한 주 늦게 오기 때문이다(MAX_AGE_* 주석). 상한이 꺼져 있으면 None."""
    if MAX_AGE_WEEKLY is None or not p:
        return MAX_AGE_WEEKLY
    try:
        hedge = WR.status(p, holidays=holidays or ())['hedge']
    except (ValueError, TypeError):
        hedge = False      # p 를 못 읽으면 too_old 가 '해석 불가'로 실패시킨다
    return MAX_AGE_WEEKLY + (WR.WEEK if hedge else 0)


def _price_since(p, cycle):
    """주간·월간 시세 원천 조회의 하한(START_WRTTIME) — 우리 최신 시점의 전달(주간은 그달 1일 'YYYYMM01', 월간 'YYYYMM').

    원천이 우리보다 최신이면 반드시 이 창에 들어온다(rone_latest 독스트링). 창이 없으면 R-ONE 은 과거부터 쪽을 나눠 주간 매매가
    170쪽 안팎의 깊은 쪽을 읽게 되고, 그 요청을 간헐적으로 응답 없이 끊는다(2026-08-15 실측 — 배치는 이미 창을 쓴다, 전수리뷰 F-4).
    우리 시점을 못 읽으면 None(예전처럼 전량).
    """
    since = _supply_since(p)
    if not since:
        return None
    return since + ('01' if cycle == 'WK' else '')


def source_jobs(stats, adv=None):
    """원천 대조에 쓸 조회를 **main()이 판정하는 순서대로** 모은다 — {키: getter}.

    main()은 이것을 prefetch()로 한꺼번에 병렬로 받은 뒤 예전처럼 한 줄씩 판정한다.
    getter는 모듈 함수(rone_latest 등)를 **부를 때** 찾으므로 시험의 monkeypatch가 먹는다.
    여기 없는 원천 조회를 main()에 새로 넣으면 그 조회만 직렬로 돈다 — 새 계열은 여기에도 넣을 것.
    """
    jobs = {}
    adv = adv or {}
    wk = ((adv.get('weekly') or {}).get('rows') or [{}])[-1].get('p')
    mo = ((adv.get('monthly') or {}).get('rows') or [{}])[-1].get('p')
    jobs['주간'] = lambda s=_price_since(wk, 'WK'): rone_latest(U.RONE_TBL['maega'], 'WK', s)
    jobs['월간'] = lambda s=_price_since(mo, 'MM'): rone_latest(U.RONE_MONTHLY_TBL['maega'], 'MM', s)
    for name, cfg in sorted(U.BASIC_CONF.items()):
        jobs[('basic', name)] = lambda c=cfg: kosis_latest(c['org'], c['tbl'], c['objn'], 'M')
    if '규모별' in stats:
        for name, tbl, _ in U.SIZE_TBLS:
            jobs[('규모별', name)] = lambda t=tbl: kosis_latest(SIZE_KOSIS[0], t, 3, 'M', SIZE_KOSIS[1])
    for name, cfg in sorted(U.SUPPLY_CONF.items()):
        last = ((stats.get(name) or {}).get('dates') or [None])[-1]
        jobs[('supply', name)] = (lambda c=cfg, sc=_supply_since(last):
                                  supply_latest_complete(c, sc))
    jobs['금리'] = lambda: ecos_latest()
    jobs[('bubble', '전환율')] = lambda: bubble_conv_latest()
    jobs[('bubble', '주담대')] = lambda: ecos_latest(BUBBLE_ECOS)
    for name, cfg in sorted(U.ANNUAL_CONF.items()):
        jobs[('annual', name)] = lambda c=cfg: kosis_latest(c['org'], c['tbl'], c['objn'], 'Y')
    for _, tbl, cycle in REGION_TABLES:
        jobs[('지역', tbl, cycle)] = lambda t=tbl, c=cycle: rone_region_names(t, c)
    return jobs


def main():
    del WARN[:]   # 시험이 main() 을 여러 번 부른다 — 앞 회차의 알림이 섞이지 않게
    # 키가 비면 모든 원천 조회가 '건너뜀'이 되어 감시가 조용히 통과한다.
    # 감시자가 무력해진 것을 감시할 사람은 없으니 여기서 바로 실패시킨다.
    missing = [k for k in ('KOSIS_API_KEY', 'RONE_API_KEY', 'ECOS_API_KEY')
               if not os.environ.get(k)]
    if missing:
        print('FAIL: %s 없음 — 원천 대조를 할 수 없습니다 (시크릿 확인)' % ', '.join(missing))
        # 시크릿은 두 잡이 같은 저장소 것을 읽으므로 새 IP로 다시 봐도 똑같이 없다.
        print('VERDICT=final  (시크릿 부재는 재확인 대상이 아니다)')
        sys.exit(EXIT_DETERMINISTIC)

    adv, stats = live_adv_stats()
    # 원천 조회는 여기서 한꺼번에 병렬로 받는다(백로그 25). 아래 판정은 받아 둔 결과로
    # 예전과 같은 순서·같은 분기로 한 줄씩 한다 — 조회 실패도 check()가 그대로 분류한다.
    jobs = source_jobs(stats, adv)
    pre = dict(zip(jobs, prefetch(jobs.values())))
    fails = []
    print('[시세 — 원천 R-ONE]')
    wk = ((adv.get('weekly') or {}).get('rows') or [{}])[-1].get('p')
    fails.append(check('주간', wk, pre['주간'], GRACE_WEEKLY, max_age=weekly_max_age(wk, adv.get('holidays'))))
    # 공유 카드는 라이브 데이터와 같은 주차여야 한다. 원천이 아니라 **라이브 주간**과
    # 대조하는 게 핵심 — 배치가 데이터를 못 받은 날은 위 '주간' 검사가 이미 잡고,
    # 여기서 보려는 건 '데이터는 새 주차인데 카드만 안 만들어진' 상태다.
    try:
        cb = live_card_basis()
        if cb is None:
            print('  공유카드: 기준일 메타 없음 — 옛 카드가 배포돼 있거나 생성기가 낡음')
            fails.append('공유카드: 기준일 메타가 없다(생성 스텝이 죽었는지 확인)')
        elif wk and cb != wk:
            print('  공유카드: %s (라이브 주간 %s) — 뒤처짐' % (cb, wk))
            fails.append('공유카드가 %s에 멈춤 — 라이브 주간은 %s (og:image가 옛 주차)' % (cb, wk))
        else:
            print('  공유카드: %s — 라이브 주간과 일치' % cb)
    except Exception as e:
        if _hard_http(e):
            # 카드 파일이 없다 — '신호 없이 옛(또는 없는) 카드'를 막으려고 둔 감시다(전수리뷰 #38).
            print('  공유카드: HTTP %d — 배포에 없음' % e.code)
            fails.append('공유카드 HTTP %d — share/weekly-map.png 가 배포에 없다' % e.code)
        else:
            FETCH_FAIL.append('공유카드')
            print('  공유카드: 조회 실패(%s) — 이번 회차 판정 못 함 (새 IP로 재확인)' % str(e)[:50])

    mo = ((adv.get('monthly') or {}).get('rows') or [{}])[-1].get('p')
    fails.append(check('월간', mo, pre['월간'], GRACE_MONTHLY, max_age=MAX_AGE_MONTHLY))

    print('[기본통계 — 원천 KOSIS]')
    for name, cfg in sorted(U.BASIC_CONF.items()):
        D = stats.get(name) or {}
        last = (D.get('dates') or [None])[-1]
        fails.append(check(name, last, pre[('basic', name)], GRACE_BASIC, max_age=MAX_AGE_BASIC))
    # 지연 로드로 뺀 계열은 split_data.LAZY_STATS가 정본이다. 목록을 여기 손으로
    # 옮겨 적으면 거기 계열이 하나 늘 때 감시만 조용히 뒤처진다 — '규모별'이
    # data-size.json으로 빠졌을 때 실제로 그렇게 감시가 꺼져 있었다(2026-08-04).
    # 라이브에 있어야 할 계열이 사라진 것 자체가 실패다. 조회 실패로 못 받은
    # 경우는 위 live_adv_stats가 SKIPPED에 남겨 뒀다.
    for fname, series in S.LAZY_FILES.items():
        for name in series:
            if name not in stats:
                fails.append('%s이(가) 라이브에 없다 — %s 배포·조회 확인 필요'
                             % (name, fname))
    if '규모별' in stats:
        fails.extend(size_checks(stats['규모별'], pre))

    # 분양·미분양은 BASIC_CONF가 아니라 SUPPLY_CONF에 있어 예전엔 감시에서 통째로
    # 빠져 있었다(2026-07-31 발견). 새 지표를 추가할 때 감시에도 들어왔는지
    # 확인하는 자리가 여기다 — 라이브 STATS 계열 수와 아래 점검 수가 맞아야 한다.
    print('[공급 파이프라인 — 원천 R-ONE(분양)·KOSIS(미분양)]')
    value_later = []   # 1차 조회가 실패해 값 대조를 미룬 공급 계열 — 재시도 뒤에 본다(아래 ②)
    for name, cfg in sorted(U.SUPPLY_CONF.items()):
        D = stats.get(name) or {}
        last = (D.get('dates') or [None])[-1]
        # 하한은 우리 시점 한 달 전 — 원천이 더 최신이면 반드시 이 창에 들어온다(_supply_since).
        since = _supply_since(last)
        # ⚠️ 원천의 '가장 최신 달'이 아니라 **우리 지역이 다 들어찬 가장 최신 달**과
        # 견준다. 배치는 시도가 하나라도 빠진 달을 일부러 버리는데(_drop_incomplete),
        # 그걸 모르면 의도된 건너뜀이 뒤처짐으로 읽혀 매일 빨개진다 — 2026.07
        # 미분양이 실제로 그랬다(원천에 광주·전남 행이 없고 통합 노드도 아직 없음).
        # 원천이 그 달을 채우면 그때부터 비교 대상이 되므로 경보가 늦지 않는다.
        fails.append(check(name, last, pre[('supply', name)], GRACE_SUPPLY, max_age=MAX_AGE_BASIC))
        # 시점이 같아도 값이 멈춰 있을 수 있다.
        # ⚠️ 두 가지를 지킨다(리뷰 2026-09-16 9번).
        #   ① 통과(None)는 fails 에 넣지 않는다. len(fails) 는 '검사한 계열 수'이고 개수
        #      게이트(SKIPPED×2 > len(fails))의 분모다. None 까지 넣으면 계열당 항목이 둘이
        #      되어 분모가 부풀고, 광역 장애가 문턱을 못 넘어 OK 가 찍힌다 — 2026-08-13 에
        #      재시도 루프에서 재현·확정한 것과 같은 회귀다.
        #   ② 위의 나이 검사 조회가 성공해 캐시에 있을 때만 값을 견준다. 조회가 실패한
        #      직후에 같은 원천을 곧바로 다시 부르면 광역 장애 때 계열당 타임아웃이 한 번씩
        #      더 붙는다. 그 계열은 retry_failed 가 시점을 다시 받아 캐시를 채운 **뒤에** 값을 견준다
        #      (value_later — 재시도는 check() 만 다시 불러, 예전엔 1차 실패·재시도 성공 날 값 대조가 꺼졌다, 전수리뷰 F-8).
        if (cfg['tbl'], since) in _COMPLETE_CACHE:
            r = supply_value_fail(name, D, cfg['tbl'], since)
            if r:
                fails.append(r)
        else:
            value_later.append((name, D, cfg['tbl'], since))

    print('[금리 — 원천 한국은행 ECOS]')
    D = stats.get('금리') or {}
    fails.append(check('금리', (D.get('dates') or [None])[-1], pre['금리'], GRACE_MONTHLY,
                       max_age=MAX_AGE_RATE))

    # 버블밴드(ADV.bubble)는 STATS 가 아니라 ADV 에 있어 감시 밖이었다(전수리뷰 #109). fetch_bubble 이
    # 매일 실패해도 배치는 ℹ️ 줄만 남기므로, 홈 버블밴드와 블로그의 주담대 금리 문장이 옛 값으로 무기한
    # 나갈 수 있었다. 같은 성격의 CD 금리는 감시하면서 주담대 금리는 보지 않는 비대칭이기도 했다.
    print('[버블밴드 — 원천 KOSIS 전월세전환율 · ECOS 주담대 금리]')
    bub = adv.get('bubble') or {}
    fails.append(check('전월세전환율', bub.get('prd'), pre[('bubble', '전환율')], GRACE_BUBBLE_CONV,
                       max_age=MAX_AGE_BUBBLE_CONV))
    fails.append(check('주담대 금리', (bub.get('loan') or {}).get('p'),
                       pre[('bubble', '주담대')], GRACE_BUBBLE_LOAN, max_age=MAX_AGE_BUBBLE_LOAN))

    print('[연간 — 원천 KOSIS]')
    for name, cfg in sorted(U.ANNUAL_CONF.items()):
        D = stats.get(name) or {}
        last = (D.get('dates') or [None])[-1]
        fails.append(check(name, last, pre[('annual', name)], None, max_age=MAX_AGE_ANNUAL))

    # 간판 지표(순부족)의 공급·재고 입력. 2026-08-06까지는 건축HUB 단지 수집이
    # 여기 있었는데, 미래 공급을 인허가 기반 준공예정으로 세던 게 착공 기준 대비
    # 1.29~1.68배 과대라 통째로 걷어냈다. 지금 입력은 위에서 이미 대조한 국토부
    # 준공·착공(SUPPLY_CONF)뿐이라 별도 감시 구획이 필요 없다.
    # 대신 라이브 점수 블록이 옛 시점에 굳는 것만 본다 — data-core.js의 ADV.sido가
    # 갱신을 멈추면 홈 표의 미래 구간이 조용히 정지한다.
    print('[시도 공급 지표 — ADV.sido]')
    try:
        core = urllib.request.urlopen(
            urllib.request.Request(SITE + '/data-core.js', headers=UA),
            timeout=SITE_TIMEOUT).read().decode('utf-8', 'replace')
        # ⚠️ 정규식으로 'L' 값만 긁지 않는다 — 키 순서가 바뀌면 조용히 못 찾는다.
        # ADV 블록을 통째로 파싱해 지역 수까지 본다.
        m = re.search(r'const ADV=(\{.*?\});\s*const STATS', core, re.S)
        sido = json.loads(m.group(1)).get('sido') if m else None
        if not sido or not sido.get('zones'):
            fails.append('라이브 data-core.js에 ADV.sido가 없다 — 홈 표가 안 그려진다')
        else:
            n_z = len(sido['zones'])
            print('  실적 마지막 분기 %s · 착공 %s · 미래 %d분기 · 지역 %d곳'
                  % (sido.get('L'), sido.get('S'), sido.get('H', 0), n_z))
            # ⚠️ 개수를 하드코딩하지 않는다. 20을 박아뒀다가 2026-09-10 광주·전남
            # 통합(19곳)에서 그대로 빨개져 감시가 이틀간 오경보를 냈다 — 데이터는
            # 멀쩡한데 감시자만 옛 세상을 보고 있었다. 모델이 곧 기대값이다.
            want = len(SZ.REF_Q)
            if n_z < want:
                fails.append('ADV.sido 지역이 %d곳뿐이다(%d곳이어야 함) — 빠진 곳: %s'
                             % (n_z, want, ', '.join(sido.get('missing') or ['?'])))
            # 상한이 꺼져 있으면(None — 시험 하니스) 보지 않되 항목은 남긴다: fails 길이가 검사한 계열 수(개수 게이트의 분모)다.
            fails.append(None if MAX_AGE_SIDO_Q is None else
                         check_age('시도 지표', None if not sido.get('L') else _q_to_date(sido['L']), MAX_AGE_SIDO_Q,
                                   what='기준 분기 끝'))
    except Exception as e:
        # 이건 조회 실패다 — SKIPPED에는 안 넣는다(위 게이트의 분자를 바꾸면
        # 안 되므로). 대신 FETCH_FAIL에 남겨 '새 IP로 재확인' 쪽으로 분류되게 한다.
        FETCH_FAIL.append('ADV.sido')
        fails.append('ADV.sido 조회 실패(%s) — data-core.js 배포 확인 필요' % str(e)[:60])

    print('[지역 계층 — 배치가 우리 지역을 집을 수 있는가]')
    fails.extend(check_region_rows(fetch=lambda t, c: pre[('지역', t, c)]()))

    fails.extend(check_sido_sum(stats))
    fails.extend(check_derived_pages(adv, stats))

    # 커버리지 가드: 라이브에 있는데 위에서 한 번도 대조 안 한 계열을 잡는다.
    # 분양·미분양이 SUPPLY_CONF에 있다는 이유로 몇 주간 감시 밖에 있었다 — 사람이
    # 기억으로 막을 일이 아니라서, 새 계열이 늘면 감시가 스스로 실패하게 둔다.
    covered = (set(U.BASIC_CONF) | set(U.ANNUAL_CONF) | set(U.SUPPLY_CONF)
               | set(S.LAZY_STATS) | {'금리'})
    uncovered = sorted(set(stats) - covered)
    if uncovered:
        fails.append('감시 누락 계열 %s — check_freshness.py에 대조를 추가할 것'
                     % ', '.join(uncovered))
    # ADV 쪽도 같은 가드를 둔다. STATS 만 훑어서 ADV.bubble 이 감시 밖에 있는 걸 몰랐다(전수리뷰 #109).
    # 새 ADV 키는 ADV_WATCHED 나 ADV_UNWATCHED(이유와 함께) 중 한쪽에 넣을 때까지 감시를 실패시킨다.
    unknown = sorted(set(adv) - set(ADV_WATCHED) - set(ADV_UNWATCHED))
    if unknown:
        fails.append('감시 누락 ADV 키 %s — check_freshness.py의 ADV_WATCHED/ADV_UNWATCHED에 분류할 것'
                     % ', '.join(unknown))

    retry_failed(fails)
    # 재시도에서 시점 조회가 살아난 공급 계열의 값 대조(위 ②). 재시도도 실패면 캐시가 비어 None 이다 — 원천을 더 부르지 않는다.
    for name, D, tbl, since in value_later:
        r = supply_value_fail(name, D, tbl, since)
        if r:
            fails.append(r)
    WARN.extend(permit_zone_warnings())
    _emit_warnings(WARN, SUMMARY)
    _gate(fails)


# ADV 키 분류. main() 끝의 커버리지 가드가 본다.
ADV_WATCHED = ('weekly',     # 원천 대조('주간') + 공유 카드
               'monthly',    # 원천 대조('월간')
               'sido',       # data-core.js ADV.sido 나이·지역 수 + 지역 페이지
               'occupancy',  # /moveins/ 화면 시점 문구(make_indicator_pages.MOVEINS_BASIS)
               'bubble')     # 원천 대조('전월세전환율'·'주담대 금리')
ADV_UNWATCHED = {
    'permits': '반기 인허가(KOSIS 누적월 조회) — 원천 대조가 아직 없다(알려진 공백)',
    'holidays': '공휴일 달력 — 배치가 실패해도 지난 목록을 유지하고, 연 단위로만 바뀐다',
    'aged30': '30년 넘은 아파트 — 배치가 받지 않는 시딩 자료다',
}


def _pz_shape_ok(g):
    """pz 묶음의 모양 — 객체이고 codes·pre 가 (있으면) 글자의 목록이다. 지도(홈 permitIn·make_weekly_page.permit_in)도 이 모양만
    그린다. 손으로 고치는 목록에 문자열 항목이 끼면 감시가 g.get 에서 멈춰 그날 대조가 모두 돌지 않았다(2026-12-10 마지막 검토)."""
    return isinstance(g, dict) and all(
        g.get(k) is None or (isinstance(g.get(k), list) and all(isinstance(x, str) for x in g[k])) for k in ('codes', 'pre'))


def _pz_date(s):
    """pz 묶음의 날짜 — 'YYYY-MM-DD' 꼴만 읽는다. 지도(홈 permitIn·make_weekly_page.permit_in)도 이 꼴만 그리므로, 감시가
    '건너뛴다'고 알리는 묶음과 지도가 실제로 건너뛰는 묶음이 같다(2026-12-07 코드 리뷰 26차). 아니면 ValueError."""
    if not (isinstance(s, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', s)):
        raise ValueError('YYYY-MM-DD 가 아니다: %r' % (s,))
    return datetime.date.fromisoformat(s)


def _pz_continued(g, end, groups):
    """다른 묶음이 끝나는 날 다음 날까지 시작해 이 묶음의 칸(codes)·앞머리(pre)를 모두 이어받았는가 — 연장을 새 묶음으로 적으면
    옛 묶음은 테두리가 끊기지 않는데도 60일 동안 '끝난다·끝났다'를 알렸다(2026-12-07 코드 리뷰 15차)."""
    if not (g.get('codes') or g.get('pre')):
        return False    # 칸이 없는 묶음은 아무 묶음이나 '이어받은' 것으로 보였다(빈 목록의 all) — 그대로 알린다(코드 리뷰 17차)
    nxt = end + datetime.timedelta(days=1)
    # 이어받는 묶음은 여럿일 수 있다 — 연장을 두 묶음으로 나눠 적어도 합쳐서 덮으면 이어진 것이다(코드 리뷰 25차)
    hc, hp = set(), []
    for h in groups:
        if h is g or not _pz_shape_ok(h):
            continue
        try:
            a, b = _pz_date(h.get('from')), _pz_date(h.get('to'))
        except (KeyError, TypeError, ValueError):
            continue
        if a <= nxt and b > end:
            hc |= set(h.get('codes') or ())
            hp += list(h.get('pre') or ())
    hp = tuple(hp)
    # 덮였는가는 permitIn 과 같은 규칙 — 칸 목록에 있거나 앞머리로 시작하면(서울 전역 묶음이 옛 네 구를 앞머리로 잇는다, 16차).
    # 옛 앞머리(pre)는 새 묶음의 앞머리로 시작하거나 칸 목록에 그대로 있으면 덮인다(25차). 칸을 낱낱이 적어 일부만 덮은 앞머리는
    # 전부 덮였는지 알 수 없어 그대로 알린다 — 놓치는 쪽보다 한 번 더 알리는 쪽이 안전하다.
    covered = lambda c: c in hc or c.startswith(hp)
    return all(covered(c) for c in (g.get('codes') or ())) and all(covered(p) for p in (g.get('pre') or ()))


def permit_zone_warnings(src=None, today=None, days=30):
    """토지거래허가구역 금색 테두리(홈 NATION_TILE.pz)의 지정 묶음 가운데 끝나는 날이 days 일 안에 드는 것을 알린다.

    pz 는 손으로 고치는 목록이라, 연장·해제가 나도 아무도 고치지 않으면 끝나는 날 테두리가 조용히 사라진다(지정이 이어져도).
    날짜가 지나서 생기는 일은 게이트가 아니라 감시 경고로 알린다는 규칙을 따른다(2026-12-06 코드 리뷰 5차). 목록을 못 읽으면 그것도 알린다."""
    today = today or TODAY
    try:
        # 생성기와 같은 파서로 읽는다(make_weekly_page.nation_tile) — 같은 목록을 두 방식으로 읽으면 한쪽만 깨질 수 있다(코드 리뷰 12차)
        groups = MW.nation_tile(src).get('pz')
    except (Exception, SystemExit) as e:      # 감시를 멈추지 않는다 — 알림 한 줄로 남긴다(nation_tile 은 못 찾으면 SystemExit)
        return ['토지거래허가구역 목록(NATION_TILE.pz)을 읽지 못했다(%s)' % e]
    if groups is None:
        return ['토지거래허가구역 목록(NATION_TILE.pz)을 홈 스크립트에서 찾지 못했다']
    if not isinstance(groups, list):
        return ['토지거래허가구역 목록(NATION_TILE.pz)이 배열이 아니다 — 지도가 금색 테두리를 긋지 않는다']
    out = []
    for g in groups:
        if not _pz_shape_ok(g):
            out.append('토지거래허가구역 묶음의 모양이 틀렸다(객체, codes·pre 는 글자 목록) — 지도가 이 묶음을 건너뛴다: %r' % (g,))
            continue
        try:
            end = _pz_date(g.get('to'))
            _pz_date(g.get('from'))     # 시작하는 날도 읽혀야 지도가 그 묶음을 그린다(못 읽으면 건너뛴다, 19차)
        except (KeyError, TypeError, ValueError):
            out.append('토지거래허가구역 묶음의 날짜(from·to)를 읽지 못했다 — 지도가 이 묶음을 건너뛴다: %r' % (g,))
            continue
        if _pz_continued(g, end, groups):
            continue    # 연장을 새 묶음으로 적었다 — 옛 묶음은 기록이라 날짜를 고치지 않는다(코드 리뷰 15차)
        left = (end - today).days
        # 끝난 뒤에도 days 일 동안 알린다 — 끝나는 날 테두리가 사라진 뒤로 아무것도 알리지 않으면, 연장을 놓친 것이 그대로
        # 묻힌다(2026-12-06 코드 리뷰 6차). 곳 수는 적지 않는다 — 칸 코드는 시·구가 섞여 곳 수가 아니다.
        if 0 <= left <= days:
            out.append('토지거래허가구역 묶음(%s~%s)이 %d일 뒤 끝난다 — 연장·해제 공고를 보고 home-app.js 의 pz 를 고칠 것'
                       % (g.get('from'), g['to'], left))
        elif -days <= left < 0:
            out.append('토지거래허가구역 묶음(%s~%s)이 %d일 전에 끝났다 — 이 날 뒤 시점의 지도부터 금색 테두리가 빠진다. 연장됐으면 home-app.js 의 pz 를 고칠 것'
                       % (g.get('from'), g['to'], -left))
    return out


def _emit_warnings(warns, summary=None):
    """감시를 실패시키지 않는 알림을 남긴다 — 로그의 WARN 목록, GitHub 실행 화면의 ::warning:: 주석,
    그리고 summary(잡 요약 파일)가 있으면 거기에도. 판정(_gate)과 종료 코드에는 손대지 않는다."""
    if not warns:
        return
    print('')
    print('WARN: 알림 %d건 — 데이터 문제가 아니라서 감시를 실패시키지 않는다' % len(warns))
    for w in warns:
        print('  - %s' % w)
        if os.environ.get('GITHUB_ACTIONS'):
            # 워크플로 명령의 메시지는 %·줄바꿈을 이스케이프해야 한 줄로 뜬다.
            print('::warning title=감시 알림(실패 아님)::%s'
                  % w.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A'))
    if summary:
        try:
            with open(summary, 'a', encoding='utf-8') as f:
                f.write('### ⚠️ 감시 알림 %d건 (실패로 올리지 않음)\n\n' % len(warns))
                f.write(''.join('- %s\n' % w for w in warns) + '\n')
        except OSError as e:
            print('  (잡 요약에 쓰지 못했다: %s)' % e)


def _gate(fails):
    """판정 게이트. 통과하면 그냥 돌아오고, 아니면 _verdict_exit로 나간다.

    main()에서 떼어 둔 이유는 시험 때문이다 — 게이트가 main 안에 있으면 원천을
    스무 번 부르지 않고는 '주간이 빠졌을 때 실패하나'를 확인할 수 없다.
    `fails`는 계열별 check() 결과 목록이고, 통과한 계열은 None이 들어 있어
    len(fails)가 곧 '검사한 계열 수'다(아래 개수 게이트의 분모).
    """
    bad = [f for f in fails if f]
    print('')
    if bad:
        # 뒤처짐과 감시 누락이 섞이므로 제목은 중립적으로 쓴다.
        print('FAIL: 문제 %d건' % len(bad))
        for b in bad:
            print('  - %s' % b)
        print('  → 먼저 원천 발표 뒤 update-cloud 가 돌았는지 볼 것(발표 뒤·배치 전이면 다음 배치가 받는다). 그다음 원천 표(KOSIS·R-ONE) ID 변경·폐지 여부')
        _verdict_exit()
    if FETCH_FAIL:
        # 조회 자체가 실패한 검사(지역 계층·지역 페이지 등)는 fails 에 항목이 없다. 여기서 보지 않으면
        # 다른 실패가 없는 날 'OK: 모든 계열이 원천과 같은 시점'이 찍힌다 — 광주·전남 결측을 잡는 유일한
        # 장치가 조회에 실패해도 초록이었다(전수리뷰 #37). 못 본 것이므로 새 IP 재확인(retry)으로 보낸다.
        print('FAIL: 조회 실패로 판정하지 못한 검사 — %s' % ', '.join(FETCH_FAIL))
        _verdict_exit()
    lost = [s for s in CRITICAL_SERIES if s in SKIPPED]
    if lost:
        # 개수 게이트보다 먼저 본다. 4/17은 임계를 못 넘지만 그 4개가 주간을
        # 포함하면 '오늘 주간을 확인하지 못했다'는 뜻이고, 그건 초록불로 덮을
        # 사실이 아니다(위 CRITICAL_SERIES 주석 참고).
        print('FAIL: 핵심 계열을 대조하지 못했습니다 — %s' % ', '.join(lost))
        print('  → 원천(R-ONE) 장애·API 키·표 ID 확인. 개수와 무관하게 실패시킨다')
        _verdict_exit()
    if len(SKIPPED) * 2 > len(fails):
        # 절반 넘게 못 봤으면 'OK'는 근거가 없다. 통과시키면 감시가 켜져 있는
        # 채로 아무것도 안 보는 상태가 된다 — 그게 가장 위험한 실패다.
        print('FAIL: %d/%d 계열을 원천과 대조하지 못했습니다(%d초 쉬고 재시도까지 실패) — %s'
              % (len(SKIPPED), len(fails), RETRY_WAIT, ', '.join(SKIPPED)))
        print('  → API 키 만료·표 ID 변경·원천 장애 여부 확인')
        _verdict_exit()
    state_dir = os.environ.get(REGION_STATE_ENV)
    if state_dir:
        twice = series_fail_escalated(list(SKIPPED), time.time(), state_dir, os.environ.get('GITHUB_RUN_ID'))
        if twice:
            print('FAIL: 이틀(이웃 예약 회차) 연속 원천과 대조하지 못한 계열 — %s' % ', '.join(twice))
            print('  → 원천 표 ID·API 응답 확인. 하루 끊김은 경고로 두고, 이틀째면 실패로 올린다(2026-11-13 대표 결정)')
            _verdict_exit()
    if SKIPPED:
        print('참고: %s 계열은 원천 조회 실패로 건너뜀%s'
              % (', '.join(SKIPPED), ' — 다음 회차(내일)도 못 보면 실패로 올린다' if state_dir else ''))
    print('VERDICT=ok')
    print('OK: 모든 계열이 원천과 같은 시점입니다.')


if __name__ == '__main__':
    SUMMARY = os.environ.get('GITHUB_STEP_SUMMARY')
    main()
