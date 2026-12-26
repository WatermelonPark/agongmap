# -*- coding: utf-8 -*-
"""도시 입주 예정 단지 편(블로그 '지역별 아파트 공급' 카테고리, 제목에 '입주물량')의 재료 — 원천 수집과 단지 병합.

2026-09-30 청주 시범 편을 스크래치 스크립트로 만들었다가 임시 폴더가 비워져 잃었다(10-16). 광역시 편(대구)을 쓰기 전에
저장소로 옮기면서 리뷰 F23(광역시에서 한 단지를 두 번 세거나 다른 단지와 짝짓는 문제)을 함께 고쳤다.

원천(키는 환경 변수로만 읽는다):
  - 한국부동산원 입주예정물량정보(공공데이터포털 15111714, 30세대 이상 단지별) — DATA_GO_KR_KEY
  - 청약홈 APT 분양정보(ApplyhomeInfoDetailSvc) — DATA_GO_KR_KEY
  - KOSIS 주민등록인구(DT_1B040A3, 시군구) — KOSIS_API_KEY

    python tools/city_movein.py 대구 2026-10 --fetch    원천을 받아 tools/cache/city/ 에 두고 병합 결과를 찍는다
    python tools/city_movein.py 청주 2026-10 충북        도시와 시도 이름이 다르면 셋째 인자로 시도(사이트 이름)

합치는 규칙: 입주예정물량정보 마지막 달(occ_max)까지는 그 자료가 정본이다. 청약홈에도 있는 단지는 한 번만 세고 세대수는
입주예정물량정보 값을 쓴다. occ_max 다음 달부터는 청약홈 공고의 입주 예정월로 채운다(청약 공급 세대만이라 조합원·임대 몫이
빠진다). 시작 달(초안을 만드는 달)의 입주분까지 넣는다(09-30 대표). 청약홈에만 있는 공고는 같은 단지끼리 묶고, '(N회차)'·
조합원 취소분은 세대를 더하며 잔여·무순위 같은 재공고는 더하지 않는다(tail_kind, 전수리뷰 BL2-5). 두 자료의 이름은 블록 번호·공고 종류·
앞에 붙은 지구 이름을 떼고 견준다(same_name, 2026-12-01). 이름도 세대수도 다른 단지(정비사업의 일반분양 공고, 이름이 바뀐 단지)는
번지와 부번까지 같은 필지로 짝짓는다(same_parcel, 2026-12-25). 분양을 취소하고 이름을 바꿔 다시 낸 공고는 나중 공고만 센다
(drop_relaunched, 2026-12-26).
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, 'cache', 'city')
OCC_API = 'https://api.odcloud.kr/api/15111714/v1/uddi:0b257760-ac19-4841-adb4-b38b4d153397'
CH_API = 'https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail'
POP_TBL = dict(orgId='101', tblId='DT_1B040A3', itmId='T20', objL1='ALL', prdSe='M', newEstPrdCnt='1')


def _get(url, params):
    q = urllib.parse.urlencode(dict(params, serviceKey=os.environ['DATA_GO_KR_KEY']))
    with urllib.request.urlopen(url + '?' + q, timeout=60) as r:
        return json.loads(r.read().decode('utf-8'))


def source_names(sido):
    """사이트 시도 키 → 청약홈 지역 이름들. 판정 단위를 합친 '전남광주'는 원천이 통합 전 두 이름(광주·전남)으로 준다
    (정본 merge_regions.SRC·DST — 손으로 적지 않는다, 전수리뷰 BL2-15)."""
    import merge_regions as MR
    return tuple(MR.SRC) if sido == MR.DST else (sido,)


def site_key(name):
    """원천 이름(통합 전 두 이름, merge_regions.SRC)을 사이트 시도 키('전남광주')로. 그 밖의 이름은 그대로."""
    import merge_regions as MR
    return MR.DST if name in MR.SRC else name


def full_names(sido):
    """사이트 시도 키 → 주소·KOSIS 행의 시도 전체 이름들('전남광주' → 광주광역시·전라남도). 정본은 update_adv_data.BUBBLE_SHORT."""
    import update_adv_data as U
    src = source_names(sido)
    return tuple(k for k, v in U.BUBBLE_SHORT.items() if v in src)


# 한 실행 안에서 전국 표 두 개(입주예정물량정보·주민등록인구)는 한 번만 받는다. 시도마다 같은 전국 표를 다시 받았는데,
# 광역시를 늘 받게 되며(make_city_moveins.metro_cities) 시도가 열넷이 되자 수집 잡의 600초 상한이 빠듯해졌다.
_NATION = {}


def _occ_all():
    if 'occ' not in _NATION:
        occ, page = [], 1
        while True:
            d = _get(OCC_API, {'page': page, 'perPage': 1000})
            occ += d.get('data') or []
            if len(occ) >= d.get('totalCount', 0) or not d.get('data'):
                break
            page += 1
        _NATION['occ'] = occ
    return _NATION['occ']


def _pop_all():
    if 'pop' not in _NATION:
        import update_adv_data as U
        _NATION['pop'] = U.kosis(POP_TBL)
    return _NATION['pop']


class SourceEmpty(Exception):
    """청약홈이 오류 없이 빈 목록(또는 알린 수보다 덜 찬 목록)을 줬다. '공고 없음'이 아니라 받기 실패다.

    왜: 2026-11-29 00:21·00:29 원고 발행 런에서 경기 청약홈이 HTTP 200 에 0건을 줬다. 같은 밤 다른 시도와 그날 저녁
    배치의 경기는 정상이었다(같은 날 다시 받으니 945건). 수집기는 그 0건을 '공고 없음'으로 받아 캐시와 자료 파일에 썼고,
    경고가 없어 원고 검사가 '2028·2029년 입주 예정이 자료에 없다'로 멈출 때까지 아무도 몰랐다. 그래서 하남·구리 글을 내렸다.
    청약홈 표는 2020년부터 쌓인 표라 시도 하나가 0건인 일은 없다 — 빈 목록은 실패로 본다."""


CH_TRIES = 2          # 한 번 더 받는다. 일시 장애는 몇 초~몇 분이라, 두 번째도 비면 그 시도는 이번 회차에 지난 값을 둔다.
CH_RETRY_SEC = 20


def _ch_area(area):
    """청약홈 공고를 지역 이름 하나로 끝까지 받는다. (받은 행, 원천이 알린 행 수)."""
    got, page, want = [], 1, 0
    while page <= 40:
        d = _get(CH_API, {'page': page, 'perPage': 500, 'cond[SUBSCRPT_AREA_CODE_NM::EQ]': area})
        want = d.get('matchCount', d.get('totalCount', 0)) or 0
        got += d.get('data') or []
        if len(got) >= want or not d.get('data'):
            break
        page += 1
    return got, want


def fetch(sido):
    """sido(사이트 시도 키, '대구'·'전남광주')의 원천을 받아 캐시에 쓴다. 입주예정물량정보는 전국을 다 받는다(도 안 몫에 쓴다).
    청약홈은 원천 지역 이름마다 받아 합친다(source_names). 전국 표 둘은 한 실행에 한 번만 받는다(_NATION)."""
    occ = _occ_all()
    ch = []
    for area in source_names(sido):
        for attempt in range(CH_TRIES):
            got, want = _ch_area(area)
            if got and len(got) >= want:
                break
            if attempt + 1 < CH_TRIES:
                time.sleep(CH_RETRY_SEC)
        else:
            # 캐시를 쓰기 전에 멈춘다 — 빈 목록을 캐시에 남기면 다음 '캐시로 다시 만들기'도 같은 빈 값을 읽는다.
            raise SourceEmpty('청약홈 %s 공고 %d건(원천이 알린 수 %d) — %d번 받아도 차지 않았다'
                              % (area, len(got), want, CH_TRIES))
        ch += got
    pop = _pop_all()
    os.makedirs(CACHE, exist_ok=True)
    raw = dict(sido=sido, occ=occ, ch=ch, pop=pop)
    with open(os.path.join(CACHE, '%s.json' % sido), 'w', encoding='utf-8') as f:
        json.dump(raw, f, ensure_ascii=False)
    return raw


def load(sido):
    with open(os.path.join(CACHE, '%s.json' % sido), encoding='utf-8') as f:
        return json.load(f)


def norm(s):
    # 같은 단지를 국민·민영 주택으로 나눠 낸 공고의 꼬리와 '&'↔'앤' 표기는 이름이 아니다(10-26 평택 '고덕 자연앤 하우스디(A4BL)(국민)'·
    # '(민영)' 328+189 가 부동산원 '고덕자연&하우스디(A4)' 517 과 따로 셌다).
    s = re.sub(r'\((국민|민영)\)', '', (s or '').replace('&', '앤'))
    s = re.sub(r'[^0-9A-Za-z가-힣]', '', s)
    for w in ('블록', 'BL', '지구', '주택', '아파트'):
        s = s.replace(w, '')
    return s.lower()


# 청약홈 공고 이름의 꼬리(같은 단지의 추가 공고) — 떼고 한 단지로 묶는다(F23 ①). 꼬리는 두 갈래다(전수리뷰 BL2-5):
#   _ADD      같은 단지의 **또 다른 공급분** — 세대를 더한다('(2회차)'로 나눠 공급한 세대, 조합원 취소분).
#   _RESUPPLY 이미 공급한 세대를 **다시 내놓은 공고** — 세대를 더하지 않는다(잔여·무순위·계약취소·재공급·사후접수·추가입주자·임의공급).
# 병합(merge)이 이 분류(tail_kind)를 쓴다(올해 공고 집계를 하던 도시 글 초안 도구는 2026-11-13 에 지웠다).
_ADD = r'조합원\s*취소분|\d+\s*회차'
_RESUPPLY = r'잔여\s*세대|추가\s*입주자|무순위|계약\s*취소\s*주택|계약\s*취소|임의\s*공급|재공급|사후\s*접수'
_TAIL = re.compile(r'\s*[\(\[]?\s*(%s|%s).*$' % (_ADD, _RESUPPLY))


def base_name(s):
    return _TAIL.sub('', s or '').strip()


def tail_kind(s):
    """공고 이름의 꼬리 종류 — 'main'(본 공고), 'add'(세대를 더하는 추가 공급), 'resupply'(세대를 더하지 않는 재공고)."""
    m = _TAIL.search(s or '')
    if not m:
        return 'main'
    return 'add' if re.match(_ADD, m.group(1)) else 'resupply'


def adds_households(s):
    """이 공고의 세대가 새 공급으로 더해지는가(본 공고·추가 공급) — 병합과 공고 집계가 같은 답을 쓴다."""
    return tail_kind(s) != 'resupply'


def addr_key(addr):
    """주소를 번지까지 정규화한 열쇠 — '대구광역시 수성구 범어동 123-4번지 일원' → '수성구범어동123'."""
    a = re.sub(r'\s+', '', addr or '')
    m = re.search(r'([가-힣]+[구군])([가-힣0-9]+?[동읍면리가로])(산?\d+)', a)
    return ''.join(m.groups()) if m else norm(a)[:14]


# 필지 열쇠 — (읍·면, 동·리·가, 본번, 부번). addr_key 와 달리 부번까지 보고, 번지를 못 읽으면 None 이다(앞 글자로 대신하지 않는다).
# 도로명('…로 12')은 번지가 아니라 읽지 않는다. '진례면 0-0' 처럼 번지가 0 인 행은 원천이 번지를 모르는 것이다.
_PARCEL = re.compile(r'(?:([가-힣]+[읍면])\s+)?([가-힣]+(?:동|리|\d가)(?:\s?\d가)?)\s*(산?)\s*(\d+)(?:-(\d+))?(?=번지|\s*[(,]|\s+(?!블록|블럭|BL)|$)')


def parcel_key(addr):
    """주소의 첫 필지 — '서울특별시 성동구 용답동 108-1번지 일원' → ('', '용답동', '108', '1'). 부동산원의 부번 0 은 부번 없음이다
    ('반포동 810-0' = '반포동 810번지 일대'). 번지가 없거나 0 이면 None."""
    m = _PARCEL.search(addr or '')
    if not m:
        return None
    town, dong, san, main, sub = m.groups()
    if not int(main):
        return None
    return town or '', re.sub(r'\s', '', dong), san + str(int(main)), str(int(sub or 0))


# '군'도 받는다: 무안·예산·홍성·음성·칠곡 같은 군 원고의 단지가 주소 '무안군 …'에서 맞지 않아 목록과 인구가 비었다(2026-11-30).
_SUFFIX = ('', '시', '광역시', '특별시', '특별자치시', '군')


def split_city(city):
    """도시 이름 → (구분 앞말, 주소에 들어가는 이름). '경기 광주' → 앞말 경기와 이름 광주, '수원' → 앞말 없이 수원.

    이름표(SGG_QNAME)는 광역시와 이름이 같은 시를 시도 이름을 앞에 붙여 가른다('경기 광주'). 주소와 KOSIS 행에는 앞말이 없다
    ('경기도 광주시 …', '광주시'). 어떤 이름이 앞말 붙은 시 이름인지는 make_city_moveins.collectable 이 이름표로 판정한다."""
    head, _, name = (city or '').rpartition(' ')
    return head, name


def _is_metro(city):
    """광역시 이름인가 — 시도 전체 이름 정본(update_adv_data.BUBBLE_SHORT)에 '<이름>광역시'가 있으면."""
    import update_adv_data as U
    return (city + '광역시') in U.BUBBLE_SHORT


def _merged_heads(city):
    """주소 첫 낱말이 통합 시도 이름이고 둘째가 구면 이 도시인가 — 통합된 옛 광역시(광주)만. 통합 시도의 구는 옛 광역시의
    구뿐이다(전남에는 구가 없다). 정본은 merge_regions.SRC·DST_FULL."""
    import merge_regions as MR
    return (MR.DST_FULL,) if city in MR.SRC and _is_metro(city) else ()


def ambiguous_short(addr, city, plain, twin):
    """전국 표 행의 줄임 주소가 같은 이름의 두 시 가운데 어느 쪽인지 정할 수 없는가(short_owner 가 None 이고 괄호 주소도 못 정함)."""
    t = (addr or '').split()[:2]
    metro = _is_metro(city)
    # 광역시와 이름이 같은 쌍은 줄임 주소 뒤 구/읍·면으로 가른다. 광역시가 아닌 앞말 시·군('경남 고성')은 가를 낱말이 없다(28차)
    heads = (city, city + '시') if metro else (city, city + '시', city + '군')
    if not (plain or (twin and metro)) or not t or t[0] not in heads:
        return False
    if metro and short_owner(t[1] if len(t) > 1 else '') is not None:
        return False
    m = re.search(r'\(([^()]+)\)', addr or '')
    return not (m and _in_city_head(m.group(1).split()[:2], city, None, plain, twin, False) is not None)


def has_twin(raw, city, within):
    """같은 이름의 다른 시도 시가 있는가(광주광역시 ↔ 경기도 광주시) — 캐시의 전국 입주예정물량정보에 '<다른 시도> <이름>시' 주소가
    있으면. 손 목록 없이 원천에서 본다(2026-12-07 코드 리뷰 18차)."""
    if within is None:
        return False
    for r in raw.get('occ') or ():
        t = (r.get('주소') or '').split()[:2]
        if len(t) > 1 and t[1] in (city + '시', city + '군') and t[0] not in within:
            return True
    # 전국 인구 표(KOSIS)에 '<이름>시·군' 줄이 있으면 같은 이름의 다른 시도 시다 — 광역시는 '<이름>광역시' 줄로 나오고, 통합된
    # 광주는 통합 시도 아래 구 줄로 나온다. 입주 표에 전체 꼴 행이 하나도 없어도 쌍둥이를 본다(코드 리뷰 22차). 줄임 주소 뒤
    # 읍·면을 증거로 삼으면 군이 있는 광역시('대구시 다사읍 …')가 제 단지를 잃었다(23차).
    return any((x.get('C1_NM') or '') in (city + '시', city + '군') for x in raw.get('pop') or ())


def in_city(addr, city, within=None, plain=False, twin=False, area=False):
    """주소의 앞 두 낱말 가운데 하나가 그 도시인가. 글자 포함으로 보면 '해운대구'가 '대구'에 걸린다(10-16 대구 편 실측:
    부산 해운대구 단지 924세대가 대구로 들어왔다). within(시도 이름들)을 주면 둘째 낱말에서 맞은 도시는 첫 낱말이 그 시도일
    때만 받는다 — '경기도 광주시'가 광주(광주광역시)로 들어오지 않게(전수리뷰 BL2-15). 첫 낱말이 곧 도시('광주광역시')면 받는다.

    area: 행의 시도가 이미 정해진 원천인가 — 청약홈 행은 공급 지역(SUBSCRPT_AREA_CODE_NM)으로 받아 캐시마다 그 시도 것뿐이다.
    이때는 줄임 주소('광주시 …')도 이 캐시의 그 도시다. twin: 같은 이름의 다른 시도 시가 있는가(has_twin) — 전국 표(입주예정물량
    정보) 행의 줄임 주소만 그때 가른다(줄임 주소 규칙은 short_owner, 2026-12-07 코드 리뷰 19차)."""
    hit = _in_city_head((addr or '').split()[:2], city, within, plain, twin, area)
    if hit is None:
        # 첫 두 낱말로 못 정하면 괄호 안 주소로 본다 — '광주연구개발특구 첨단3지구 A7블록(광주광역시 북구 월출동)'은 특구 이름이
        # 앞에 와서 광주 목록에서 빠졌다(18차)
        m = re.search(r'\(([^()]+)\)', addr or '')
        hit = bool(m) and bool(_in_city_head(m.group(1).split()[:2], city, within, plain, twin, area))
    return hit


def short_owner(second):
    """같은 이름의 광역시와 다른 시도 시가 함께 있을 때, 시도 없이 줄여 적은 주소('광주시 X …')의 주인 — 둘째 낱말 X 로 가른다.
    'metro'(구·군 — 광역시의 구·군), 'twin'(읍·면 — 광역시의 읍·면은 늘 군 아래라 바로 오지 않는다), None(동·택지지구 등 —
    어느 쪽인지 모른다. 괄호 주소로 정하거나 넣지 않고 알린다). '…지구'는 택지지구 이름이지 구가 아니다(코드 리뷰 9차)."""
    if re.fullmatch(r'[가-힣]+[구군]', second or '') and not second.endswith('지구'):
        return 'metro'
    if re.fullmatch(r'[가-힣]+[읍면]', second or ''):
        return 'twin'
    return None


def _in_city_head(t, city, within, plain, twin, area):
    """in_city 의 몸통 — 앞 두 낱말 t 로 판정한다. 받으면 True, 이 도시 꼴이 아니거나 정할 수 없으면 None(괄호 주소를 더 볼 수
    있다), 이 도시 꼴이지만 다른 시 몫이면 False."""
    second = t[1] if len(t) > 1 else ''
    if plain:
        # 앞말로 가른 시('경기 광주')다. 광역시 꼴('광주광역시')은 같은 이름의 광역시이므로 받지 않는다 — 입주예정물량정보는 전국
        # 표라 경기 캐시에도 '광주광역시 북구 …' 행이 있다. 시도 없이 시작하는 주소는 '<이름>시·군'과 맨이름 꼴을 본다.
        if not t or t[0] not in (city, city + '시', city + '군'):
            if len(t) > 1 and t[1] in (city + '시', city + '군'):
                return within is None or t[0] in within
            if len(t) > 1 and t[1] == city and within is not None and t[0] in within:
                return True     # 이 시도 이름 뒤 맨이름('경기 광주 탄벌동 …')도 이 시다 — 앞말 없는 도시의 '경기 수원 …'과 같이(27차)
            return False if _head_is_place(t) else None     # 머리가 이미 시·군·구를 가리키면 괄호를 보지 않는다(21차)
        # 앞말로 가른 시에는 구가 없다 — '광주시 광산구 …'는 광역시 단지다(2026-12-06 코드 리뷰 4차)
        if short_owner(second) == 'metro' and second.endswith('구'):
            return False
        if area:
            return True     # 청약홈 행은 시도가 정해져 맨이름('광주 탄벌동 …')도 이 시다 — 광역시 쪽 area 와 같이(20차)
        if not _is_metro(city):
            # 앞말로 가른 시·군은 다른 시도에 같은 이름이 있다('경남 고성' ↔ 강원 고성군) — 전국 표에서 시도 없이 줄인 주소는
            # 어느 쪽인지 정할 수 없다. 괄호 주소를 보고, 그래도 모르면 넣지 않고 알린다(ambiguous_short, 코드 리뷰 28차)
            return None
        return {'twin': True, 'metro': False}.get(short_owner(second))      # 전국 표: 같은 이름 광역시와 가른다(19차)
    names = [city + x for x in _SUFFIX]
    if t and t[0] in names:
        if t[0] in (city, city + '시') and _is_metro(city) and twin and not area:
            # 전국 표의 줄임 주소는 같은 이름의 다른 시도 시가 있을 때만 가른다 — 없으면 '대구시 다사읍 …'도 대구 몫이다(19차)
            return {'metro': True, 'twin': False}.get(short_owner(second))
        return True
    if not plain and len(t) > 1 and t[0] in _merged_heads(city):
        # 통합 시도 이름 + 구는 옛 광역시다. 구가 아니면 정하지 않고 괄호 주소를 본다(19차)
        return True if short_owner(second) == 'metro' and second.endswith('구') else None
    if len(t) > 1 and t[1] in names:
        return within is None or t[0] in within
    # 머리가 이미 시·군·구를 가리키면 다른 곳의 주소다 — 괄호를 보지 않는다. '경기도 오산시 세교동 (화성 동탄 인근)'이 괄호 덕에
    # 화성에 들어갔다(2026-12-07 코드 리뷰 21차). 시도 이름 뒤가 택지지구('경기도 용인고림지구 H5BL(경기도 용인시 …)')거나 특구
    # 이름처럼 시·군·구가 없을 때만 괄호 주소를 본다.
    return False if _head_is_place(t) else None


def _sido_name(w):
    """시도 이름인가 — 정본 update_adv_data.BUBBLE_SHORT(전체·짧은 이름)와 통합 시도 이름(merge_regions.DST_FULL)."""
    import merge_regions as MR
    import update_adv_data as U
    return w in U.BUBBLE_SHORT or w in U.BUBBLE_SHORT.values() or w == MR.DST_FULL


def _head_is_place(t):
    """앞 두 낱말이 이미 시·군·구를 가리키는가('경기도 오산시'·'오산시 세교동') — 시도 이름만 있거나 특구·지구 이름이면 아니다."""
    if len(t) > 1 and _admin_name(t[1]):
        return True
    return bool(t) and _admin_name(t[0]) and not _sido_name(t[0])


def _admin_name(w):
    """행정 이름 꼴인가('경기도'·'오산시'·'달성군'·'북구') — '광주연구개발특구'·'첨단3지구'·'위례신도시'·'송도국제도시'·'영종도'는 아니다
    (신도시·섬 이름이 '…시'·'…도'로 끝나 행정 이름으로 읽혀 괄호 주소를 보지 못했다, 코드 리뷰 30·31차)."""
    if not re.fullmatch(r'[가-힣]+[시도군구]', w or '') or w.endswith(('특구', '지구', '도시')):
        return False    # '…도시'는 신도시·혁신도시·국제도시·기업도시다(30·31차)
    # '…도'는 시도 이름일 때만 행정 이름이다 — 섬 이름('영종도')이 행정 이름으로 읽혀 괄호 주소를 보지 못했다(31차)
    return _sido_name(w) if w.endswith('도') else True


def within_of(raw):
    """캐시(raw)의 시도 키로 주소 첫 낱말이 될 수 있는 이름들(전체·짧은 이름). 키가 없으면 None(거르지 않는다)."""
    import merge_regions as MR
    sido = raw.get('sido')
    if not sido:
        return None
    return full_names(sido) + source_names(sido) + ((MR.DST_FULL,) if sido == MR.DST else ())


def gu_of(addr, city):
    m = re.search(r'\(([^()]+)\)', addr or '')
    for a in (addr, m.group(1) if m else None):     # 괄호 안 주소도 본다(특구 이름이 앞에 오는 공고, 18차)
        t = (a or '').split()
        heads = [city + x for x in _SUFFIX] + list(_merged_heads(city))
        for i, w in enumerate(t[:2]):
            if w in heads and i + 1 < len(t) and re.fullmatch(r'[가-힣]+[구군]', t[i + 1]):
                return t[i + 1]
    return ''


def in_list(ym, start):
    """목록 시작 달(start) 뒤인가. 원천은 달이 정해지지 않은 단지를 '2027-00' 으로 준다 — 그 해 1월로 보아, 새해 첫 회차에 그 해에서 빠지지 않게 한다."""
    return (ym or '').replace('-00', '-01') >= start


def _months(ym):
    return int(ym[:4]) * 12 + int(ym[5:7])


NAME_CORE_MIN = 6       # 같은 세대수 짝짓기에 요구하는 이름의 공통 핵심(정규화 뒤 이어진 글자 수)


def _common_core(a, b):
    """두 정규화 이름에 이어서 겹치는 가장 긴 부분의 길이."""
    import difflib
    m = difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return m.size


# 택지지구 블록 번호('A-4블록'·'A4BL'·'(RC4-1,2BL)'). 같은 블록의 공고가 이름 꼴이 달라 따로 묶일 때 블록으로 다시 맞춘다(2026-11-30).
_BLOCK = re.compile(r'([A-Z]{1,3})\s*-?\s*(\d+(?:\s*[-,]\s*\d+)*)\s*(?:블록|블럭|BL)', re.I)


def block_of(name):
    """(블록 앞 지구 이름(정규화), 블록 번호) 또는 None. '시흥하중지구 A-4블록 …' → ('시흥하중', 'A4')."""
    m = _BLOCK.search(name or '')
    if not m:
        return None
    return norm(name[:m.start()]), m.group(1).upper() + re.sub(r'\s', '', m.group(2))


def same_block(a, b, city):
    """두 공고 이름이 같은 지구의 같은 블록인가. 블록 번호가 같고, 블록 앞 이름이 도시 이름보다 두 글자 이상 더 겹쳐야 한다 —
    '시흥하중 A4'와 '시흥하중지구 A-4'는 같고, '시흥거모 A5'와 '시흥하중 A5'(겹침 '시흥')는 다르다."""
    x, y = block_of(a), block_of(b)
    if not x or not y or x[1] != y[1]:
        return False
    return _common_core(x[0], y[0]) >= len(city) + 2


# 부동산원 행과 청약홈 공고의 이름을 견줄 때 떼는 것 — 공고 종류와 블록 번호. 블록은 이름 앞뒤 어디에나 붙는다('B-3-1BL 영무예다음' ↔
# '영무예다음(B-3-1)').
_KIND = re.compile(r'\((?:본청약|사전청약|공공분양|행복주택|공공임대)\)')
_BLOCK_ANY = re.compile(r'[(\[]\s*([A-Z]{1,3}\s*-?\s*\d+(?:\s*[-,]\s*\d+)*)\s*(?:블록|블럭|BL)?\s*[)\]]'
                        r'|([A-Z]{1,3}\s*-?\s*\d+(?:\s*[-,]\s*\d+)*)\s*(?:블록|블럭|BL)', re.I)
_RENT = re.compile(r'\((?:행복주택|공공임대)\)')
NAME_TAIL_MIN = 8       # 한쪽 이름이 다른 쪽 이름의 끝과 같다고 볼 때 요구하는 글자 수(앞에 지구 이름만 더 붙은 꼴)


def bare(name):
    """(블록 번호와 공고 종류를 뗀 정규화 이름, 블록 번호). '부산 장안지구 B-2블록 중흥S-클래스(본청약)' → ('부산장안중흥s클래스', 'B2')."""
    t = _KIND.sub('', base_name(name))
    m = _BLOCK_ANY.search(t)
    return norm(_BLOCK_ANY.sub(' ', t)), re.sub(r'[^0-9A-Z]', '', (m.group(1) or m.group(2)).upper()) if m else ''


def same_name(a, b):
    """블록 번호와 공고 종류를 떼면 같은 이름인가 — 또는 한쪽이 앞에 지구 이름만 더 붙은 꼴인가. 블록이 둘 다 적혀 있는데 다르면 다른 단지다.

    '엘리프 남위례역 에듀포레' ↔ '성남 복정1지구 B3블록 엘리프 남위례역 에듀포레(본청약)' 은 같고, '…2차'·'…2단지'처럼 뒤에 더 붙은 이름은 다르다.
    a 는 부동산원 행의 이름이다 — 임대 몫으로 나눠 적은 행('…(행복주택)')에는 분양 공고를 붙이지 않는다.
    """
    (x, p), (y, q) = bare(a), bare(b)
    if not x or not y or (p and q and p != q) or _RENT.search(a):
        return False
    if x == y:
        return len(x) >= NAME_CORE_MIN
    short, long_ = sorted((x, y), key=len)
    return len(short) >= NAME_TAIL_MIN and long_.endswith(short)


def same_newlywed(a, b, city):
    """신혼희망타운 한 단지인가 — 부동산원은 분양과 행복주택을 합친 이름('공릉군관사신혼희망타운' 214), 청약홈은 분양분만('서울공릉
    신혼희망타운(공공분양)' 139)을 준다. 종류를 나눠 적은 부동산원 행('…(행복주택)')에는 쓰지 않는다(그 행은 임대 몫이다)."""
    key = '신혼희망타운'
    if key not in a or key not in b or _KIND.search(a):
        return False
    x, y = (re.sub('^' + city, '', bare(n)[0].replace(key, '')) for n in (a, b))
    short, long_ = sorted((x, y), key=len)
    return len(short) >= 2 and long_.startswith(short)


PARCEL_GAP_MAX = 24     # 같은 필지 짝짓기가 받는 입주월 간격(달)
_ANY_BLOCK = re.compile(r'\d\s*(?:블록|블럭|BL)|사전청약', re.I)
_PART_NO = re.compile(r'(\d+)\s*(?:단지|차)')


# 주소로도 판정할 수 없는 같은 단지 — (부동산원 이름, 청약홈 이름). 한 줄마다 근거를 적는다. 근거 없이 비슷하다고 넣지 않는다.
ALIASES = (
    # 부동산원 서초동 1448-1 임대 835 ↔ 청약홈 서초동 1448 분양 146(2026-12-03 공고). 유형과 부번이 다르게 적혔지만 한 단지다: 분양 보도가
    # '서초동 1448번지, 총 835세대 가운데 일반분양 146, 나머지 689 는 임대인 청년안심주택'이라고 적는다(2026-12 보도 세 곳 대조).
    ('서초구서초동1448-1(청년안심주택)', '서초 롯데캐슬 아트팰리스'),
)


# 분양을 취소하고 이름을 바꿔 다시 낸 단지 — (옛 공고 이름, 새 공고 이름). 옛 공고의 세대는 지어지지 않으므로 새 공고만 센다(drop_relaunched).
# 취소를 보도로 확인한 것만 한 줄마다 근거와 함께 적는다. 의심되는 쌍은 merge 가 경고로 알린다(relaunch_suspects, 2026-12-26).
RELAUNCHED = (
    # 울산 남구 무거동 822-1, 481 → 481. 2025-03 보도: 분양을 취소하고 계약을 합의 해지했으며 일정을 다시 잡는다. 2026-04 같은 시행자가 다시 공고했다.
    ('무거 비스타동원', '울산신복역 비스타 메트로'),
    # 구미 도량동 산40-4(꽃동산 1단지), 1,350 → 1,355. 공사가 멈춰 2025-01 보증기관이 환급 절차를 안내했고, 2026-11 이름을 바꿔 같은 1단지를 공급한다(보도).
    ('구미 그랑포레 데시앙', '구미 파크원 데시앙'),
)


def is_alias(a, b):
    """부동산원 이름 a 와 청약홈 이름 b 가 표로 확인한 한 단지인가 — 다시 낸 단지가 부동산원 목록에 옛 이름으로 있을 때도 한 번만 센다."""
    return any(norm(a) == norm(x) and norm(base_name(b)) == norm(y) for x, y in ALIASES + RELAUNCHED)


def same_parcel(r, c, ym, n, gc):
    """이름과 세대수가 모두 달라도 부동산원 행 r 과 청약홈 공고 c 가 한 단지인가 — 번지와 부번까지 같은 필지로 판정한다(2026-12-25).

    정비사업·지역주택조합은 부동산원이 전체 세대, 청약홈이 일반분양 세대만 적고, 공사 중에 단지 이름이 바뀌면 어느 이름 규칙에도
    걸리지 않는다: '반포디에이치클래스트' 5,007 ↔ '디에이치 반포124' 1,801(반포동 810), '성동자이리버뷰' 1,670 ↔ '청계리버뷰자이'
    797(용답동 108-1). 구·달만 같은 것은 근거가 아니다. 아래를 모두 지켜야 한다.
      · 필지(parcel_key)가 같다 — 부번이 다르면 옆 땅일 수 있어 짝짓지 않는다(부번이 달라도 한 단지인 드문 경우는 ALIASES 에 근거와 함께 적는다).
      · 부동산원 행이 임대가 아니고, 이미 짝지어진 공고에 이 공고를 더한 세대가 전체 세대를 넘지 않는다. 넘으면 다른 단지이거나 다시 짠 공고라
        어느 쪽인지 모른다(공릉동 240-1: 부동산원 214 에 신혼희망타운 139 가 붙은 뒤의 공공분양 209 는 따로 둔다).
      · 입주월이 PARCEL_GAP_MAX 안이다 — 공고 뒤 준공이 밀려 여섯 달을 넘기도 한다('창경궁 롯데캐슬 시그니처' 7달, 홍은동 322-1 17달).
      · 공고 이름에 블록 번호나 '사전청약'이 없다 — 택지지구는 여러 블록이 대표 번지 하나를 같이 적는다(파주 운정3 동패동 산80-1).
        그 공고는 블록 규칙(same_name·same_block·_moved_to_list)이 본다.
      · 두 이름에 적힌 단지·차수 번호가 다르지 않다."""
    p = parcel_key(r['addr'])
    if p is None or p != parcel_key(c.get('HSSPLY_ADRES')) or (r['gu'] and gc and r['gu'] != gc):
        return False
    if r['kind'] == '임대' or r.get('ch_n', 0) + n > r['n'] or abs(_months(r['ym']) - _months(ym)) > PARCEL_GAP_MAX:
        return False
    x, y = (_PART_NO.search(base_name(s)) for s in (r['name'], c.get('HOUSE_NM')))
    return not (_ANY_BLOCK.search(c.get('HOUSE_NM') or '') or (x and y and x.group(1) != y.group(1)))


RELAUNCH_UNITS_MIN = 0.95      # 다시 낸 공고로 의심하는 세대수 비(작은 쪽 ÷ 큰 쪽)


def _owners(c):
    """공고의 시행자 이름들 — 회사 꼴 표기를 떼고 쉼표로 나눈다('지엠파크(주),(주)태영건설' ↔ '지엠파크 주식회사')."""
    return {re.sub(r'주식회사|\(주\)|㈜|\s', '', x) for x in (c.get('BSNS_MBY_NM') or '').split(',')} - {''}


def _ch_ym(c):
    ym = c.get('MVN_PREARNGE_YM') or ''
    return ym[:4] + '-' + ym[4:6] if len(ym) >= 6 else ''


def is_relaunch(old, new):
    """청약홈 공고 new 가 old 의 분양을 취소하고 다시 낸 공고로 **의심되는가** — 알리는 데만 쓰고 세대를 빼지 않는다(relaunch_suspects).

    필지·시행자·세대수가 같아도 취소를 뜻하지는 않는다. 광양 마동 348-4 는 번지와 시행자(신탁사)가 같은 두 단지가 920·925세대이고 입주가 14달
    차이다('더샵 광양라크포엠'·'더샵 광양레이크센텀'). 그래서 빼는 일은 취소를 확인한 쌍(RELAUNCHED)만 한다. 의심 조건은 다음과 같다.
      · 필지(parcel_key)가 같고 시행자가 하나라도 겹친다.
      · 둘 다 본 공고다 — 회차·조합원 취소분·잔여 공고는 같은 분양의 나머지다(tail_kind).
      · 입주가 여섯 달 넘게 밀렸다. 한 단지를 유형·블록·회차로 나눈 공고는 입주월이 같거나 몇 달 차이다(광교 A17 360·240, 내포 605·122).
      · 세대수가 거의 같다(RELAUNCH_UNITS_MIN).
      · 이름에 블록 번호·사전청약이 없고 단지·차수 번호가 같다(한쪽에만 있어도 다른 것이다)."""
    p = parcel_key(old.get('HSSPLY_ADRES'))
    if p is None or p != parcel_key(new.get('HSSPLY_ADRES')) or not _owners(old) & _owners(new):
        return False
    a, b = _ch_ym(old), _ch_ym(new)
    if (old.get('RCRIT_PBLANC_DE') or '') >= (new.get('RCRIT_PBLANC_DE') or '') or not a or not b or _months(b) - _months(a) <= 6:
        return False
    n, m = sorted(int(c.get('TOT_SUPLY_HSHLDCO') or 0) for c in (old, new))
    if not n or n < m * RELAUNCH_UNITS_MIN:
        return False
    names = [c.get('HOUSE_NM') or '' for c in (old, new)]
    if any(tail_kind(x) != 'main' or _ANY_BLOCK.search(x) for x in names):
        return False
    x, y = (_PART_NO.findall(s) for s in names)
    return x == y


def drop_relaunched(ch):
    """RELAUNCHED 의 새 공고가 목록에 있으면 그보다 앞서 난 옛 이름의 공고(본 공고·추가·잔여)를 모두 뺀다."""
    dead = []
    for x, y in RELAUNCHED:
        days = [c.get('RCRIT_PBLANC_DE') or '' for c in ch if norm(base_name(c.get('HOUSE_NM'))) == norm(y)]
        if days:
            dead.append((norm(x), max(days)))
    return [c for c in ch if not any(norm(base_name(c.get('HOUSE_NM'))) == x and (c.get('RCRIT_PBLANC_DE') or '') < d for x, d in dead)]


def relaunch_suspects(ch, start):
    """다시 낸 공고로 의심되지만 표(RELAUNCHED)에 없는 쌍의 이름 — 옛 공고의 입주월이 목록 기간(start 뒤)인 것만."""
    return [(a.get('HOUSE_NM'), b.get('HOUSE_NM')) for a in ch if in_list(_ch_ym(a), start) for b in ch if is_relaunch(a, b)]


def _superseded(g, groups, city):
    """같은 블록의 다른 공고 묶음이 이 묶음을 대신하는가 — 두 경우만 본다(2026-11-30 시흥 하중 A4·A1 실측).
      · 재공고뿐인 묶음(추가입주자·잔여 등): 같은 블록 본 공고가 입주 월 여섯 달 안에 있으면 그 세대를 다시 내놓은 것이다.
        '시흥하중지구 A-4블록 … 추가입주자모집' 61 이 '시흥하중 A4블록 …(본청약)' 390 옆에 따로 섰다.
      · 사전청약 묶음: 같은 블록의 본청약(사전청약이 아닌 공고)이 있으면 그 공급이 본청약으로 옮겨 간 것이다. 입주 월은 대개 밀려
        있다('성남 복정1지구 B3블록(사전청약)' 417·2026-11 → '…B3블록 엘리프 남위례역 에듀포레(본청약)' 367·2027-06)."""
    others = [h for h in groups if h is not g and same_block(g['name'], h['name'], city)]
    if not g['n'] and any(h['n'] and abs(_months(h['ym']) - _months(g['ym'])) <= 6 for h in others):
        return True
    return '사전청약' in g['name'] and any('사전청약' not in h['name'] for h in others)


def _moved_to_list(g, rows, city):
    """사전청약 묶음의 블록이 부동산원 목록에 있는가 — 본청약이 목록의 단지와 짝지어지면 청약홈 묶음에 남지 않아 _superseded 가 못 본다.
    2026-12-02 수원 당수지구: 사전청약 C3 385·D3 593(2026-12)이 '엘리프 한신더휴 수원 C3블록' 452(2027-12)·'엘리프한신더휴수원(D3)' 697(2028-04) 옆에 따로 섰다.
    블록 번호가 같고, 사전청약 이름의 지구('당수')가 그 행의 이름이나 주소에 있어야 한다(다른 지구의 같은 번호를 지우지 않는다)."""
    b = block_of(g['name'])
    if '사전청약' not in g['name'] or not b:
        return False
    zone = b[0][len(norm(city)):] if b[0].startswith(norm(city)) else b[0]
    num = re.sub(r'[^0-9A-Z]', '', b[1])
    return len(zone) >= 2 and any(bare(r['name'])[1] == num and zone in norm(r['name'] + (r['addr'] or '')) for r in rows)


def merge(raw, city, start):
    """도시 단지 목록. city 는 주소에 들어가는 이름('대구', '청주'), start 는 'YYYY-MM'.

    짝짓기는 부동산원 행에만 한다. 청약홈에만 있는 공고는 기간과 관계없이 (단지 이름, 주소 열쇠, 입주 월 ±6개월)로 한 묶음에
    모으고, 묶음 세대는 본 공고·추가 공급(tail_kind)의 합이다(재공고는 더하지 않는다). 공고는 공고일 순으로 처리해 원천이 주는
    순서와 무관하게 같은 답을 낸다(전수리뷰 BL2-5: 목록 기간의 청약홈 단독 행이 다음 공고의 짝이 되어 세대가 순서에 따라 갈리고
    출처가 '두 자료 모두'로 바뀌었다)."""
    occ_max = max(r['입주예정월'] for r in raw['occ'] if r.get('입주예정월'))
    within = within_of(raw)
    label = city
    head, city = split_city(city)        # 아래는 주소에 들어가는 이름으로 본다. 돌려주는 묶음의 city 는 받은 이름 그대로다
    plain = bool(head)
    if plain and within is not None and head not in within:
        raise KeyError('%s — 앞말 %s 이(가) 이 캐시의 시도(%s)가 아니다' % (label, head, raw.get('sido')))
    twin = not plain and _is_metro(city) and has_twin(raw, city, within)
    # 시작 달보다 앞선 행도 짝짓기에는 쓰고 맨 끝에서 뺀다. 먼저 빼면 해가 바뀐 날 짝을 잃은 청약홈 공고가 새 단지로 선다 — 2026-12 '성동자이리버뷰'가
    # 빠지자 2027-02 공고 '청계리버뷰자이' 797 이 서울 2027년에 더해질 참이었다(2026-12-26 전체 리뷰).
    occ = [r for r in raw['occ'] if in_city(r.get('주소'), city, within, plain, twin) and r.get('입주예정월')]
    # 전국 표에서 어느 시인지 정할 수 없는 줄임 주소는 넣지 않고 알린다 — 조용히 한쪽에 넣으면 남의 세대가 된다(19차)
    amb = [r.get('주소') for r in raw['occ'] if in_list(r.get('입주예정월'), start) and ambiguous_short(r.get('주소'), city, plain, twin)]
    if amb:
        # GitHub Actions 에서는 실행 화면 주석으로도 띄운다 — 표준 오류 한 줄은 아무도 읽지 않았다(코드 리뷰 25차)
        print('%s%s — 어느 시인지 모르는 줄임 주소 %d건은 넣지 않았다: %s'
              % ('::warning::' if os.environ.get('GITHUB_ACTIONS') else 'WARN: ', label, len(amb), amb[:3]), file=sys.stderr)
    # 청약홈 행은 공급 지역으로 받아 이 캐시의 시도 것뿐이다(area) — 줄임 주소도 이 도시다(19차)
    ch = sorted((r for r in raw['ch'] if in_city(r.get('HSSPLY_ADRES'), city, within, plain, twin, area=True)),
                key=lambda c: (c.get('RCRIT_PBLANC_DE') or '', c.get('HOUSE_NM') or '', c.get('TOT_SUPLY_HSHLDCO') or ''))
    ch = drop_relaunched(ch)
    again = relaunch_suspects(ch, start)
    if again:
        print('%s%s — 분양을 취소하고 다시 낸 공고로 의심되는 쌍 %d건(둘 다 셌다, 확인되면 RELAUNCHED 에 적는다): %s'
              % ('::warning::' if os.environ.get('GITHUB_ACTIONS') else 'WARN: ', label, len(again), again[:3]), file=sys.stderr)
    rows = [dict(ym=r['입주예정월'], name=r['아파트명'], gu=gu_of(r['주소'], city), addr=r['주소'],
                 n=int(r['세대수'] or 0), kind=r['사업유형'], src='입주예정물량정보', note='') for r in occ]
    # 청약홈 주소의 '구' 는 부동산원 목록에 나온 구일 때만 구다. gu_of 는 '…구' 로 끝나는 낱말을 모두 구로 읽어 '성남낙생지구'·
    # '고덕국제화계획지구' 같은 택지지구 이름을 구로 세웠다(11-20 성남 2029년 '성남낙생지구' 933세대가 구 칸에 섰다). 끝 글자로 거르면
    # 용인 '수지구' 가 빠지므로, 구 목록을 손으로 적지 않고 그 도시 부동산원 행의 구에서 센다.
    known_gu = {gu_of(r.get('주소'), city) for r in raw['occ'] if in_city(r.get('주소'), city, within, plain, twin)} - {''}

    def ch_gu(addr):
        g = gu_of(addr, city)
        return g if g in known_gu else ''

    groups = []
    for c in ch:
        ym = _ch_ym(c)
        if not ym or not in_list(ym, start):
            continue
        n = int(c.get('TOT_SUPLY_HSHLDCO') or 0)
        add = adds_households(c.get('HOUSE_NM'))
        b = norm(base_name(c.get('HOUSE_NM')))
        akey = addr_key(c.get('HSSPLY_ADRES'))
        # ② 짝짓기(부동산원 행만): 이름이 정확히 같은 행을 먼저 고르고, 없으면 (이름 일부 + 같은 주소 열쇠 또는 같은 달) 행.
        #    예전의 '이름 앞 6글자 같음'만으로는 광역시에서 다른 단지끼리 붙었다(F23).
        #    이름이 정확히 같지 않아도 블록 번호·공고 종류·앞에 붙은 지구 이름만 다르면 같은 단지다(same_name) — 이름 일부·같은 세대수 규칙보다
        #    앞선다. 2026-12-01 실측: 안성 '아양지구 B-3-1BL 영무예다음' 288 ↔ '안성아양지구영무예다음(B-3-1)' 288(핵심이 다섯 글자라 빗나갔다), 부산
        #    장안지구 중흥S-클래스 488 ↔ 514(세대수가 다르다), 성남 엘리프 남위례역 에듀포레 367 ↔ 510(석 달 밀렸다)이 두 번 셌다.
        best, strong = None, None
        gc = ch_gu(c.get('HSSPLY_ADRES'))
        for i, r in enumerate(rows):
            a = norm(r['name'])
            gap = abs(_months(r['ym']) - _months(ym))
            if a == b and gap <= 6:      # 이름이 똑같으면 입주 월이 몇 달 밀려도 같은 단지다(10-17 전주 '에코시티 더 클래스' 5월↔8월)
                best, strong = i, None
                break
            clash = bool(r['gu'] and gc and r['gu'] != gc)      # 두 쪽 구가 모두 적혀 있는데 다르다
            if strong is None and gap <= 6 and not clash and same_name(r['name'], c.get('HOUSE_NM')):
                strong = i
            if gap > 2:
                continue
            if strong is None and r['ym'] == ym and r['gu'] and r['gu'] == gc and same_newlywed(r['name'], c.get('HOUSE_NM') or '', city):
                strong = i
            part = bool(a and b and (a in b or b in a))
            if best is None and part and (addr_key(r['addr']) == akey or r['ym'] == ym):
                best = i
            # 이름이 전혀 달라도(부동산원 '본리동자이' ↔ 청약홈 '달서자이 제니크', 10-16 대구) 같은 구·같은 달·같은 세대수면 같은 단지다.
            if best is None and r['ym'] == ym and r['n'] == n and r['gu'] and r['gu'] == gc:
                best = i
            # 이름 꼴이 달라도(블록 꼬리·지구 이름이 붙고 빠짐) 세대수가 정확히 같고 입주 월이 두 달 안이며 정규화한 이름에 같은 핵심
            # 글자(NAME_CORE_MIN 자 이상 이어진 부분)가 있으면 같은 단지다. 두 쪽 구가 모두 적혀 있는데 다르면 짝짓지 않는다.
            # 11-20 원천: 남양주(구 없는 시) 부동산원 '왕숙푸르지오더퍼스트1단지(B1)' 560 ↔ 청약홈 '왕숙 푸르지오 더 퍼스트 1단지
            # 공공분양주택(본청약)' 560(2단지 587 도 같은 꼴), 화성 '금성백조 예미지2차M(B-1BL)' 530(9월) ↔ '화성 비봉지구 B1블록 금성백조
            # 예미지2차' 530(10월)이 두 번 셌다. 이름 앞 여섯 글자만 보던 옛 규칙(F23 ②)과 달리 세대수가 정확히 같아야 한다.
            if best is None and r['n'] == n and not clash and _common_core(a, b) >= NAME_CORE_MIN:
                best = i
        best = best if strong is None else strong
        if best is None:
            # 이름·세대수로 못 찾으면 필지로 본다. 같은 필지의 행이 둘 이상이면 어느 쪽인지 모르므로 짝짓지 않는다.
            lot = [i for i, r in enumerate(rows) if is_alias(r['name'], c.get('HOUSE_NM'))] \
                or [i for i, r in enumerate(rows) if same_parcel(r, c, ym, n if add else 0, gc)]
            best = lot[0] if len(lot) == 1 else None
        if best is not None:
            r = rows[best]
            r['ch_n'] = r.get('ch_n', 0) + (n if add else 0)
            r['ch_date'] = min(r.get('ch_date') or '9', c.get('RCRIT_PBLANC_DE') or '9')
            r['src'] = '입주예정물량정보 + 청약홈'
            r['note'] = '두 자료에 모두 있음, 세대수는 입주예정물량정보'
            continue
        # ① 청약홈 단독 공고는 같은 단지끼리 묶는다 — 추가·취소분·회차 공고가 따로 세지지 않게(F23).
        g = next((g for g in groups if g['key'] == (b, akey) and abs(_months(g['ym']) - _months(ym)) <= 6), None)
        if g is None:
            g = dict(key=(b, akey), ym=ym, name=base_name(c.get('HOUSE_NM')), gu=gc,
                     addr=c.get('HSSPLY_ADRES'), n=0, re_n=None, kind='분양', src='청약홈', ch_date=c.get('RCRIT_PBLANC_DE'))
            groups.append(g)
        else:
            g['ch_date'] = min(g['ch_date'] or '9', c.get('RCRIT_PBLANC_DE') or '9')
        if add:
            g['n'] += n
        elif g['re_n'] is None:
            g['re_n'] = n         # 재공고뿐인 묶음은 첫 재공고 세대로 센다(본 공고가 목록 밖이다)
    groups = [g for g in groups if not _superseded(g, groups, city) and not _moved_to_list(g, rows, city)]
    for g in groups:
        if not g['n']:
            g['n'] = g['re_n'] or 0
        if g['ym'] <= occ_max and g['n'] < 30:
            continue      # 부동산원 목록은 30세대 이상 단지다. 그보다 작은 청약홈 묶음은 잔여·추가 공고다(10-17 천안 '용곡 두산위브' 7세대)
        del g['key'], g['re_n']
        g['ch_n'] = g['n']
        # 부동산원 목록 기간인데 그쪽에 없는 공고는 목록 갱신 뒤에 나온 공고다(10-16 대구 '더샵 동인센트리체' 10-02 공고).
        g['note'] = '입주예정물량정보에 없음 · 청약 공급 세대만 셈' if g['ym'] <= occ_max else '청약 공급 세대만 셈(조합원·임대 몫 제외)'
        rows.append(g)
    rows = [r for r in rows if in_list(r['ym'], start)]
    rows.sort(key=lambda r: (r['ym'], r['name']))
    return dict(city=label, start=start, occ_max=occ_max, rows=rows)


def population(raw, name):
    """(인구, 기준 'YYYYMM'). KOSIS 행 이름은 '대구광역시'·'청주시'·'충청북도'처럼 붙는다. 같은 줄기의 이름이 여럿이면
    정확한 이름 → 광역시·특별시 → '…시' → '…군' 순으로 고른다 — 도시 광주가 경기 광주시(KOSIS 행 광주시)가 아니라 광주광역시가 되게(전수리뷰 BL2-15)."""
    pop, prd, _nm = population_row(raw, name)
    return pop, prd


def population_row(raw, name):
    """(인구, 기준 'YYYYMM', 고른 KOSIS 행 이름). 행 이름의 끝 글자가 그 도시가 시인지 군인지 알려 준다('무안군') —
    허브 칩이 군을 '무안시'로 적던 것을 이 이름으로 가른다(2026-12-06 코드 리뷰 3차)."""
    rows, seen = {}, {}
    for x in raw['pop']:
        nm = x.get('C1_NM') or ''
        rows.setdefault(nm, x)
        seen[nm] = seen.get(nm, 0) + 1
    label = name
    head, name = split_city(name)
    cands = (name, name + '특별시', name + '광역시', name + '특별자치시', name + '시', name + '군')
    if head:
        cands = (name + '시', name + '군')      # 앞말로 가른 시('경기 광주')는 같은 이름의 광역시 줄을 고르지 않는다
    elif _is_metro(name):
        # 광역시는 '<이름>시'·'<이름>군' 줄로 내려가지 않는다 — 통합 뒤 KOSIS 에 '광주광역시' 줄이 없어져 '광주시'(경기 광주,
        # 40만)를 골랐다(2026-12-07 코드 리뷰 19차). 통합된 옛 광역시는 통합 시도 아래 구 줄의 합이다(전남에는 구가 없다).
        cands = cands[:4]
        merged = [x for x in raw['pop'] if (x.get('C1_NM') or '') in _merged_heads(name)]
        if merged and not any(nm in rows for nm in cands):
            code = str(merged[0].get('C1') or '')
            gus = [x for x in raw['pop'] if str(x.get('C1') or '').startswith(code) and str(x.get('C1')) != code
                   and short_owner(x.get('C1_NM') or '') == 'metro' and (x.get('C1_NM') or '').endswith('구')]
            if gus:
                return sum(int(float(x['DT'])) for x in gus), gus[0]['PRD_DE'], name + '광역시'
    for nm in cands:
        if nm in rows:
            if seen[nm] > 1:
                # 같은 이름의 행이 둘이면 어느 시도의 것인지 모른다(고성군은 강원·경남에 다 있다). 첫 행을 쓰면 남의 인구가 된다.
                raise KeyError('%s — 인구 행 %s 이(가) %d개라 고르지 않는다' % (label, nm, seen[nm]))
            return int(float(rows[nm]['DT'])), rows[nm]['PRD_DE'], nm
    raise KeyError(label)


def main(argv):
    args = [a for a in argv if not a.startswith('--')]
    city, start = args[0], args[1]
    sido = site_key(args[2] if len(args) > 2 else city)      # 통합 전 원천 이름 → 사이트 시도 키
    raw = fetch(sido) if '--fetch' in argv else load(sido)
    m = merge(raw, city, start)
    from collections import Counter
    by = Counter()
    for r in m['rows']:
        by[r['ym'][:4]] += r['n']
    print('occ_max', m['occ_max'], '단지', len(m['rows']), '세대', sum(r['n'] for r in m['rows']), dict(sorted(by.items())))
    print('인구', population(raw, city))
    for r in m['rows']:
        print(' ', r['ym'], '%6d' % r['n'], r['kind'][:4], r['src'][:6], r.get('ch_n', ''), r['gu'], r['name'][:34])
    return 0


if __name__ == '__main__':
    sys.path.insert(0, HERE)
    sys.exit(main(sys.argv[1:]))
