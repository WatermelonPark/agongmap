# -*- coding: utf-8 -*-
"""심화통계 데이터 자동 갱신 (KOSIS OpenAPI).

data.js 안의 /*ADV_DATA_START*/ ... /*ADV_DATA_END*/ 블록을 최신 데이터로 교체한다.
(2026-07-19 분리: 데이터는 index.html이 아니라 data.js에 있다.)
실운영 갱신은 클라우드 배치(.github/workflows/update-cloud.yml) 하나가 담당한다. KOSIS가 해외 IP를
간헐 차단하므로 러너 3개의 IP 프리플라이트로 우회하고, 0/3이면 update-cloud-retry.yml이 재시도한다.
로컬 러너(tools/run_weekly_update.bat)는 2026-07-23 이후 휴면이고, 2026-09-23 대표 결정으로 휴면 확정이다(백로그 22 — bat 은 비상용).

사용:
  KOSIS_API_KEY=... python tools/update_adv_data.py --update      # 실제 갱신
  KOSIS_API_KEY=... python tools/update_adv_data.py --discover 주택규모별   # 표 ID 탐색

데이터셋 구성:
  permits  — 국토교통부 「주택건설실적통계」 주택유형별 인허가실적(월별 누계, DT_MLTM_1948)의
             아파트 행: 6월 누계 = 상반기, 12월 누계 − 6월 누계 = 하반기
  occupancy — 입주물량 표. main()이 매 회차 sido_zones.supply_rows(준공 실적 + 착공 3년 시프트 — 홈 공급표와 같은 원천)로
             다시 만든다(옛 odcloud 입주예정 수동 시딩은 2026-08-07 에 걷어냈다)
  monthly  — 월간 매매·전세·월세 동향(R-ONE 단일 소스): 시장동향 월간 지도·그래프에
             쓰이는 라이브 데이터로 매 실행 갱신한다(fetch_monthly, adv['monthly']).
"""
import copy, io, os, re, sys, json, time
import datetime
import urllib.request
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sido_zones as SZ  # noqa: E402  지역 정본(판정 모델)
import adv_io as AIO  # noqa: E402  data.js ADV·STATS 읽기·쓰기 정본(백로그 61-A)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data.js')
API = 'https://kosis.kr/openapi/Param/statisticsParameterData.do'
LIST_API = 'https://kosis.kr/openapi/statisticsList.do'
KEY = os.environ.get('KOSIS_API_KEY', '')
ECOS_KEY = os.environ.get('ECOS_API_KEY', '')   # 한국은행 ECOS (CD금리용, 없으면 금리만 건너뜀)
DATAGO_KEY = os.environ.get('DATA_GO_KR_KEY', '')   # 공공데이터포털 (입주예정물량용, 없으면 입주물량만 건너뜀)
RONE_KEY = os.environ.get('RONE_API_KEY', '')       # 부동산원 R-ONE (주간 속보용 — KOSIS보다 4~7일 빠름)
# R-ONE 주간 아파트 가격지수 (발표 당일 반영). 지수 → 전주비 변동률 계산.
RONE_API = 'https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do'
# 공공데이터 특일정보 — 법정공휴일. 발표일 휴일 보정에 쓴다(프론트 _bizDay).
HOLIDAY_API = 'https://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService/getRestDeInfo'
RONE_TBL = {'maega': 'T244183132827305', 'jeonse': 'T247713133046872'}
# 월간 아파트 매매/전세 가격지수 (R-ONE, KOSIS보다 한 달 빠름). 시작 2003.
# 월세는 '월세통합가격지수'(순수월세+준월세+준전세 통합)를 쓴다. 순수 월세가격지수
# (A_2024_00055)는 보증금이 적은 계약만 담아 시장 전체를 대표하지 못한다.
# 2026-07-25 실측: 매매표와 CLS_ID 234개·최신월이 완전히 같아 기존 매핑을 그대로 재사용한다.
RONE_MONTHLY_TBL = {'maega': 'A_2024_00045', 'jeonse': 'A_2024_00050', 'wolse': 'A_2024_00054'}
# 한국부동산원 주택공급정보 입주예정물량정보 (data.go.kr/data/15111714) — 반기 갱신, 30세대 이상 단지별
OCC_API = 'https://api.odcloud.kr/api/15111714/v1/uddi:0b257760-ac19-4841-adb4-b38b4d153397'

# ---- KOSIS 표 설정 ------------------------------------------------------
# tblId는 `--discover <검색어>` 로 확인 후 채운다.
# DT_MLTM_1948(주택유형별 인허가실적 월별누계)만 예외로, 검색으로는 잘 잡히지 않아
# 표 ID를 직접 지정해 넣었다. 실재와 구조는 실호출로 확인돼 있다 — 아래 인허가
# 주석(전국·지방소계 실재 확인)과 _fetch_apt_permits()가 그 근거다.
CONF = {
    # 주간·월간 시세는 R-ONE 단일 소스(RONE_TBL/RONE_MONTHLY_TBL). KOSIS 표 설정은
    # 2026-07-28 폴백 제거와 함께 삭제 — 여기 남은 건 보관 깊이뿐이다.
    'weekly': {
        'sgg_hist': 156,       # 서울 구·시군구 시계열 유지 주수. 표는 최근 12개만 쓰지만
                               # 그래프에서 구 단위 3년을 보려면 쌓아둬야 한다.
                               # 이 분량은 data-sgg.json으로 분리돼 구를 고를 때만 전송된다.
        'weeks_hist': 2600,    # 시도 시계열 유지 주수(50년) — 그래프 '전체'가 원천의 첫 주(2012-05)부터 보이게 둔다. 20년(1040)이면
                               # 2032-05 부터 정기 병합이 2012년 주를 잘랐다(2026-12-06 코드 리뷰 11차)
                               # (2026-12-04 대표 요청: 예전엔 156 이라 '3년'과 '전체'가 같은 그림이었다). 시군구는 용량 때문에
                               # 156 그대로다(sgg_hist). 과거분은 --backfill-weekly 가 한 번 받아 붙이고, 그 뒤로는 병합이 보존한다.
    },
    'monthly': {
        'sgg_hist': 120,       # 시군구 시계열 유지 개월수(그래프 '전체'용, 지연 로드 파일로 분리)
        'months_hist': 120,    # 시도 시계열 유지 개월수
    },
}

WEEKLY_REGIONS = ['전국','수도권','지방','서울','경기','인천','부산','대구','전남광주','대전','세종','울산',
                  '강원','충북','충남','전북','경북','경남','제주']

# ---- 버블밴드 (전월세전환율 × 전세가율 밴드 vs 주담대금리) -------------------
# 전세가율은 STATS(DT_30404_N0006_R1)에 이미 있어 페이지에서 병합. 여기선 전환율+금리만.
# ⚠️ 2026-08-06 시도 20곳 재편을 따라가야 한다. '지방'이 빠져 있어 버블밴드만
# 19곳이었다(다른 화면은 20곳) — 원천 DT_30404_N0010에 a2='지방'이 실재한다.
BUBBLE_REGIONS = ['전국','수도권','지방','서울','경기','인천','부산','대구','전남광주','대전','울산',
                  '세종','강원','충북','충남','전북','경북','경남','제주']
BUBBLE_SHORT = {'서울특별시':'서울','부산광역시':'부산','대구광역시':'대구','인천광역시':'인천',
                '광주광역시':'광주','대전광역시':'대전','울산광역시':'울산','세종특별자치시':'세종',
                '경기도':'경기','강원도':'강원','강원특별자치도':'강원','충청북도':'충북','충청남도':'충남',
                '전라북도':'전북','전북특별자치도':'전북','전라남도':'전남','경상북도':'경북',
                '경상남도':'경남','제주도':'제주','제주특별자치도':'제주'}

# ---- 기본통계(STATS) 월간 자동 갱신 --------------------------------------
# data.js의 /*STATS_DATA_START*/const STATS={...};/*STATS_DATA_END*/ 블록을
# 증분 갱신한다(최근 N개월만 조회해 기존 시계열 끝에 병합 — 소급 정정 반영).
# 연간 통계(보급률·아파트건설·멸실·노후)와 금리(ECOS 필요)는 대상 아님.
BASIC_CONF = {
    '매매지수': {'org': '408', 'tbl': 'DT_KAB_11672_S1',   'mode': 'flat',  'itm': '지수', 'objn': 1, 'dec': 2},
    '전세지수': {'org': '408', 'tbl': 'DT_KAB_11672_S23',  'mode': 'flat',  'itm': '지수', 'objn': 1, 'dec': 2},
    '전세가율': {'org': '408', 'tbl': 'DT_30404_N0006_R1', 'mode': 'typed', 'type': '아파트', 'objn': 2, 'dec': 1},
    '인허가':   {'org': '116', 'tbl': 'DT_MLTM_1948',      'mode': 'mltm',  'type': '아파트', 'objn': 4, 'dec': 0},
    '착공':     {'org': '116', 'tbl': 'DT_MLTM_5387',      'mode': 'mltm',  'type': '아파트', 'objn': 4, 'dec': 0},
    '준공':     {'org': '116', 'tbl': 'DT_MLTM_5373',      'mode': 'mltm',  'type': '아파트', 'objn': 4, 'dec': 0},
}
BASIC_REGMAP = {'지방소계': '지방', '총계': '전국', '수도권소계': '수도권'}   # KOSIS 지역명 → STATS 지역명
BASIC_MONTHS = 8                      # 최근 8개월 조회(잠정치 소급 정정 커버)
# ⚠️ '1년 전 대비'를 그리는 계열은 **12개월 전 값도 다시 받아야 한다**. 8개월만
# 훑으면 KOSIS가 그보다 옛 달을 소급 정정해도 영영 반영되지 않아, 기준점만 옛 값인
# 채로 증감을 계산한다 — 전세가율 서울 2025.09가 저장 54.3 vs 원천 53.0으로
# 1.3%p 어긋난 채 /jeonse-ratio/의 '1년 전 대비'에 쓰였다(2026-08-07 감사).
BASIC_MONTHS_DEEP = {'전세가율': 15}   # 계열별 조회 깊이 override
# ⚠️ 지역을 **이름으로만** 키잉하면 시도와 시군구가 같은 이름일 때 뒤 행이 앞을 덮는다.
# DT_30404_N0006_R1(아파트)에 '제주'가 둘(C2=c8 제주도 · c801 제주시), '광주'가 둘
# (C2=b3 광주광역시 · a80404 경기 광주시) 있고, 응답 순서가 c8→c801이라 제주는
# **제주시 값**이 저장돼 있었다(2026-08-07 감사, 65.9 vs 65.2). 지역코드가 짧을수록
# 상위 행정단위라는 KOSIS 규칙을 써서 같은 이름이면 짧은 코드를 채택한다.

# ---- 분양·미분양 (기본통계 공급 파이프라인 보강) --------------------------
# 기본통계 공급 구간이 인허가→착공→준공이라, 실제 단계(인허가→착공→분양→준공)의
# 중간이 비어 있었다. 분양·미분양을 나란히 넣어 그 고리를 잇는다.
# ⚠️ 미분양은 '결과값'이라 아공맵 순위 산식(원인값=인허가)에는 넣지 않는다.
#    분양물량을 함께 넣는 이유: 분양이 없으면 미분양도 자동으로 줄어든다.
#    분모 없이 미분양만 보면 그 감소를 '수요 회복'으로 오독한다.
# 준공후 미분양은 월간·시도별 공개 소스가 없어(KOSIS DT_MLTM_2086은 전국·연간) 제외.
SUPPLY_CONF = {
    '분양':   {'tbl': 'T244633134461863', 'unit': '세대 (월별)',
               'source': '한국부동산원 R-ONE 신규 분양세대수'},
    # 미분양은 KOSIS 국토교통부 표(2026-10-07 대표 승인으로 R-ONE T237973129847263 에서 옮김). R-ONE 은 2026.07 에
    # 광주·전남·전남광주 행을 모두 빠뜨려 화면이 2026.06 에 묶였고, 같은 통계를 KOSIS 는 2026.08 까지 통합 행 '전남광주'로
    # 줬다. 옮기기 전 배치 대조(조사 도구 probe_unsold_alt, 10-07 — 대조 뒤 걷어 냄)에서 2026.03~06 네 달 17곳이 R-ONE 값과 모두 같았다.
    # 표 모양: C1 지역 · C2 부문(총합·공공·민간) · C3 규모(총합·소계·면적) · 항목 '호' — 총합×총합 행만 쓴다.
    '미분양': {'via': 'kosis', 'org': '116', 'tbl': 'DT_MLTM_2080', 'objn': 3, 'itm': '호',
               'only': {'C2_NM': '총합', 'C3_NM': '총합'}, 'unit': '호 (월별)',
               'source': '국토교통부 미분양주택현황(KOSIS)'},
}
SUPPLY_MONTHS = 8          # 최근 8개월(소급 정정 커버) — BASIC_MONTHS와 같은 기조
SUPPLY_SIDO = [r for r in WEEKLY_REGIONS if r not in ('전국', '수도권', '지방')]

# 원천 표의 지역 축이 판정 모델(시도)인 계열 — 모델 밖 원천 집계 행(6대·5대광역시·9개도·8개도·기타광역시·기타지방)을 싣지 않는다
# (대표 결정 2026-10-18 D2, 전수리뷰 A-5). 원천은 2026.07 광주·전남 통합 때 같은 이름의 집계 행 구성을 바꿨는데(광역시 묶음에서 광주,
# 도 묶음에서 전남이 빠졌다) 이름만 보고 이어 붙여, 홈 통계에 '8개도 전세가율 −5.8%p'·'기타광역시 인허가 전년 동월 대비 −41%' 같은
# 없던 변화가 그려졌다. 이 행들을 읽는 곳은 홈 통계 지역 선택뿐이었다. 지역 키는 모델(sido_zones.ORDER)에서 유도한다.
# KAB 실거래가격지수(매매·전세지수, mode 'flat')의 원천 권역 행(광역시·지방도·서울 권역)은 결정 밖이라 그대로 둔다.
MODEL_REGION_SERIES = [n for n, c in BASIC_CONF.items() if c['mode'] != 'flat'] + list(SUPPLY_CONF)


def drop_raw_aggregates(stats):
    """MODEL_REGION_SERIES 계열에서 판정 모델(sido_zones.ORDER) 밖 지역 키를 뺀다 → {계열: [뺀 키]}. 한 번 빼면 merge_basic 은
    저장된 키만 채우므로 다시 들어오지 않는다(배치가 매 회차 불러도 두 번째부터는 빈 결과)."""
    keep = set(SZ.ORDER)
    out = {}
    for name in MODEL_REGION_SERIES:
        ser = (stats.get(name) or {}).get('series')
        gone = [r for r in (ser or {}) if r not in keep]
        for r in gone:
            ser.pop(r)
        if gone:
            out[name] = gone
    return out


def _supply_region(full):
    """R-ONE CLS_FULLNM → STATS 지역명. 배치는 분양표(R-ONE)에, 감시(check_freshness.rone_latest_complete)도 같은 함수를 쓴다.
       분양표:  '전국' · '수도권' · '수도권>서울' · '기타지방>강원'
       옛 R-ONE 미분양표: '강원>계' (시도 소계가 '계') — 미분양은 2026-10-07 KOSIS(C1_NM, _fetch_supply_kosis)로 옮겼고
       이 갈래는 그 모양을 다시 만나도 읽게 남긴다.
       '기타지방'·'5대광역시 및 세종특별자치시' 같은 중간 집계행은 STATS에
       대응 지역이 없어 버린다(전국/수도권/지방은 아래 _supply_rollup이 만든다)."""
    parts = [p.strip() for p in (full or '').split('>') if p.strip()]
    if not parts:
        return None
    last = parts[-1]
    if last == '계':
        return parts[0] if len(parts) > 1 else None
    if last in ('전국', '수도권'):
        return last
    if len(parts) == 1:
        return None
    return last


# 통합 전 이름(원천이 아직 이 이름으로 준다)과 통합 뒤 이름, 지수·비율을 합칠 때의 광주 몫.
# 정본은 과거 시계열을 합친 merge_regions.py 다 — 사본을 두면 이력 병합과 수집 병합이 서로
# 다른 이름·가중치를 보게 된다.
from merge_regions import SRC as _GJ_OLD, DST as _GJ_NEW, W_GJ  # noqa: E402
from merge_regions import WEIGHTED as _GJ_WEIGHTED, UNFOLDABLE as _GJ_UNFOLDABLE  # noqa: E402
from merge_regions import HOUSING_PARTS, fold_housing_ratio as _fold_housing_ratio  # noqa: E402  (백로그 52)


def _fold_gj(vals, weighted=False, synth=True):
    """한 시점의 {지역: 값}에서 통합 전 두 이름(광주·전남)을 통합 지역(전남광주)으로 접는다. vals를 고쳐 돌려준다.
    synth=False 면(merge_regions.UNFOLDABLE — 주택보급률, 대표 결정 2026-10-18 D3) 두 조각으로 통합 값을 만들지 않는다 — 원천이
    통합 행을 직접 줄 때만 남고 옛 두 이름은 빠진다.

    **수집 다섯 경로(아파트 인허가 표 · 기본통계 STATS · 분양·미분양 · 연간 계열 · 버블밴드 전월세전환율)가 이 함수
    하나를 쓴다**(연간·버블은 2026-09-30 전수리뷰 #1·#5에서 합류). 규칙이 경로마다
    달랐다 — 인허가 표는 두 조각이 다 있어야 더했고, 공급은 한 조각만 와도 그 값을 통합 지역에 실었고,
    기본통계(인허가·착공·준공 월별)는 옛 두 이름을 merge_basic 의 지역 필터에서 **조용히 버렸다.**
    원천(DT_MLTM_1948/5387/5373)은 2026.06까지 두 이름으로만 주고 배치는 8개월 창을 매일 다시 받으므로,
    창 안의 통합 전 달은 전국·지방만 원천을 따라가고 전남광주는 09-10 병합 스냅숏에 굳었다. 원천이 그 달
    광주나 전남을 소급 정정하면 시도합≠전국이 되어 pytest 게이트가 그 달이 창을 벗어날 때까지 매일 빨개지고,
    권하는 교정(--heal-basic)도 같은 경로라 못 고친다(2026-09-26 데이터 감사 #4).

    규칙(merge_regions 의 이력 병합과 같은 정본 — 이름·가중치·반올림. 한 조각 규칙만은 다르다 — 09-10 1회용 merge_series 는
    한 조각 값을 쓰거나 0 으로 더했고, 여기서는 만들지 않는다):
      - 원천이 통합 행을 직접 주면 그 값을 쓴다(원천 숫자 우선).
      - 아니면 **두 조각이 다 있을 때만** 만든다. 물량(호·세대)은 합, 지수·비율(merge_regions.WEIGHTED)은
        W_GJ 가중평균(소수 2자리, merge_regions.merge_series 와 같다).
      - 한 조각만 오면 통합 지역을 만들지 않는다. 한쪽만 싣는 것은 없는 쪽을 0으로 세는 것과 같다 —
        미분양이면 전국 롤업까지 같은 만큼 모자라 합계 검사도 통과한다(감사 #7). 비워 두면 공급은
        _drop_incomplete 가 그 달을 보류하고, 기본통계는 merge_basic 이 저장 값을 건드리지 않는다.
    옛 두 이름은 어느 경우에도 빠진다(저장 계열에는 통합 지역만 있다).
    """
    g, j = (vals.pop(k, None) for k in _GJ_OLD)
    if synth and _GJ_NEW not in vals and g is not None and j is not None:
        vals[_GJ_NEW] = round(W_GJ * g + (1 - W_GJ) * j, 2) if weighted else g + j
    return vals


def _merge_gj(fetched):
    """공급(분양·미분양) {(y,m): {지역: 값}}의 광주·전남을 '전남광주'로 접는다(2026-09-10 통합).

    분양(R-ONE)은 아직 두 지역을 따로 주고, 미분양(KOSIS)은 통합 뒤 달을 통합 행 '전남광주'로 준다(통합 전 달은 두 이름).
    규칙은 _fold_gj(수집 경로 공통)다 — 호·세대라 합이고, 원천 통합 행이 있으면 그것, 아니면 두 조각이 다 있을 때만 만든다.
    한 조각만 온 달은 전남광주가 비어 _drop_incomplete 가 보류한다.
    """
    for vals in fetched.values():
        _fold_gj(vals)
    return fetched


# 받은 달을 전부 버린 공급 계열의 이름. main()이 .supply_stalled 로 남기고, 워크플로가
# 그것을 배치 알림의 ⚠️ 줄로 올린다(백로그 14, 2026-09-17).
# 왜 파일인가: 이 가드는 print 뒤에 넘어가므로 회차가 ✅로 끝났다. `::warning::`은 러너
# 로그 안의 글자일 뿐 아무에게도 닿지 않는다. 2026-09-08~12 에 정확히 이 모양으로 닷새를
# 지나쳤고, 감시의 값 대조는 원천이 같은 달 값을 바꿀 때만 걸려서 그때도 초록이었다.
SUPPLY_STALLED = []
STALLED_FILE = '.supply_stalled'


def _drop_incomplete(fetched, regions, name):
    """시도가 하나라도 빠진 달은 통째로 버린다(2026-09-10).

    ⚠️ 왜 필요한가: _supply_rollup은 **있는 지역만 더해** 전국/수도권/지방을 만든다.
    그래서 원천이 개편 중이라 한 지역을 빠뜨리면, 전국이 그만큼 적은 채로 저장되고
    합계 검사(시도합=전국)는 **양쪽이 똑같이 적으므로 통과한다.** 조용히 틀린 값이
    되는 경로다 — 실제로 2026.07 미분양에서 광주·전남이 원천에서 빠지며 전국이
    3,894호 모자랐다(그 시점 원천은 통합 노드도 아직 안 만들었다).

    빠진 달은 안 받는 편이 낫다. 다음 회차에 원천이 채우면 그때 들어오고,
    계속 비면 감시의 나이 검사가 뒤처짐으로 잡는다.
    """
    want = {r for r in regions if r not in ('전국', '수도권', '지방')}
    had = len(fetched)
    for ym in sorted(fetched):
        missing = want - set(fetched[ym])
        if missing:
            del fetched[ym]
            print('supply %s: %d-%02d 제외, 시도 %d곳 결측(%s)'
                  % (name, ym[0], ym[1], len(missing), ', '.join(sorted(missing)[:4])))
    # 받은 달을 **전부** 버렸다면 개별 달의 결측이 아니라 기준이 틀린 것이다.
    # 8개월치가 모두 불완비일 수는 없다. 2026-09-08~12에 정확히 이 모양으로
    # 공급 갱신이 멈췄는데, 로그가 평범한 제외 줄과 같아 닷새를 지나쳤다.
    if had and not fetched:
        print('::warning::supply %s: 받은 %d개 달을 전부 버렸다 — 완비 기준(%d개 이름)이 '
              '원천이 주는 이름과 어긋났을 수 있다' % (name, had, len(want)))
        print('supply %s: ⛔ 완비된 달이 하나도 없다 — 이번 회차 갱신 없음' % name)
        if name not in SUPPLY_STALLED:
            SUPPLY_STALLED.append(name)
    return fetched


def write_supply_stalled(root=None):
    """멈춘 공급 계열을 파일로 남긴다. 멈춘 것이 없으면 빈 파일이다(옛 회차 것이 남지 않게)."""
    path = os.path.join(root or ROOT, STALLED_FILE)
    io.open(path, 'w', encoding='utf-8').write(','.join(SUPPLY_STALLED))
    return path


def _supply_rollup(fetched, regions):
    """원천이 합계 행을 주지 않으면(옛 R-ONE 미분양표는 시도만 줬다) 전국/수도권/지방 합계를 직접 만든다.
       분양표(R-ONE)·미분양(KOSIS, 전국·수도권 행이 있다)처럼 원천이 이미 주는 경우엔 덮어쓰지 않는다."""
    for vals in fetched.values():
        sido = {k: v for k, v in vals.items() if k in SUPPLY_SIDO}
        if len(sido) < len(SUPPLY_SIDO) - 2:     # 결측이 많으면 합계를 만들지 않는다
            continue
        if '전국' in regions and '전국' not in vals:
            vals['전국'] = sum(sido.values())
        cap = [vals.get(x) for x in ('서울', '경기', '인천')]
        if '수도권' in regions and '수도권' not in vals and all(c is not None for c in cap):
            vals['수도권'] = sum(cap)
        if ('지방' in regions and '지방' not in vals
                and '전국' in vals and '수도권' in vals):
            vals['지방'] = vals['전국'] - vals['수도권']


def _fetch_supply_one(cfg, regions, months=None):
    """R-ONE 월간표에서 최근 months개월치 {(y,m):{region:val}}.
       months=0이면 전량(최초 시딩용 — 미분양은 2000-12부터 26년치가 있다)."""
    months = SUPPLY_MONTHS if months is None else months
    # 미분양은 시군구까지 담겨 월당 ~246행, 분양은 ~21행. 넉넉히 받아 뒤에서 자른다.
    need = 10 ** 9 if months == 0 else max((months + 2) * 260, 3000)
    # 시딩(months=0)은 26년치 전량이라 기간 필터를 걸지 않는다. 증분일 때만
    # 요청 구간을 좁혀 깊은 페이지를 피한다(미분양 56쪽 → 1쪽, 위 주석 참조).
    # 여유 +4개월은 소급 정정과 발표 지연을 덮는다 — need로 뒤에서 다시 자른다.
    rows = _rone_recent_rows(cfg['tbl'], need, cycle='MM',
                             since=None if months == 0 else _rone_since('MM', months + 4))
    out = {}
    for r in rows:
        t = (r.get('WRTTIME_IDTFR_ID') or '').strip()
        if len(t) != 6 or not t.isdigit():
            continue
        reg = _supply_region(r.get('CLS_FULLNM'))
        if reg not in regions:
            continue
        try:
            v = float(r['DTA_VAL'])
        except (TypeError, ValueError, KeyError):
            continue
        out.setdefault((int(t[:4]), int(t[4:6])), {})[reg] = v
    keys = sorted(out)
    return {k: out[k] for k in (keys if months == 0 else keys[-months:])}


def _fetch_supply_kosis(cfg, regions, months=None, get=None):
    """KOSIS 월간표에서 최근 months개월치 {(y,m):{region:val}} — R-ONE 경로(_fetch_supply_one)와 같은 모양.
       cfg['only'] 의 분류(부문·규모 '총합')와 항목 이름이 맞는 행만 쓴다. months=0 이면 전량(해마다 끊어 받는다 —
       한 달 약 420칸이라 40,000칸 상한에 걸린다)."""
    months = SUPPLY_MONTHS if months is None else months
    base = {'orgId': cfg['org'], 'tblId': cfg['tbl'], 'itmId': 'ALL', 'prdSe': 'M'}
    for i in range(1, cfg['objn'] + 1):
        base['objL%d' % i] = 'ALL'
    if months == 0:
        import datetime
        rows = []
        for y in range(2000, datetime.date.today().year + 1):
            try:
                rows += kosis(dict(base, startPrdDe='%d01' % y, endPrdDe='%d12' % y), get=get)
            except RuntimeError as e:
                if 'err 30' not in str(e):      # 그 해 자료 없음
                    raise
            time.sleep(0.15)
    else:
        # 여유 +4개월은 소급 정정과 발표 지연을 덮는다(R-ONE 경로와 같다) — 뒤에서 months 로 자른다.
        rows = kosis(dict(base, newEstPrdCnt=str(months + 4)), get=get)
    out = {}
    for r in rows if isinstance(rows, list) else []:
        if (r.get('ITM_NM') or '').strip() != cfg['itm']:
            continue
        if any((r.get(k) or '').strip() != v for k, v in cfg['only'].items()):
            continue
        t = (r.get('PRD_DE') or '').strip()
        if len(t) != 6 or not t.isdigit():
            continue
        reg = (r.get('C1_NM') or '').strip()
        reg = BASIC_REGMAP.get(reg, BUBBLE_SHORT.get(reg, reg))
        if reg not in regions:
            continue
        try:
            v = float(str(r['DT']).replace(',', ''))
        except (TypeError, ValueError, KeyError):
            continue
        out.setdefault((int(t[:4]), int(t[4:6])), {})[reg] = v
    keys = sorted(out)
    return {k: out[k] for k in (keys if months == 0 else keys[-months:])}


def fetch_supply(cfg, regions, months=None, get=None):
    """공급 계열 원천 조회의 입구 — cfg['via'] 로 KOSIS·R-ONE 을 가른다. 배치와 감시(check_freshness)가 같이 부른다.
    get 은 KOSIS 조회 함수(감시가 짧은 타임아웃 조회를 넘긴다 — kosis 참고)."""
    if cfg.get('via') == 'kosis':
        return _fetch_supply_kosis(cfg, regions, months, get=get)
    return _fetch_supply_one(cfg, regions, months)


def update_supply(stats, months=None, failed=None):
    changed = []
    del SUPPLY_STALLED[:]      # 회차마다 새로 센다
    base = list(((stats.get('준공') or {}).get('series') or {}).keys()) or list(WEEKLY_REGIONS)
    for name, cfg in SUPPLY_CONF.items():
        try:
            # 시딩(months=0)은 계열을 새로 짓는다. 지금은 merge_basic이 끝에 정렬하므로 순서 문제는 없지만,
            # ⚠️ 갈아 끼우는 것은 원천 조회·완비 검사를 **통과한 뒤**다 — 예전엔 fetch 앞에서 stats.pop(name, None) 을
            # 해서, 한 계열 조회가 실패한 회차에 그 계열의 저장 이력이 통째로 사라졌다(백로그 59). 실패하면
            # 저장분을 그대로 두고 다음 시딩 회차를 기다린다.
            seeded = months == 0
            fresh = seeded or name not in stats
            if fresh:
                D = {'dates': [], 'unit': cfg['unit'],
                     'series': {r: [] for r in base}, 'source': cfg['source']}
            else:
                D = stats[name]
            regions = set(D['series'])
            # ⚠️ 원천은 분양을 아직 광주·전남으로 따로 주고, 미분양도 통합 전 달은 두 이름이다. 저장 계열에는
            # '전남광주'만 있으므로, 조회 단계에서 지역 필터에 두 옛 이름을 함께
            # 넣어야 _merge_gj가 합칠 대상을 받는다. 이걸 빠뜨리면 두 지역이
            # 조회에서 버려져 전남광주가 비고, 롤업이 만든 '전국'이 그만큼
            # 줄어든다(2026-09-10 실측: 전국이 3,894호 모자랐다).
            fetched = fetch_supply(cfg, regions | set(_GJ_OLD), months)
            if not fetched:
                # 기간 필터가 비면 _rone_recent_rows 가 이미 전량 재조회로 되돌린 뒤다 — 26년치 표에서 '빈 응답'은
                # 정상일 수 없다. 실패로 올려 .fetch_failed(배치 알림 ℹ️ 줄)에 닿게 한다(전수리뷰 #8 — 예전엔 print 뿐).
                print('supply %s: 빈 응답 — 건너뜀(실패로 기록)' % name)
                if failed is not None:
                    failed.append(name)
                continue
            _merge_gj(fetched)
            # ⚠️ 완비 기준은 regions가 아니라 SUPPLY_SIDO(실제 시도 16곳)다.
            # regions는 저장 계열의 키라 예전엔 '기타광역시'·'기타지방'까지 안고 있었는데(2026-10-18 D2 로 수집에서 뺐다 —
            # drop_raw_aggregates), 그 둘은 _supply_region()이 중간 집계행이라고 **일부러 버리는** 이름이라
            # 원천 응답에 영영 나타나지 않는다. regions로 재면 missing이 절대 비지
            # 않아 **모든 달이 제외된다** — 2026-09-08~12 배치 로그에 'supply 분양:
            # 완비된 달이 없어 건너뜀'이 매 회차 찍혔고 미분양이 2026.06에 묶였다.
            # 원천 개편 때 조용히 틀린 값이 들어오는 걸 막으려던 가드가 반대로
            # 조용한 정지를 만든 것이다. SUPPLY_SIDO는 감시(check_freshness의
            # rone_latest_complete)가 쓰는 집합과 같아서 두 기준이 자동으로 맞는다.
            _drop_incomplete(fetched, SUPPLY_SIDO, name)
            if not fetched:
                print('supply %s: 완비된 달이 없어 건너뜀' % name)
                continue
            _supply_rollup(fetched, regions)
            D['source'] = cfg['source']     # 원천을 옮기면(미분양 R-ONE → KOSIS, 2026-10-07) 계열의 출처 칸도 따라간다
            n = merge_basic(D, fetched)
            if fresh:
                stats[name] = D             # 조회·완비 검사를 통과한 뒤에만 갈아 끼운다(백로그 59)
            if n:
                changed.append('%s(%d)' % (name, n))
            time.sleep(0.2)
        except Exception as e:
            if failed is not None:
                failed.append(name)
            print('supply %s skip: %s' % (name, e))
    return changed


# ---- 연간 계열 자동 갱신 --------------------------------------------------
# 연 1회 발표라 수동 시딩으로 두었더니 아무도 새 연도를 가져오지 않아 뒤처졌다
# (2026-07-30 감사에서 노후주택30년이 2025 미반영으로 발견). 배치에 편입한다.
# 표는 각 계열의 기존 값과 대조해 특정했다(전국 2024: 보급률 102.9·멸실 85,069·
# 아파트건설 333,452·노후 2,517,244가 아래 표에서 그대로 재현됨).
#   only: 그 컬럼이 해당 값인 행만 사용. region: 지역축이 없는 표의 고정 지역명.
#   shortmap: 원천이 '서울특별시' 같은 전체명이라 BUBBLE_SHORT로 축약해 맞춘다.
#   zero_missing: 원천의 0 은 값이 아니라 '없음'이다(0 이 될 수 없는 비율). 받을 때 버리고, 저장된 0 도 매 회차 칸 단위로 지운다.
ANNUAL_CONF = {
    # 보급률(주택 수 ÷ 가구 수 %)은 0 이 될 수 없다. 2026-08-08 '--heal-annual 보급률' 재조회가 새 지표가 없는 2005~2009(17곳)와
    # 세종 2010~2014 에 원천이 준 0 을 그대로 실어, 홈 통계 '주택보급률'이 0% 에서 100% 대로 뛰는 선을 그렸다(전수리뷰 A-4).
    '보급률':      {'org': '116', 'tbl': 'DT_MLTM_2100', 'objn': 1, 'dec': 1,
                    'itm': '보급률(다가구 구분거처 반영)', 'zero_missing': True},
    '주택멸실':    {'org': '116', 'tbl': 'DT_MLTM_5416', 'objn': 1, 'dec': 0,
                    'itm': '계'},
    # 같은 표에서 유형만 '아파트'로 좁힌 계열. 러닝재고(준공−멸실−적정)가 쓰는 건
    # 이쪽이다 — '계'는 단독이 절반 가까이(2024 전국 85,069호 중 39,169호)라
    # 아파트 재고에서 빼면 과대 차감된다. 2010~ 시도별 연간으로 모형 앵커(2010Q1)와
    # 시작점이 같다. 건축HUB 철거멸실관리대장은 2020년에서 끊겨 있어(전 기간 누적
    # 189,939세대 < KOSIS 2024 한 해 85,069호) 이걸 단일 소스로 쓴다.
    '아파트멸실':  {'org': '116', 'tbl': 'DT_MLTM_5416', 'objn': 1, 'dec': 0,
                    'itm': '아파트'},
    '아파트건설':  {'org': '116', 'tbl': 'DT_MLTM_692', 'objn': 2, 'dec': 0,
                    'itm': '계', 'only': {'C1_NM': '총합계', 'C2_NM': '계'},
                    'region': '전국'},
    '노후주택30년': {'org': '101', 'tbl': 'DT_1JU1521', 'objn': 2, 'dec': 0,
                    'itm': '아파트', 'only': {'C2_NM': '30년 이상'},
                    'shortmap': True},
}
ANNUAL_YEARS = 3                      # 최근 3개년 조회(소급 정정 흡수)
# 보급률을 두 조각(광주·전남)으로 다시 계산할 때만 받는 원자료(백로그 52) — 같은 원천 표의 같은 기준 항목이다.
# 보급률 = (주택수 합) ÷ (가구수 합) × 100 이며, 원천도 시도 합으로 전국을 만든다(로컬 14 확인, 검산 29/30 일치).
# 저장 계열(STATS)로는 싣지 않는다 — 비율을 다시 계산하는 재료로만 쓰고, 화면·감시에 새 계열을 늘리지 않는다.
HOUSING_CONF = {
    '주택수': {'org': '116', 'tbl': 'DT_MLTM_2100', 'objn': 1, 'dec': 1,
              'itm': '주택수(다가구 구분거처 반영)', 'zero_missing': True},
    '가구수': {'org': '116', 'tbl': 'DT_MLTM_2100', 'objn': 1, 'dec': 1,
              'itm': '가구수(등록센서스)', 'zero_missing': True},
}

# 시세(주간·월간)는 3년 히스토리를 매번 전량 재조회하면 R-ONE 페이징이 수십 회라
# 배치가 느리다(클라우드 40분의 83%). 과거 주/월은 소급수정 외엔 안 바뀌고 저장돼
# 있으며 main()의 병합이 저장분을 보존하므로, 실제 fetch는 최근 구간만 받는다.
# 서울 구별 상세(12주/12월)와 병합 겹침을 덮을 여유를 둔다 — 이 값을 넘겨 미조회된
# 과거가 필요하면 저장분이 이미 그 깊이를 갖고 있어 그래프는 온전하다.
RECENT_WEEKS = 20     # 주간 fetch 깊이 (서울 12주 + 여유). 그보다 옛 주는 병합이 보존(시도 weeks_hist·시군구 sgg_hist).
RECENT_MONTHS = 14    # 월간 fetch 깊이 (서울 12월 + 여유). 10년(120월)은 병합이 보존.

# 아파트 인허가(fetch_permits)의 지역 = 판정 모델의 지역 전부, 보여 주는 순서로.
# 홈 인허가 표가 이 순서 그대로 열을 세운다(CLAUDE.md: 목록 표시는 DISPLAY_ORDER).
# ⚠️ 예전엔 옛 15곳 목록(REG15, '광주'·'전남' 따로)에서 파생했다. 원천 DT_MLTM_1948이
# 2026.07분부터 '전남광주' 한 행만 내는데 그 이름이 목록에 없어 필터에서 버려졌고,
# 2026H2부터 광주·전남 두 칸이 모두 빈칸이 될 참이었다(2026-09-23 전체 점검). 같은 원천을
# 쓰는 STATS 인허가는 이미 '전남광주'로 받고 있었다 — 두 경로가 다른 지역을 봤다.
PERMIT_REGIONS = list(SZ.DISPLAY_ORDER)


def http_json(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:   # 순단(타임아웃 등)은 잠시 쉬고 재시도
            last = e
            time.sleep(3 * (i + 1))
    raise last


def kosis(params, get=None):
    """KOSIS getList 한 번. get 은 주소 → JSON 함수(기본 http_json — 60초·3번). 감시는 자기 짧은 조회(check_freshness.get_json)를
    넘긴다 — 감시 잡의 예산(FETCH_TIMEOUT)은 그 함수에 맞춰 셈해 두었다(2026-10-07 리뷰)."""
    q = dict(method='getList', apiKey=KEY, format='json', jsonVD='Y', **params)
    url = API + '?' + urllib.parse.urlencode(q)
    data = (get or http_json)(url)
    if isinstance(data, dict) and data.get('err'):
        raise RuntimeError('KOSIS err %s: %s' % (data.get('err'), data.get('errMsg')))
    return data


def discover(keyword):
    """통계표 이름으로 tblId 탐색 (국토부 116, 부동산원 408 하위 전체 훑기)"""
    assert KEY, 'KOSIS_API_KEY 필요'
    hits = []
    for vw in ['MT_ZTITLE']:
        stack = ['']
        seen = set()
        while stack:
            parent = stack.pop()
            q = dict(method='getList', apiKey=KEY, format='json', jsonVD='Y', vwCd=vw)
            if parent: q['parentListId'] = parent
            url = LIST_API + '?' + urllib.parse.urlencode(q)
            try:
                items = http_json(url)
            except Exception:
                continue
            if not isinstance(items, list): continue
            for it in items:
                lid = it.get('LIST_ID'); nm = it.get('LIST_NM') or it.get('TBL_NM') or ''
                tbl = it.get('TBL_ID')
                if tbl and keyword in nm:
                    hits.append((it.get('ORG_ID'), tbl, nm))
                    print('HIT', it.get('ORG_ID'), tbl, nm)
                if lid and lid not in seen and ('주택' in nm or '부동산' in nm or not parent):
                    seen.add(lid); stack.append(lid)
            time.sleep(0.15)
    return hits


# ---- permits: 아파트 인허가 월별 누계 → 반기 ----------------------------
# (규모별 표 DT_MLTM_1952로 '40㎡ 제외'를 만들던 _region_of/_fetch_period는 쓰는 곳이 없어
#  2026-09-23 전체 점검에서 걷어냈다. 아파트만 뽑을 수 없는 표라 유형별 표로 옮긴 뒤 남은 잔재다.)
def _fold_old_permits(out):
    """통합 전 두 이름(광주·전남)을 통합 지역(전남광주)으로 **합산**한다. out을 고쳐 돌려준다.

    호(물량) 단위라 합이 곧 정답이다. 규칙은 수집 경로 공통의 _fold_gj 다 — 원천 통합 행 우선,
    ⚠️ 두 조각이 **다 있을 때만** 더한다. 한쪽만 더하면 모자란 값이 정상값처럼 실리고,
    하반기 = 12월 누계 − 6월 누계 차감에서 가짜 급증·급감이 된다.
    """
    return _fold_gj(out)


def _fetch_apt_permits(prd_de):
    """아파트 인허가 누계(유형별 표 DT_MLTM_1948) → {지역: 호}.
    C1_NM=지역, C2_NM=주택유형. 규모별 표(1952)는 주택 전체라 아파트만 못 뽑아 이 표를 쓴다."""
    try:
        data = kosis({'orgId': '116', 'tblId': 'DT_MLTM_1948',
                      'objL1': 'ALL', 'objL2': 'ALL', 'objL3': 'ALL', 'objL4': 'ALL',
                      'itmId': 'ALL', 'prdSe': 'M', 'startPrdDe': prd_de, 'endPrdDe': prd_de})
    except RuntimeError as e:
        if 'err 30' in str(e):   # 해당 시점 데이터 없음
            return {}
        raise
    out = {}
    for row in data:
        if (row.get('C2_NM') or '').strip() != '아파트': continue
        if (row.get('C4_NM') or '').strip() != '아파트': continue
        reg = (row.get('C1_NM') or '').strip()
        reg = BASIC_REGMAP.get(reg, reg)      # 지방소계 → 지방, 총계 → 전국
        # 옛 이름(광주·전남)은 버리지 않고 받아 두었다가 아래에서 합친다. 2026.06까지는
        # 원천이 두 이름으로만 준다 — 여기서 버리면 전남광주의 과거가 통째로 빈다.
        if reg not in PERMIT_REGIONS and reg not in _GJ_OLD: continue
        try: out[reg] = int(float(row['DT']))
        except (TypeError, ValueError, KeyError): continue
    return _fold_old_permits(out)


def permit_ref(regions, rows):
    """지역별 [연간 저점, 연간 고점]. 인허가 표의 색 판정·참조선·각주가 전부 이걸 쓴다.

    ⚠️ 예전엔 시딩 때 한 번 만들고 손대지 않아, PERMIT_REGIONS에 전국·지방을 넣은
    회차에 그 둘만 ref가 없었다. 하필 '전국'이 탭의 기본 선택이라, 인허가를 처음
    여는 사람은 범례만 있고 색도 점선도 각주도 없는 화면을 봤다(2026-08-08 감사).
    이제 rows에서 매번 다시 만든다 — 지역이 늘면 자동으로 따라온다.
    """
    import collections
    cnt = collections.Counter(r['p'][:4] for r in rows)
    full = {y for y, n in cnt.items() if n == 2}      # 상·하반기가 다 있는 연도만
    ann = collections.defaultdict(dict)
    for r in rows:
        y = r['p'][:4]
        if y not in full:
            continue
        for k, rg in enumerate(regions):
            v = r['v'][k]
            if v is None:
                continue
            ann[rg][y] = ann[rg].get(y, 0) + v
    out = {}
    for rg in regions:
        ys = ann.get(rg) or {}
        if len(ys) >= 2:
            out[rg] = [min(ys.values()), max(ys.values())]
    return out


def fetch_permits():
    import datetime
    now = datetime.date.today()
    rows_out = []
    for y in range(2007, now.year + 1):
        h1 = _fetch_apt_permits('%d06' % y)
        time.sleep(0.15)
        v1 = [h1.get(r) for r in PERMIT_REGIONS]
        if any(v is not None for v in v1):
            rows_out.append({'p': '%dH1' % y, 'v': v1})
        cum = _fetch_apt_permits('%d12' % y)
        time.sleep(0.15)
        vc = [cum.get(r) for r in PERMIT_REGIONS]
        if any(v is not None for v in vc):
            v2 = [None if (a is None or b is None) else a - b for a, b in zip(vc, v1)]
            rows_out.append({'p': '%dH2' % y, 'v': v2})
    return rows_out


# ---- weekly: 주간 아파트 매매·전세 변동률 --------------------------------
# KOSIS 지역 분류코드: 서울 25개 구 = ^a70\d{5}$ (주간 C1, 월간 C2 공통).
# 이름만으로는 '중'·'강서' 등이 타 도시 구와 겹쳐 코드로 식별한다.
# KOSIS SGG 코드 → R-ONE 주간표(T244183132827305) CLS_ID. 월간(A_2024_00045)과
# CLS_ID 체계가 달라 별도. 재생성: python tools/gen_sgg_rone_map.py --weekly (예전 주석의 gen_map_wk.py 는 저장소에
# 없었다 — 전수리뷰 A-9). (KOSIS 폴백은 2026-07-28 제거)
SGG_RONE_CLS_WK = {"a901": 50261, "a902": 50262, "a908": 50264, "a909": 50263, "a0": 50001, "a7": 50008, "a7010101": 50043, "a7010102": 50044, "a7010103": 50045, "a7010201": 50047, "a7010202": 50048, "a7010203": 50049, "a7010204": 50050, "a7010205": 50051, "a7010206": 50052, "a7010207": 50053, "a7010208": 50054, "a7010301": 50056, "a7010302": 50057, "a7010303": 50058, "a7020101": 50060, "a7020102": 50061, "a7020103": 50062, "a7020104": 50063, "a7020105": 50064, "a7020106": 50065, "a7020107": 50066, "a7020201": 50067, "a7020202": 50068, "a7020203": 50069, "a7020204": 50070, "a8": 50016, "a80101": 50071, "a80104": 50075, "a80105": 50076, "a80201": 50081, "a80303": 50103, "a80304": 50097, "a80306": 50102, "a80307": 50098, "a80401": 50107, "a80402": 50106, "a80403": 50108, "a80404": 50109, "a80501": 50111, "a80502": 50112, "a80601": 50118, "a80603": 50253, "a80701": 50123, "a80702": 50121, "a80703": 50122, "a80704": 50120, "a9": 50124, "a903": 50254, "a904": 50127, "a905": 50128, "a906": 50129, "a907": 50130, "b1": 50025, "b10101": 50132, "b10102": 50133, "b10103": 50134, "b10104": 50135, "b10105": 50137, "b10106": 50136, "b10107": 50138, "b10108": 50139, "b10201": 50142, "b10202": 50143, "b10203": 50141, "b10204": 50144, "b10301": 50146, "b10302": 50148, "b10303": 50149, "b10304": 50147, "b2": 50150, "b201": 50151, "b202": 50152, "b203": 50153, "b204": 50154, "b205": 50155, "b206": 50156, "b207": 50157, "b208": 50158, "b3": 50159, "b301": 50160, "b302": 50161, "b303": 50162, "b304": 50163, "b305": 50164, "b4": 50165, "b401": 50166, "b402": 50167, "b403": 50168, "b404": 50169, "b405": 50170, "b5": 50171, "b501": 50172, "b502": 50173, "b503": 50174, "b504": 50175, "b505": 50176, "b6": 50033, "c1": 50177, "c101": 50178, "c102": 50179, "c103": 50180, "c104": 50181, "c105": 50182, "c106": 50183, "c107": 50184, "c2": 50185, "c201": 50186, "c20101": 50187, "c20102": 50188, "c20103": 50189, "c20104": 50190, "c203": 50191, "c204": 50192, "c206": 50193, "c3": 50194, "c301": 50195, "c302": 50196, "c303": 50197, "c304": 50198, "c305": 50199, "c306": 50200, "c307": 50201, "c308": 50202, "c309": 50203, "c311": 50205, "c312": 50206, "c313": 50204, "c4": 50207, "c401": 50208, "c402": 50209, "c403": 50210, "c404": 50211, "c405": 50212, "c406": 50213, "c407": 50214, "c408": 50215, "c5": 50216, "c501": 50217, "c502": 50218, "c503": 50219, "c504": 50220, "c505": 50221, "c506": 50222, "c6": 50223, "c601": 50227, "c602": 50230, "c603": 50224, "c60301": 50225, "c60302": 50226, "c604": 50228, "c605": 50229, "c606": 50231, "c607": 50232, "c608": 50233, "c609": 50234, "c610": 50235, "c611": 50236, "c7": 50237, "c701": 50238, "c70101": 50239, "c70102": 50240, "c70103": 50241, "c70104": 50242, "c702": 50243, "c703": 50255, "c704": 50244, "c705": 50245, "c706": 50246, "c707": 50247, "c708": 50248, "c709": 50249, "c8": 50250, "c801": 50251, "c802": 50252, "a802031": 50084, "a802032": 50085, "a802033": 50086, "a802034": 50087, "a801031": 50078, "a801032": 50079, "a801033": 50080, "a802021": 50089, "a802022": 50090, "a802023": 50091, "a801021": 50073, "a801022": 50074, "a806021": 50115, "a806022": 50116, "a806023": 50117, "a803011": 50094, "a803012": 50095, "a803013": 50096, "a803021": 50100, "a803022": 50101, "a803051": 50259, "a803052": 50256, "a803053": 50258, "a803054": 50257, "a80203": 50083, "a80103": 50077, "a80202": 50088, "a80102": 50072, "a80602": 50114, "a80301": 50093, "a80302": 50099, "a80305": 50104}

# 전국 상세 지도(ENJ식 시군구 타일)용 지역코드 — home-app.js NATION_TILE과 동일 집합
SGG_CODES = ["a0", "a7", "a7010101", "a7010102", "a7010103", "a7010201", "a7010202", "a7010203", "a7010204", "a7010205", "a7010206", "a7010207", "a7010208", "a7010301", "a7010302", "a7010303", "a7020101", "a7020102", "a7020103", "a7020104", "a7020105", "a7020106", "a7020107", "a7020201", "a7020202", "a7020203", "a7020204", "a8", "a80101", "a80102", "a801021", "a801022", "a80103", "a801031", "a801032", "a801033", "a80104", "a80105", "a80201", "a80202", "a802021", "a802022", "a802023", "a80203", "a802031", "a802032", "a802033", "a802034", "a80301", "a803011", "a803012", "a803013", "a80302", "a803021", "a803022", "a80303", "a80304", "a80305", "a803051", "a803052", "a803053", "a803054", "a80306", "a80307", "a80401", "a80402", "a80403", "a80404", "a80501", "a80502", "a80601", "a80602", "a806021", "a806022", "a806023", "a80603", "a80701", "a80702", "a80703", "a80704", "a9", "a901", "a902", "a903", "a904", "a905", "a906", "a907", "a908", "a909", "b1", "b10101", "b10102", "b10103", "b10104", "b10105", "b10106", "b10107", "b10108", "b10201", "b10202", "b10203", "b10204", "b10301", "b10302", "b10303", "b10304", "b2", "b201", "b202", "b203", "b204", "b205", "b206", "b207", "b208", "b3", "b301", "b302", "b303", "b304", "b305", "b4", "b401", "b402", "b403", "b404", "b405", "b5", "b501", "b502", "b503", "b504", "b505", "b6", "c1", "c101", "c102", "c103", "c104", "c105", "c106", "c107", "c2", "c201", "c20101", "c20102", "c20103", "c20104", "c203", "c204", "c206", "c3", "c301", "c302", "c303", "c304", "c305", "c306", "c307", "c308", "c309", "c311", "c312", "c313", "c4", "c401", "c402", "c403", "c404", "c405", "c406", "c407", "c408", "c5", "c501", "c502", "c503", "c504", "c505", "c506", "c6", "c601", "c602", "c603", "c60301", "c60302", "c604", "c605", "c606", "c607", "c608", "c609", "c610", "c611", "c7", "c701", "c70101", "c70102", "c70103", "c70104", "c702", "c703", "c704", "c705", "c706", "c707", "c708", "c709", "c8", "c801", "c802"]

# KOSIS SGG 코드 → R-ONE CLS_ID (월간 시군구를 R-ONE로 받기 위한 매핑).
# 부동산원 통계표 재구조화·행정구역 개편 시 갱신 필요.
#
# 재생성:  python tools/gen_sgg_rone_map.py            # 현재 값과 대조만
#          python tools/gen_sgg_rone_map.py --write    # tools/data/sgg_rone_cls.json 저장(현재에만 있는 코드가 있으면 거부)
# 저장소 안의 자료(SGG_CODES + 홈 SGG_QNAME)와 R-ONE 최신월 응답만으로 다시 만든다(2026-08-01 평평한 계층에서 일치 208).
# 시도 행은 배치와 같은 rone_sido_key 로 찾으므로 광주·전남이 '전남광주>' 밑으로 옮겨진 계층에서도 붙는다(전수리뷰 A-9).
# ⚠️ 이 표는 손으로 옮기는 표다 — 원천이 새 시군구를 내기 시작해도 저절로 붙지 않는다. 인천 신설 4구(a901·a902·a908·a909,
# 2026-07 개편)는 2026-08-01 재생성 때 월간 원천에 없어 빠졌고 그 뒤 다시 확인한 기록이 없다. 주간 매핑에는 있는데 이 표에
# 없는 코드는 배치 기록 ℹ️ 줄(batch_notes.sgg_map_gap_lines)이 알린다 — 키가 있는 세션이 재생성해 '신규'를 옮긴다.
SGG_RONE_CLS = {"a0": 500001, "a7": 500008, "a7010101": 530011, "a7010102": 530012, "a7010103": 530013, "a7010201": 530015, "a7010202": 530016, "a7010203": 530017, "a7010204": 530018, "a7010205": 530019, "a7010206": 530020, "a7010207": 530021, "a7010208": 530022, "a7010301": 530024, "a7010302": 530025, "a7010303": 530026, "a7020101": 530029, "a7020102": 530030, "a7020103": 530031, "a7020104": 530032, "a7020105": 530033, "a7020106": 530034, "a7020107": 530035, "a7020201": 530037, "a7020202": 530038, "a7020203": 530039, "a7020204": 530040, "a8": 500009, "a80101": 520018, "a80104": 520021, "a80105": 520022, "a80201": 520024, "a80303": 520030, "a80304": 520031, "a80306": 520033, "a80307": 520034, "a80401": 520036, "a80402": 520037, "a80403": 520038, "a80404": 520039, "a80501": 520041, "a80502": 520042, "a80601": 520044, "a80603": 520046, "a80701": 520048, "a80702": 520049, "a80703": 520050, "a80704": 520051, "a9": 500010, "a903": 510022, "a904": 510023, "a905": 510024, "a906": 510025, "a907": 510026, "b1": 500011, "b10101": 520063, "b10102": 520064, "b10103": 520065, "b10104": 520066, "b10105": 520067, "b10106": 520068, "b10107": 520069, "b10108": 520070, "b10201": 520072, "b10202": 520073, "b10203": 520074, "b10204": 520075, "b10301": 520077, "b10302": 520078, "b10303": 520079, "b10304": 520080, "b2": 500012, "b201": 510033, "b202": 510034, "b203": 510035, "b204": 510036, "b205": 510037, "b206": 510038, "b207": 510039, "b208": 510040, "b3": 500013, "b301": 510042, "b302": 510043, "b303": 510044, "b304": 510045, "b305": 510046, "b4": 500014, "b401": 510048, "b402": 510049, "b403": 510050, "b404": 510051, "b405": 510052, "b5": 500015, "b501": 510054, "b502": 510055, "b503": 510056, "b504": 510057, "b505": 510058, "b6": 500016, "c1": 500017, "c101": 510061, "c102": 510062, "c103": 510063, "c104": 510064, "c105": 510065, "c106": 510066, "c107": 510067, "c2": 500018, "c201": 510069, "c20101": 520119, "c20102": 520120, "c20103": 520121, "c20104": 520122, "c203": 510070, "c204": 510071, "c206": 510072, "c3": 500019, "c301": 510074, "c302": 520128, "c303": 520129, "c304": 510075, "c305": 510076, "c306": 510077, "c307": 510078, "c308": 510079, "c309": 510080, "c311": 510081, "c312": 510082, "c313": 510083, "c4": 500020, "c401": 510085, "c402": 520141, "c403": 520142, "c404": 510086, "c405": 510087, "c406": 510088, "c407": 510089, "c408": 510090, "c5": 500021, "c501": 510092, "c502": 510093, "c503": 510094, "c504": 510095, "c505": 510096, "c506": 510097, "c6": 500022, "c601": 510100, "c602": 510103, "c603": 510099, "c60301": 520157, "c60302": 520158, "c604": 510101, "c605": 510102, "c606": 510104, "c607": 510105, "c608": 510106, "c609": 510107, "c610": 510108, "c611": 510109, "c7": 500023, "c701": 510111, "c70101": 520171, "c70102": 520172, "c70103": 520173, "c70104": 520174, "c702": 520175, "c703": 510112, "c704": 510113, "c705": 510114, "c706": 510115, "c707": 510116, "c708": 510117, "c709": 510118, "c8": 500024, "c801": 510120, "c802": 510121, "a802031": 530060, "a802032": 530061, "a802033": 530062, "a802034": 530063, "a801031": 530048, "a801032": 530049, "a801033": 530050, "a802021": 530056, "a802022": 530057, "a802023": 530058, "a801021": 530045, "a801022": 530046, "a806021": 530085, "a806022": 530086, "a806023": 530087, "a803011": 530088, "a803012": 530089, "a803013": 530090, "a803021": 530067, "a803022": 530068, "a803051": 530094, "a803052": 530091, "a803053": 530093, "a803054": 530092, "a80203": 520026, "a80103": 520020, "a80202": 520025, "a80102": 520019, "a80602": 520045, "a80301": 520028, "a80302": 520029, "a80305": 520032, "a901": 530096, "a902": 530097, "a908": 530099, "a909": 530098}

# ---- R-ONE 주간 속보 (시도 18 + 서울 25구 + 시군구) ------------------------
# 주간·월간 시세는 부동산원 R-ONE 단일 소스다(KOSIS는 같은 데이터가 4~7일 늦음).
def _rone_since(cycle, back):
    """START_WRTTIME 값 — 주간은 YYYYMMDD, 월간은 YYYYMM. back은 개월 수."""
    d = datetime.date.today()
    y, m = d.year, d.month - back
    while m <= 0:
        y, m = y - 1, m + 12
    return '%04d%02d' % (y, m) + ('01' if cycle == 'WK' else '')


def _rone_recent_rows(tbl, need_rows, cycle='WK', since=None):
    """R-ONE 표의 최신 구간 행. since를 주면 서버측에서 기간을 잘라 받는다.

    ⚠️ 왜 기간 필터가 필요한가(2026-08-15): R-ONE은 과거부터 페이징돼 최신은 늘
    마지막 페이지다. 그런데 표가 크면 그 페이지 번호가 깊어지고(주간 매매 166,
    미분양 56), 서버가 그 요청을 간헐적으로 응답 없이 끊는다
    (RemoteDisconnected). 브라우저 UA로도, 3회 재시도로도 안 막혔다 —
    2026-08-11·14 감시와 배치가 미분양에서 실제로 이걸로 실패했다.
    START_WRTTIME을 붙이면 조회 대상이 줄어 페이지가 얕아진다(미분양
    55,987행/56쪽 → 492행/1쪽, 주간 165,993→6,249). 요청이 가벼워질 뿐
    받는 내용은 같다.

    ⚠️ 필터가 빈손이면 필터 없이 다시 받는다. since는 오늘 날짜에서 거꾸로
    계산하므로, 원천이 예상보다 더 뒤처져 있으면 창이 통째로 빌 수 있다.
    그때 조용히 빈 결과를 돌려주면 배치가 '원천에 자료가 없다'고 판단해
    계열이 갱신되지 않는다 — 성능 최적화가 데이터 사고가 되는 길이다.
    """
    def _fetch(start):
        base = {'KEY': RONE_KEY, 'Type': 'json', 'pSize': 1000,
                'STATBL_ID': tbl, 'DTACYCLE_CD': cycle}
        if start:
            base['START_WRTTIME'] = start
        d = http_json(RONE_API + '?' + urllib.parse.urlencode(dict(base, pIndex=1, pSize=1)))
        k = list(d.keys())[0]
        # 조회 결과가 없으면 표 블록 대신 {'RESULT':{'CODE':'INFO-200'}}가 온다 —
        # 그대로 인덱싱하면 KeyError로 죽어 아래 폴백이 영영 안 돈다.
        # ⚠️ INFO-200(자료 없음)만 빈 결과다. 인증·트래픽·표 폐지 같은 오류 코드까지 []로 돌려주면 부른 쪽이
        # '원천에 자료가 없다'로 읽어 실패 기록 없이 넘어가거나(공급), 월세처럼 빈 값으로 덮는다(전수리뷰 #3·#8).
        if k == 'RESULT':
            res = d.get('RESULT') or {}
            code = str(res.get('CODE') or '')
            if code != 'INFO-200':
                raise RuntimeError('R-ONE %s %s: %s' % (tbl, code or '?', res.get('MESSAGE') or ''))
            return []
        if not isinstance(d[k], list):
            return []
        total = d[k][0]['head'][0]['list_total_count']
        got = []
        p = (total + 999) // 1000
        while p >= 1 and len(got) < need_rows:
            d = http_json(RONE_API + '?' + urllib.parse.urlencode(dict(base, pIndex=p)))
            k = list(d.keys())[0]
            got = d[k][1]['row'] + got
            p -= 1
            time.sleep(0.15)
        return got

    rows = _fetch(since)
    if since and not rows:
        print('rone %s: START_WRTTIME=%s 구간이 비었다 — 전량 조회로 되돌린다'
              % (tbl, since))
        rows = _fetch(None)
    return rows


# R-ONE 이 우리 지역 이름과 다르게 부르는 행. 평평한 이름으로 못 찾을 때만 쓰지 않고 **늘** 이 이름으로 찾는다.
RONE_ALIAS = {'지방': '지방권'}


def rone_sido_key(names, name):
    """R-ONE 계층 이름(CLS_FULLNM) 모음에서 우리 지역 name 의 행 키. 못 찾으면 None. **계층 개편을 자동으로 따라간다.**

    names 는 이름 목록이든 {이름: 값} 이든 된다(있는지 보고 훑기만 한다). 규칙: RONE_ALIAS 로 원천 이름을 고른 뒤, 평평한
    이름이 있으면 그것, 없으면 '>이름'으로 끝나는 키 중 **가장 얕은 것**(시군구가 아니라 시도를 집는다).

    ⚠️ 이 함수 하나를 주간·월간 시세 수집(fetch_weekly_rone·fetch_monthly_rone)과 감시(check_freshness.check_region_rows)가
    함께 쓴다(전수리뷰 A-7). 예전엔 두 수집 함수 안의 클로저 둘과 감시의 거울 하나, 세 벌이었고 일치 시험은 원문에 규칙
    문자열이 하나라도 있는지만 봐서 월간 쪽 별칭 하나만 바뀌어도(→ 월간 '지방' 열 통째 None) 관련 시험이 모두 초록이었다.
    ⚠️ 예전엔 '전남광주>광주' 같은 전체 경로를 하드코딩했다. R-ONE 이 상위 묶음을 바꾸면(2026-07 에 '전남광주'가 새로 생겼다)
    그 즉시 그 지역이 통째로 None 이 된다 — 시점은 최신이고 합계 검사 대상도 아니라 **아무 경보 없이 값만 빈다**(2026-08-26
    리뷰). 이 프로젝트는 같은 함정에 강원·전북으로 두 번, 광주·전남으로 15개월 당했다(2026-08-07 감사 — 2025-05 부터
    '광주'·'전남'이 '전남광주>광주'·'전남광주>전남'으로 옮겨 갔는데 평평한 이름만 찾았다).
    """
    key = RONE_ALIAS.get(name, name)
    if key in names:
        return key
    cand = [k for k in names if k.endswith('>' + key)]
    if not cand:
        return None
    return min(cand, key=lambda k: k.count('>'))


def rone_sido_value(snap, name):
    """한 시점 {R-ONE 계층 이름: 값}에서 우리 지역 name 의 값. 계층 규칙은 rone_sido_key.

    ⚠️ 원천이 통합 마디('전남광주')를 빼고 조각('전남광주>광주'·'>전남')만 주는 회차가 있다 — 2025-05~2026-07 월간
    13달·주간 11주가 그래서 전남광주 열이 통째로 비어 있었다(로컬 15 결과 4, 백로그 53). 그때는 두 조각을
    W_GJ 가중평균한다(지수·비율이라 합이 아니다 — merge_regions.WEIGHTED·_size_fold_old 와 같은 정본).
    조각이 하나라도 없거나 값이 비면 None — 한쪽으로 채우면 그 칸이 한 도시 값으로 바뀐다.
    """
    k = rone_sido_key(snap, name)
    if k is not None:
        return snap[k]
    if name != _GJ_NEW:
        return None
    gk, jk = (rone_sido_key(snap, n) for n in _GJ_OLD)
    if gk is None or jk is None or snap[gk] is None or snap[jk] is None:
        return None
    return W_GJ * snap[gk] + (1 - W_GJ) * snap[jk]


def rone_seoul_gu(snap):
    """{CLS_FULLNM: 값} 한 시점에서 서울 구 값 {구 이름: 값}(계층 마지막 조각을 이름으로). 주간·월간 수집이 같이 쓴다."""
    out = {}
    for full, v in snap.items():
        if full.startswith('서울>') and full.endswith('구'):
            out[full.rsplit('>', 1)[-1]] = v
    return out


def fetch_weekly_rone(weeks=None):
    weeks = weeks or RECENT_WEEKS   # 최근 구간만 — 3년 히스토리는 main() 병합이 보존
    need = (weeks + 2) * 240        # 주당 ~236행
    need = max(need, 12000)   # 시군구(236지역)는 최신주 전량이 여러 페이지에 흩어져 있어 넉넉히
    by, by_cls = {}, {}   # by=이름키(시도/서울구), by_cls=CLS_ID키(시군구 지도용)
    # 주간표는 165,993행으로 가장 깊다(166쪽) — 필요한 건 최근 weeks주뿐이다.
    since = _rone_since('WK', (weeks // 4) + 3)
    for key, tbl in RONE_TBL.items():
        m, mc = {}, {}
        for r in _rone_recent_rows(tbl, need, since=since):
            full = (r.get('CLS_FULLNM') or '').strip()
            cid = r.get('CLS_ID')
            t = (r.get('WRTTIME_DESC') or '').strip()
            try: v = float(r['DTA_VAL'])
            except (TypeError, ValueError, KeyError): continue
            if len(t) == 10:
                m.setdefault(t, {})[full] = v
                if cid is not None: mc.setdefault(t, {})[cid] = v
        by[key] = m; by_cls[key] = mc
        time.sleep(0.2)
    dates = sorted(set(by['maega']) & set(by['jeonse']))[-(weeks + 1):]
    if len(dates) < 2:
        raise RuntimeError('R-ONE 주간 데이터 부족')

    def sido(week, name):
        """시도 이름 → 그 주의 값(계층 규칙은 rone_sido_key, 통합 마디가 없는 주는 두 조각 가중평균 — rone_sido_value)."""
        return rone_sido_value(week, name)

    seoul_gu = rone_seoul_gu

    def chg(a, b):
        return None if (a in (None, 0) or b is None) else round((b / a - 1) * 100, 4)

    rows, se_rows = [], []
    gus = sorted(seoul_gu(by['maega'][dates[-1]]))
    for prev, cur in zip(dates, dates[1:]):
        rows.append({'p': cur,
                     'ma': [chg(sido(by['maega'][prev], r), sido(by['maega'][cur], r)) for r in WEEKLY_REGIONS],
                     'je': [chg(sido(by['jeonse'][prev], r), sido(by['jeonse'][cur], r)) for r in WEEKLY_REGIONS]})
        ma_p, ma_c = seoul_gu(by['maega'][prev]), seoul_gu(by['maega'][cur])
        je_p, je_c = seoul_gu(by['jeonse'][prev]), seoul_gu(by['jeonse'][cur])
        se_rows.append({'p': cur,
                        'ma': [chg(ma_p.get(g), ma_c.get(g)) for g in gus],
                        'je': [chg(je_p.get(g), je_c.get(g)) for g in gus]})
    # 시군구 지도(전국 187) — R-ONE 주간표에서 직접 산출(KOSIS 수일 지연 회피).
    # 미매핑 코드는 값이 None으로 남는다(지도에서 '·' 표기).
    sg_rows = []
    for prev, cur in zip(dates, dates[1:]):
        mp, mc2 = by_cls['maega'].get(prev, {}), by_cls['maega'].get(cur, {})
        jp, jc2 = by_cls['jeonse'].get(prev, {}), by_cls['jeonse'].get(cur, {})
        sg_rows.append({'p': cur,
            'ma': [chg(mp.get(SGG_RONE_CLS_WK.get(c)), mc2.get(SGG_RONE_CLS_WK.get(c))) for c in SGG_CODES],
            'je': [chg(jp.get(SGG_RONE_CLS_WK.get(c)), jc2.get(SGG_RONE_CLS_WK.get(c))) for c in SGG_CODES]})
    return {'regions': WEEKLY_REGIONS, 'rows': rows,
            'seoul': {'regions': gus, 'rows': se_rows[-CONF['weekly']['sgg_hist']:]},
            'sgg': {'codes': SGG_CODES, 'rows': sg_rows[-CONF['weekly']['sgg_hist']:]},
            'note': '주간 아파트 매매·전세가격지수 변동률(%) · 발표 당일 반영'}



def _no_wo(r):
    """행에 월세 값이 하나도 없나 — wo 키가 없거나, 목록이 전부 None."""
    w = r.get('wo')
    return not isinstance(w, list) or all(v is None for v in w)


def _keep_wolse(new_rows, cur_rows, new_cols=None, cur_cols=None):
    """새 rows에 wo(월세)가 없는데(키 없음·전부 None) 기존에 값이 있으면 살려 준다. KOSIS 폴백 시절
    월세 12개월이 통째로 지워진 실사고(2026-07)의 재발 방지.

    ⚠️ 예전 판정은 'wo 키가 없을 때'뿐이었는데 fetch_monthly_rone 은 wo 를 늘 목록으로 만들어서, 월세 표만
    빈 응답인 회차에 [None,…] 목록이 14달 창을 통째로 덮었다 — 이 방어선은 실제 경로에서 한 번도 돌지 않았다
    (전수리뷰 #3). 열 목록(new_cols·cur_cols)을 주면 이름으로 옮겨 싣는다(서울구 열은 회차마다 다시 만든다)."""
    if not (new_rows and cur_rows):
        return
    old = {r['p']: r.get('wo') for r in cur_rows if not _no_wo(r)}
    move = new_cols is not None and cur_cols is not None and list(new_cols) != list(cur_cols)
    idx = {c: i for i, c in enumerate(cur_cols or [])}
    for r in new_rows:
        if _no_wo(r) and r['p'] in old:
            w = old[r['p']]
            if move:
                if len(w) != len(cur_cols):
                    continue
                w = [w[idx[c]] if c in idx else None for c in new_cols]
            r['wo'] = list(w)


def _cols(blk):
    """행 값 배열의 열 이름 목록. 서울구·시도는 'regions', 시군구는 'codes'."""
    return (blk or {}).get('regions') or (blk or {}).get('codes')


def _align_rows(rows, old_cols, new_cols, label=''):
    """옛 열 목록(old_cols)으로 쌓인 rows를 새 열 목록(new_cols) 기준으로 **이름으로** 다시 놓는다.

    ⚠️ 왜 필요한가: 과거 행은 값만 배열로 들고 있고 열 이름은 블록에 하나뿐이다. 병합 결과의
    열 목록은 최신 응답의 것이라, 구가 하나 생기거나(인천 신설구 2026-07) 사라지거나 이름이
    바뀌면 156주치 옛 행이 **한 칸씩 밀린 채** 새 이름으로 읽힌다 — 강남구 값이 강동구로
    그려지고 아무 검사도 빨개지지 않는다(2026-09-23 전체 점검). 이름이 같으면 그대로 두고,
    다르면 이름으로 옮긴다. 새로 생긴 열의 과거는 None(모른다), 사라진 열의 과거는 버리고 알린다.
    (주간·월간 **시도** 열은 모델 상수 WEEKLY_REGIONS 라 열이 사라지는 것은 모델 결정 — 2026-09-10 처럼
    merge_regions 로 이력을 먼저 옮긴 뒤다. 응답에서 열을 만드는 서울구·시군구 블록은 _merge_hist 가
    옛 열 ∪ 새 열을 넘기므로 이력 있는 열이 여기서 사라지지 않는다.)
    """
    # 새 응답에 열이 하나도 없으면(그 주 서울 구 행이 통째로 빠진 응답) 옮길 기준이 없다.
    # list(None) 으로 죽어 주간 섹션 전체를 잃지 말고 예전처럼 그대로 둔다(2026-09-23 재검토).
    if not rows or old_cols is None or not new_cols or list(old_cols) == list(new_cols):
        return rows
    gone = [c for c in old_cols if c not in set(new_cols)]
    born = [c for c in new_cols if c not in set(old_cols)]
    print('::warning::%s 열 목록이 바뀌어 과거 %d행을 이름으로 다시 맞춘다(사라짐 %s · 새로 생김 %s)'
          % (label or '시계열', len(rows), ', '.join(map(str, gone)) or '없음',
             ', '.join(map(str, born)) or '없음'))
    return _reindex_rows(rows, old_cols, new_cols)


def _reindex_rows(rows, old_cols, new_cols):
    """rows 의 값 배열을 old_cols 순서에서 new_cols 순서로 이름으로 옮긴다(없는 열은 None). 알림 없음."""
    idx = {c: i for i, c in enumerate(old_cols)}
    out = []
    n_old = len(old_cols)
    for r in rows:
        r2 = dict(r)
        for k, v in r.items():
            if isinstance(v, list) and len(v) == n_old:
                r2[k] = [v[idx[c]] if c in idx else None for c in new_cols]
            elif isinstance(v, list):
                # 길이가 열 목록과 다르면 어느 열인지 알 수 없다 — 밀린 값을 싣느니 비운다.
                r2[k] = [None] * len(new_cols)
        out.append(r2)
    return out


def _hold_sido_empty(monthly, cur, failed=None, tag='monthly', unit='달'):
    """월간 응답에서 **시도 값(매매·전세)이 전부 빈 달**은 싣지 않는다(전수리뷰 T2-2, 2026-10-18 결정).

    원천이 시도 이름·계층을 바꾸면(2025-05 광주·전남이 '전남광주>광주'로 옮겨 간 전례) fetch_monthly_rone 의 sido() 가 이름을
    못 찾아 그 달 시도 칸이 전부 None 이 된다. 그대로 실으면 /monthly/ 시도 표가 '·'로 비고, 개편이 창(최근 RECENT_MONTHS 달)
    전체에 걸리면 저장된 시도 값이 None 으로 덮인다. '원천 분류가 바뀐 달은 보류한다'(데이터 원칙, _drop_incomplete 와 같은 꼴):
      - 저장분에 있던 달은 저장된 시도 행을 그대로 쓴다(열은 이름으로 맞춘다).
      - 저장분에 없던 새 달은 시도·서울구·시군구 세 블록 모두에서 뺀다(그 달을 통째로 보류 — 화면마다 다른 달을 보이지 않게).
    다음 회차에 원천이 시도를 채우면 그때 들어오고, 계속 비면 감시가 우리 최신 달이 원천보다 늦은 것으로 잡는다. 보류한
    회차는 failed 에 'monthly:시도 결측 보류'로 남긴다(.fetch_failed → 배치 알림 ℹ️ 줄). 집계(전국·수도권·지방) 열은 보지
    않는다 — 집계만 남은 달이 바로 이 모양이다. 월세(wo)는 원래 늦게 붙는 계열이라 판정에 넣지 않는다.

    주간도 같은 함수를 탄다(tag='weekly', unit='주' — 2026-11-13 전수 리뷰). 주간 수집도 같은 sido() 로 시도 행을 찾으므로 같은
    회차에 시도 칸이 전부 None 이 되는데, 주간에는 이 보류가 없어 저장된 최근 주들의 시도 값이 '주간소급수정'이라는 이름으로
    None 에 덮였다(스텁 재현: 시도 값 756칸 → 0칸, 실패 기록 없음).
    """
    regs = monthly.get('regions') or []
    idx = [i for i, r in enumerate(regs) if r in SZ.ORDER and r not in SZ.AGG]
    if not idx or not monthly.get('rows'):
        return []

    def empty(row):
        return all(i >= len(row.get(k) or []) or row[k][i] is None for k in ('ma', 'je') for i in idx)
    cur = cur or {}
    saved = {r['p']: r for r in cur.get('rows') or []}
    held, rows, gone = [], [], _one_sido_gone(monthly['rows'], idx)
    for row in monthly['rows']:
        if not empty(row):
            rows.append(row)
            continue
        held.append(row['p'])
        if row['p'] in saved:
            rows += _reindex_rows([copy.deepcopy(saved[row['p']])], cur.get('regions') or regs, regs)
    if not held:
        _hold_one_sido(monthly, saved, cur, regs, gone, failed, tag, unit)
        return []
    monthly['rows'] = rows
    _hold_one_sido(monthly, saved, cur, regs, gone, failed, tag, unit)
    new = [p for p in held if p not in saved]
    for part in ('seoul', 'sgg'):
        if monthly.get(part) and new:
            monthly[part]['rows'] = [r for r in monthly[part].get('rows') or [] if r.get('p') not in new]
    print('::warning::%s: 시도 값이 전부 빈 %s %s — 저장값을 지키고 새 %s(%s)은 보류한다(원천 시도 이름·계층 확인)'
          % (tag, unit, ', '.join(held), unit, ', '.join(new) or '없음'))
    if failed is not None:
        failed.append('%s:시도 결측 보류' % tag)
    return held


def _one_sido_gone(rows, idx):
    """받은 응답의 모든 시점에서 매매·전세가 빈 시도 칸 번호 — 빈 시점을 저장분으로 되돌리기 **전에** 세야 한다."""
    return [i for i in idx if all(i >= len(r.get(k) or []) or r[k][i] is None for r in rows for k in ('ma', 'je'))]


def _hold_one_sido(block, saved, cur, regs, gone, failed, tag, unit):
    """응답의 **모든** 시점에서 매매·전세가 빈 시도 하나는 저장된 값을 지킨다(2026-12-25 전체 리뷰).

    위 보류는 시도가 '전부' 빌 때만 선다. 원천이 한 시도의 이름만 바꾸면('강원' → '강원특별자치도') 그 시도만 창 전체(최근 20주·
    14달)가 None 으로 덮이고 '소급수정'으로 기록됐다. 응답에 값이 한 칸이라도 있으면 건드리지 않는다 — 원천이 어느 시점 값만
    거둔 것은 원천을 따른다. 저장분에 없던 새 시점은 빈 채로 실린다(다른 시도의 새 값을 막지 않는다).
    """
    rows, old_regs = block['rows'], cur.get('regions') or regs

    def val(row, k, i):
        return row[k][i] if isinstance(row.get(k), list) and i < len(row[k]) else None
    lost = []
    for i in gone:
        if regs[i] not in old_regs:
            continue
        j, hit = old_regs.index(regs[i]), False
        for r in rows:
            old = saved.get(r['p']) or {}
            for k in ('ma', 'je', 'wo'):
                v = val(old, k, j)
                if v is not None and isinstance(r.get(k), list) and i < len(r[k]) and r[k][i] is None:
                    r[k][i], hit = v, True
        if hit:
            lost.append(regs[i])
    if lost:
        print('::warning::%s: %s 값이 받은 %s 모두에서 비었다 — 저장값을 지킨다(원천 이름·계층 확인)' % (tag, ', '.join(lost), unit))
        if failed is not None:
            failed.append('%s:%s 결측 보류' % (tag, '·'.join(lost)))


def _union_cols(old_cols, new_cols):
    """새 열 목록에 옛 열 중 빠진 것을 **옛 순서 자리에** 끼운 목록. 둘 다 정렬돼 있으면 결과도 정렬된다."""
    out = list(new_cols)
    have = set(out)
    prev = None
    for c in old_cols:
        if c not in have:
            out.insert(out.index(prev) + 1 if prev is not None else 0, c)
            have.add(c)
        prev = c
    return out


def _has_value(rows, j):
    """rows 의 j 번째 열에 None 아닌 값이 하나라도 있나(값 배열 필드 전부)."""
    return any(isinstance(v, list) and j < len(v) and v[j] is not None
               for r in rows for v in r.values())


def _merge_hist(new, cur, keep, label='', failed=None):
    """시군구·서울구 시계열도 시도처럼 과거를 살린다.
    매 실행은 최근 구간만 받아오므로, 이게 없으면 통째 교체돼 히스토리가 12개에서
    영영 늘지 않는다(구 단위 그래프가 '최근 12개'에 갇히던 원인).
    열 목록이 바뀌었으면 옛 행을 이름으로 다시 맞춘 뒤 붙인다(_align_rows).

    ⚠️ **이력이 있는 열은 버리지 않는다.** 서울구 열 목록은 고정 상수가 아니라 매 회차 응답의 최신 주
    매매값에서 다시 만든다(fetch_weekly_rone·fetch_monthly_rone 의 gus). 그래서 최신 주에 구 하나가 빠진
    부분 응답(페이지 경계에서 행이 밀리거나 그 칸 DTA_VAL 이 비는 회차) 한 번이면, 예전 코드는 그 구의
    창 밖 이력(주간 136주·월간 106달)을 영구히 지웠다 — 창 밖은 다시 받지 않고 --heal-price 도 서울구
    블록은 안 고친다. 다음 회차에 구가 돌아와도 '새 열'이라 과거가 전부 None 이었다(2026-09-26 데이터
    감사 #8). 이제 열 목록은 옛 열 ∪ 새 열이고, 응답에 없는 열의 이번 구간 값은 None(모름)이다.
    한 칸도 값이 남지 않은 열(이력이 keep 밖으로 다 밀려난 열)만 뺀다.
    응답에서 열이 빠진 회차는 failed 에 '<label> 열 빠짐(이름)'으로 남긴다(.fetch_failed → 배치 알림 ℹ️ 줄).
    """
    if not (new and new.get('rows')):
        return cur if (cur and cur.get('rows')) else new
    if not (cur and cur.get('rows')):
        return new
    old_cols, new_cols = _cols(cur), _cols(new)
    if old_cols and not new_cols:
        # 응답에 열이 하나도 없다(최신 주에 서울 구 행이 통째로 빠진 부분 응답 — fetch_*_rone 의 gus 가 빈다).
        # 예전엔 _cols 가 [] 를 None 으로 보아 gone 이 비고 regions=[] 블록이 저장돼, 실데이터를 읽는 게이트 시험이
        # regions[0] IndexError 로 그날 커밋 전체를 막았다(전수리뷰 #4). 합집합 경로로 보내면 창 안 기존 값을 이번 회차
        # None 으로 덮고 창 밖으로 밀리는 한 주를 영구히 잃으므로, 직전 블록을 그대로 두고 부분 실패로만 남긴다.
        name = label or '시계열'
        print('::warning::%s 응답에 열이 하나도 없다 — 직전 블록을 그대로 둔다' % name)
        if failed is not None:
            failed.append('%s 열 빠짐(전부)' % name)
        return cur
    first = new['rows'][0]['p']
    older = [r for r in cur['rows'] if r['p'] < first]
    key = 'regions' if (new.get('regions') is not None) else 'codes'
    gone = [c for c in (old_cols or []) if new_cols and c not in set(new_cols)]
    if gone:
        name = label or '시계열'
        print('::warning::%s 응답에서 열이 빠졌다(%s) — 이력을 지키려고 열을 남기고 이번 구간은 비운다'
              % (name, ', '.join(map(str, gone))))
        if failed is not None:
            failed.append('%s 열 빠짐(%s)' % (name, '·'.join(map(str, gone))))
        cols = _union_cols(old_cols, new_cols)
        new = dict(new)
        new['rows'] = _reindex_rows(new['rows'], new_cols, cols)
        new[key] = cols
    if older:
        older = _align_rows(older, old_cols, _cols(new), label)
        new = dict(new)
        new['rows'] = (older + new['rows'])[-keep:]
    # 이력이 keep 밖으로 다 밀려나 값이 한 칸도 남지 않은 옛 열만 뺀다(정말로 없어진 열).
    if gone:
        cols = _cols(new)
        dead = {c for j, c in enumerate(cols) if c in gone and not _has_value(new['rows'], j)}
        if dead:
            live = [c for c in cols if c not in dead]
            new = dict(new)
            new['rows'] = _reindex_rows(new['rows'], cols, live)
            new[key] = live
    return new


def _rone_cls_rows(tbl, cls_id, cycle='WK'):
    """R-ONE 표에서 **지역 하나**(CLS_ID)의 전 기간 행. 주간 한 지역은 760행 남짓이라 한두 쪽이면 끝난다.

    표 전량(주간 매매 166쪽)을 깊은 쪽부터 거슬러 받는 길은 쪽마다 느리고 끊겨, 2026-12-05 과거분 붙이기가 1시간 제한에
    걸렸다. 지역으로 좁히면 조회 대상이 작아 얕은 쪽만 읽는다. ⚠️ 서버가 CLS_ID 를 무시하면 표 전량이 온다 — 건수가
    한 지역치고 터무니없으면(5000 초과) 조용히 받지 않고 멈춘다.
    """
    base = {'KEY': RONE_KEY, 'Type': 'json', 'pSize': 1000, 'STATBL_ID': tbl, 'DTACYCLE_CD': cycle, 'CLS_ID': cls_id}
    got, p, total = [], 1, None
    while total is None or len(got) < total:
        d = http_json(RONE_API + '?' + urllib.parse.urlencode(dict(base, pIndex=p)))
        k = list(d.keys())[0]
        if k == 'RESULT':
            res = d.get('RESULT') or {}
            code = str(res.get('CODE') or '')
            if code != 'INFO-200':
                raise RuntimeError('R-ONE %s CLS_ID=%s %s: %s' % (tbl, cls_id, code or '?', res.get('MESSAGE') or ''))
            break
        total = d[k][0]['head'][0]['list_total_count']
        if total > 5000:
            raise RuntimeError('R-ONE %s CLS_ID=%s: %d행 — 지역 필터가 듣지 않는다' % (tbl, cls_id, total))
        page = d[k][1]['row']
        if not page:
            break
        got += page
        p += 1
        time.sleep(0.15)
    # 서버가 지역 필터를 반쯤만 들어 남의 지역 행이 섞여 와도 그 지역 것만 돌려준다 — 섞인 행이 이 지역 값으로 저장되면
    # 과거분이 다른 지역 숫자로 덮인다(코드 리뷰 25차). 버린 행이 있으면 로그에 남긴다.
    mine = [r for r in got if str(r.get('CLS_ID')) == str(cls_id)]
    if len(mine) != len(got):
        print('  ⚠️ R-ONE %s CLS_ID=%s: 다른 지역 행 %d건을 버렸다' % (tbl, cls_id, len(got) - len(mine)))
    return mine


def fetch_weekly_sido_history():
    """시도 주간 변동률을 **원천의 첫 주부터** — 지역 하나씩 받아 조립한다(--backfill-weekly 전용, 시군구·서울구는 받지 않는다).

    ① 최근 두 달치로 '계층 이름 → CLS_ID'를 읽고(계층 규칙은 정기 배치와 같은 rone_sido_key), ② 우리 지역이 가리키는 마디만
    _rone_cls_rows 로 전 기간을 받는다. 통합 마디('전남광주')가 없는 옛 주를 위해 두 조각도 늘 함께 받는다(rone_sido_value 가
    그 주만 가중평균한다). 변동률 계산은 fetch_weekly_rone 과 같다(직전 조사 주 대비, 소수 넷째 자리).
    """
    since = _rone_since('WK', 2)
    by = {}
    for key, tbl in RONE_TBL.items():
        cid_of = {}
        for r in _rone_recent_rows(tbl, 3000, since=since):
            full = (r.get('CLS_FULLNM') or '').strip()
            if full and r.get('CLS_ID') is not None:
                cid_of[full] = r['CLS_ID']
        need = {}
        for name in list(WEEKLY_REGIONS) + list(_GJ_OLD):
            k = rone_sido_key(cid_of, name)
            if k is not None:
                need[k] = cid_of[k]
        # 지역마다 따로 본다 — 개수로만 보면 시도 몇 곳이 빠져도 통과해, 붙인 수백 주가 그 칸만 영구히 비었다(2026-12-06 코드 리뷰).
        # 전남광주는 두 조각(광주·전남)이 늘 있어야 한다 — 통합 전 주에는 조각만 있어(rone_sido_value 가 가중평균) 한 조각이라도 빠지면
        # 통합 마디가 있어도 옛 주 칸이 모두 빈다(2026-12-06 코드 리뷰 2차). 통합 마디 자체는 없어도 된다.
        miss = [n for n in WEEKLY_REGIONS if n != _GJ_NEW and rone_sido_key(cid_of, n) is None]
        miss += [g for g in _GJ_OLD if rone_sido_key(cid_of, g) is None]
        if miss:
            raise RuntimeError('R-ONE %s: 시도 마디를 못 찾았다(%s)' % (tbl, ', '.join(miss)))
        m = {}
        for full, cid in need.items():
            got = _rone_cls_rows(tbl, cid)
            if not got:
                raise RuntimeError('R-ONE %s: %s(CLS_ID=%s) 행이 하나도 없다' % (tbl, full, cid))
            for r in got:
                t = (r.get('WRTTIME_DESC') or '').strip()
                try: v = float(r['DTA_VAL'])
                except (TypeError, ValueError, KeyError): continue
                if len(t) == 10:
                    m.setdefault(t, {})[full] = v
            time.sleep(0.2)
        by[key] = m
    dates = sorted(set(by['maega']) & set(by['jeonse']))
    if len(dates) < 2:
        raise RuntimeError('R-ONE 주간 데이터 부족')

    def chg(a, b):
        return None if (a in (None, 0) or b is None) else round((b / a - 1) * 100, 4)

    # 변동은 두 표에 함께 있는 조사일의 이웃끼리 셈한다 — 매주 받는 길(fetch_weekly_rone)이 써 온 규칙 그대로다. 두 길이 같은 값을
    # 내는지는 test_daily_weekly_fetch_and_backfill_follow_one_week_rule 이 묶는다. 한 표에만 빠진 주를 빈칸으로 두는 규칙(29·32차)은
    # 매주 저장 경로의 보류 장치(_hold_sido_empty)가 빈 시도 행을 원천 계층 변경으로 읽어 그 주를 보류하거나 최신 주를 통째로
    # 빼서 되돌렸다(2026-12-10 마지막 검토). 원천이 한 표에서만 주를 빠뜨린 적은 아직 없다.
    rows = [{'p': cur,
             'ma': [chg(rone_sido_value(by['maega'][prev], r), rone_sido_value(by['maega'][cur], r)) for r in WEEKLY_REGIONS],
             'je': [chg(rone_sido_value(by['jeonse'][prev], r), rone_sido_value(by['jeonse'][cur], r)) for r in WEEKLY_REGIONS]}
            for prev, cur in zip(dates, dates[1:])]
    return {'regions': WEEKLY_REGIONS, 'rows': rows}


def prepend_older_rows(cur, new, keep, label=''):
    """저장된 블록(cur) **앞에** 새로 받은 블록(new)의 더 옛 행만 붙인 rows 를 돌려준다. 저장된 행은 한 칸도 건드리지 않는다.

    --backfill-weekly 가 쓴다(시도 주간 시계열을 원천의 첫 주까지 늘리는 1회성 작업). 열은 저장분의 열 목록에 **이름으로** 맞춘다
    (_align_rows — 받은 쪽에 없는 열은 None). 시도 값이 하나도 없는 맨 앞 행들은 버린다(그래프 '전체'의 시작점이 빈 주가 되지 않게).
    keep 은 보관 상한(CONF weeks_hist) — 넘치면 옛 쪽부터 자른다. 붙일 것이 없으면 cur 의 rows 를 그대로 돌려준다.
    """
    rows = list(cur.get('rows') or [])
    if not rows:
        return rows
    first = rows[0]['p']
    older = [r for r in (new.get('rows') or []) if r['p'] < first]
    older = _align_rows(older, new.get('regions'), cur.get('regions'), label)
    while older and not any(v is not None for f in ('ma', 'je') for v in (older[0].get(f) or [])):
        older = older[1:]
    return (older + rows)[-keep:]


def fetch_weekly():
    """주간 시세는 R-ONE 단일 소스(2026-07-28 KOSIS 폴백 제거).
    KOSIS 주간표는 같은 부동산원 데이터를 4~7일 늦게 실을 뿐이라, R-ONE이 실패한
    회차에 폴백이 반환돼도 main()의 역행 가드가 걸러내 '갱신 없음'과 결과가 같았다.
    반면 월세처럼 R-ONE에만 있는 계열을 폴백이 지우는 사고가 실제로 났다(2026-07,
    월세 12개월 결손). 실패는 예외로 올려 main()이 해당 소스만 건너뛰게 한다."""
    assert RONE_KEY, 'RONE_API_KEY 필요'
    return fetch_weekly_rone()


# ---- occupancy: 준공실적(과거) + 입주예정물량(미래) ------------------------


# ── odcloud 입주예정 경로는 2026-08-07에 걷어냈다 ──────────────────────────
# 통계 탭 '입주물량'과 /moveins/가 이 소스를 쓰는 바람에 같은 서울 2027Q2를 홈은
# 2,107, 통계 탭은 1,073으로 보여줬고(2배), 기준선도 적정물량·적정밴드·ref 셋이
# 공존해 제주가 동시에 '매우 부족'이자 '밴드 상단 초과'였다. 지금은 sido_zones.
# supply_rows()가 홈 표와 **같은 소스**(준공+착공 3년 시프트)로 만든다.
# 삭제한 것: occ_rows / fetch_moveins / fetch_completions / _complete_quarters /
# update_occupancy, 그리고 --rebuild-occupancy CLI.

def fetch_holidays(prev=None, failed=None):
    """올해+내년 법정공휴일 ['YYYY-MM-DD']. 연말 경계까지 다음 발표일을 계산하려면
    두 해가 필요하다. DATAGO 키가 없거나 실패하면 None(프론트가 하드코딩 폴백).

    ⚠️ 한 해만 실패하면 그 해는 **저장분(prev)을 그대로 쓴다.** 예전엔 성공한 해만 담아
    돌려줘, 내년 조회 하나가 순단으로 죽은 회차에 저장 목록이 올해분만으로 덮였다 — 연말에
    다음 발표일 계산이 휴일을 못 보고 틀린다(2026-09-23 전체 점검). 실패한 해는 failed에
    'holidays:연도'로 남긴다."""
    import datetime
    if not DATAGO_KEY:
        return None
    yr = datetime.date.today().year
    # 작년 공휴일은 저장분에서 이어 둔다(원천은 다시 묻지 않는다 — 호출 수 그대로). 예전엔 새해 첫 회차가 목록을 올해·내년으로
    # 갈아 끼워, 1월 초에 아직 최신인 12월 조사 주의 발표 지연 판정(weekly_release.status 의 hedge — 성탄이 월요일인 해)을 잃었다.
    # 홈 '반영 대기'와 감시 주간 나이 상한이 그 주에 헛경보를 낼 수 있었다(전수리뷰 A overflow). 목록은 늘 세 해까지다.
    out = [d for d in (prev or []) if str(d).startswith('%d-' % (yr - 1))]
    for y in (yr, yr + 1):
        n0 = len(out)
        try:
            url = HOLIDAY_API + '?' + urllib.parse.urlencode(
                {'serviceKey': DATAGO_KEY, 'solYear': y, 'numOfRows': 50, '_type': 'json'})
            d = http_json(url)
            items = (d.get('response', {}).get('body', {}) or {}).get('items') or {}
            it = items.get('item', []) if items else []
            if isinstance(it, dict):
                it = [it]
            for x in it:
                v = str(x.get('locdate', ''))
                if len(v) == 8 and v.isdigit():
                    out.append('%s-%s-%s' % (v[:4], v[4:6], v[6:8]))
            # HTTP 200 인데 비었거나 오류 JSON 이면 예외 없이 0개가 된다. 한 해에 공휴일이 0개일 수는
            # 없으므로 실패로 다뤄 저장분을 지킨다(2026-09-23 재검토 — 예외 경로만 지키고 있었다).
            if len(out) == n0:
                # ⚠️ 단, **내년**이 오류 없는 정상 응답(resultCode 00)으로 0건(totalCount 0)이면 실패가 아니라
                # '아직 발표 전'이다. 다음 해 달력은 한 해의 중반쯤 나오므로, 이걸 실패로 세면 1월부터 발표
                # 때까지 매 회차 .fetch_failed 에 'holidays:내년'이 실려 배치 알림의 ℹ️ 줄(준공·인허가 같은
                # 핵심 계열의 부분 실패도 싣는 줄)이 반년 내내 '키·주소 확인'을 외친다(2026-09-26 데이터
                # 감사 #16). 저장분에 그해가 이미 있으면 발표 뒤에 빈 응답이 온 것이므로 예전대로 실패다.
                hdr = (d.get('response', {}) or {}).get('header') or {}
                body = (d.get('response', {}) or {}).get('body') or {}
                had = any(str(x).startswith('%d-' % y) for x in (prev or []))
                if (y == yr + 1 and not had and str(hdr.get('resultCode')) == '00'
                        and str(body.get('totalCount')) == '0'):
                    print('holidays %d: 아직 발표 전(정상 응답 0건) — 실패로 세지 않는다' % y)
                    continue
                raise ValueError('공휴일 0개 응답')
        except Exception as e:
            print('holidays %d skip: %s' % (y, e))
            if failed is not None:
                failed.append('holidays:%d' % y)
            kept = [d for d in (prev or []) if str(d).startswith('%d-' % y)]
            out += kept
            if kept:
                print('holidays %d: 저장분 %d개 유지' % (y, len(kept)))
    return sorted(set(out)) or None


# ---- monthly: 월간 아파트 매매·전세·월세 지수 → 전월비 변동률 (R-ONE) ------
def fetch_monthly_rone(months=None):
    """월간 시도·서울구·시군구 변동률을 R-ONE에서 직접 산출한다."""
    months = months or RECENT_MONTHS  # 최근 구간만 — 10년 히스토리는 main() 병합이 보존
    need = (months + 2) * 260        # 월당 계층 지역 ~234
    by, by_cls = {}, {}   # by=이름키(시도/서울구), by_cls=CLS_ID키(시군구 지도용)
    since = _rone_since('MM', months + 4)
    for key, tbl in RONE_MONTHLY_TBL.items():
        m, mc = {}, {}
        for r in _rone_recent_rows(tbl, need, cycle='MM', since=since):
            full = (r.get('CLS_FULLNM') or '').strip()
            cid = r.get('CLS_ID')
            tid = (r.get('WRTTIME_IDTFR_ID') or '').strip()   # '202606'
            try: v = float(r['DTA_VAL'])
            except (TypeError, ValueError, KeyError): continue
            if len(tid) == 6 and tid.isdigit():
                d = tid[:4] + '-' + tid[4:6]
                m.setdefault(d, {})[full] = v
                if cid is not None: mc.setdefault(d, {})[cid] = v
        by[key] = m; by_cls[key] = mc
        time.sleep(0.2)
    # 월세는 나중에 붙은 계열이라 결측/지연 가능 — 교집합에 넣지 않고 없는 달은 None으로 둔다
    dates = sorted(set(by['maega']) & set(by['jeonse']))[-(months + 1):]
    if len(dates) < 2:
        raise RuntimeError('R-ONE 월간 데이터 부족')

    def sido(mon, name):
        """시도 이름 → 그 달의 값(계층 규칙은 rone_sido_key, 통합 마디가 없는 달은 두 조각 가중평균 — rone_sido_value)."""
        return rone_sido_value(mon, name)

    seoul_gu = rone_seoul_gu

    def chg(a, b):
        return None if (a in (None, 0) or b is None) else round((b / a - 1) * 100, 4)

    wo = by.get('wolse', {})
    # 월세 표가 비었거나(빈 응답) 창의 어느 달도 없으면 wo 키를 아예 싣지 않는다 — [None,…] 목록을 실으면 저장된
    # 월세 14달을 덮는다. main() 의 _keep_wolse 가 저장분을 살리고 '_wolse_missing' 표지로 부분 실패를 남긴다(전수리뷰 #3).
    wo_ok = any(d in wo for d in dates[1:])
    rows, se_rows = [], []
    gus = sorted(seoul_gu(by['maega'][dates[-1]]))
    for prev, cur in zip(dates, dates[1:]):
        wo_p, wo_c = wo.get(prev, {}), wo.get(cur, {})
        rows.append({'p': cur,
                     'ma': [chg(sido(by['maega'][prev], r), sido(by['maega'][cur], r)) for r in WEEKLY_REGIONS],
                     'je': [chg(sido(by['jeonse'][prev], r), sido(by['jeonse'][cur], r)) for r in WEEKLY_REGIONS],
                     'wo': [chg(sido(wo_p, r), sido(wo_c, r)) for r in WEEKLY_REGIONS]})
        if not wo_ok:
            rows[-1].pop('wo')
        ma_p, ma_c = seoul_gu(by['maega'][prev]), seoul_gu(by['maega'][cur])
        je_p, je_c = seoul_gu(by['jeonse'][prev]), seoul_gu(by['jeonse'][cur])
        wg_p, wg_c = seoul_gu(wo_p), seoul_gu(wo_c)
        se_rows.append({'p': cur,
                        'ma': [chg(ma_p.get(g), ma_c.get(g)) for g in gus],
                        'je': [chg(je_p.get(g), je_c.get(g)) for g in gus],
                        'wo': [chg(wg_p.get(g), wg_c.get(g)) for g in gus]})
        if not wo_ok:
            se_rows[-1].pop('wo')
    # 시군구 지도(전국 187) — KOSIS(수일 지연) 대신 R-ONE에서 직접 산출해 최신월로.
    sg_rows = []
    for prev, cur in zip(dates, dates[1:]):
        mp, mc2 = by_cls['maega'].get(prev, {}), by_cls['maega'].get(cur, {})
        jp, jc2 = by_cls['jeonse'].get(prev, {}), by_cls['jeonse'].get(cur, {})
        wp, wc2 = by_cls.get('wolse', {}).get(prev, {}), by_cls.get('wolse', {}).get(cur, {})
        sg_rows.append({'p': cur,
            'ma': [chg(mp.get(SGG_RONE_CLS.get(c)), mc2.get(SGG_RONE_CLS.get(c))) for c in SGG_CODES],
            'je': [chg(jp.get(SGG_RONE_CLS.get(c)), jc2.get(SGG_RONE_CLS.get(c))) for c in SGG_CODES],
            'wo': [chg(wp.get(SGG_RONE_CLS.get(c)), wc2.get(SGG_RONE_CLS.get(c))) for c in SGG_CODES]})
        if not wo_ok:
            sg_rows[-1].pop('wo')
    out = {'regions': WEEKLY_REGIONS, 'rows': rows,
            'seoul': {'regions': gus, 'rows': se_rows[-CONF['monthly']['sgg_hist']:]},
            'sgg': {'codes': SGG_CODES, 'rows': sg_rows[-CONF['monthly']['sgg_hist']:]},
            'note': '월간 아파트 매매·전세·월세가격지수 변동률(%) · 매월 발표 (지수 전월비 환산)'}
    if not wo_ok:
        out['_wolse_missing'] = True     # main() 이 떼어 내고 부분 실패로 남긴다(저장되지 않는다)
    return out


def fetch_monthly():
    """월간 시세도 R-ONE 단일 소스(fetch_weekly와 같은 이유로 폴백 제거)."""
    assert RONE_KEY, 'RONE_API_KEY 필요'
    return fetch_monthly_rone()


# ---- 기본통계 fetch & merge ----------------------------------------------
def merged_sido_rows(names):
    """원천이 시도 둘 이상을 한 행으로 합쳐 낸 것을 찾는다. {병합이름: [구성 시도]}

    2026-07분부터 국토교통부 주택건설실적통계에서 '광주'와 '전남'이 각각 사라지고
    '전남광주' 한 행이 나타났다(원천 최종변경일 2026-08-31). 2026.05·06에는 두
    지역이 따로 있었다. 소계도 함께 바뀌어서 '기타광역시'에서 광주가, '기타지방'에서
    전남이 빠지고 그 둘을 합친 값이 별도 행으로 나온다.

    이름이 구성 시도들로 **온전히** 덮일 때만 병합으로 본다. 시군구 이름이 시도
    이름을 하나 품는 경우(광주시·제주시)는 조각이 하나뿐이라 걸리지 않는다.
    """
    import sido_zones as SZ          # 지역 정본. 손 목록을 두면 재편 때 갈린다.
    known = [z for z in SZ.ORDER if z not in SZ.AGG]
    found = {}
    for nm in names:
        if nm in known:
            continue
        parts = [k for k in known if k in nm]
        if len(parts) < 2:
            continue
        parts.sort(key=nm.find)
        if ''.join(parts) == nm:
            found[nm] = parts
    return found


def drop_unsplittable_months(name, out):
    """원천이 시도를 합쳐 낸 달을 out에서 제거한다. 제거한 (y,m) 목록 반환.

    왜 버리는가: 합쳐 낸 달은 빠진 지역이 None으로 남고, 저장분 정합 검사가
    null을 0으로 세므로(KOSIS 규약) 17시도 합이 전국보다 작아진다. 그 검사는
    배포 게이트라 **배치 전체가 멈춘다** — 2026-09-08·09·10 세 회차가 이 사유로
    연속 실패했고 그동안 주간 시세까지 함께 묶여 있었다.

    왜 안분해 채우지 않는가: 이 서비스의 근거는 '숫자를 원천에서 그대로 가져온다'는
    것이다. 합친 값을 비율로 쪼개면 그 자리에서 검증 불가능한 수가 된다. 그래서
    **받지 않는다.** 원천이 분해를 되돌리면 다음 회차에 자동으로 다시 들어오고,
    끝내 안 되돌리면 감시가 뒤처짐으로 잡아 사람에게 넘긴다(GRACE_BASIC 100일이라
    약 한 달의 유예가 있다). 조용히 사라지는 경로가 없다는 것이 이 선택의 전제다.

    ⚠️ 합친 행이 있어도 **개별 시도가 함께 오면 버리지 않는다.** R-ONE처럼 상위
    묶음을 새로 만들면서 하위를 유지하는 원천이 있기 때문이다(2026-07 R-ONE이
    '전남광주>광주' 형태로 그렇게 했다). 그 경우는 분해가 가능하므로 정상이다.
    """
    dropped = []
    for ym in sorted(out):
        merged = merged_sido_rows(out[ym])
        if not merged:
            continue
        lost = sorted({p for parts in merged.values() for p in parts
                       if p not in out[ym]})
        if not lost:
            continue
        # 조사('을/를')는 지역명 받침에 따라 갈리는데 목록이 동적이라, 조사가
        # 필요 없는 어순으로 쓴다.
        print('  %s %d.%02d 보류: 시도 분해 불가 — 원천이 합쳐 냈다(%s → %s)'
              % (name, ym[0], ym[1], '·'.join(lost), ', '.join(sorted(merged))))
        del out[ym]
        dropped.append(ym)
    return dropped


def _claim_code(won, key, code):
    """같은 이름·시점에 시도 행과 시군구 행이 겹칠 때 **짧은 코드(상위 행정단위)가 이긴다**. 우선권은 값의 유무가
    아니라 행의 존재로 정한다 — 값이 빈 시도 행 뒤에 오는 시군구 행 값으로 대신 채우면 상위 집계 자리에 하위 값이
    앉는다(2026-11-13 전수 리뷰 잠복 결함, 백로그 59). 채택하면 True.

    won: {키: 채택한 코드}. key 는 계열마다 다르다(기본통계 (ym, 지역), 버블 (PRD_DE, 지역), 규모별 (지역, PRD_DE, 구간))."""
    prev = won.get(key)
    if prev is not None and len(prev) <= len(code):
        return False
    won[key] = code
    return True


def _fetch_basic_one(name, months=None, upto=None):
    """upto=(y,m)이 주어지면 그 달을 끝으로 months개월을 받는다(이력 교정용).
       기본은 오늘 기준 최근 창(BASIC_MONTHS / BASIC_MONTHS_DEEP)."""
    import datetime
    cfg = BASIC_CONF[name]
    base = {'orgId': cfg['org'], 'tblId': cfg['tbl'], 'itmId': 'ALL', 'prdSe': 'M'}
    for k in range(1, cfg['objn'] + 1):
        base['objL%d' % k] = 'ALL'
    n = months or BASIC_MONTHS_DEEP.get(name, BASIC_MONTHS)
    if cfg['mode'] == 'mltm':
        # objL 4단 × 다월 요청은 40,000셀 초과(err31) → 월별 개별 호출
        data = []
        today = datetime.date.today()
        y, m = upto or (today.year, today.month)
        for _ in range(n):
            prd = '%d%02d' % (y, m)
            try:
                data += kosis(dict(base, startPrdDe=prd, endPrdDe=prd))
            except RuntimeError as e:
                if 'err 30' not in str(e): raise
            time.sleep(0.15)
            m -= 1
            if m == 0: y, m = y - 1, 12
    elif upto:
        y, m = upto
        sy, sm = y, m - n + 1
        while sm <= 0: sy, sm = sy - 1, sm + 12
        data = kosis(dict(base, startPrdDe='%d%02d' % (sy, sm), endPrdDe='%d%02d' % (y, m)))
    else:
        data = kosis(dict(base, newEstPrdCnt=str(n)))
    out = {}    # 확정치 {(y,m): {region: value}}
    rates = {}  # 잠정 증감률(%) — 실거래지수의 최신월은 지수 대신 이것만 발표됨
    regcol = 'C2' if cfg['mode'] == 'typed' else 'C1'   # 지역축이 실린 컬럼
    won = {}    # {(ym, region): 채택한 지역코드} — 같은 이름이면 짧은 코드가 이긴다
    for row in data:
        itm = (row.get('ITM_NM') or '').strip()
        if cfg['mode'] == 'flat':
            if itm not in (cfg['itm'], '잠정 증감률'): continue
            reg = (row.get('C1_NM') or '').strip()
        elif cfg['mode'] == 'typed':   # C1=유형, C2=지역
            if (row.get('C1_NM') or '').strip() != cfg['type']: continue
            reg = (row.get('C2_NM') or '').strip()
        else:                          # mltm: C1=지역, C2=유형
            if (row.get('C2_NM') or '').strip() != cfg['type']: continue
            reg = (row.get('C1_NM') or '').strip()
        reg = BASIC_REGMAP.get(reg, reg)
        prd = row.get('PRD_DE') or ''
        try:
            ym = (int(prd[:4]), int(prd[4:6]))
        except (TypeError, ValueError):
            continue
        if cfg['mode'] == 'flat' and itm == '잠정 증감률':
            try: v = float(row['DT'])
            except (TypeError, ValueError, KeyError): continue
            rates.setdefault(ym, {})[reg] = v
            continue
        # ⚠️ 우선권(짧은 코드 = 상위 행정단위)은 **값의 유무가 아니라 행의 존재**로 정한다. 값이 빈 시도 행도 그
        # 회차의 정본이라, 뒤따르는 시군구 행 값으로 대신 채우지 않는다(2026-11-13 전수 리뷰 잠복 결함, 백로그 59).
        if not _claim_code(won, (ym, reg), str(row.get(regcol) or '')):
            continue
        try: v = float(row['DT'])
        except (TypeError, ValueError, KeyError): continue
        v = round(v, cfg['dec']) if cfg['dec'] else int(round(v))
        out.setdefault(ym, {})[reg] = v

    drop_unsplittable_months(name, out)
    # 통합 전 두 이름(광주·전남)을 접는다 — 인허가 표·공급과 같은 함수(_fold_gj). 이게 없으면
    # merge_basic 의 지역 필터가 두 이름을 버려, 창 안의 통합 전 달 전남광주가 병합 스냅숏에
    # 굳고 원천 소급 정정이 전국·지방에만 실린다(2026-09-26 데이터 감사 #4). 잠정 증감률(rates)은
    # 접지 않는다 — 두 조각의 전월 지수가 저장돼 있지 않아 통합 지수의 증감률을 원천 값에서 만들 수 없다.
    weighted = name in _GJ_WEIGHTED
    for vals in out.values():
        _fold_gj(vals, weighted)
    if data and not out and not rates:
        # 원천은 행을 줬는데 읽은 값이 0건 = 파싱 규칙이 어긋났다(항목·지역 이름이 바뀐 회차 등). 예전엔 조용히
        # 0건 병합으로 끝나 .fetch_failed 에도 배치 기록에도 남지 않았다(백로그 59). 행 자체가 빈 응답은 새 표의
        # 첫 공개 전 같은 정상 상태일 수 있어 여기서 실패로 올리지 않는다(그 계열은 저장분을 지키며 기다린다).
        raise RuntimeError('빈 파싱 — 원천 행 %d개에서 읽은 값이 없다' % len(data))
    return out, rates


def _label_ym(label):
    m = re.match(r'^(\d{4})[.\/]\s*(\d{1,2})', str(label).strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def _label_year(label):
    """연도 축 라벨('2025') → 2025. 못 읽으면 None(_sort_by_date 가 순서를 건드리지 않는다)."""
    m = re.match(r'^(\d{4})$', str(label).strip())
    return int(m.group(1)) if m else None


def _sort_by_date(D, key=_label_ym):
    """D['dates']를 시간순으로 맞추고 series의 값 배열을 **같은 순서로 함께** 옮긴다.
    key 는 라벨 → 정렬 키(월 축은 _label_ym, 연도 축은 _label_year — merge_annual).

    ⚠️ 왜 필요한가: 병합은 저장분에 없는 달을 끝에 덧붙인다. 앞 회차가 불완비로 버린 달
    (미분양 2026.07 — _drop_incomplete)이 다음 달보다 늦게 들어오면 dates가
    [..., '2026.06', '2026.08', '2026.07']이 된다. 소비처는 전부 '마지막 칸 = 최신'으로
    읽는다 — sido_zones.unsold_latest, /monthly/의 '전월 대비'(인덱스 차), 감시의 dates[-1].
    그 상태면 최신이 07로 보이고 전월 대비가 08→07 역방향으로 계산된다(2026-09-23 전체 점검).
    라벨을 못 읽는 칸이 있으면 순서를 모르므로 건드리지 않는다.
    """
    keys = [key(d) for d in D['dates']]
    if any(k is None for k in keys) or keys == sorted(keys):
        return
    order = sorted(range(len(keys)), key=lambda i: keys[i])
    D['dates'] = [D['dates'][i] for i in order]
    for r, arr in D['series'].items():
        D['series'][r] = [arr[i] if i < len(arr) else None for i in order]


def merge_basic(D, fetched):
    """fetched {(y,m):{region:val}} 를 D(dates/series)에 병합. 변경 셀 수 반환.
    끝나면 dates를 시간순으로 맞춘다(_sort_by_date — 늦게 도착한 옛 달)."""
    key2idx = {}
    for i, d in enumerate(D['dates']):
        ym = _label_ym(d)
        if ym: key2idx[ym] = i
    changed = 0
    for ym in sorted(fetched):
        vals = {r: v for r, v in fetched[ym].items() if r in D['series']}
        if not vals: continue
        if ym in key2idx:
            i = key2idx[ym]
            plain = '%d.%02d' % ym
            if _label_ym(D['dates'][i]) == ym and D['dates'][i] != plain and 'p' in str(D['dates'][i]):
                D['dates'][i] = plain   # 잠정(p) 꼬리표 제거
        else:
            D['dates'].append('%d.%02d' % ym)
            for s_ in D['series'].values(): s_.append(None)
            i = len(D['dates']) - 1
            key2idx[ym] = i
        for r, v in vals.items():
            if D['series'][r][i] != v:
                D['series'][r][i] = v
                changed += 1
    _sort_by_date(D)
    return changed


def merge_prov(D, rates, dec):
    """잠정 증감률 → 전월 지수 × (1+r/100)로 잠정 지수 계산해 'YYYY.MM p)' 행에 반영.
    해당 월에 확정 지수가 이미 있으면 건드리지 않는다."""
    changed = 0
    for ym in sorted(rates):
        key2idx = {}
        for i, d in enumerate(D['dates']):
            k = _label_ym(d)
            if k: key2idx[k] = i
        prev = ym[0] - 1 if ym[1] == 1 else ym[0]
        prev_ym = (prev, 12 if ym[1] == 1 else ym[1] - 1)
        if prev_ym not in key2idx: continue
        pi = key2idx[prev_ym]
        if ym in key2idx:
            i = key2idx[ym]
            if 'p' not in str(D['dates'][i]):   # 확정 라벨이면 잠정으로 덮지 않음
                if any(D['series'][r][i] is not None for r in D['series']): continue
                D['dates'][i] = '%d.%02d p)' % ym
        else:
            D['dates'].append('%d.%02d p)' % ym)
            for s_ in D['series'].values(): s_.append(None)
            i = len(D['dates']) - 1
        for r, rate in rates[ym].items():
            base = D['series'].get(r, [None])[pi] if r in D['series'] else None
            if base is None: continue
            v = round(base * (1 + rate / 100), dec)
            if D['series'][r][i] != v:
                D['series'][r][i] = v
                changed += 1
    _sort_by_date(D)     # merge_basic과 같은 이유 — 잠정 달도 끝에 덧붙인다
    return changed


# ---- 지수 기준시점 변경(리베이스) — 전 기간 재수집 ---------------------------
# ⚠️ 왜 필요한가(전수리뷰 #61, 2026-09-30): 한국부동산원 실거래가격지수(DT_KAB_11672_S1·S23)가 기준시점을
# 2017.11=100 에서 2026.06=100 으로 바꿨다. 평소 배치는 최근 8개월만 다시 받아 옛 계열 끝에 덮어쓰므로
# 매매지수는 2026.01, 전세지수는 2025.12 에서 한 달에 −25~−54% 짜리 가짜 절벽이 생겼고(서울 매매 189.83 →
# 94.62), /cycle/ 차트·홈 기본통계·블로그 썸네일이 그것을 폭락으로 그렸다. unit 도 옛 기준을 적은 채였다.
# 대표 결정(2026-09-30): **전 기간을 새 기준으로 다시 받아 원천 그대로 둔다. 연결계수로 잇지 않는다.**
# 다시 받지 못하면 그 계열은 갱신을 보류한다(옛 값 유지, 새 달 안 붙임) — 다음 회차가 또 시도한다.
#
# 문턱의 근거(저장소 data.js 이력 58판, 2026-07-30~09-28 · 단절 전 계열 2006.01~2026.07):
#   - BREAK_JUMP 15% · BREAK_REGIONS 2곳: 한 달 사이 15% 넘게 움직인 지역이 두 곳 이상이면 기준 단절로 본다.
#     옛 기준 계열의 실제 월간 최대 변동은 한 지역 13.4%(제주 전세 2014.05)·11.9%(세종 매매 2020.08)였고, 같은 달에
#     15% 넘게 움직인 지역이 둘인 달은 없다. 기준 단절 달에는 매매 12곳·전세 20곳이 한꺼번에 넘었다.
#     **사이클 도구(rebuild_cycle_analysis.index_breaks — 묶음 C)와 같은 규칙·같은 값이다.** 같은 대상(저장 지수 계열의
#     단절)을 재는 두 코드이므로 통합 때 한 정본으로 합친다(이름·반환 모양을 맞춰 두었다).
#   - REVISION_TOL 5% · REBASE_SHARE 1/3: 겹치는 달의 배치 간 소급 정정은 최대 2.0%(전세지수)·0.6%(매매지수)였다.
#     실제 기준 변경 회차(3a823bc)에서는 5%를 넘은 지역이 매매 21/27·전세 26/27 이었다. 기준 변경은 지역마다 다른
#     배수(100 ÷ 새 기준 달 옛 값)라 기준 달 값이 100 근처였던 지역은 거의 안 바뀐다 — 모든 지역을 요구하면 놓친다.
# 대상 계열은 BASIC_CONF 에서 항목이 '지수'인 것(손 목록을 두지 않는다).
BASIS_SERIES = [n for n, c in BASIC_CONF.items() if c.get('itm') == '지수']
BREAK_JUMP = 0.15
BREAK_REGIONS = 2
REVISION_TOL = 0.05
REBASE_SHARE = 1 / 3
_BASIS_MIN_REGIONS = 3          # 이보다 적은 지역으로는 기준시점 표지·겹침 어긋남을 말하지 않는다
BASIS_CHUNK = 12                # 재수집 한 번에 받는 달 수 — flat 표 27지역 × 12달은 40,000셀에 한참 못 미친다


def basis_months(D):
    """확정 달 가운데 값이 있는 모든 지역이 정확히 100.0 인 달(기준시점 표지) 라벨 목록. 지역이 적으면 세지 않는다."""
    out = []
    for i, d in enumerate(D['dates']):
        if 'p' in str(d):
            continue
        vs = [a[i] for a in D['series'].values() if i < len(a) and a[i] is not None]
        if len(vs) >= _BASIS_MIN_REGIONS and all(v == 100.0 for v in vs):
            out.append(d)
    return out


def index_breaks(st, keys=None):
    """지수 계열에서 기준 단절로 보이는 달. [(계열, 달, 넘은 지역 수, (가장 크게 움직인 지역, 전달 값, 그달 값))].

    한 달 사이 BREAK_JUMP 넘게 움직인 지역이 BREAK_REGIONS 곳 이상인 달이다. 비어 있는 칸은 건너뛰고 그 지역의 바로
    앞 값과 견준다(원천이 한 달 비운 지역도 이어서 본다). rebuild_cycle_analysis.index_breaks(묶음 C)와 같은 규칙·
    같은 반환 모양이다 — 통합 때 한 정본으로 합친다. keys 를 안 주면 BASIS_SERIES."""
    out = []
    for key in (BASIS_SERIES if keys is None else keys):
        blk = st.get(key) or {}
        dates = blk.get('dates') or []
        prev, hits = {}, {}
        for k in range(len(dates)):
            for r, s in (blk.get('series') or {}).items():
                v = s[k] if k < len(s) else None
                if v is None:
                    continue
                p = prev.get(r)
                if p:
                    jump = abs(v / p - 1.0)
                    if jump > BREAK_JUMP:
                        hits.setdefault(k, []).append((jump, r, p, v))
                prev[r] = v
        for k in sorted(hits):
            if len(hits[k]) >= BREAK_REGIONS:
                _, r, p, v = max(hits[k])
                out.append((key, dates[k], len(hits[k]), (r, p, v)))
    return out


def basis_breaks(D):
    """한 계열(D = STATS[계열])의 기준 단절 달 라벨 목록 — index_breaks 의 한 계열판."""
    return [d for _, d, _, _ in index_breaks({'_': D}, ('_',))]


def rebase_in_overlap(D, fetched):
    """이번에 받은 달과 저장분이 겹치는 확정 달에서 신·구 비(지역별 중앙값)가 REVISION_TOL 넘게 어긋난 지역이
    REBASE_SHARE 이상이면 True — 원천이 기준시점을 바꿨다고 본다(평소 소급 정정은 2% 안쪽)."""
    idx = {}
    for i, d in enumerate(D['dates']):
        ym = _label_ym(d)
        if ym and 'p' not in str(d):
            idx[ym] = i
    ratios = {}
    for ym, vals in fetched.items():
        i = idx.get(ym)
        if i is None:
            continue
        for r, v in vals.items():
            old = (D['series'].get(r) or [])[i] if r in D['series'] and i < len(D['series'][r]) else None
            if old and v is not None:
                ratios.setdefault(r, []).append(v / old)
    if len(ratios) < _BASIS_MIN_REGIONS:
        return False
    off = 0
    for rs in ratios.values():
        rs = sorted(rs)
        if abs(rs[len(rs) // 2] - 1) > REVISION_TOL:
            off += 1
    return off >= REBASE_SHARE * len(ratios)


def basis_unit(D, unit):
    """unit 문자열의 기준시점 표기('(YYYY.MM=100)')를 데이터의 마지막 기준시점 표지로 맞춘다. 표지가 없으면 그대로."""
    marks = basis_months(D)
    if not marks:
        return unit
    ym = _label_ym(marks[-1])
    tag = '%d.%02d=100' % ym
    if re.search(r'\d{4}\.\d{2}=100', unit or ''):
        return re.sub(r'\d{4}\.\d{2}=100', tag, unit)
    return '지수(%s)' % tag


def _basis_reason(D, fetched):
    """update_basic 이 이 지수 계열을 전 기간 재수집해야 하는 이유. 없으면 None.
    ① 저장 계열 안에 이미 단절이 있다(index_breaks — 이미 이어 붙인 판을 다음 배치가 스스로 고친다)
    ② 저장 계열에 기준시점 표지(모든 지역 100.0 인 달)가 둘 이상이다(옛 기준과 새 기준이 한 계열에 섞였다 —
       단절 달의 움직임이 문턱에 못 미쳐도 잡는다) ③ 겹치는 달의 신·구 비가 지역 전반에서 어긋난다(이번 회차에
       원천이 기준을 바꿨다)."""
    br = basis_breaks(D)
    if br:
        return '저장 계열 기준 단절(%s)' % ', '.join(br)
    marks = basis_months(D)
    if len(marks) >= 2:
        return '저장 계열에 기준시점 표지가 둘 이상(%s)' % ', '.join(marks)
    if fetched and rebase_in_overlap(D, fetched):
        return '겹치는 달 신·구 비가 지역 전반에서 %d%% 넘게 어긋남(기준시점 변경)' % round(REVISION_TOL * 100)
    return None


def refetch_basic_full(name, D, today=None):
    """지수 계열을 저장분 첫 달부터 오늘까지 원천에서 다시 받아 **새 계열**을 만든다(저장 값은 하나도 쓰지 않는다).

    받은 것이 온전하지 않으면 RuntimeError — 부른 쪽이 그 계열 갱신을 보류한다. 온전함의 기준:
      - 받은 확정 달이 끊김 없이 이어진다(중간 달이 빠지면 조회가 부분 실패한 것이다).
      - 마지막 확정 달이 저장분의 마지막 확정 달보다 앞서지 않는다.
      - 저장분 마지막 확정 달에 값이 있던 지역이 새 계열 마지막 확정 달에도 모두 있다.
      - 새 계열 안에 기준 단절(basis_breaks)도, 기준시점 표지 둘도 없다 — 원천 자체가 섞여 있으면 싣지 않는다.
        (원천에 실제로 두 지역 넘게 15% 넘는 급변이 생기면 여기서 보류가 이어진다 — 20년 동안 없던 일이라 사람이
        .fetch_failed 의 '기준변경 보류'를 보고 판단한다.)
    원천에 옛 달이 아예 없으면(err 30) 새 계열이 늦게 시작한다 — 정의가 다른 옛 값을 잇는 것보다 정직하다.
    """
    today = today or datetime.date.today()
    conf = [_label_ym(d) for d in D['dates'] if 'p' not in str(d) and _label_ym(d)]
    assert conf, '%s: 저장 확정 달 없음' % name
    start, last_old = min(conf), max(conf)
    y, m = today.year, today.month
    fetched, rates, first_rates = {}, {}, True
    while (y, m) >= start:
        k = min(BASIS_CHUNK, (y - start[0]) * 12 + m - start[1] + 1)
        try:
            f, r = _fetch_basic_one(name, months=k, upto=(y, m))
        except RuntimeError as e:
            if 'err 30' not in str(e):
                raise
            f, r = {}, {}
        fetched.update(f)
        if first_rates:
            rates, first_rates = r, False     # 잠정 증감률은 가장 최근 조각의 것만 쓴다
        m -= k
        while m <= 0:
            y, m = y - 1, m + 12
        time.sleep(0.2)
    got = sorted(fetched)
    if not got:
        raise RuntimeError('%s 재수집: 받은 달이 없다' % name)
    seq, ym = [], got[0]
    while ym <= got[-1]:
        seq.append(ym)
        ym = (ym[0] + 1, 1) if ym[1] == 12 else (ym[0], ym[1] + 1)
    if seq != got:
        raise RuntimeError('%s 재수집: 중간 달이 빠졌다(%d달 중 %d달)' % (name, len(seq), len(got)))
    if got[-1] < last_old:
        raise RuntimeError('%s 재수집: 마지막 달 %d.%02d 가 저장분 %d.%02d 보다 이르다' % ((name,) + got[-1] + last_old))
    i_old = [i for i, d in enumerate(D['dates']) if _label_ym(d) == last_old and 'p' not in str(d)][0]
    need = {r for r, a in D['series'].items() if i_old < len(a) and a[i_old] is not None}
    lost = sorted(need - {r for r, v in fetched[got[-1]].items() if v is not None})
    if lost:
        raise RuntimeError('%s 재수집: 마지막 달에 지역이 빠졌다(%s)' % (name, ', '.join(lost)))
    new = {k: copy.deepcopy(v) for k, v in D.items() if k not in ('dates', 'series')}
    new['dates'] = []
    new['series'] = {r: [] for r in D['series']}
    merge_basic(new, fetched)
    merge_prov(new, rates, BASIC_CONF[name]['dec'])
    br = basis_breaks(new)
    marks = basis_months(new)
    # 한 기준의 계열은 기준시점 표지(모든 지역 100.0 인 달)가 **정확히 하나**다(2026-09-30 data.js 실측: 옛 2017.11·새
    # 2026.06 모두 전 지역 100.0). 둘이면 시간축으로 섞였고, 없으면 지역마다 기준이 다르게 섞인 원천이다 — 예전엔 둘만
    # 걸러, 일부 지역만 새 기준인 원천이 통과해 unit 은 옛 기준으로 남고 다음 회차도 다시 잡지 않았다(통합 검토).
    if br or len(marks) != 1:
        raise RuntimeError('%s 재수집: 원천 계열이 한 기준이 아니다(%s)'
                           % (name, ', '.join(br) or '기준시점 표지 %s' % (', '.join(marks) or '없음 — 지역마다 기준이 다름')))
    new['unit'] = basis_unit(new, D.get('unit'))
    return new


def _merge_gj_rate(by_prd):
    """버블밴드 전월세전환율 {PRD_DE: {지역: %}}의 광주·전남을 전남광주로 접는다. **규칙은 정본 _fold_gj(weighted=True)다.**

    비율(%)이라 합산이 아니라 W_GJ 가중평균(merge_regions.WEIGHTED 와 같은 근거)이다. 원천이 통합 행을 주면 그 값을
    쓰고, 두 조각이 다 있을 때만 만들며, 한 조각만 온 달은 만들지 않는다 — 그 달은 fetch_bubble 의 완비 판정에서
    빠져 직전 완비 달이 쓰인다. 예전 규칙(통합 행을 가중평균으로 덮고, 한 조각만 오면 그 도시 값을 전남광주로 실음)은
    같은 KOSIS 408 표를 다른 경로와 반대로 접었다(전수리뷰 #5·#107).

    ⚠️ fetch_bubble 안에 인라인으로 두면 원천 호출 없이는 시험할 수 없다(2026-09-12 — 인라인 시절 시험은 자기 산식을
    검사해 합산으로 바꿔도 통과했다). 그래서 이름을 시험 입구로 남긴다.
    """
    for vals in by_prd.values():
        _fold_gj(vals, weighted=True)
    return by_prd


def bubble_conv_by_prd(rows):
    """KOSIS 408/DT_30404_N0010 응답 행 → {PRD_DE: {지역: 전환율%}}(아파트·모델 지역, 광주·전남은 전남광주로 접음).

    배치(fetch_bubble)와 감시(check_freshness.bubble_conv_latest)가 같은 응답을 이 함수 하나로 읽는다 — 감시가 예전
    규칙(10곳 이상, 한 조각만 와도 전남광주)을 따로 적어, 배치가 보류한 달을 감시는 원천 최신으로 읽고 매일 뒤처짐
    경보를 낼 수 있었다(전수 리뷰 통합 검토).
    """
    by_prd = {}
    # ⚠️ 지역을 이름으로만 키잉하면 시도와 시군구가 같은 이름일 때 뒤 행이 앞을 덮는다.
    # 이 표에도 '광주'가 둘(a11 광주광역시 · a1525 경기 광주시), '제주'가 둘(a23 · a2301
    # 제주시) 있고 응답 순서가 a11→a1525라 **광주가 경기 광주시 값**이었다
    # (2026-08-08 감사, 5.71 vs 5.57). _fetch_basic_one과 같은 규칙 — 짧은 코드가 이긴다.
    won = {}
    for r in rows:
        if (r.get('C1_NM') or '').strip() != '아파트':
            continue
        rg = (r.get('C2_NM') or '').strip()
        rg = BUBBLE_SHORT.get(rg, rg)
        # ⚠️ 옛 이름(광주·전남)은 여기서 버리지 않고 그대로 통과시킨다. 아래에서
        # 가중평균해 '전남광주'를 만든다. 예전엔 BUBBLE_SHORT가 옛 이름으로
        # 매핑하고 바로 이 필터가 둘 다 버려서, 버블밴드 conv가 18곳이 되고
        # 전남광주가 통째로 빠진 채 배포됐다(2026-09-12 발견). 누락이 조용했던
        # 이유는 payload의 regions가 `if r in conv`로 걸러지기 때문이다.
        if rg not in BUBBLE_REGIONS and rg not in _GJ_OLD:
            continue
        prd = r.get('PRD_DE', '')
        # 우선권은 값의 유무가 아니라 행의 존재로 정한다 — 값이 빈 시도 행 뒤의 시군구 값으로 채우지 않는다(백로그 59).
        if not _claim_code(won, (prd, rg), str(r.get('C2') or '')):
            continue
        try:
            v = round(float(r['DT']), 2)
        except (TypeError, ValueError, KeyError):
            continue
        by_prd.setdefault(prd, {})[rg] = v
    return _merge_gj_rate(by_prd)


def bubble_full_months(by_prd):
    """bubble_conv_by_prd 결과에서 모델 지역(BUBBLE_REGIONS)이 **전부** 찬 달(PRD_DE) 목록, 오름차순.

    모델의 모든 지역이 찬 최신 달만 쓴다(전수리뷰 #6·#108). 예전 문턱은 손으로 센 '10곳 이상'이라, 원천이 최신 달을
    일부만 낸 회차에 서울·경기 같은 지역이 빠진 달이 채택되고 payload 의 regions 필터가 그 지역을 조용히 지웠다.
    최신 달이 덜 찼으면 직전 완비 달로 물러난다. 완비된 달이 하나도 없으면 [] — fetch_bubble 이 예외로 'bubble' 실패를
    남기고 직전 값을 지킨다(build_size 의 '모델 전체 요구'와 같은 정책). 감시도 이 함수로 원천의 최신 완비 달을 센다.
    """
    need = set(BUBBLE_REGIONS)
    return [p for p in sorted(by_prd) if need <= set(by_prd[p])]


def fetch_bubble():
    """버블밴드: 전월세전환율(아파트·시도, KOSIS DT_30404_N0010) + 주담대 신규취급 가중평균금리
    (ECOS 121Y006/BECBLA0302). {'prd','loan':{'v','p'},'regions','conv':{지역:%}} 반환."""
    assert KEY and ECOS_KEY, 'KOSIS_API_KEY, ECOS_API_KEY 필요'
    rows = kosis(dict(orgId='408', tblId='DT_30404_N0010', itmId='ALL',
                      objL1='ALL', objL2='ALL', prdSe='M', newEstPrdCnt='3'))
    by_prd = bubble_conv_by_prd(rows)
    full = bubble_full_months(by_prd)
    need = set(BUBBLE_REGIONS)
    if not full:
        last = max(by_prd) if by_prd else None
        raise RuntimeError('전월세전환율 GUARD: 모델 %d곳을 다 채운 달이 없다(최신 %s 빠짐 %s) — 직전 값 유지'
                           % (len(need), last, ', '.join(sorted(need - set(by_prd.get(last) or {}))) or '응답 없음'))
    prd, conv = full[-1], by_prd[full[-1]]
    import datetime
    today = datetime.date.today()
    sy, sm = (today.year, today.month - 5) if today.month > 5 else (today.year - 1, today.month + 7)
    url = ('https://ecos.bok.or.kr/api/StatisticSearch/%s/json/kr/1/10/121Y006/M/%d%02d/%d%02d/BECBLA0302'
           % (ECOS_KEY, sy, sm, today.year, today.month))
    lr = [r for r in ((http_json(url).get('StatisticSearch') or {}).get('row') or []) if r.get('DATA_VALUE')]
    assert lr, '주담대 금리 응답 없음'
    loan = {'v': round(float(lr[-1]['DATA_VALUE']), 2),
            'p': lr[-1]['TIME'][:4] + '.' + lr[-1]['TIME'][4:6]}
    return {'prd': prd[:4] + '.' + prd[4:6], 'loan': loan,
            'regions': [r for r in BUBBLE_REGIONS if r in conv], 'conv': conv}


# ---- data.js 재작성 ----------------------------------------------------
# 표식 찾기·JSON 자리 바꾸기는 adv_io 한 곳(백로그 61-A) — 생성기·감시가 같은 정규식으로 읽는다.

def read_current_stats():
    return AIO.stats_of(io.open(DATA, encoding='utf-8').read())   # 읽기·쓰기 정본은 adv_io(백로그 61-A)


def write_stats(stats):
    c = io.open(DATA, encoding='utf-8').read()
    io.open(DATA, 'w', encoding='utf-8').write(AIO.put(c, 'STATS', stats))


def update_rate(stats):
    """CD(91일) 월평균 — 한국은행 ECOS 721Y001/2010000. 최근 13개월 병합."""
    if not ECOS_KEY:
        print('rate skip: ECOS_API_KEY 없음')
        return []
    import datetime
    today = datetime.date.today()
    start = '%d%02d' % (today.year - 1, today.month)
    end = '%d%02d' % (today.year, today.month)
    url = ('https://ecos.bok.or.kr/api/StatisticSearch/%s/json/kr/1/50/721Y001/M/%s/%s/2010000'
           % (ECOS_KEY, start, end))
    data = http_json(url)
    rows = (data.get('StatisticSearch') or {}).get('row') or []
    fetched = {}
    for r in rows:
        t = r.get('TIME') or ''
        try: v = round(float(r['DATA_VALUE']), 2)
        except (TypeError, ValueError, KeyError): continue
        if len(t) == 6:
            fetched[(int(t[:4]), int(t[4:6]))] = {'CD(91일)': v}
    n = merge_basic(stats['금리'], fetched)
    if not fetched:
        # 빈 파싱은 실패다 — update_basic 이 잡아 .fetch_failed 로 올린다(백로그 59). 예전엔 0건 병합으로 조용히 끝났다.
        raise RuntimeError('빈 응답 — ECOS 행 %d개에서 읽은 값이 없다' % len(rows))
    return ['금리(%d)' % n] if n else []


def _fetch_annual_one(name, years=None):
    """{연도(str): {지역: 값}} 반환(광주·전남은 접은 뒤 — fold_annual_fetched). 원천 응답 그대로는 _fetch_annual_raw."""
    return fold_annual_fetched(name, _fetch_annual_raw(name, years), years)


def fold_annual_fetched(name, raw, years=None, raw_of=None):
    """연간 원자료(raw)를 통합 지역으로 접는다. 일반 계열은 fold_annual 그대로.
    주택보급률은 비율이라 조각 두 개의 가중평균밖에 못 만든다 — 대신 두 조각의 **주택수·가구수를 함께 받아**
    (주택수 합) ÷ (가구수 합) × 100 으로 다시 계산한다(대표 결정 2026-10-18 D3, 백로그 52).
    raw_of 는 이름 → 원자료 함수다(배치가 캐시를 쓰도록 넘긴다. 없으면 years 로 직접 받는다)."""
    raw = copy.deepcopy(raw)
    if name != '보급률':
        return fold_annual(name, raw)
    get = raw_of or (lambda nm: _fetch_annual_raw(nm, years, cfg=HOUSING_CONF.get(nm)))
    _fold_housing_ratio(raw, get(HOUSING_PARTS[0]), get(HOUSING_PARTS[1]), ANNUAL_CONF[name]['dec'])
    return raw


def fold_annual(name, out):
    """연간 응답 {연도: {지역: 값}}의 통합 전 두 이름(광주·전남)을 접는다(out 을 고쳐 돌려준다) — 기본통계·인허가 표·공급과 같은
    함수(_fold_gj). 이게 없으면 merge_annual 의 지역 필터가 두 이름을 버려, 새 연도에 전남광주만 None 이 되고(멸실은
    sido_zones.demol_of 가 직전 연도 값으로 조용히 대체한다) 3년 창 안의 원천 소급 정정도 전남광주에 실리지 않는다(전수리뷰 #1).
    UNFOLDABLE 계열(주택보급률)은 조각으로 만들지 않는다(D3)."""
    weighted, synth = name in _GJ_WEIGHTED, name not in _GJ_UNFOLDABLE
    for vals in out.values():
        _fold_gj(vals, weighted, synth)
    return out


def _fetch_annual_raw(name, years=None, cfg=None):
    """원천 응답 {연도(str): {지역: 값}} — 옛 두 이름(광주·전남)이 있으면 그대로 둔다. 다년 요청이 40,000셀을 넘으면 연 단위로
       쪼갠다(노후주택30년은 지역×유형이 넓어 3년치가 한계다). cfg 는 HOUSING_CONF 처럼 ANNUAL_CONF 밖 표를 넘길 때 쓴다."""
    import datetime
    cfg = cfg or ANNUAL_CONF[name]
    n = years or ANNUAL_YEARS
    p = {'orgId': cfg['org'], 'tblId': cfg['tbl'], 'itmId': 'ALL', 'prdSe': 'Y',
         'newEstPrdCnt': str(n)}
    for i in range(1, cfg['objn'] + 1):
        p['objL%d' % i] = 'ALL'
    try:
        data = kosis(p)
    except RuntimeError as e:
        if 'err 31' not in str(e):
            raise
        data = []
        y0 = datetime.date.today().year
        for y in range(y0, y0 - n, -1):
            q = dict(p); q.pop('newEstPrdCnt')
            q['startPrdDe'] = q['endPrdDe'] = str(y)
            try:
                data += kosis(q)
            except RuntimeError as e2:
                if 'err 30' not in str(e2):
                    raise
            time.sleep(0.15)
    out = {}
    for row in data:
        if (row.get('ITM_NM') or '').strip() != cfg['itm']:
            continue
        if any((row.get(k) or '').strip() != v for k, v in (cfg.get('only') or {}).items()):
            continue
        reg = cfg.get('region') or (row.get('C1_NM') or '').strip()
        if cfg.get('shortmap'):
            reg = BUBBLE_SHORT.get(reg, reg)
        reg = BASIC_REGMAP.get(reg, reg)
        y = (row.get('PRD_DE') or '').strip()
        try:
            v = float(row['DT'])
        except (TypeError, ValueError, KeyError):
            continue
        if cfg.get('zero_missing') and v == 0:
            continue                       # 원천의 0 = 없음(ANNUAL_CONF 주석) — 값으로 싣지 않는다
        if len(y) == 4 and y.isdigit():
            out.setdefault(y, {})[reg] = v
    if not out:
        # 빈 파싱은 실패다 — update_annual 이 계열별로 잡아 .fetch_failed 로 올린다(백로그 59).
        raise RuntimeError('빈 응답 — 원천 행 %d개에서 읽은 값이 없다' % len(data))
    return out


def merge_annual(D, fetched, dec):
    """연도 문자열('2025') 축의 병합. 새 연도는 뒤에 붙이고, 기존 연도는 값만 고친다.
    끝나면 연도를 시간순으로 맞추고 모든 계열의 값을 같은 순서로 옮긴다(_sort_by_date, 2026-10 리뷰 C4). 원천이 저장분
    보다 **앞선** 연도(소급 공개·조회 창 확대)를 내면 뒤에 붙어 [2010, 2011, 2024, 2008, 2009] 가 되고, 소비처는 '마지막
    칸 = 최신'으로 읽어(감시의 dates[-1], 3년 창) 2009 를 최신으로 본다."""
    changed = 0
    for y in sorted(fetched):
        vals = {r: v for r, v in fetched[y].items() if r in D['series']}
        if not vals:
            continue
        if y in D['dates']:
            i = D['dates'].index(y)
        else:
            D['dates'].append(y)
            for s_ in D['series'].values():
                s_.append(None)
            i = len(D['dates']) - 1
        for r, v in vals.items():
            nv = round(v, dec) if dec else round(v)
            if D['series'][r][i] != nv:
                D['series'][r][i] = nv
                changed += 1
    _sort_by_date(D, key=_label_year)
    return changed


def blank_zero_cells(name, D):
    """zero_missing 계열(ANNUAL_CONF)의 저장된 0 을 칸 단위로 None 으로 바꾼다. 바꾼 칸 수.

    받을 때 거르는 것만으로는 안 된다 — 평소 배치는 최근 ANNUAL_YEARS 해만 다시 받고, 해 단위 지우기(--heal-annual)는 원천이 그 해를
    아예 안 준 경우만 지워 '다른 지역 값이 있는 해의 0'(세종 2010~2014)이 남는다. 매 회차 칸 단위로 지워 다음 배치가 스스로 고친다."""
    if not ANNUAL_CONF.get(name, {}).get('zero_missing'):
        return 0
    n = 0
    for arr in (D.get('series') or {}).values():
        for i, v in enumerate(arr):
            if v is not None and v == 0:
                arr[i] = None
                n += 1
    return n


def blank_unfoldable(name, D, raw):
    """UNFOLDABLE 계열(주택보급률)의 저장된 통합 지역 값 가운데 **두 조각에서 만든 것**을 지운다. 지운 칸 수(대표 결정 2026-10-18 D3).

    원천이 이번 응답에서 아직 옛 두 조각(광주·전남)으로 주는 가장 늦은 해 hi 까지는 통합 전 해다 — 그 해들의 저장 통합 값은 원천이
    준 것이 아니라 merge_regions(09-10)·옛 접기가 W_GJ 가중평균으로 만든 것이므로 지운다. 원천이 통합 행을 직접 준 해는 남긴다.
    조각이 응답에 없으면(통합 뒤 해만 받는 날) 아무것도 지우지 않는다 — 이미 지운 뒤이고, 그 뒤의 값은 원천 통합 행이다.
    배치가 매 회차 부르므로 PR 에 data.js 를 싣지 않아도 다음 배치가 이력을 비운다."""
    if name not in _GJ_UNFOLDABLE:
        return 0
    arr = (D.get('series') or {}).get(_GJ_NEW)
    pieces = [y for y, vals in raw.items() if any(k in vals for k in _GJ_OLD)]
    if not arr or not pieces:
        return 0
    hi = max(pieces)
    direct = {y for y, vals in raw.items() if _GJ_NEW in vals}
    n = 0
    for i, y in enumerate(D['dates']):
        if i < len(arr) and arr[i] is not None and y <= hi and y not in direct:
            arr[i] = None
            n += 1
    return n


def update_annual(stats, failed=None):
    changed = []
    raw_cache = {}

    def raw_of(nm):
        """한 회차 안에서 같은 원자료를 두 번 받지 않는다 — 주택보급률은 자기 원자료에 더해
        주택수·가구수 원자료까지 필요하다(백로그 52)."""
        if nm not in raw_cache:
            raw_cache[nm] = _fetch_annual_raw(nm, cfg=HOUSING_CONF.get(nm))
            time.sleep(0.2)
        return raw_cache[nm]

    for name in ANNUAL_CONF:
        if name not in stats:
            print('annual %s skip: STATS에 없음' % name)
            continue
        n = blank_zero_cells(name, stats[name])      # 원천 조회와 무관한 저장분 정리 — 조회가 죽은 날도 돈다
        try:
            raw = raw_of(name)
            n += merge_annual(stats[name], fold_annual_fetched(name, raw, raw_of=raw_of), ANNUAL_CONF[name]['dec'])
            n += blank_unfoldable(name, stats[name], raw)
        except Exception as e:
            if failed is not None:
                failed.append(name)
            print('annual %s skip: %s' % (name, e))
        if n:
            changed.append('%s(%d)' % (name, n))
    return changed


# ---- 창 밖 원천 소급 정정(전수리뷰 A-1·H2-1) -------------------------------------
# 같은 원천 표(DT_MLTM_1948 아파트)를 두 경로가 읽는다 — 투자지표 인허가(fetch_permits)는 2007~올해 6·12월 누계를 매 회차 전부
# 다시 받고, 기본통계 인허가(STATS)는 최근 BASIC_MONTHS 달만 다시 받는다. 원천이 2026-10-07 회차에 2025년을 고치자 ADV.permits 만
# 따라가 두 화면이 다른 수를 냈다(전국 2025 하반기 232,955 대 224,469, 경북 +40%). 착공·준공(같은 국토교통부 실적 표 묶음)도 같은
# 창이라 같은 회차의 정정을 놓쳤을 수 있다 — 대조할 두 번째 경로가 없어 인허가가 어긋난 해에 셋을 함께 다시 받는다.
# 창을 넓히지 않는 까닭: mltm 은 달마다 한 번씩 부르는 표라 창을 전년 1월까지 넓히면 매일 호출이 세 배가 된다(KOSIS 차단 위험).
# 어긋날 때만, 한 회차에 최대 PERMIT_HEAL_MAX_YEARS 해까지 다시 받는다(해마다 세 표 × 12달 = 36호출). 게이트로 막지 않는다 — 원천이 고친 날
# 커밋이 멈추면 안 된다. 다시 받은 회차는 변경 토큰에 REVISION_MARK 를 달아 배치 기록 ℹ️ 줄로 올리고(update-cloud.yml 커밋 잡),
# 받지 못했거나 받아도 어긋나면 .fetch_failed(ℹ️ 원천 일부 실패 줄)에 남긴다. 상한을 넘는 해는 '원천 정정 대기'로 남겨
# 다음 회차에 이어 받는다 — 예전엔 상한(1)이 늘 가장 늦은 해만 골라, 옛 해 정정이 여러 회차째 밀렸다(백로그 59).
PERMIT_HEAL_SERIES = [n for n, c in BASIC_CONF.items() if c['mode'] == 'mltm']    # 인허가·착공·준공
PERMIT_HEAL_MAX_YEARS = 4               # 한 회차 API 호출 상한 — 이보다 많이 어긋나면 다음 회차로 미룬다
REVISION_MARK = '원천정정'


def permit_half_mismatch(permits, stats):
    """ADV.permits 반기 값과 STATS 인허가 누계(상반기 = 6월 누계, 하반기 = 12월 누계 − 6월 누계)가 다른 칸 →
    [(반기 'YYYYH1|H2', 지역, ADV 값, STATS 값)]. 한쪽이라도 비어 있는 칸은 견주지 않는다(세종 2012 상반기처럼 출범 전)."""
    D = (stats or {}).get('인허가') or {}
    at = {}
    for i, d in enumerate(D.get('dates') or []):
        ym = _label_ym(d)
        if ym and 'p' not in str(d):
            at[ym] = i
    ser = D.get('series') or {}
    regions = (permits or {}).get('regions') or []
    out = []
    for row in (permits or {}).get('rows') or []:
        p = str(row.get('p') or '')
        if len(p) != 6 or p[4:] not in ('H1', 'H2'):
            continue
        y = int(p[:4])
        for k, reg in enumerate(regions):
            v = (row.get('v') or [])[k] if k < len(row.get('v') or []) else None
            arr = ser.get(reg) or []
            cum = [arr[at[(y, m)]] if (y, m) in at and at[(y, m)] < len(arr) else None for m in (6, 12)]
            got = cum[0] if p.endswith('H1') else (None if None in cum else cum[1] - cum[0])
            if v is not None and got is not None and int(round(got)) != int(round(v)):
                out.append((p, reg, v, got))
    return out


def heal_permit_years(stats, permits, failed):
    """permit_half_mismatch 가 어긋난 해를 가장 늦은 해부터 최대 PERMIT_HEAL_MAX_YEARS 해까지 인허가·착공·준공 12달씩 다시 받아
    병합한다. 변경 토큰 목록(REVISION_MARK 포함)을 돌려준다. 받지 못했거나 받아도 어긋나면 failed 에 남기고, 상한을 넘겨 이번에
    못 받은 해는 '원천 정정 대기' 한 줄로 남겨 다음 회차에 이어 받는다."""
    # ⚠️ 다 찬 해(12월이 STATS 인허가에 있는 해)만, 이미 있는 달만 고친다 — 다시 받기가 새 달을 덧붙이면 _hold_horizon(이 함수보다
    # 앞에서 돈다)을 비켜 준공·착공의 끝 분기가 갈라질 수 있다(올해 상반기 칸이 그날 기본통계 조회 실패로 어긋난 회차 등).
    have = {name: {_label_ym(d) for d in (stats.get(name) or {}).get('dates') or []} for name in PERMIT_HEAL_SERIES}
    years = sorted({int(h[:4]) for h, _, _, _ in permit_half_mismatch(permits, stats)
                    if (int(h[:4]), 12) in have.get('인허가', ())}, reverse=True)
    out = []
    for y in years[:PERMIT_HEAL_MAX_YEARS]:
        n = 0
        try:
            for name in PERMIT_HEAL_SERIES:
                fetched, _ = _fetch_basic_one(name, 12, upto=(y, 12))
                n += merge_basic(stats[name], {ym: v for ym, v in fetched.items() if ym in have[name]})
                time.sleep(0.2)
        except Exception as e:
            print('basic 인허가: %d년 원천 정정 재수집 실패 — %s' % (y, e))
            failed.append('인허가:원천 정정 재수집 실패(%d)' % y)
            continue
        left = [b for b in permit_half_mismatch(permits, stats) if b[0].startswith(str(y))]
        print('basic 인허가: 투자지표 인허가와 %d년 누계가 갈려 %s 를 다시 받았다(%d칸 교정, 남은 어긋남 %d칸)'
              % (y, '·'.join(PERMIT_HEAL_SERIES), n, len(left)))
        if left:
            failed.append('인허가:원천 정정 대조 어긋남(%d)' % y)
        if n:
            out.append('%s(%s %d년 %d칸)' % ('·'.join(PERMIT_HEAL_SERIES), REVISION_MARK, y, n))
    rest = years[PERMIT_HEAL_MAX_YEARS:]
    if rest:
        print('basic 인허가: 원천 정정 대기 %d개 해 — %s (한 회차 상한 %d; 다음 회차에 이어 받는다)'
              % (len(rest), ','.join(str(y) for y in rest), PERMIT_HEAL_MAX_YEARS))
        failed.append('인허가:원천 정정 대기(%s)' % ','.join(str(y) for y in rest))
    return out


# sido_zones.calc 가 미래 시야 H(= 착공 끝 분기 − 준공 끝 분기 + LEAD_Q)를 재는 두 계열.
_HORIZON_SERIES = ('준공', '착공')


def _horizon_ok(stats):
    """make_sido_pages 게이트와 **같은 측정**(sido_zones.calc 의 H == lead). 계산할 수 없으면 None."""
    try:
        r = SZ.calc(stats)
    except Exception:
        return None
    return r['H'] == r['lead']


def _hold_horizon(stats, before, failed):
    """이번 회차 병합으로 준공·착공의 끝 분기가 갈라졌으면(H != lead) 두 계열을 병합 전으로 되돌린다.

    ⚠️ 왜: 준공과 착공은 KOSIS 의 서로 다른 표(DT_MLTM_5373·5387)를 달마다 따로 부른다. 분기를 닫는 달
    (03·06·09·12)이 처음 들어오는 회차에 착공 호출만 순단으로 죽으면(부분 실패라 rc=0, 러너는 clean) 준공만
    새 분기로 넘어가 H=11 이 된다. make_sido_pages 는 STATS 로 다시 재서 H != lead 면 ABORT 하므로 그날
    커밋 전체(주간·월간 시세 포함)가 막히고, 원천이 착공을 늦게 싣는 달이면 착공이 올 때까지 매 회차 막힌다
    (2026-09-26 데이터 감사 #5). ADV.sido 만 옛것으로 두어서는 못 막는다 — 게이트는 STATS 에서 다시 잰다.
    그래서 병합 전 STATS 가 정합(H == lead)이었을 때만, 두 계열을 병합 전으로 두고 'sido-h' 부분 실패를 남긴다.
    다음 회차가 두 계열을 다시 받으므로 지워지는 것은 없다. 병합 전부터 어긋나 있었으면 지킬 상태가 없으니 둔다.
    되돌렸으면 True.
    """
    if not before or _horizon_ok(stats) is not False:
        return False
    prev = dict(stats)
    prev.update(before)
    if _horizon_ok(prev) is not True:
        return False
    for k, D in before.items():
        stats[k] = copy.deepcopy(D)
    print('basic 준공·착공: 끝 분기가 갈라져(미래 시야 ≠ %d분기) 이번 회차 두 계열을 병합 전으로 둔다 — '
          '한쪽만 새 분기를 받았다(부분 실패·원천 지연)' % SZ.LEAD_Q)
    if 'sido-h' not in failed:
        failed.append('sido-h')
    return True


def update_basic(failed=None, permits=None):
    """기본통계(STATS) 증분 갱신. 변경 토큰 목록을 돌려주고, 실패한 계열 이름은 failed에 넣는다.
    permits(ADV.permits)를 주면 같은 원천 표의 STATS 인허가 누계와 맞춰 보고 어긋난 해를 다시 받는다(heal_permit_years, A-1).

    ⚠️ 예전엔 여기 예외가 print로만 끝나 .fetch_failed 에 닿지 않았다. 준공·착공·인허가가
    KOSIS 오류로 몇 회차째 죽어도 배치 기록은 ✅였고, 감시의 나이 검사(100일 유예)가 잡을
    때까지 아무도 몰랐다(2026-09-23 전체 점검). 이제 main()이 이 목록을 .fetch_failed 에
    함께 적어 배치 알림의 ℹ️ 줄로 올린다.
    """
    failed = [] if failed is None else failed
    stats = read_current_stats()
    changed = []
    gone = drop_raw_aggregates(stats)           # 모델 밖 원천 집계 행(D2) — 원천 조회와 무관한 저장분 정리
    if gone:
        print('basic: 모델 밖 집계 행을 뺀다 — %s' % ' · '.join('%s:%s' % (k, '·'.join(v)) for k, v in gone.items()))
        changed.append('집계행정리(%d)' % sum(len(v) for v in gone.values()))
    try:
        changed += update_rate(stats)
    except Exception as e:
        failed.append('rate'); print('rate skip:', e)
    before = {k: copy.deepcopy(stats[k]) for k in _HORIZON_SERIES if k in stats}
    tokens = {}
    for name in BASIC_CONF:
        try:
            fetched, rates = _fetch_basic_one(name)
            time.sleep(0.2)
            why = _basis_reason(stats[name], fetched) if name in BASIS_SERIES else None
            if why:
                # 기준시점 변경 — 이어 붙이지 않고 전 기간을 새로 받는다(전수리뷰 #61, 대표 결정 2026-09-30).
                # 못 받으면 이 계열만 보류: 저장분 그대로, 이번 회차의 새 달도 붙이지 않는다(섞인 판을 늘리지 않는다).
                print('basic %s: %s — 전 기간 재수집' % (name, why))
                try:
                    new = refetch_basic_full(name, stats[name])
                except Exception as e:
                    print('basic %s: 재수집 실패, 갱신 보류(저장분 유지) — %s' % (name, e))
                    failed.append('%s:기준변경 보류' % name)
                    continue
                stats[name] = new
                tokens[name] = '%s(기준변경 전기간 재수집 %s~%s · %s)' % (
                    name, new['dates'][0], new['dates'][-1], new.get('unit'))
                changed.append(tokens[name])
                continue
            n = merge_basic(stats[name], fetched)
            n += merge_prov(stats[name], rates, BASIC_CONF[name]['dec'])
            if n:
                tokens[name] = '%s(%d)' % (name, n)
                changed.append(tokens[name])
        except Exception as e:
            failed.append(name); print('basic %s skip: %s' % (name, e))
    if _hold_horizon(stats, before, failed):
        changed[:] = [t for t in changed if t not in {tokens.get(k) for k in before}]
    if permits:
        # 시야 보류 뒤에 한다 — 보류가 병합 전으로 되돌리는 준공·착공에 창 밖 정정이 함께 지워지지 않게(지난 해만 고치므로 끝 분기는 그대로).
        changed += heal_permit_years(stats, permits, failed)
    try:
        changed += update_size(stats, failed)
    except Exception as e:
        failed.append('규모별'); print('size skip:', e)
    try:
        changed += update_supply(stats, failed=failed)
    except Exception as e:
        failed.append('supply'); print('supply skip:', e)
    try:
        changed += update_annual(stats, failed=failed)
    except Exception as e:
        failed.append('annual'); print('annual skip:', e)
    if changed:
        write_stats(stats)
    return changed


# ---- 규모별 동향 (기본통계 '규모별' 피벗) ---------------------------------
# 시장 관행: 가격지수는 총계·유형별이 아니라 규모별로
# 본다 — 총계는 초소형(오피스텔성)이 섞여 왜곡되기 때문. 월간 4표를 아파트만
# 걸러 시도급 20지역 × 규모 6구간으로 담는다. 지수 3종은 전월비 %를 사전 계산,
# 전월세전환율은 수준(%) 그대로(단위가 달라 UI가 지표 블록으로 격리 표기).
# 매 실행 전량 재조회(62개월×표 넷)라 증분 병합이 필요 없다.
# 가격지수 셋은 R-ONE '(월) 규모별 …가격지수_아파트', 전환율만 KOSIS 다(2026-12-27). KOSIS 의 같은 표(B014·B015·B005)는 2026.06 에서 멈췄고
# R-ONE 은 2026.11 까지 있었다. 겹치는 달의 전월비를 지역 15곳 × 규모 6구간에서 견줘 2,012칸이 모두 같은 것을 확인하고 옮겼다.
SIZE_TBLS = [('매매', 'T248413131622531', True), ('전세', 'T241913131645021', True),
             ('월세', 'T244963131668796', True), ('전환율', 'DT_30404_N0009', False)]
SIZE_LABELS = ['40㎡↓', '40~60㎡', '60~85㎡', '85~102㎡', '102~135㎡', '135㎡↑']
SIZE_MONTHS = 62
# R-ONE 규모 이름 → 구간 번호(KOSIS C3 과 같은 1~6). 둘째 구간은 표마다 이름이 다르다(매매·전세 '60㎡이하', 월세 '40㎡초과 ~ 60㎡이하' — 값은 같은
# 40~60㎡ 구간이다). 분류 번호가 아니라 이름으로 고른다: 지역 번호는 표마다 달라, 매매 표의 서울 번호가 월세 표에서는 다른 지역이다.
SIZE_RONE_CLS = {'40㎡이하': 1, '60㎡이하': 2, '40㎡초과~60㎡이하': 2, '60㎡초과~85㎡이하': 3, '85㎡초과~102㎡이하': 4, '102㎡초과~135㎡이하': 5,
                 '135㎡초과': 6}


def size_from_rone(tbl):
    """규모별 표가 R-ONE 것인가(KOSIS 표 이름은 'DT_' 로 시작한다). 수집(update_size)과 감시(check_freshness.source_jobs)가 함께 쓴다."""
    return not tbl.startswith('DT_')


def _rone_size_rows(tbl):
    """R-ONE 규모별 표 → KOSIS 규모별 응답과 같은 모양의 행(C2_NM 모델 지역, C3 구간, PRD_DE, DT). 뒤의 처리(_size_series)를 한 벌로 쓴다.

    지역은 계층 이름(GRP_FULLNM)에서 rone_sido_key 로 고른다 — '전남광주>광주'도 옛 이름 '광주'로 받아 통합 전 달을 가중평균한다.
    모르는 규모 이름이 오면 예외다. 조용히 버리면 그 구간만 빈다."""
    src = _rone_recent_rows(tbl, 10 ** 9, 'MM', _rone_since('MM', SIZE_MONTHS))
    full = {(r.get('GRP_FULLNM') or r.get('GRP_NM') or '').strip() for r in src}
    want = {}
    for n in list(WEEKLY_REGIONS) + list(_GJ_OLD):
        k = rone_sido_key(full, n)
        if k is not None:
            want[k] = n
    out = []
    for r in src:
        reg = want.get((r.get('GRP_FULLNM') or r.get('GRP_NM') or '').strip())
        if reg is None:
            continue
        cls = re.sub(r'\s', '', r.get('CLS_NM') or '')
        if cls not in SIZE_RONE_CLS:
            raise RuntimeError('규모별 GUARD: R-ONE %s 의 규모 이름 %r 을 모른다 — 채택하지 않음' % (tbl, cls))
        out.append({'C2_NM': reg, 'C2': '', 'C3': SIZE_RONE_CLS[cls], 'PRD_DE': str(r.get('WRTTIME_IDTFR_ID') or ''), 'DT': r.get('DTA_VAL')})
    return out


def size_last(D):
    """규모별 페이로드(STATS['규모별']) → {지표: 그 지표에 값이 하나라도 있는 마지막 달 라벨}. 값이 하나도 없는 지표는 빠진다.

    축(dates)은 네 표 시점의 **합집합**이라 끝 달이 한 지표에만 있을 수 있다 — 2026-09-28 전환율(N0009)이 2026.07 을 실어
    축 끝이 2026.07 이 됐는데 매매·전세·월세는 2026.06 에서 석 달째 멈춰 있었다. 감시와 월간 뒤처짐 알림이 축 끝(dates[-1])을
    읽어 그 정지가 가려졌다(전수리뷰 A-2). 감시(check_freshness)·month_lag 가 이 함수 하나로 지표별 최신을 읽는다.
    """
    dates = D.get('dates') or []
    out = {}
    for m, per in (D.get('series') or {}).items():
        for i in range(len(dates) - 1, -1, -1):
            if any(isinstance(a, list) and i < len(a) and isinstance(a[i], list) and any(v is not None for v in a[i])
                   for a in (per or {}).values()):
                out[m] = dates[i]
                break
    return out


def _size_levels(rows):
    """규모별 표 응답 → {지역: {PRD_DE: [6구간 값]}} (원천 수준값 그대로).

    ⚠️ 같은 이름이면 지역코드가 짧은 행(상위 행정단위)이 이긴다 — '광주'는 광주광역시와
    경기 광주시가 같은 이름이다(_fetch_basic_one·fetch_bubble과 같은 규칙). 옛 이름
    (광주·전남)은 버리지 않고 받아 둔다 — _size_fold_old가 전남광주로 합친다.
    """
    by, won = {}, {}
    for r in rows:
        reg = (r.get('C2_NM') or '').strip()
        if reg not in WEEKLY_REGIONS and reg not in _GJ_OLD:
            continue
        try:
            si = int(r.get('C3') or 0) - 1
        except (TypeError, ValueError):
            continue
        p = r.get('PRD_DE') or ''
        if not (0 <= si < 6) or len(p) != 6:
            continue
        # 우선권은 값의 유무가 아니라 행의 존재로 정한다(백로그 59).
        if not _claim_code(won, (reg, p, si), str(r.get('C2') or '')):
            continue
        try:
            v = float(r['DT'])
        except (TypeError, ValueError, KeyError):
            continue
        by.setdefault(reg, {}).setdefault(p, [None] * 6)[si] = v
    return by


def _size_changes(mp):
    """{PRD_DE: 수준[6]} → {PRD_DE: 전월비 %[6]}. 첫 달은 비교 대상이 없어 싣지 않는다."""
    ps = sorted(mp)
    out = {}
    for i, p in enumerate(ps):
        if i == 0:
            continue
        prev = mp[ps[i - 1]]
        out[p] = [round((mp[p][k] / prev[k] - 1) * 100, 2)
                  if (mp[p][k] is not None and prev[k]) else None
                  for k in range(6)]
    return out


def _size_levels_round(mp):
    return {p: [round(x, 2) if x is not None else None for x in v] for p, v in mp.items()}


def _size_fold_old(by, is_idx):
    """광주·전남 → 전남광주 계열 {PRD_DE: [6]}(지수는 전월비, 전환율은 수준). 없으면 {}.

    지수·비율이라 합이 아니라 **가중평균**이다. 가중치는 merge_regions.W_GJ(원천 R-ONE의
    통합 지수에서 역산한 광주 몫)로, STATS 매매·전세지수 이력을 합칠 때와 버블밴드
    (_merge_gj_rate)가 쓰는 것과 같은 정본이다.

    원천이 '전남광주' 행을 직접 주면 그 값을 먼저 쓴다(원천 숫자 우선). 다만 지수의 전월비는
    **두 달이 같은 바탕일 때만** 만든다 — 원천 통합값끼리, 아니면 가중평균끼리. 원천 통합
    수준과 가중평균 수준을 한 달씩 섞어 나누면 두 산식의 차이가 그 달 변동률로 둔갑한다.
    전환율(수준 %)은 그 달 값만 쓰므로 원천 우선, 없으면 가중평균이다.

    두 조각이 **다 있을 때만** 가중평균한다. 한쪽만으로 채우면 그 칸이 한 도시 값으로 바뀌어
    급변처럼 보인다.
    """
    g, j = (by.get(k) or {} for k in _GJ_OLD)
    src = by.get(_GJ_NEW) or {}
    syn = {}
    for p in set(g) & set(j):
        syn[p] = [a * W_GJ + b * (1 - W_GJ) if (a is not None and b is not None) else None
                  for a, b in zip(g[p], j[p])]
    if is_idx:
        out = _size_changes(syn)
        out.update(_size_changes(src))
        return out
    lv = dict(syn)
    lv.update(src)
    return _size_levels_round(lv)


def _size_series(rows, is_idx):
    """규모별 표 한 장의 응답 → {지역: {PRD_DE: [6]}}. 지역은 WEEKLY_REGIONS(모델) 이름이다."""
    by = _size_levels(rows)
    out = {reg: (_size_changes(mp) if is_idx else _size_levels_round(mp))
           for reg, mp in by.items() if reg in WEEKLY_REGIONS and reg != _GJ_NEW}
    gj = _size_fold_old(by, is_idx)
    if gj:
        out[_GJ_NEW] = gj
    return out


def update_size(stats, failed=None):
    """규모별 표 넷을 받아 STATS['규모별'] 을 다시 만든다(직전 값과 칸 단위로 병합 — build_size). failed 에는 build_size 가 남기는
    부분 실패(응답에서 빠져 직전 값을 지킨 지역)가 붙는다."""
    metrics = {}
    for name, tbl, is_idx in SIZE_TBLS:
        if size_from_rone(tbl):
            rows = _rone_size_rows(tbl)
        else:
            rows = kosis({'orgId': '408', 'tblId': tbl, 'objL1': '01', 'objL2': 'ALL',
                          'objL3': 'ALL', 'itmId': 'ALL', 'prdSe': 'M',
                          'newEstPrdCnt': str(SIZE_MONTHS)})
        time.sleep(0.2)
        metrics[name] = _size_series(rows, is_idx)
    old = copy.deepcopy(stats.get('규모별'))
    stats['규모별'] = build_size(metrics, stats.get('규모별') or {}, failed)
    # 값이 그대로면 토큰을 내지 않는다 — 매 회차 '규모별(N)'이 changed 를 채우면 rc=3 판정(`and not changed`)이
    # 무뎌지고 커밋 메시지도 헛 변경을 적는다(전수리뷰 #2).
    if json.dumps(old, sort_keys=True, ensure_ascii=False) == json.dumps(stats['규모별'], sort_keys=True, ensure_ascii=False):
        return []
    return ['규모별(%d)' % len(stats['규모별']['dates'])]


def build_size(metrics, prev, failed=None):
    """{지표: {지역: {PRD_DE: [6]}}} → STATS['규모별'] 페이로드. 가드에 걸리면 RuntimeError.

    예외로 올리는 이유: 예전엔 print 뒤 []를 돌려줘 '변경 없음'과 겉모습이 같았다. 지금은
    update_basic이 받아 .fetch_failed 에 남긴다(배치 알림의 ℹ️ 줄).

    ⚠️ 직전 페이로드(prev)와 (지표·지역·달) 칸 단위로 **병합**한다(전수리뷰 A-3). 축은 이번 응답이 정하고(매 회차 SIZE_MONTHS
    달을 다시 받는다 — 축이 끝없이 늘지 않는다), 이번 응답에 **없는** 칸(그 지역의 그 달 항목이 통째로 없다)만 직전 값을 지킨다.
    예전엔 통째로 갈아 끼워, 원천이 광주·전남 옛 두 행을 빼고 통합 행을 새 달에만 내자(2026-09-28 전환율 N0009) 그 회차 응답 안의
    조각만으로 만든 전남광주 이력이 61달 중 1달로 줄었다 — 가드는 지역 키가 있는지만 봤다. 지수 3종은 전월비라 직전 칸을 그대로
    이어도 바탕이 섞이지 않는다(통합 첫 달은 같은 바탕의 전달 수준이 없어 비워 둔다 — _size_fold_old).
    응답에서 지역이 통째로 빠졌는데 직전 값이 있으면 직전 값을 지키고 failed 에 '규모별:<지역> 응답 빠짐(직전 값 유지)'을 남긴다
    (.fetch_failed → 배치 알림 ℹ️ 줄). 직전 값도 없으면 예전처럼 채택하지 않는다(가드).
    """
    dates = set()
    for per in metrics.values():
        for ser in per.values():
            dates.update(ser)
    # 공통 시간축: 지수 변동률이 시작되는 달부터 (전환율의 2011~ 과거는 싣지 않음)
    base = min(min(s) for s in metrics['매매'].values())
    ds = sorted(d for d in dates if d >= base)
    _pd = prev.get('dates') or []
    _nd = ['%s.%s' % (d[:4], d[4:6]) for d in ds]
    old = {}       # {지표: {지역: {달 라벨: 직전 칸}}}
    for name, per in (prev.get('series') or {}).items():
        for reg, arr in (per or {}).items():
            old.setdefault(name, {})[reg] = {lab: v for lab, v in zip(_pd, arr or []) if v is not None}
    series, kept = {}, []
    for name, _, _ in SIZE_TBLS:
        series[name] = {}
        for reg in WEEKLY_REGIONS:
            new, was = metrics[name].get(reg), (old.get(name) or {}).get(reg)
            if new is None and not was:
                continue                      # 응답에도 직전에도 없다 — 아래 lack 가드
            if new is None:
                kept.append(reg)
            series[name][reg] = [(new or {}).get(d) if (new or {}).get(d) is not None else (was or {}).get(lab)
                                 for d, lab in zip(ds, _nd)]
    # 기존 계열보다 얕으면 채택하지 않는다 — KOSIS가 한 번만 부분 응답을 주면 20지역×60개월이 1지역×5개월로 조용히
    # 쪼그라들었다(2026-08-07 감사). 칸 병합은 축이 아니라 칸을 지키므로 이 가드는 그대로 둔다.
    _nr = [r for r in WEEKLY_REGIONS if r in series['매매']]
    if _pd and len(_nd) < len(_pd) * 0.8:
        raise RuntimeError('규모별 GUARD: %d개월 -> %d개월로 급감해 채택하지 않음(KOSIS 부분 응답 의심)'
                           % (len(_pd), len(_nd)))
    # ⚠️ 지역은 비율이 아니라 **모델 전체**를 요구한다. 예전 기준(직전의 80%)은 한두 지역이
    # 빠지는 것을 통과시켰고, 2026-09-10 통합 뒤 광주·전남이 버려진 채 전남광주도 없이
    # 18곳(직전 20곳의 90%)이 그대로 실렸다(2026-09-23 전체 점검). 지표 넷을 다 본다 —
    # UI가 지역을 고른 뒤 지표를 바꾸므로 한 지표에만 빠져도 빈 표가 된다.
    lack = sorted({r for name in series for r in WEEKLY_REGIONS if r not in series[name]})
    if lack:
        raise RuntimeError('규모별 GUARD: 모델 지역 %d곳 중 %s 빠짐 — 채택하지 않음(직전 값 유지)'
                           % (len(WEEKLY_REGIONS), ', '.join(lack)))
    for reg in sorted(set(kept), key=WEEKLY_REGIONS.index):
        print('size %s: 응답에서 빠진 지표가 있어 직전 값을 지킨다(이번 달 칸은 빈다)' % reg)
        if failed is not None and '규모별:%s 응답 빠짐(직전 값 유지)' % reg not in failed:
            failed.append('규모별:%s 응답 빠짐(직전 값 유지)' % reg)
    return {
        'dates': _nd,
        'sizes': SIZE_LABELS,
        # 아파트 전월세전환율(N0009)은 자체 3구간(값은 배열 0~2번 슬롯에만) —
        # 가격표 6구간과 경계가 달라 UI가 이 라벨로 매핑해 표기한다.
        # ⚠️ 실측(R-ONE A_2024_00159 · KOSIS DT_30404_N0009, 2026-08-07):
        # 전환율 구간은 '60㎡이하 / 60㎡초과 85㎡이하 / 85㎡초과'다.
        # 옛 라벨 ['40㎡↓','40~60㎡','60㎡↑']은 셋 다 틀렸고, UI 매핑도 그 전제라
        # 6개 규모 버튼 중 2개가 다른 평형대 값을 읽었다.
        'conv_sizes': ['60㎡↓', '60~85㎡', '85㎡↑'],
        'metrics': [n for n, _, _ in SIZE_TBLS],
        'regions': _nr,
        'unit': '전월 대비 % (전환율은 %)',
        'source': '한국부동산원 전국주택가격동향조사(월간) · 아파트',
        # 계산법 공개: 통합 지역을 원천 통합값이 없는 달에 어떻게 잇는지 화면 각주(※)에 싣는다. 지역은 화면 이름(SZ.disp — 백로그 46,
        # 전수리뷰 H2-12)이고, 조사가 이름 받침에 기대지 않는 어순으로 쓴다.
        'note': ('지수 3종은 전월 대비 변동률, 전월세전환율은 수준(%%) · %s 통합 값을 원천이 내지 않은 달은 '
                 '옛 두 지역(%s·%s) 값의 가중평균(%s 몫 %.3f)으로 잇는다'
                 % (SZ.disp(_GJ_NEW), _GJ_OLD[0], _GJ_OLD[1], _GJ_OLD[0], W_GJ)),
        'series': series}


def read_current_adv():
    return AIO.adv_of(io.open(DATA, encoding='utf-8').read())


def write_adv(adv):
    c = io.open(DATA, encoding='utf-8').read()
    io.open(DATA, 'w', encoding='utf-8').write(AIO.put(c, 'ADV', adv))


# ── 생활권(31곳)·건축HUB 파생 코드는 2026-08-06에 통째로 걷어냈다 ──────────
# 지역이 국토부 통계와 같은 시도 단위가 되면서 안분 잣대(LIVEZONE/LZ_*)도,
# 단지별 수집(fetch_hub_permits → hub_derive)도 필요 없어졌다. 미래 공급을
# 인허가 기반 준공예정으로 세던 게 1.29~1.68배 과대였던 게 직접적인 이유다.
# 지금은 tools/sido_zones.py가 STATS의 준공·착공만으로 점수를 낸다.
# 근거: docs/superpowers/specs/2026-08-06-sido-supply-table-design.md

# rc=3(원천 전면 장애 → 35분 뒤 재시도) 판정에 쓰는 주요 원천 갈래. **다섯이 모두 실패하고 바뀐 것이 없을 때**만
# 멈춘다. 예전 문턱 `len(failed) >= 5` 는 '여섯 갈래(…·공휴일·버블·시도)'를 전제로 한 손 숫자였는데, 공휴일은
# 연도별 실패만 부분 실패로 남겨 failed 에 들어가지 않았고 시도는 저장 STATS 로 다시 재서 장애 때 실패하지 않아
# 도달할 수 없었다(전수리뷰 #2). 이제 갈래 목록 자체가 문턱이다. 클라우드 배치는 네 키를 모두 가진다.
MAIN_SOURCES = ('weekly', 'monthly', 'permits', 'holidays', 'bubble')


class _SidoHeld(Exception):
    """시도 점수 가드(H ≠ lead)에 걸려 입주물량 갱신도 건너뛴다는 신호. 실패가 아니라 보류다."""


def sido_guard(sd, n_old=0):
    """시도 점수 sd 를 채택하면 안 되는 까닭 — 'shrink'(지역이 모델보다 적거나 직전 n_old 곳보다 줄었다) | 'h'(준공·착공 끝 분기가
    갈라져 미래 시야 H ≠ lead) | None. --update(main)와 --seed-sido 가 같은 판정을 쓴다 — 예전 --seed-sido 는 가드 없이 ADV.sido·
    occupancy 를 써서, 그 상태로 make_sido_pages 가 ABORT 하거나 /zone/ 이 지역을 잃을 수 있었다(전수리뷰 A overflow)."""
    n_new = len(sd.get('zones') or [])
    if n_new < len(SZ.ORDER) or (n_old and n_new < n_old):
        return 'shrink'
    if sd.get('H') != sd.get('lead'):
        return 'h'
    return None


def main():
    # 기본값을 --update로. --dry-run 핸들러는 사라졌는데 기본 인자만 남아
    # 인자 없이 실행하면 AssertionError로 죽었다(2026-08-07 감사).
    arg = sys.argv[1] if len(sys.argv) > 1 else '--update'
    if arg == '--discover':
        discover(sys.argv[2])
        return
    adv = read_current_adv()
    if arg == '--seed-bubble':   # 버블밴드 최초 시딩 (KOSIS+ECOS 필요)
        adv['bubble'] = fetch_bubble()
        write_adv(adv)
        print('bubble seeded: prd %s, loan %s, %d regions' % (
            adv['bubble']['prd'], adv['bubble']['loan'], len(adv['bubble']['regions'])))
        return
    if arg == '--seed-supply':   # 분양·미분양 장기 시계열 최초 시딩(1회성, 원천 전량 — 분양 R-ONE·미분양 KOSIS)
        st = read_current_stats()
        ch = update_supply(st, months=0)
        if ch:
            write_stats(st)
        print('supply seeded:', ', '.join(ch) or '변경 없음')
        for k in SUPPLY_CONF:
            D = st.get(k) or {}
            if D.get('dates'):
                print('  %s: %s ~ %s (%d개월)' % (k, D['dates'][0], D['dates'][-1], len(D['dates'])))
        return
    if arg == '--heal-price':
        # 주간·월간 시세도 **최근 구간만** 다시 받는다(RECENT_WEEKS 20 / RECENT_MONTHS 14).
        # 그 밖의 과거는 저장분을 그대로 보존하므로, 옛 회차가 잘못 담은 값이 영영 남는다 —
        # 주간 제주가 2026-03-02 이전 88주 동안 제주도가 아니라 **제주시** 계열이었다
        # (2026-08-08 감사, 최근 22주는 정상이라 평소 배치로는 안 드러난다).
        # usage: --heal-price [주] [월]
        weeks = int(sys.argv[2]) if len(sys.argv) > 2 else 160
        months = int(sys.argv[3]) if len(sys.argv) > 3 else 130
        assert RONE_KEY, 'RONE_API_KEY 필요'
        fixed = 0
        for kind, fn, depth in (('weekly', fetch_weekly_rone, weeks),
                                ('monthly', fetch_monthly_rone, months)):
            cur = adv.get(kind) or {}
            new = fn(depth)
            got = {r['p']: r for r in new.get('rows') or []}
            n = 0
            for r in cur.get('rows') or []:
                g = got.get(r['p'])
                if not g:
                    continue
                for f in ('ma', 'je', 'wo'):
                    # 전부 None 인 목록(그 표가 빈 응답)으로는 덮지 않는다(전수리뷰 #3)
                    if (isinstance(g.get(f), list) and any(v is not None for v in g[f])
                            and r.get(f) != g[f]):
                        r[f] = g[f]; n += 1
            print('  %s: %d주/월 조회, %d개 계열행 교정 (%s ~ %s)'
                  % (kind, len(got), n, min(got or ['-']), max(got or ['-'])))
            fixed += n
        if fixed:
            write_adv(adv)
        print('heal-price: %d개 행 교정' % fixed)
        return
    if arg == '--backfill-weekly':
        # 시도 주간 시계열을 원천(R-ONE 주간 아파트 매매·전세가격지수)의 첫 주까지 늘린다 — 1회성(2026-12-04 대표 요청).
        # 정기 배치는 최근 RECENT_WEEKS 만 받고 그 앞은 저장분을 보존하므로, 보관 상한(weeks_hist)만 올려서는 과거가 생기지 않는다.
        # 저장된 행은 건드리지 않고 그보다 옛 주만 앞에 붙인다(prepend_older_rows). 시군구·서울구 블록은 그대로다(sgg_hist).
        # 표 전량을 거슬러 받지 않고 지역 하나씩 받는다(fetch_weekly_sido_history) — 전량 조회는 1시간 제한에 걸렸다(2026-12-05).
        keep = CONF['weekly']['weeks_hist']
        assert RONE_KEY, 'RONE_API_KEY 필요'
        cur = adv.get('weekly') or {}
        assert cur.get('rows'), '저장된 주간 시계열이 없다 — 정기 배치가 먼저 돌아야 한다'
        new = fetch_weekly_sido_history()
        rows = prepend_older_rows(cur, new, keep, '주간 시도')
        added = len(rows) - len(cur['rows'])
        print('backfill-weekly: %d주 조회, %d주를 앞에 붙였다 (%s ~ %s → %s ~ %s)'
              % (len(new.get('rows') or []), added, cur['rows'][0]['p'], cur['rows'][-1]['p'], rows[0]['p'], rows[-1]['p']))
        if added > 0:
            cur['rows'] = rows
            adv['weekly'] = cur
            write_adv(adv)
        return
    if arg == '--heal-annual':
        # 연간 계열도 ANNUAL_YEARS(3년)만 덮어쓰므로, 그보다 옛 구간은 최초 시딩 때의
        # 판본이 그대로 굳는다. 주택보급률이 2014년까지 **구지표**, 2015년부터 신지표라
        # 2015년에 1.9%p짜리 없던 급락이 그려졌다(2026-08-08 감사). 전량 재조회한다.
        # ⚠️ 새 지표가 없는 옛 연도는 값을 지운다 — 정의가 다른 값을 한 선으로 잇는 것보다
        #    선이 늦게 시작하는 게 정직하다.
        # usage: --heal-annual <계열> [연수]
        name = sys.argv[2]
        years = int(sys.argv[3]) if len(sys.argv) > 3 else 30
        assert name in ANNUAL_CONF, '계열: %s' % ', '.join(ANNUAL_CONF)
        assert KEY, 'KOSIS_API_KEY 환경변수 필요'
        st = read_current_stats()
        raw = _fetch_annual_raw(name, years)
        fetched = fold_annual_fetched(name, raw, years)   # 주택보급률은 주택수·가구수로 다시 계산(백로그 52)
        D = st[name]
        n = (merge_annual(D, fetched, ANNUAL_CONF[name]['dec']) + blank_zero_cells(name, D)
             + blank_unfoldable(name, D, raw))
        # ⚠️ 조회 범위 **안**에서만 지운다. 밖(더 옛 연도)은 '새 지표에 없다'가 아니라
        # '이번에 안 물어봤다'이다 — 이걸 구분하지 않아 아파트건설의 1970~1994년
        # 25셀을 한 번 날렸다(2026-08-08, 백업에서 복원).
        lo, hi = (min(fetched), max(fetched)) if fetched else ('9999', '0000')
        wiped = 0
        for i, y in enumerate(D['dates']):
            if y in fetched or not (lo <= y <= hi):
                continue
            for r in D['series']:
                if D['series'][r][i] is not None:
                    D['series'][r][i] = None
                    wiped += 1
        if n or wiped:
            write_stats(st)
        print('heal %s: %d개 연도 조회(%s~%s), %d셀 교정, %d셀 삭제(새 지표 없음)'
              % (name, len(fetched), min(fetched or ['-']), max(fetched or ['-']), n, wiped))
        return
    if arg == '--heal-basic':
        # 갱신창(BASIC_MONTHS / _DEEP) 밖 이력을 원천과 다시 맞춘다. 창 안만 훑는
        # 평소 배치로는 옛 달의 오류가 스스로 낫지 않는다 — 전세가율이 2025.03↔04
        # 경계로 두 판본이 이어 붙어 전북에 +8.9%p 인공 절벽이 있었다(2026-08-07 감사).
        # usage: --heal-basic <계열> [개월수]
        import datetime
        name = sys.argv[2]
        months = int(sys.argv[3]) if len(sys.argv) > 3 else 60
        assert name in BASIC_CONF, '계열: %s' % ', '.join(BASIC_CONF)
        assert KEY, 'KOSIS_API_KEY 환경변수 필요'
        st = read_current_stats()
        today = datetime.date.today()
        y, m = today.year, today.month
        got, fixed, chunk = 0, 0, 12   # 12개월씩 — 지역×유형 전량이라 한 번에 받으면 40,000셀 초과
        while got < months:
            k = min(chunk, months - got)
            fetched, rates = _fetch_basic_one(name, months=k, upto=(y, m))
            fixed += merge_basic(st[name], fetched)
            fixed += merge_prov(st[name], rates, BASIC_CONF[name]['dec'])
            print('  ~%d.%02d %d개월: %d셀 누적 교정' % (y, m, k, fixed))
            got += k
            m -= k
            while m <= 0: y, m = y - 1, m + 12
            time.sleep(0.2)
        if fixed:
            write_stats(st)
        print('heal %s: %d개월 조회, %d셀 교정' % (name, months, fixed))
        return
    if arg == '--seed-sido':
        # 시도 20곳 공급 지표 재계산. STATS만 읽으므로 API 키가 필요 없다 —
        # 산식이나 적정물량 상수를 고친 뒤 데이터를 즉시 맞출 때 쓴다.
        import sido_zones
        st = read_current_stats()
        sd = sido_zones.calc(st)
        why = sido_guard(sd)       # 직전과의 비교(n_old)는 빼고 모델·시야만 본다 — 모델이 지역을 합칠 때(09-10) 다시 굽는 길이다
        if why:
            raise SystemExit('sido GUARD(--seed-sido): %s — 쓰지 않는다(지역 %d곳/모델 %d곳 · 미래 시야 %s분기/정상 %s, 준공 %s·착공 %s)'
                             % ({'shrink': '지역이 빠졌다', 'h': '준공·착공의 끝 분기가 갈라졌다'}[why],
                                len(sd.get('zones') or []), len(sido_zones.ORDER), sd.get('H'), sd.get('lead'),
                                sd.get('L'), sd.get('S')))
        adv['sido'] = sd
        adv.pop('livezone', None)   # 생활권 31곳 체제 잔재 (2026-08-06 폐기)
        # ⚠️ occupancy(통계 탭 입주물량·/moveins/)도 같은 함수에서 나온다. 여기서 같이
        # 갱신하지 않으면 산식을 고친 뒤 홈만 새 값, 통계 탭은 옛 값이 된다 —
        # supply_rows의 반올림을 고쳤는데 --update를 돌리기 전까지 안 따라왔다
        # (2026-08-08). --seed-sido는 STATS만 읽으므로 API 키가 필요 없다.
        sup = sido_zones.supply_rows(st)
        if sup:
            occ = dict(adv.get('occupancy') or {})
            occ.update(sup)
            for dead in ('band', 'band_note', 'ref_note'):
                occ.pop(dead, None)
            adv['occupancy'] = occ
        write_adv(adv)
        print('sido seeded: %d곳, 실적~%s, 착공~%s, 미래 %d분기 (occupancy %s)'
              % (len(adv['sido']['zones']), adv['sido']['L'], adv['sido']['S'],
                 adv['sido']['H'], '갱신' if sup else '건너뜀'))
        return
    assert arg == '--update', 'usage: --update | --seed-bubble | --seed-sido | --seed-supply | --backfill-weekly | --heal-basic <계열> [개월] | --heal-annual <계열> [연수] | --discover <kw>'
    assert KEY, 'KOSIS_API_KEY 환경변수 필요'
    changed = []
    failed = []     # 어떤 지표 fetch가 죽었는지 집계 — 전량 실패를 '변경 없음'과 구분한다
    # 부분 실패(기본통계 계열 하나, 공휴일 한 해 등)는 **따로** 모은다. .fetch_failed(알림의
    # ℹ️ 줄)에는 함께 적지만 아래 rc=3 판정(MAIN_SOURCES 가 모두 failed)에는 넣지 않는다. 기본통계
    # 열 갈래 남짓을 그 판정에 섞으면 KOSIS만 잠깐 막힌 조용한 날(새 주차 없음 = changed 비어 있음)도
    # '원천 전면 장애'로 올라가 재시도 경로를 탄다. 기록은 늘리되 rc 의미는 바꾸지 않는다
    # (2026-09-23 전체 점검 — 예전엔 update_basic 안의 실패가 print로만 끝났다).
    soft_failed = []

    def differs(a, b):
        return json.dumps(a, sort_keys=True, ensure_ascii=False) != json.dumps(b, sort_keys=True, ensure_ascii=False)

    try:
        weekly = fetch_weekly()
        cur = adv.get('weekly') or {}
        _hold_sido_empty(weekly, cur, soft_failed, tag='weekly', unit='주')   # 시도 값이 전부 빈 주는 보류(월간과 같은 규칙)
        cur_last = cur['rows'][-1]['p'] if cur.get('rows') else ''
        # 역행 방지 + 병합: R-ONE 부분 응답 등으로 새 데이터가 기존 최신 주보다 뒤처지면
        # 최신 주와 서울/시군구 상세는 기존 것을 유지하고 과거 시계열만 확장한다
        if weekly['rows'] and weekly['rows'][-1]['p'] < cur_last:
            new_last = weekly['rows'][-1]['p']
            weekly['rows'] += _align_rows([r for r in cur['rows'] if r['p'] > new_last],
                                          cur.get('regions'), weekly['regions'], '주간 시도')
            if cur.get('seoul'): weekly['seoul'] = cur['seoul']
            if cur.get('sgg'): weekly['sgg'] = cur['sgg']
        # 깊이 역행 방지: 이번에 짧게 받아졌더라도 이미 갖고 있던 과거는 살린다.
        # 이게 없으면 통째 교체라 화면의 '3년' 탭이 주 단위로 나타났다 사라진다.
        if weekly['rows'] and cur.get('rows'):
            first = weekly['rows'][0]['p']
            older = [r for r in cur['rows'] if r['p'] < first]
            # 시도 열도 모델이 바뀌면(2026-09-10 광주·전남 통합) 옛 행이 밀린다 — 같은 방어.
            older = _align_rows(older, cur.get('regions'), weekly['regions'], '주간 시도')
            if older:
                weekly['rows'] = (older + weekly['rows'])[-CONF['weekly'].get('weeks_hist', len(weekly['rows'])):]
        kw = CONF['weekly']['sgg_hist']
        weekly['sgg'] = _merge_hist(weekly.get('sgg'), cur.get('sgg'), kw, '주간 시군구', soft_failed)
        weekly['seoul'] = _merge_hist(weekly.get('seoul'), cur.get('seoul'), kw, '주간 서울구', soft_failed)
        if weekly['rows'] and differs(weekly, cur):
            adv['weekly'] = weekly
            # '바이트가 달라짐'과 '새 주차가 나옴'은 다르다. 부동산원이 과거 주차를
            # 소급 수정하기만 해도 differs()는 참이 되므로, 실제로 기간이 전진했을 때만
            # 'weekly(~주차)' 토큰을, 아니면 '주간소급수정' 토큰을 커밋 메시지에 남긴다.
            # (2026-07-24 발송 채널 제거 전엔 이 구분이 뉴스레터 중복발송 방지에도 쓰였다.)
            new_last = weekly['rows'][-1]['p']
            changed.append(('weekly(~%s)' % new_last) if new_last > cur_last
                           else ('주간소급수정(~%s)' % new_last))
    except Exception as e:
        failed.append('weekly'); print('weekly skip:', e)
    try:
        monthly = fetch_monthly()
        if monthly.pop('_wolse_missing', None):
            print('monthly: 월세 표가 빈 응답 — 저장된 월세를 유지한다')
            soft_failed.append('monthly:월세 빈 응답')
        mo_cur = adv.get('monthly') or {}
        _hold_sido_empty(monthly, mo_cur, soft_failed)   # 시도 값이 전부 빈 달은 보류(전수리뷰 T2-2)
        mo_last = mo_cur['rows'][-1]['p'] if mo_cur.get('rows') else ''
        # 역행 방지(weekly와 동일 가드). 부분 응답으로 옛 월만 받아졌더라도
        # 이미 갖고 있던 더 최신 월을 덮어쓰지 않는다(과거 실사고 재발 방지).
        if monthly['rows'] and mo_last and monthly['rows'][-1]['p'] < mo_last:
            new_last = monthly['rows'][-1]['p']
            monthly['rows'] += _align_rows([r for r in mo_cur['rows'] if r['p'] > new_last],
                                           mo_cur.get('regions'), monthly['regions'], '월간 시도')
            if mo_cur.get('seoul'): monthly['seoul'] = mo_cur['seoul']
            if mo_cur.get('sgg'): monthly['sgg'] = mo_cur['sgg']
        # 주간과 같은 이유 — 월간도 깊이가 줄지 않게 과거를 살려 병합한다.
        if monthly['rows'] and mo_cur.get('rows'):
            m_first = monthly['rows'][0]['p']
            m_older = [r for r in mo_cur['rows'] if r['p'] < m_first]
            m_older = _align_rows(m_older, mo_cur.get('regions'), monthly['regions'], '월간 시도')
            if m_older:
                monthly['rows'] = (m_older + monthly['rows'])[-CONF['monthly'].get('months_hist', len(monthly['rows'])):]
        _keep_wolse(monthly.get('rows'), mo_cur.get('rows'))
        for _p in ('sgg', 'seoul'):
            if monthly.get(_p) and mo_cur.get(_p):
                _keep_wolse(monthly[_p].get('rows'), mo_cur[_p].get('rows'),
                            _cols(monthly[_p]), _cols(mo_cur[_p]))
        # 저장분에도 없던 달(월세 빈 응답 회차의 새 달)은 예전과 같은 모양(열 수만큼 None)으로 둔다 — 소비처는
        # 모든 행에 wo 목록이 있다고 읽는다.
        for blk in (monthly, monthly.get('seoul'), monthly.get('sgg')):
            n_cols = len(_cols(blk) or []) if blk else 0
            for r in (blk or {}).get('rows') or []:
                if not isinstance(r.get('wo'), list):
                    r['wo'] = [None] * n_cols
        km = CONF['monthly']['sgg_hist']
        monthly['sgg'] = _merge_hist(monthly.get('sgg'), mo_cur.get('sgg'), km, '월간 시군구', soft_failed)
        monthly['seoul'] = _merge_hist(monthly.get('seoul'), mo_cur.get('seoul'), km, '월간 서울구', soft_failed)
        if monthly['rows'] and differs(monthly, adv.get('monthly')):
            adv['monthly'] = monthly
            # weekly와 같은 이유 — 소급 수정은 커밋만 하고 발송은 하지 않는다.
            mo_new = monthly['rows'][-1]['p']
            changed.append(('monthly(~%s)' % mo_new) if mo_new > mo_last
                           else ('월간소급수정(~%s)' % mo_new))
    except Exception as e:
        failed.append('monthly'); print('monthly skip:', e)
    try:
        rows = fetch_permits()
        if rows and len(rows) >= len(adv['permits']['rows']) and differs(rows, adv['permits']['rows']):
            adv['permits']['rows'] = rows
            adv['permits']['regions'] = list(PERMIT_REGIONS)
            # ref(저점·고점)를 rows에서 다시 만든다 — 안 그러면 지역을 늘린 회차에
            # 새 지역만 색·참조선·각주가 통째로 빠진다(2026-08-08 감사).
            adv['permits']['ref'] = permit_ref(PERMIT_REGIONS, rows)
            changed.append('permits(%d)' % len(rows))
    except Exception as e:
        failed.append('permits'); print('permits skip:', e)
    try:
        n0 = len(soft_failed)
        h = fetch_holidays(adv.get('holidays'), soft_failed)
        # fetch_holidays 는 연도별 예외를 안에서 삼키고 'holidays:연도'만 부분 실패로 남긴다(한 해 실패는 저장분 유지).
        # 조회한 해가 **모두** 예외로 실패했으면 공휴일 원천 자체가 죽은 것이므로 주요 실패로 올린다 — 이게 없으면
        # 'holidays'가 failed 에 들어갈 길이 없어 원천 전면 장애에도 rc=3 문턱에 닿지 못했다(전수리뷰 #2).
        # 내년 달력 '발표 전'(정상 응답 0건)은 실패로 세지 않으므로 조용한 날이 여기로 올라오지 않는다.
        import datetime      # main() 안에 같은 이름의 지역 import 가 있어 모듈 이름을 바로 못 쓴다
        yr = datetime.date.today().year
        if DATAGO_KEY and {'holidays:%d' % y for y in (yr, yr + 1)} <= set(soft_failed[n0:]):
            failed.append('holidays')
        # 공휴일 원천이 통째로 죽은 회차(위 주요 실패)에는 fetch_holidays 가 돌려준 '저장분 중 올해·내년'을 쓰지 않는다.
        # 해가 바뀐 뒤 첫 장애 회차엔 그것이 저장 목록(작년·올해)과 달라 changed 가 되고, 원천 전면 장애인데 rc=3 이
        # 나지 않아 '갱신됨'으로 커밋·재시도 없음이 됐다(통합 검토). 목록 정리는 원천이 살아 있는 회차에 한다.
        if h and h != adv.get('holidays') and 'holidays' not in failed:
            # changed에 넣지 않으면 main()의 `if changed: write_adv(adv)`가 그 회차에
            # 호출되지 않을 때 새 공휴일 목록이 메모리에서 그대로 버려진다
            # (2026-08-04 감사). 값이 실제로 달라졌을 때만 신호를 올린다.
            adv['holidays'] = h
            changed.append('holidays')
    except Exception as e:
        failed.append('holidays'); print('holidays skip:', e)
    try:
        if ECOS_KEY:
            bub = fetch_bubble()
            if differs(bub, adv.get('bubble')):
                adv['bubble'] = bub
                changed.append('bubble(%s)' % bub['prd'])
        else:
            print('bubble skip: ECOS_API_KEY 없음')
    except Exception as e:
        failed.append('bubble'); print('bubble skip:', e)
    if changed:
        write_adv(adv)
    changed += update_basic(soft_failed, adv.get('permits'))   # 기본통계(STATS) 증분 갱신 + 인허가 두 경로 대조(A-1)
    # ── 시도 공급 지표 ───────────────────────────────────────────────────────
    # STATS의 준공·착공·아파트멸실에서 파생하므로 **update_basic 뒤**에 와야 한다.
    # 앞에 두면 이번 회차에 갱신된 통계가 아니라 지난 회차 값으로 점수가 나온다.
    try:
        import sido_zones
        sd = sido_zones.calc(read_current_stats())
        n_new = len(sd['zones'])
        n_old = len((adv.get('sido') or {}).get('zones') or [])
        # 가드: 지역이 빠지면 채택하지 않는다. make_sido_pages가 매 실행마다 /zone/을
        # 통째로 지우고 이 목록으로만 재생성하므로, 통계 부분 응답을 그대로 받으면
        # 색인된 URL이 무더기로 404가 된다(옛 livezone 가드와 같은 이유).
        # ⚠️ 이전 값과의 비교만으로는 부족하다 — 첫 시딩(n_old==0)에는 검사가 통째로
        # 건너뛰어져 17곳짜리 결과가 그대로 실린다(2026-08-07 리뷰). 기대 개수는
        # sido_zones.ORDER가 알고 있으므로 절대 기준으로도 본다.
        want = len(sido_zones.ORDER)
        gone = sorted(sd.get('missing') or [])
        why = sido_guard(sd, n_old)      # --seed-sido 와 같은 판정
        if why == 'shrink':
            if not gone and n_old:
                gone = sorted({z['z'] for z in adv['sido']['zones']} - {z['z'] for z in sd['zones']})
            print('sido GUARD: 지역이 %d곳뿐이라 채택하지 않음(%d곳이어야 함, 직전 %d곳). 빠진 곳: %s '
                  '(통계 부분 응답 의심. zone 페이지·sitemap 보존)'
                  % (n_new, want, n_old, ', '.join(gone) or '?'))
            failed.append('sido-shrink')
        elif why == 'h':
            # 가드: 준공·착공의 끝 분기가 갈라진 점수(미래 시야 H ≠ lead)는 채택하지 않는다. 그런 점수는
            # 전 지역 비율이 함께 움직인 값이고 make_sido_pages 가 어차피 ABORT 한다. 옛 점수·입주물량을
            # 지키고 부분 실패('sido-h')로만 남긴다 — rc=3 판정(failed)에는 넣지 않는다(2026-09-26 데이터
            # 감사 #5). 보통은 update_basic 의 _hold_horizon 이 STATS 단계에서 먼저 막는다.
            print('sido GUARD: 미래 시야가 %s분기라 채택하지 않음(정상 %s — 준공 %s·착공 %s). 점수·입주물량 보존'
                  % (sd.get('H'), sd.get('lead'), sd.get('L'), sd.get('S')))
            if 'sido-h' not in soft_failed:
                soft_failed.append('sido-h')
        elif differs(sd, adv.get('sido')):
            adv['sido'] = sd
            changed.append('sido(%d곳, 실적~%s, 미래 %d분기)' % (n_new, sd['L'], sd['H']))
            write_adv(adv)
        # ⚠️ 가드에 걸린 회차는 occupancy도 쓰지 않는다. 점수(ADV.sido)만 지키고
        # 여기서 쓰면 홈 표와 통계 탭이 다시 갈리고, write_adv가 성공해 '변경 있음'이
        # 되면서 전량실패 회로차단기(set(MAIN_SOURCES) <= set(failed) and not changed)까지 풀린다
        # (2026-08-07 감사).
        if 'sido-shrink' in failed:
            raise RuntimeError('sido 가드에 걸려 occupancy도 갱신하지 않는다')
        if sd.get('H') != sd.get('lead'):
            raise _SidoHeld()
        # 통계 탭 '입주물량'과 /moveins/도 **같은 소스**를 쓴다. 2026-08-07까지
        # 여기는 odcloud 입주예정이라 같은 서울 2027Q2를 홈은 2,107, 통계 탭은
        # 1,073으로 보여줬고 기준선도 셋(적정물량·밴드·ref)이 공존했다.
        sup = sido_zones.supply_rows(read_current_stats())
        if sup and differs(sup, {k: (adv.get('occupancy') or {}).get(k) for k in sup}):
            occ = dict(adv.get('occupancy') or {})
            occ.update(sup)
            for dead in ('band', 'band_note', 'ref_note'):
                occ.pop(dead, None)      # 충돌하던 두 번째·세 번째 기준선
            adv['occupancy'] = occ
            changed.append('occupancy(공급표와 통일)')
            write_adv(adv)
    except _SidoHeld:
        pass            # 'sido-h' 는 위에서 soft_failed 에 남겼다 — failed(rc=3 판정)에 'sido'를 더하지 않는다
    except Exception as e:
        failed.append('sido'); print('sido skip:', e)
    # 후속 단계(뉴스레터 발송 등)에 변경 내역 전달 — 커밋 대상 아님
    io.open(os.path.join(ROOT, '.stats_changed'), 'w', encoding='utf-8').write(','.join(changed))
    # 이 실행에서 실패한 원천·계열 목록. 워크플로는 러너 채택을 rc 로만 하고, 이 파일은 배치 보고의
    # ℹ️ 줄(메일 없음)에 싣는다(2026-09-23 재검토 — 예전 주석은 이 파일로 러너를 거른다고 적었으나
    # 사실이 아니었다). 기본통계·공휴일 같은 부분 실패(soft_failed)도 함께 적는다. 성공 러너는 빈 파일.
    io.open(os.path.join(ROOT, '.fetch_failed'), 'w', encoding='utf-8').write(','.join(failed + soft_failed))
    write_supply_stalled()
    if SUPPLY_STALLED:
        print('WARN: 공급 갱신 멈춤 -> %s (받은 달을 전부 버렸다)' % ', '.join(SUPPLY_STALLED))
    if failed or soft_failed:
        print('WARN: fetch 실패 %d개 -> %s' % (len(failed) + len(soft_failed), ', '.join(failed + soft_failed)))
    if changed:
        print('updated:', ', '.join(changed))
    else:
        print('no changes')
    # 전량 실패는 '변경 없음'과 겉모습이 같다. 예전에는 이 둘이 구분되지 않아
    # 데이터 소스가 멎어도 배치가 매일 'OK'를 보고했다(watchdog 13일 임계까지 무증상).
    # 주요 지표가 하나도 안 살아 돌아왔으면 배치를 중단시킨다(배치 rc=12).
    if set(MAIN_SOURCES) <= set(failed) and not changed:
        print('ERROR: 주요 지표 fetch가 모두 실패했다 — 데이터 소스 장애로 판단해 중단한다')
        sys.exit(3)


if __name__ == '__main__':
    main()
