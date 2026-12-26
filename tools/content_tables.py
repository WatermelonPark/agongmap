# -*- coding: utf-8 -*-
"""원고의 자리표(`{{table:...}}`·`{{v:...}}`)를 사이트 데이터로 채운다(백로그 50).

왜 자리표인가. 원고에 숫자를 손으로 적으면 그 글은 쓴 날에 멈춘다. 배치는 매일 도는데 글만 옛 숫자를
말하게 된다 — 저장소 규칙(CLAUDE.md '사람이 센 수를 코드에 박지 않는다')을 콘텐츠로 넓힌 것이다.
모르는 자리표·없는 지역·빈 값은 **실패**다. 빈 표나 '·' 를 조용히 내보내면 AI 가 그걸 인용한다.

쓸 수 있는 것(자리표 이름 = 종류:인자…)
  moveins:<지역>[:<연도>]  입주물량. 연도를 주면 그 해 분기별, 없으면 연도별 합계(예정 포함)
  supply:<지역>            공급 판정 요약(적정물량·앞으로 3년·재고·누적 과부족·등급)
  stats:<계열>:<지역>      STATS 계열 최근 12기간(인허가·미분양·전세가율·준공·착공)
  weekly:<지역>            최근 8주 매매·전세 변동률
값 전용으로 더 있는 것은 아래 value() 와 content/README.md 에 적는다(share3·moveins3 등).
"""
import io
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

STATS_SERIES = ('인허가', '미분양', '전세가율', '준공', '착공')
WEEKLY_WEEKS = 8
STATS_PERIODS = 12


class TableError(Exception):
    """자리표를 채우지 못했다 — 생성기가 배치를 세운다."""


class Pending(TableError):
    """아직 자료가 없어 **기다리는** 자리표 — 오타가 아니다.

    원고 검사는 이것을 경고(…)로 넘겨 원고를 올릴 수 있게 하고, 생성기는 그 글만 건너뛴다. 자료가
    들어온 회차에 저절로 구워진다. 오타는 이 갈래에 넣지 않는다 — 그냥 TableError 로 막는다.
    """


class PendingCity(Pending):
    """아직 수집되지 않은 시군구다 — 오타가 아니라 '배치가 다음에 받아 올' 도시.

    이름표(홈 SGG_QNAME)로 시도를 찾을 수 있으면 실재하는 시군구이고, 수집기가 원고의 region 을 읽어
    다음 회차에 넣는다. 그래서 원고 검사는 이것을 **경고**로 넘기고(올릴 수 있게) 생성기는 그 글만
    건너뛴다. 모르는 이름이면 그냥 TableError 다 — 오타를 통과시키지 않는다.
    """


class PendingYear(Pending):
    """3년 합계가 재는 연도 하나가 아직 공개 목록에 없다 — 분양이 되는 대로 들어온다.

    왜 기다림인가. 입주 예정 목록은 앞으로 갈수록 얇다(마지막 입주월은 f['occ_max']). 2029년분이 없는
    도시의 글을 막으면, 그 글은 분양이 끝날 때까지 올릴 수조차 없다. 그래서 '올려 두고 기다리는' 쪽으로
    둔다 — 자료가 들어온 회차에 저절로 구워진다(총괄 요청 2026-11-05).
    """


def _pending_or_error(name, msg):
    """도시 자료에 없을 때: 실재하는 시군구면 PendingCity, 아니면 TableError."""
    try:
        import make_city_moveins as MCM
        if MCM.sido_of(name) and not MCM.collectable(name):
            raise TableError('%r 는 도시 자료를 받을 수 없는 이름이다 — 도시 자리표에는 시 이름을 적는다(구 이름은 받지 못한다)' % name)
        if MCM.collectable(name):
            raise PendingCity('%r 는 아직 도시 자료에 없다 — 배치가 다음 회차에 받는다(원고의 region 으로)' % name)
    except TableError:               # PendingCity 도 이 갈래다
        raise
    except Exception:
        pass
    raise TableError(msg)


def _read_json(path):
    return json.load(io.open(path, encoding='utf-8'))


def load(root=None):
    """자리표가 읽는 데이터 묶음. 생성기가 한 번 읽어 모든 글에 넘긴다."""
    root = root or ROOT
    core = io.open(os.path.join(root, 'data-core.js'), encoding='utf-8').read()
    adv = json.loads(re.search(r'const ADV=(\{.*?\});', core, re.S).group(1))
    trend = _read_json(os.path.join(root, 'data-trend.json'))['ADV']
    rest = _read_json(os.path.join(root, 'data-rest.json'))['STATS']
    sgg = (_read_json(os.path.join(root, 'data-sgg.json'))['ADV'].get('weekly') or {}).get('sgg') or {}
    # 주간은 **trend** 쪽을 쓴다. data-core.js 에는 홈이 쓰는 최신 1주만 실려 있어, core 로는 '최근 8주' 표가
    # 한 줄짜리가 된다(2026-10-27 확인). 같은 원천의 같은 값이고 길이만 다르다.
    weekly_long = trend.get('weekly') or adv.get('weekly') or {}
    return {'sido': adv.get('sido') or {}, 'weekly': weekly_long,
            'occupancy': trend.get('occupancy') or {}, 'stats': rest,
            'sgg': sgg, 'sgg_names': _sgg_names(root), 'cities': _city_moveins(root)}


def _city_moveins(root):
    """도시(시군구) 입주물량 — tools/data/city_moveins.json. 없으면 빈 묶음(시도 자리표는 그대로 돈다)."""
    p = os.path.join(root, 'tools', 'data', 'city_moveins.json')
    return _read_json(p) if os.path.exists(p) else {}


def _sgg_names(root):
    """시군구 코드 → 이름표(SGG_QNAME). 홈이 TOP 10·지도에 쓰는 그 표를 그대로 쓴다 — 이름이 갈리지 않게."""
    import home_src as HS
    m = re.search(r'const SGG_QNAME=(\{.*?\});', HS.home_source(root))
    if not m:
        raise TableError('홈에서 시군구 이름표(SGG_QNAME)를 찾지 못했다')
    return json.loads(m.group(1))


def _zones(data):
    return {z['z']: z for z in (data['sido'].get('zones') or [])}


def _is_zone(name):
    import sido_zones as SZ
    return name in SZ.ORDER or SZ.key_of(name) in SZ.ORDER


def city(data, name):
    """도시(시군구) 입주물량 묶음 — tools/data/city_moveins.json. 없으면 None.

    ⚠️ 시도 키와 같은 이름(대구·부산 같은 광역시)에는 None 이다 — 그 묶음이 파일에 있어도. 광역시는 도시이면서 곧 시도라,
    도시 산식(인구 ÷ 2.5 × 2%)의 적정물량·단지 목록 합을 쓰면 같은 지역을 시도 리포트(기준표 적정물량·착공 추정)와 다른
    숫자로 말하게 된다(대구 1년 적정물량 20,000 대 약 18,900세대). 그래서 적정물량·해마다 입주·비율은 시도 값을 쓰고
    (2026-11-13 대표 결정 '시도 리포트와 같게'), 단지 목록·몰리는 달·인구만 `listing` 으로 이 묶음을 읽는다.
    """
    if '+' in name:
        return area_sum(data, name)
    if _is_zone(name):
        return None
    return listing(data, name)


def area_sum(data, name):
    """생활권 합산 묶음 — `{{v:share3:과천+안양+의왕}}` 처럼 '+' 로 이은 도시들을 한 도시처럼 더한다(2026-12-06 대표 지적).

    왜 여는가. 인구가 적은 도시(과천 등)는 적정물량이 작게 잡혀, 이웃 도시와 한 생활권인데도 혼자 재면 입주가 몇 배로
    넘치는 것처럼 보인다. 입주 세대와 적정물량을 각각 더한 뒤 나눈다(비율을 평균하지 않는다). 한 해는 모든 도시의 목록이
    그 해를 덮을 때만 더한다 — 한 곳이라도 아직 공개 전이면 그 해는 빠진 해(기다림)다. 광역시(시도 키)는 산식이 달라 받지 않는다.
    """
    names = [n.strip() for n in name.split('+')]
    if len(names) < 2 or len(set(names)) != len(names) or not all(names):
        raise TableError('%r — 생활권 합산은 서로 다른 도시 둘 이상을 + 로 잇는다(예: 과천+안양+의왕)' % name)
    fs = []
    for n in names:
        if _is_zone(n):
            raise TableError('%r 는 시도(광역시)다 — 생활권 합산에는 도시만 넣는다(산식이 다르다)' % n)
        f = listing(data, n)
        if not f:
            _pending_or_error(n, '%r 는 도시 자료에 없다(생활권 합산 %r)' % (n, name))
        fs.append(f)
    years = sorted({y for f in fs for y in (f.get('by_year') or {})})
    by = {}
    for y in years:
        if all(y in (f.get('by_year') or {}) or _listed(f, y) for f in fs):
            by[y] = sum(int((f.get('by_year') or {}).get(y) or 0) for f in fs)
    occ = [f.get('occ_max') for f in fs if f.get('occ_max')]
    asof = [f.get('as_of') for f in fs if f.get('as_of')]
    return {'need': sum(int(f['need']) for f in fs), 'pop': sum(int(f['pop']) for f in fs),
            'pop_prd': min(f['pop_prd'] for f in fs), 'by_year': by, 'by_year_gu': {},
            'rows': [r for f in fs for r in (f.get('rows') or [])],
            'occ_max': min(occ) if len(occ) == len(fs) else '', 'as_of': min(asof) if asof else '',
            'need_note': '%s 생활권 합산' % '·'.join(names), 'complexes': [c for f in fs for c in (f.get('complexes') or [])]}


def listing(data, name):
    """단지 목록 묶음 — 시도 키(광역시)여도 돌려준다. 단지 목록(complexes)·몰리는 달(peak)·인구(pop)만 이것을 쓴다."""
    return ((data.get('cities') or {}).get('cities') or {}).get(name)


def _listed(f, year):
    """공개 목록이 그 해를 끝까지 덮는가 — 목록의 마지막 입주월(occ_max)이 그 해 뒤 해에 있다. 덮는데 단지가 없으면 그 해는 0 이다."""
    ym = f.get('occ_max') or ''
    return len(ym) >= 4 and ym[:4].isdigit() and int(ym[:4]) > int(year)


def _city_years(f, year=None):
    by = {y: n for y, n in (f.get('by_year') or {}).items()}
    if year:
        if str(year) not in by and _listed(f, year):
            return {str(year): 0}         # 목록이 덮는 해에 단지가 없으면 0(표·그림의 '입주 예정 없음'과 같은 뜻)
        if str(year) not in by:
            raise TableError('그 도시의 %s년 입주 예정이 자료에 없다(%s)' % (year, _upto(f)))
        return {str(year): by[str(year)]}
    return by


# 공개 목록에 그 해 입주가 하나도 없는 해(안산 2028 등). 표·그림에서 해를 건너뛰면 2027 → 2029 로 붙어 빈 해가 사라졌다
# (2026-11-12 디자인 마감 점검·대표 결정 '빈 해를 입주 예정 없음으로'). 값을 0 으로 꾸미지 않고 자리만 둔다.
NO_MOVEIN = '입주 예정 없음'


def year_span(by, also=()):
    """by(연도 → 세대)의 첫 해부터 끝 해까지 모든 해 — 빠진 해는 값 None. also 의 해도 범위에 넣는다(값은 by 를 따른다)."""
    ys = sorted({int(y) for y in by} | {int(y) for y in also})
    return [(str(y), by.get(str(y))) for y in range(ys[0], ys[-1] + 1)] if ys else []


def covered_years(data, f):
    """글의 3년 창 첫 해부터, 공개 목록이 끝까지 덮는 해들(_listed). 덮는 해에 단지가 없으면 그 해는 '입주 예정 없음'이다.

    왜 여는가(2026-11-29 대표 지시 '새 아파트 없는 도시' 글 틀). 표·그림은 단지가 있는 해만 그렸다. 2027년 입주가 하나도 없는
    도시(목포처럼 2026년 12월 한 건뿐)는 그림에 2026년 막대 하나만 남아, 정작 제목이 말하는 2027년이 화면에서 사라졌다. 단지가
    하나도 없는 도시는 그림이 '연도별 입주물량이 없다'로 막히고 연도별 표는 빈 표로 나갔다. 목록이 덮는 해는 단지가 없어도
    자리를 둔다 — 값을 0 으로 꾸미지 않고 NO_MOVEIN 으로 적는다(2026-11-12 결정과 같은 뜻).
    """
    out, y = [], _first_year(data)
    while _listed(f, y):
        out.append(str(y))
        y += 1
    return out


# 첫 인자로 **도시 이름**이 올 수 있는 자리표 종류. 수집기(make_city_moveins)가 원고에서 도시를
# 찾을 때 이 목록을 쓴다 — 종류를 늘리면 여기도 늘려야 그 도시가 수집된다(시험이 대조한다).
CITY_KINDS = ('moveins', 'share', 'complexes', 'need', 'pop', 'peak', 'ratio',
              'share3', 'moveins3')
# streak·weekly 는 뺀다 — 주간 시세는 data-sgg 에서 오고 도시 자료가 필요 없다. 게다가 그 인자는
# '부천 소사구' 처럼 구 이름이라 수집 대상에 넣으면 시도를 못 찾는 경고만 쏟아진다(2026-10-30 확인).

SRC_CITY = '한국부동산원 입주예정물량정보 · 청약홈 분양정보'

# 3년 합계 자리표(share3·moveins3)가 재는 창. 사이트 모델의 '앞으로 3년'과 같은 길이다
# (시도는 ADV.sido.H 분기 = 12분기).
FUT_YEARS = 3


def for_post(data, meta):
    """글 하나가 읽는 데이터 — 도시 3년 창과 그림 기본 연도를 **그 글의 작성 연도 다음 해**로 고정한다.

    왜 글이 정하나(2026-11-13 대표 결정 '글이 연도를 고정'). 예전 창은 수집 목록의 기준월(cities['start'])을 따라 굴렀다.
    2027-01-01 첫 배치에서 창이 2028~2030 으로 넘어가면, 2030 년분이 아직 목록에 없는 글(전주·원주…)이 기다림으로 빠지고 그 글을
    전제하는 시험이 빨개져 그날 데이터 커밋이 멈춘다. 게다가 제목은 '2027년'인데 본문 3년 합계가 2028~2030 을 말하게 된다.
    작성일로 고정하면 2026년에 쓴 글은 늘 2027~2029 를 말하고(지금과 같은 수), 새해 글은 새 창을 쓴다.
    작성일이 없으면(원고 밖에서 부르는 길) 데이터 그대로 — 예전처럼 기준월을 따른다.
    """
    d = str((meta or {}).get('date') or '')
    if len(d) < 4 or not d[:4].isdigit():
        return data
    out = dict(data)
    out['from_year'] = int(d[:4]) + 1
    return out


def _first_year(data):
    """3년 창의 첫 해 — 글이 정한 해(for_post), 없으면 수집 목록 기준월의 다음 해."""
    if data.get('from_year'):
        return int(data['from_year'])
    return int(((data.get('cities') or {}).get('start') or '2026-01')[:4]) + 1


def _future_years(data):
    """3년 합계가 더할 연도들 — 창의 첫 해부터 FUT_YEARS 해. 그림의 기본 연도(_chart_moveins)도 같은 첫 해다."""
    y0 = _first_year(data)
    return tuple(str(y0 + i) for i in range(FUT_YEARS))


def _upto(f):
    """'2028년 6월 입주분까지 공개된 목록(2026-10-27 조사)' — 목록이 어디까지 담고 있고 언제 받았는지.

    예전에는 '2028-06 목록 기준' 이라고만 적었는데, 읽는 사람이 '2028년 6월에 만든 목록' 으로 오해한다
    (총괄 제보 2026-10-27). 그 달은 **목록에 실린 마지막 입주월**이고, 목록을 받은 날은 따로 있다.
    """
    ym = f.get('occ_max') or ''
    out = ('%s년 %d월 입주분까지 공개된 목록' % (ym[:4], int(ym[5:7]))) if len(ym) >= 7 else '공개된 목록'
    return out + ('(%s 조사)' % _dt(f['as_of']) if f.get('as_of') else '')


def _city_note(f, tail=None):
    return ' · '.join([SRC_CITY, _upto(f)] + ([tail] if tail else []))


def _eun(word):
    """'은/는' 을 붙인다 — 받침이 있으면 '은'(의정부는·춘천은). 표 각주가 도시 이름을 말할 때 쓴다."""
    c = word[-1]
    return word + ('은' if '가' <= c <= '힣' and (ord(c) - 0xAC00) % 28 else '는')


def city_moveins(data, f, name, year=None):
    """도시 입주물량. 연도를 주면 그 해를 쪼개 보여 주고(구별, 구가 없는 시는 분기별), 없으면 연도별."""
    if year:
        gu = (f.get('by_year_gu') or {}).get(str(year)) or {}
        # 구가 갈리지 않는 시(의정부·김포처럼 자치구가 없는 곳)는 '(구 없음)' 한 줄 + 합계가 되어 읽을 것이
        # 없다(2026-10-27 라이브에서 그랬다). 그 해를 분기로 쪼개 같은 자리에 쓸모 있는 표를 낸다.
        if len([g for g in gu if g]) < 2:
            q = {}
            for r in (f.get('rows') or []):
                if r['ym'].startswith(str(year)) and r['ym'][5:7] == '00':      # 달이 정해지지 않은 단지(_ms)
                    q['시기 미정'] = q.get('시기 미정', 0) + r['n']
                elif r['ym'].startswith(str(year)):
                    q['%sQ%d' % (year, (int(r['ym'][5:7]) - 1) // 3 + 1)] = \
                        q.get('%sQ%d' % (year, (int(r['ym'][5:7]) - 1) // 3 + 1), 0) + r['n']
            if not q and _listed(f, year):
                raise TableError('%s년 %s 에는 입주 예정 단지가 없다(%s) — 쪼갤 것이 없으니 표 대신 문장으로 쓸 것'
                                 % (year, name, _upto(f)))
            if not q:
                raise TableError('%s년 %s 입주 예정이 자료에 없다' % (year, name))
            rows = [[k, num(v)] for k, v in sorted(q.items())]
            if len(rows) > 1:                     # 한 분기뿐이면 합계가 같은 수를 두 번 적는 것이 된다
                rows.append(['합계', num(sum(q.values()))])
            return (['분기', '세대'], rows,
                    _city_note(f, '%s 자치구가 없어 분기로 나눴다' % _eun(name)))
        rows = [[g or '구 미상', num(v)] for g, v in sorted(gu.items(), key=lambda x: -x[1])]
        tot = sum(gu.values())
        rows.append(['합계', num(tot)])
        return (['지역', '세대'], rows, _city_note(f))
    by = _city_years(f)
    span = year_span(by, covered_years(data, f))
    if not span:
        raise TableError('%r 의 연도별 입주물량이 없다(%s)' % (name, _upto(f)))
    rows = [[y, num(v), '%d%%' % int(round(v / float(f['need']) * 100))] if v is not None else [y, NO_MOVEIN, '—']
            for y, v in span]
    return (['연도', '세대', '적정물량 대비'], rows,
            '한국부동산원 입주예정물량정보 · 청약홈 분양정보 · 적정물량 %s세대(%s, 인구 %s년 %d월)'
            % (num(f['need']), f.get('need_note') or '', f['pop_prd'][:4], int(f['pop_prd'][4:])))


def city_share(data, f, year):
    """그 해 입주 물량 ÷ 한 해 적정 입주량(%)."""
    by = _city_years(f, year)
    v = list(by.values())[0]
    return '%d%%' % int(round(v / float(f['need']) * 100))


def city_moveins3_n(data, f, name):
    """도시의 3년 입주 합(세대, 정수). 창 안의 해 하나라도 없으면 PendingYear 를 올린다."""
    by = dict(f.get('by_year') or {})
    want = _future_years(data)
    for y in want:
        if y not in by and _listed(f, y):
            by[y] = 0             # 목록이 그 해를 다 덮는데 단지가 없다 — 기다릴 것이 아니라 '입주 예정 없음'이다(0)
    missing = [y for y in want if y not in by]
    if missing:
        raise PendingYear('%s 의 %s년 입주 예정이 아직 목록에 없다 — %s. 분양이 되는 대로 들어온다'
                          % (name, '·'.join(missing), _upto(f)))
    return sum(int(by[y]) for y in want)


def city_moveins3(data, f, name):
    """`{{v:moveins3:청주}}` → '21,859세대' (3년 합)."""
    return num(city_moveins3_n(data, f, name)) + '세대'


def city_share3(data, f, name):
    """`{{v:share3:청주}}` → '106%' (3년 합 ÷ 한 해 적정물량 × 3).

    왜 여는가. 한 달·한 해 몰림 숫자만 적으면 '그래서 3년을 보면 어떤가' 가 빠진다(대표 지시 11-05).
    글쓴이가 손으로 셈하면 글마다 숫자가 갈리므로 자리표로 받는다(총괄 요청 11-05).
    """
    tot = city_moveins3_n(data, f, name)
    return '%d%%' % int(round(tot / float(f['need'] * FUT_YEARS) * 100))


def city_ratio(data, f, year, base):
    """두 해 물량의 비 — `{{v:ratio:의정부:2028:2027}}` → '19%'(2028년이 2027년의 몇 %인가).

    왜 여는가. '그다음 해에는 5분의 1로 줄어든다'·'두 배로 늘어난다' 같은 문장을 쓰려면 두 해를 견주어야
    하는데, 그러면 글이 두 숫자를 손으로 적게 된다(콘텐츠-도시 세션 요청 2026-10-27). 비만 자리표로
    받으면 글은 '5분의 1' 이라는 말만 쓰고 수치는 데이터가 채운다.
    """
    # 자료에 없는 해는 _city_years 가 먼저 막는다(어느 해가 없는지 말해 준다). 여기서 볼 것은 0 뿐이다.
    a = list(_city_years(f, year).values())[0]
    b = list(_city_years(f, base).values())[0]
    if not b:
        raise TableError('%s년 물량이 0이라 견줄 수 없다' % base)
    return '%d%%' % int(round(a / float(b) * 100))


def _unit_ho():
    """원천 단위 '호'의 화면 글자(SZ.unit_text — '세대')."""
    import sido_zones as SZ
    return SZ.unit_text('호')


def sido_need(data, key):
    """시도의 **한 해** 적정물량. 기준표의 분기 적정물량(zone.ref)에 4를 곱한다.

    ⚠️ 도시(시군구)의 v:need 와 산식이 다르다. 도시는 인구 ÷ 2.5 × 2%(movein_need)이고, 시도는 국토교통부
    자료로 만든 기준표 값이다(sido_zones, 상수 고정 — 재계산하지 않는다). 화면 단위는 둘 다 '세대'다(2026-10-06 대표 결정
    — 원천 '호'는 SZ.unit_text 로 바꾼다, 아파트는 1호가 1세대. 11-12 디자인 마감 점검에서 글에 '74,800호'가 남아 있었다).
    한 글에서 시도와 도시를 나란히 견주면 두 수의 성격이 다르다는 것을 글이 밝혀야 한다.
    """
    z = _zones(data).get(key)
    if not z or not z.get('ref'):
        raise TableError('%r 의 적정물량이 없다' % key)
    return num(int(round(z['ref'] * 4))) + _unit_ho()


def _sido_fut3(data, key):
    """시도의 (앞으로 3년 물량, 3년 적정물량). 사이트 모델의 그 값을 그대로 쓴다 — 따로 세지 않는다.

    `zone.fut` 은 '앞으로 H분기 지어질 물량'(supply 표의 그 줄)이고 `zone.ref` 는 분기 적정물량이다.
    홈의 등급도 이 둘로 나온다. 그래서 글의 '3년 합계 적정물량 대비'가 홈 판정과 같은 수가 된다.

    ⚠️ H 가 12분기(3년)가 아니면 막는다. 이름이 '3년'인데 창이 달라지면 글이 틀린 말을 하게 된다 —
       조용히 다른 길이를 재는 것이 가장 나쁘다.
    """
    z = _zones(data).get(key)
    if not z or not z.get('ref') or z.get('fut') is None:
        raise TableError('%r 의 앞으로 3년 물량·적정물량이 없다' % key)
    H = data['sido'].get('H')
    if H != FUT_YEARS * 4:
        raise TableError('사이트 모델의 앞으로 %s분기가 3년(12분기)이 아니다 — share3 를 쓸 수 없다' % H)
    return int(z['fut']), z['ref'] * H


def sido_moveins3(data, key):
    """`{{v:moveins3:서울}}` → '…세대' (앞으로 3년 지어질 물량). supply 표의 그 줄과 같은 수다."""
    return num(_sido_fut3(data, key)[0]) + '세대'


def sido_share3(data, key):
    """`{{v:share3:서울}}` → '…%' (앞으로 3년 물량 ÷ 3년 적정물량).

    ⚠️ 도시의 share3 와 분자의 출처가 다르다 — 시도는 준공 실적과 착공에서 민 추정이고, 도시는 청약홈·
       부동산원의 입주 예정 목록이다(sido_share 의 같은 주의와 한 뜻이다).
    """
    fut, need3 = _sido_fut3(data, key)
    return '%d%%' % int(round(fut / float(need3) * 100))


def quarters_in(data, key, year):
    """시도 입주물량 자료에 들어온 그 해의 분기들 — [1, 2, 3]. 창 경계의 해(2026년 말에는 2029년)는 넷이 안 된다."""
    return sorted(int(str(p)[-1]) for p, _v, _e in _series_rows(data['occupancy'], key) if str(p).startswith(str(year)))


def part_quarters(data, key, year):
    """덜 찬 해면 들어온 분기를 '1~3분기'로, 네 분기가 다 있으면 ''. 새 분기 착공이 들어와 그 해가 차면 저절로 빈다."""
    q = quarters_in(data, key, year)
    if not q or len(q) == 4:
        return ''
    return '%d분기' % q[0] if len(q) == 1 else '%d~%d분기' % (q[0], q[-1])


def sido_span(data, key, year):
    """`{{v:span:부산:2029}}` → '2029년 1~3분기'(덜 찬 해), 다 찬 해는 '2029년'. 문장의 해를 손으로 적지 않게 연다."""
    if not quarters_in(data, key, year):
        raise TableError('%r 의 %s년 입주물량이 자료에 없다' % (key, year))
    part = part_quarters(data, key, year)
    return '%s년%s' % (year, ' ' + part if part else '')


def sido_share(data, key, year):
    """그 해 입주물량 ÷ 같은 기간 적정물량(%). 분자는 시도 입주물량 표의 그 해 값이다.

    ⚠️ 시도의 입주물량은 준공 실적과 착공에서 민 추정이고(moveins 표의 '구분' 칸), 도시는 청약홈·
    부동산원의 입주 예정 목록이다. 같은 '적정물량 대비'라도 분자의 출처가 다르다.

    ⚠️ 창 경계의 해는 들어온 분기만큼의 적정물량과 견준다(2026-12-01). 1~3분기 입주를 한 해 적정물량(분기 × 4)으로 나눠 부산
       2029년이 43% 대신 33%, 인천이 100% 대신 75%로 나갔고, 글 제목이 그 값으로 '크게 줄어든다'고 말했다. 기간은 v:span 이 말한다.
    """
    head, rows, _ = moveins(data, key)
    by = {r[0]: r[1] for r in rows if r[0] != '합계'}
    if str(year) not in by:
        raise TableError('%r 의 %s년 입주물량이 자료에 없다' % (key, year))
    v = int(by[str(year)].replace(',', ''))
    z = _zones(data).get(key)
    if not z or not z.get('ref'):
        raise TableError('%r 의 적정물량이 없다' % key)
    return '%d%%' % int(round(v / float(z['ref'] * len(quarters_in(data, key, year))) * 100))


def city_need(data, f):
    """한 해 적정 입주량. 원고가 '6,030세대' 를 손으로 적지 않게 연다 — 인구가 바뀌면 그 값도 바뀐다."""
    return num(f['need']) + '세대'


def city_pop(data, f):
    """인구와 그 기준월 — 적정 입주량을 설명하는 자리에 쓴다."""
    return '%s명(%s년 %d월 주민등록)' % (num(f['pop']), f['pop_prd'][:4], int(f['pop_prd'][4:]))


def city_peak(data, f, year=None):
    """입주가 가장 몰리는 달과 그 세대 수. 연도를 주면 그 해 안에서 고른다.

    단지 이름은 담지 않는다 — 데이터의 이름은 '…외가로주택정비사업' 처럼 길어 문장에 그대로 넣기 어렵다.
    글이 단지를 말할 때는 원고가 쓰고 숫자만 이 자리표로 받는다.
    """
    agg = {}
    for r in (f.get('rows') or []):
        if (year and not r['ym'].startswith(str(year))) or r['ym'][5:7] == '00':
            continue
        agg[r['ym']] = agg.get(r['ym'], 0) + r['n']
    if not agg:
        raise TableError('입주 예정 목록이 비었다%s' % (' (%s년)' % year if year else ''))
    ym, n = max(sorted(agg.items()), key=lambda x: x[1])
    return '%s년 %d월 %s세대' % (ym[:4], int(ym[5:7]), num(n))


def city_complexes(data, f, year=None):
    """단지 목록 표(입주월·단지·구·세대). 연도를 주면 그 해만."""
    rows = [r for r in (f.get('rows') or []) if not year or r['ym'].startswith(str(year))]
    if not rows and year and _listed(f, year):
        # 목록이 그 해를 덮는데 단지가 없다 — 오류가 아니라 '입주 예정 없음'이다. 다만 빈 표는 읽을 것이 없으니 표 대신
        # 문장으로 쓰게 이끈다(값은 {{v:moveins:도시:연도}} 가 '0세대'를 낸다).
        raise TableError('%s년에는 입주 예정 단지가 없다(%s) — 단지 표 대신 문장으로 쓸 것. 숫자가 필요하면 '
                         '{{v:moveins:도시:%s}}(0세대)' % (year, _upto(f), year))
    if not rows:
        raise TableError('단지 목록이 비었다(%s년)' % year if year else '단지 목록이 비었다')
    if len({(r.get('gu') or '') for r in rows}) < 2:   # 구가 갈리지 않으면 그 열은 전부 같은 값이다
        return (['입주 예정', '단지', '세대'],
                [[_ms(r['ym']), r['name'], num(r['n'])] for r in rows], _city_note(f))
    # 구는 단지 이름 옆 괄호로 접는다 — 네 열이면 휴대폰에서 '세대' 열이 첫 화면 밖으로 밀렸다(2026-10-31 디자인 리뷰 2차).
    body = [[_ms(r['ym']), '%s (%s)' % (r['name'], r.get('gu') or '구 미상'), num(r['n'])] for r in rows]
    return (['입주 예정', '단지(구)', '세대'], body, _city_note(f))


def region_key(data, name):
    """화면 이름(광주·전남)과 내부 키(전남광주)를 모두 받아 내부 키로 돌려준다."""
    import sido_zones as SZ
    if name in SZ.ORDER:
        return name
    key = SZ.key_of(name)
    if key in SZ.ORDER:
        return key
    # 시도도 도시 자료도 아닌 이름이다. 실재하는 시군구면 '아직 안 받은 도시'이고(PendingCity),
    # 아니면 오타다. 도시 자리표는 여기로 모이므로 한 곳에서 가른다.
    _pending_or_error(name, '모르는 지역이다: %r' % name)


def num(v):
    if v is None:
        raise TableError('값이 비었다')
    return format(int(round(v)), ',')


def pct(v, digits=2):
    """변동률 표기. 소수 둘째 자리는 사이트 정본(make_weekly_page.pv2 = 홈 JS pv2r)을 그대로 쓴다.

    ⚠️ 부호는 **표시값** 으로 정한다. 원값 부호를 쓰면 -0.0012 가 '-0.00%' 로 나가 글자와 뜻이 어긋난다
       (사이트가 같은 이유로 pv2r 를 쓴다).
    """
    if v is None:
        raise TableError('값이 비었다')
    if digits == 2:
        import make_weekly_page as MW
        return MW.pv2(v)
    r = round(v, digits) + 0.0
    return ('+' if r > 0 else '') + ('%%.%df' % digits) % r


def level(v, digits=1):
    """수준 값(비율·지수) 표기 — 부호를 붙이지 않는다. 변동률은 pct 를 쓴다."""
    if v is None:
        raise TableError('값이 비었다')
    return ('%%.%df' % digits) % (round(v, digits) + 0.0)


def _series_rows(block, key):
    """{'regions','rows'} 꼴에서 지역 열을 뽑는다 → [(기간, 값, 예정인가)]"""
    regs = block.get('regions') or []
    if key not in regs:
        raise TableError('%s 자료에 지역 %r 이 없다' % (block.get('note') or '', key))
    i = regs.index(key)
    out = []
    for r in block.get('rows') or []:
        v = (r.get('v') or [])
        out.append((r.get('p'), v[i] if i < len(v) else None, bool(r.get('e'))))
    return out


# ── 종류별 ──────────────────────────────────────────────────────────────────
def moveins(data, key, year=None):
    """입주물량. year 가 있으면 분기별, 없으면 연도별 합계. (머리, 행들, 각주)"""
    rows = _series_rows(data['occupancy'], key)
    if not rows:
        raise TableError('입주물량 자료가 비었다')
    if year:
        got = [(p, v, e) for p, v, e in rows if str(p).startswith(str(year))]
        if not got:
            raise TableError('입주물량에 %s년 자료가 없다(%s)' % (year, key))
        body = [[p, num(v), '예정' if e else '실적'] for p, v, e in got]
        tot = sum(v for _, v, _ in got if v is not None)
        body.append(['합계', num(tot), '예정 포함' if any(e for _, _, e in got) else '실적'])
        return ['분기', '세대', '구분'], body, '국토교통부 준공 실적 · 앞으로의 분기는 착공 실적에서 추정'
    by, qn = {}, {}
    for p, v, e in rows:
        y = str(p)[:4]
        a, kind = by.get(y, (0, '실적'))
        by[y] = (a + (v or 0), '예정' if e else kind)
        qn[y] = qn.get(y, 0) + 1
    body = []
    for y, (t, kind) in sorted(by.items()):
        if qn[y] < 4:                    # 창 경계의 해 — 달력 한 해 네 분기가 다 들어오지 않았다
            kind = '%s(일부 분기)' % kind
        body.append([y, num(t), kind])
    return ['연도', '세대', '구분'], body, '국토교통부 준공 실적 · 앞으로의 분기는 착공 실적에서 추정' \
        ' · 창 경계의 해는 들어온 분기만 합산'


def supply(data, key):
    z = _zones(data).get(key)
    if not z:
        raise TableError('공급 판정에 지역 %r 이 없다' % key)
    import sido_zones as SZ
    H = data['sido'].get('H')
    body = [['분기 적정물량', num(z.get('ref')) + _unit_ho()],
            ['앞으로 %d분기 지어질 물량' % H, num(z.get('fut')) + '세대'],
            ['지난 재고(적정물량 대비)', num(z.get('inow')) + '세대'],
            ['누적 과부족', z.get('ctxt') or (num(z.get('dtot')) + '세대')],
            ['판정', SZ.GRADE_LABS[z['grade']] if hasattr(SZ, 'GRADE_LABS') else z['grade']]]
    return ['항목', '값'], body, '기준 %s · 국토교통부 준공·착공 실적' % (data['sido'].get('Ltxt') or data['sido'].get('L'))


def stats(data, name, key):
    if name not in STATS_SERIES:
        raise TableError('자리표가 모르는 계열이다: %r (쓸 수 있는 것: %s)' % (name, ', '.join(STATS_SERIES)))
    d = data['stats'].get(name) or {}
    ser = (d.get('series') or {}).get(key)
    dates = d.get('dates') or []
    if not ser or not dates:
        raise TableError('%s 자료에 지역 %r 이 없다' % (name, key))
    pairs = [(p, v) for p, v in zip(dates, ser)][-STATS_PERIODS:]
    unit = d.get('unit') or ''
    # 비율 계열(전세가율)은 **수준**이다 — 변동률 서식(pct)을 쓰면 '+52.3' 처럼 부호가 붙는다(2026-11-13 전수 리뷰).
    body = [[p, (level(v, 1) if '%' in unit else num(v))] for p, v in pairs if v is not None]
    if not body:
        raise TableError('%s %s 에 값이 하나도 없다' % (name, key))
    return ['기간', '%s(%s)' % (name, unit) if unit else name], body, d.get('source') or ''


def sgg_codes(data, name):
    """도시·구 이름 → [(코드, 이름표)]. 받는 꼴은 셋이다(이름표는 홈 시군구 지도와 같은 SGG_QNAME).

      '고양 덕양구'  정확한 이름표 → 그 구 하나
      '고양'         시 이름 → 그 시의 구를 모두(이름표 순서)
      '덕양구'       구 이름만 → 그 구 하나(여러 시에 같은 구 이름이 있으면 모두)

    ⚠️ 도시 한 줄 값을 만들지 않는다. 주간 시세는 지수 변동률이라 구를 평균 내면 원천이 발표하지 않은 수가
       된다(저장소 데이터 원칙). 도시 글에는 구별 표를 싣는다.
    """
    q = data.get('sgg_names') or {}
    exact = [(c, n) for c, n in q.items() if n == name]
    if exact:
        return exact
    # 시 이름(앞말)을 구 이름(끝말)보다 **먼저** 본다. '광주'는 광주광역시의 구들이다 — 예전엔 끝말을 먼저 봐 '경기 광주'
    # 한 곳으로 풀렸고, 같은 이름이 입주물량 자리표·수집에서는 광주광역시라 한 글 안에서 입주는 광역시, 시세는 경기
    # 광주시가 됐다(2026-11-13 전수 리뷰). 경기 광주시는 이름표 그대로 '경기 광주'로 적는다.
    pre = [(c, n) for c, n in q.items() if n.startswith(name + ' ')]
    if pre:
        return sorted(pre, key=lambda x: x[1])
    tail = [(c, n) for c, n in q.items() if n.rsplit(' ', 1)[-1] == name]   # '분당구' → '성남 분당구'
    return sorted(tail, key=lambda x: x[1])


def weekly_sgg(data, name):
    """시군구 주간 변동률. 구가 여럿인 도시는 **구별 최신 주** 한 줄씩."""
    S = data.get('sgg') or {}
    codes, rows = S.get('codes') or [], S.get('rows') or []
    got = [(c, n) for c, n in sgg_codes(data, name) if c in codes]
    if not got or not rows:
        raise TableError('주간 시세에 시군구 %r 이 없다' % name)
    last = rows[-1]
    body = []
    for c, n in got:
        i = codes.index(c)
        ma = (last.get('ma') or [None] * len(codes))[i]
        je = (last.get('je') or [None] * len(codes))[i]
        if ma is None and je is None:
            continue
        body.append([n, pct(ma) + '%' if ma is not None else '·',
                     pct(je) + '%' if je is not None else '·'])
    if not body:
        raise TableError('주간 시세 %s 에 값이 하나도 없다' % name)
    return (['지역', '매매', '전세'], body,
            '한국부동산원 주간 아파트가격동향 · %s 조사 · 전주 대비 변동률' % _dt(last.get('p')))


def _weekly_series(data, name, kind='ma'):
    """[(조사일, 값)] — 시도면 ADV.weekly, 시군구면 sgg 계열. 연속 주수·구별 표가 같은 원천을 쓴다."""
    import sido_zones as SZ
    if name in SZ.ORDER or SZ.key_of(name) in SZ.ORDER:
        key = region_key(data, name)
        W = data['weekly']
        regs = W.get('regions') or []
        i = regs.index(key)
        return [(r.get('p'), (r.get(kind) or [None] * len(regs))[i]) for r in (W.get('rows') or [])]
    got = sgg_codes(data, name)
    if not got:
        # 이름표에 없는 이름(오타·행정구역 개편 전 이름 — 2026-07 인천 '서구'는 '서해구'·'검단구'로 갈렸다). 예전엔 아래 예시를 고르다
        # IndexError 로 죽어, 원고 검사가 고칠 곳(✗)으로 짚지 못하고 그 글을 '탈'로만 건너뛰었다(2026-11-14 광역시 원고 작성 중).
        raise TableError('%r 는 시군구 이름표에 없다 — 홈 지도의 시군구 이름으로 적을 것' % name)
    if len(got) != 1:
        raise TableError('주간 계열은 한 지역만 받는다 — %r 는 %d곳이다. 구 이름까지 적을 것(예: %s)'
                         % (name, len(got), got[0][1]))
    S = data.get('sgg') or {}
    codes = S.get('codes') or []
    c = got[0][0]
    if c not in codes:
        raise TableError('주간 시세에 %r 자료가 없다' % got[0][1])
    i = codes.index(c)
    return [(r.get('p'), (r.get(kind) or [None] * len(codes))[i]) for r in (S.get('rows') or [])]


def _weekly_block(data, name):
    """(주간 행, 열 번호) — 시도면 ADV.weekly, 시군구면 sgg. 이름 검사는 _weekly_series 와 같다(같은 오류 문구)."""
    import sido_zones as SZ
    if name in SZ.ORDER or SZ.key_of(name) in SZ.ORDER:
        W = data['weekly']
        return W.get('rows') or [], (W.get('regions') or []).index(region_key(data, name))
    _weekly_series(data, name)
    S = data.get('sgg') or {}
    return S.get('rows') or [], (S.get('codes') or []).index(sgg_codes(data, name)[0][0])


CUM_BACK = 3      # 최신 주의 창을 못 잡으면(기준 주를 원천이 걸렀거나 최신 값이 빔) 몇 회차까지 물러서 보나


def cum(data, name, what='매매', weeks=None):
    """'+1.65%' — 최근 weeks 주 누적 변동률(주간 변동률을 이어 곱한 값). 셈은 주간 정본(weekly_moves.cum_window·cum_change)이라
    시도 리포트 12주 누적 칸과 같은 값이 나온다. 최신 회차의 창을 잡지 못하면 앞 회차로 물러서고, 그때는 '(10월 26일 조사까지)'를
    붙여 어느 주까지의 값인지 밝힌다 — 원천 값을 쪼개거나 빈 주를 0 으로 채우지 않는다."""
    kinds = {'매매': 'ma', '전세': 'je'}
    if what not in kinds:
        raise TableError('cum 은 매매 또는 전세다: %r' % what)
    import weekly_moves as WM
    weeks = int(weeks or WM.CUM_WEEKS)
    if weeks < 1:
        raise TableError('cum 주수는 1 이상이다: %r' % weeks)
    rows, i = _weekly_block(data, name)
    for back in range(CUM_BACK + 1):
        part = rows[:len(rows) - back] if back else rows
        v = WM.cum_change(part, WM.cum_window(part, weeks), i, kinds[what])
        if v is not None:
            return pct(v, 2) + '%' + ('(%s 조사까지)' % _kdate(part[-1].get('p')) if back else '')
    raise TableError('%s %s %d주 누적을 셀 주간 값이 없다(최근 %d회차)' % (name, what, weeks, CUM_BACK + 1))


def streak(data, name, what='매매'):
    """'42주 연속 상승(10월 19일 조사)' — 최신 주와 같은 방향이 이어진 주 수.

    ⚠️ 방향은 **표시값**(소수 둘째 자리 반올림) 기준이다. 화면의 '+0.00%' 를 상승으로 세면 글자와 뜻이 어긋난다.
       0.00 이 나오는 주에서 연속이 끊긴다 — 원천이 '보합'이라고 말한 주다.
    """
    kinds = {'매매': 'ma', '전세': 'je'}
    if what not in kinds:
        raise TableError('streak 은 매매 또는 전세다: %r' % what)
    import weekly_moves as WM
    ser = _weekly_series(data, name, kinds[what])
    while ser and ser[-1][1] is None:          # 최신 주가 빈 지역은 값이 있는 마지막 주를 말한다(그 조사일을 적는다)
        ser = ser[:-1]
    if not ser:
        raise TableError('%s %s 주간 값이 없다' % (name, what))
    # 셈은 주간 정본(weekly_moves.streak·opened)이 한다 — /weekly/ 표·시도 리포트와 같은 주 수가 나온다. 연속이 보관 이력의
    # 첫 주까지 닿으면 '이상'을 붙인다: 실제로는 더 길 수 있다(예전엔 따로 세어 '156주 연속'이라고 잘라 말했다 — 전수 리뷰).
    vals = [v for _p, v in ser]
    s = WM.streak(vals)
    if not s:
        return '보합(%s 조사)' % _kdate(ser[-1][0])
    return '%d주%s 연속 %s(%s 조사)' % (abs(s), ' 이상' if WM.opened(vals, abs(s)) else '',
                                     '상승' if s > 0 else '하락', _kdate(ser[-1][0]))


# 화면 날짜 두 단계(CLAUDE.md, sido_zones 정본) — 읽는 자리(각주·출처 '10/26 조사')는 day_text, 표 칸은 day_short·month_short.
def _dt(iso):
    import sido_zones as SZ
    return SZ.day_text(iso)


def _ds(iso):
    import sido_zones as SZ
    return SZ.day_short(iso)


def _ms(ym):
    """단지 표의 입주월 — 원천이 달을 정하지 않은 '2027-00' 은 '27년 중'(예전엔 '27.0' 으로 나갔다, 2026-12-26 전체 리뷰)."""
    import sido_zones as SZ
    if str(ym)[4:] == '-00':
        return '%s년 중' % ym[2:4]
    return SZ.month_short(ym)


def _kdate(iso):
    m = re.match(r'^(\d{4})-(\d{2})-(\d{2})$', str(iso) or '')
    return '%d월 %d일' % (int(m.group(2)), int(m.group(3))) if m else str(iso)


def weekly(data, key):
    W = data['weekly']
    regs = W.get('regions') or []
    if key not in regs:
        raise TableError('주간 시세에 지역 %r 이 없다' % key)
    i = regs.index(key)
    rows = (W.get('rows') or [])[-WEEKLY_WEEKS:]
    body = []
    for r in rows:
        ma = (r.get('ma') or [None] * len(regs))[i]
        je = (r.get('je') or [None] * len(regs))[i]
        if ma is None and je is None:
            continue
        body.append([_ds(r.get('p')), pct(ma) + '%' if ma is not None else '·',
                     pct(je) + '%' if je is not None else '·'])
    if not body:
        raise TableError('주간 시세 %s 에 값이 하나도 없다' % key)
    return ['조사 기준일', '매매', '전세'], body, '한국부동산원 주간 아파트가격동향 · 전주 대비 변동률'


# ── 자리표 해석 ─────────────────────────────────────────────────────────────
def table(data, kind, args):
    """(머리, 행들, 각주)"""
    if kind == 'moveins':
        if not 1 <= len(args) <= 2:
            raise TableError('moveins 자리표는 지역[:연도] 꼴이다')
        f = city(data, args[0])
        if f:
            return city_moveins(data, f, args[0], args[1] if len(args) > 1 else None)
        return moveins(data, region_key(data, args[0]), args[1] if len(args) > 1 else None)
    if kind in ('share', 'need', 'pop', 'peak', 'ratio', 'share3', 'moveins3', 'span'):
        raise TableError('%s 는 표가 아니라 값이다 — {{v:%s:…}} 로 쓸 것' % (kind, kind))
    if kind == 'complexes':
        if not 1 <= len(args) <= 2:
            raise TableError('complexes 자리표는 도시[:연도] 꼴이다')
        f = listing(data, args[0])
        if not f:
            _pending_or_error(args[0], '%r 의 단지 목록이 없다 — 도시 자료에 없는 도시다' % args[0])
        return city_complexes(data, f, args[1] if len(args) > 1 else None)
    if kind == 'supply':
        if len(args) != 1:
            raise TableError('supply 자리표는 지역 하나를 받는다')
        return supply(data, region_key(data, args[0]))
    if kind == 'stats':
        if len(args) != 2:
            raise TableError('stats 자리표는 계열:지역 꼴이다')
        return stats(data, args[0], region_key(data, args[1]))
    if kind == 'cum':
        raise TableError('cum 은 표가 아니라 값이다 — {{v:cum:...}} 로 쓸 것')
    if kind == 'streak':
        if not 1 <= len(args) <= 2:
            raise TableError('streak 자리표는 지역[:매매|전세] 꼴이다')
        raise TableError('streak 은 표가 아니라 값이다 — {{v:streak:...}} 로 쓸 것')
    if kind == 'weekly':
        if len(args) != 1:
            raise TableError('weekly 자리표는 지역 하나를 받는다')
        # 시도가 먼저다 — '서울'은 시도이고 '서울 강남구'는 시군구다. 시도가 아닐 때만 시군구로 본다.
        import sido_zones as SZ
        if args[0] in SZ.ORDER or SZ.key_of(args[0]) in SZ.ORDER:
            return weekly(data, region_key(data, args[0]))
        if sgg_codes(data, args[0]):
            return weekly_sgg(data, args[0])
        return weekly(data, region_key(data, args[0]))
    raise TableError('모르는 자리표 종류다: %r (쓸 수 있는 것: moveins, supply, stats, weekly, complexes · 값 전용: v:share, v:share3, v:moveins3, v:span, v:streak, v:cum, v:need, v:pop, v:peak, v:ratio, v:asof)' % kind)


def value(data, kind, args):
    """문장 안에 넣는 한 값. 표의 '대표 값'과 같은 수를 쓴다."""
    if kind == 'asof':
        # 자료 시점 — 출처 줄의 '(2026-10-19 조사)' 를 원고가 손으로 적지 않게 연다(2026-10-31 디자인 리뷰 2차: 같은 글의
        # 그림·표 각주는 배치가 최신 주로 고치는데 출처만 옛 날짜에 머물러 한 글 안에서 시점이 둘이었다).
        if args != ['weekly']:
            raise TableError('asof 자리표는 v:asof:weekly 꼴이다(주간 시세 최신 조사일)')
        rows = (data.get('weekly') or {}).get('rows') or []
        if not rows:
            raise TableError('주간 시세 자료가 없다')
        return _dt(rows[-1].get('p'))
    if kind == 'streak':
        if not 1 <= len(args) <= 2:
            raise TableError('streak 자리표는 지역[:매매|전세] 꼴이다')
        return streak(data, args[0], args[1] if len(args) > 1 else '매매')
    if kind == 'cum':
        if not 2 <= len(args) <= 3 or not args[-1].isdigit():
            raise TableError('cum 자리표는 지역[:매매|전세]:주수 꼴이다(예: v:cum:서울 노원구:4)')
        return cum(data, args[0], args[1] if len(args) == 3 else '매매', args[-1])
    if kind in ('need', 'pop', 'peak', 'ratio'):
        want = {'need': (1, 1), 'pop': (1, 1), 'peak': (1, 2), 'ratio': (3, 3)}[kind]
        if not want[0] <= len(args) <= want[1]:
            raise TableError('%s 자리표는 도시%s 꼴이다' % (kind, {'peak': '[:연도]', 'ratio': ':연도:견줄 연도'}.get(kind, '')))
        f = listing(data, args[0]) if kind in ('pop', 'peak') else city(data, args[0])
        if not f:
            # 시도는 기준표(sido_zones)로 낸다 — need·share 만. 인구(pop)와 단지 목록(peak)은 도시 자료에만 있다
            # (광역시는 그 묶음이 있으면 listing 으로 위에서 받는다).
            if kind == 'need' and region_key(data, args[0]) in _zones(data):
                return sido_need(data, region_key(data, args[0]))
            if kind == 'ratio' and _is_zone(args[0]):
                # 기다림(PendingCity)으로 떨어뜨리면 영영 구워지지 않는다 — 광역시의 도시 묶음은 city() 가 읽지 않는다.
                raise TableError('%r 는 시도다 — ratio 는 도시 자료에만 있다(시도는 v:share 두 개로 견줄 것)' % args[0])
            _pending_or_error(args[0], '%r 는 도시 자료에 없다%s'
                              % (args[0], ' — 시도는 need·share 만 쓸 수 있다' if kind in ('pop', 'peak') else ''))
        if kind == 'need':
            return city_need(data, f)
        if kind == 'pop':
            return city_pop(data, f)
        if kind == 'ratio':
            return city_ratio(data, f, args[1], args[2])
        return city_peak(data, f, args[1] if len(args) > 1 else None)
    if kind in ('share3', 'moveins3'):
        if len(args) != 1:
            raise TableError('%s 자리표는 지역 하나를 받는다 — 연도는 적지 않는다(글의 작성 연도 다음 해부터 3년이다)' % kind)
        f = city(data, args[0])
        if f:
            return (city_share3 if kind == 'share3' else city_moveins3)(data, f, args[0])
        if region_key(data, args[0]) in _zones(data):
            key = region_key(data, args[0])
            return (sido_share3(data, key) if kind == 'share3' else sido_moveins3(data, key))
        _pending_or_error(args[0], '%r 의 3년 합계를 낼 자료가 없다(도시 자료에도 시도에도 없다)' % args[0])
    if kind == 'span':
        if len(args) != 2 or not re.match(r'^\d{4}$', args[1]):
            raise TableError('span 자리표는 시도:연도 꼴이다')
        if not _is_zone(args[0]):
            raise TableError('span 은 시도에만 쓴다(%r) — 도시 목록은 분기로 잘리지 않으니 %s년이라고 적으면 된다' % (args[0], args[1]))
        return sido_span(data, region_key(data, args[0]), args[1])
    if kind == 'share':
        if len(args) != 2:
            raise TableError('share 자리표는 지역:연도 꼴이다')
        f = city(data, args[0])
        if f:
            return city_share(data, f, args[1])
        if region_key(data, args[0]) in _zones(data):
            return sido_share(data, region_key(data, args[0]), args[1])
        _pending_or_error(args[0], '%r 의 적정 대비 비율을 낼 자료가 없다(도시 자료에도 시도에도 없다)' % args[0])
    if kind == 'moveins' and args and city(data, args[0]):
        f = city(data, args[0])
        by = _city_years(f, args[1]) if len(args) > 1 else _city_years(f)
        return num(sum(by.values())) + '세대'
    if kind == 'weekly' and args and sgg_codes(data, args[0]):
        import sido_zones as SZ
        if not (args[0] in SZ.ORDER or SZ.key_of(args[0]) in SZ.ORDER):
            # 시군구 한 곳이면 최신 주 매매 변동률. 구가 여럿이면 어느 구인지 알 수 없다.
            got = sgg_codes(data, args[0])
            if len(got) != 1:
                raise TableError('%r 는 %d곳이다 — 구 이름까지 적을 것(예: 고양 덕양구)' % (args[0], len(got)))
            ser = [v for _, v in _weekly_series(data, args[0], 'ma') if v is not None]
            if not ser:
                raise TableError('주간 시세 %s 에 값이 없다' % args[0])
            return pct(ser[-1]) + '%'
    head, body, _ = table(data, kind, args)
    if kind == 'moveins':
        row = body[-1]                      # 연도 표는 합계, 연도별 표는 마지막 해
        # 덜 찬 해의 합은 한 해 물량이 아니다 — 어느 분기까지인지 값에 붙인다(2026-12-01, sido_share 주석).
        part = part_quarters(data, region_key(data, args[0]), args[1]) if len(args) > 1 else ''
        return row[1] + '세대' + ('(%s)' % part if part else '')
    if kind == 'supply':
        return dict((r[0], r[1]) for r in body)['누적 과부족']
    if kind == 'stats':
        unit = head[1]
        return body[-1][1] + ('%' if '%' in unit else _unit_ho())
    if kind == 'weekly':
        return body[-1][1]                  # 최신 주 매매 변동률
    raise TableError('값으로 쓸 수 없는 자리표다: %r' % kind)


# ── 글 머리 '한눈에' 그림과 시세 세 칸(2026-12-01 콘텐츠 화면 개편) ────────────────────────────────────────────
# 그림·표·문장이 같은 수를 말하게 여기서도 위의 함수만 부른다(따로 세지 않는다). 그리는 일은 content_blocks 가 한다.
def _month_span(yms):
    """['2026-11', '2026-12'] → '2026년 11~12월'(한 해 안의 달들)."""
    ms = sorted({int(m[5:7]) for m in yms} - {0})
    if not ms:
        return '%s년' % yms[0][:4]
    return '%s년 %d월' % (yms[0][:4], ms[0]) if len(ms) == 1 else '%s년 %d~%d월' % (yms[0][:4], ms[0], ms[-1])


def glance(data, name, years=None):
    """해마다 입주와 적정물량 대비 — {'name','sido','need','rows','total','extra','src','need_src'}. 자료가 없는 이름이면 None.

    rows: [{'y','part','n','pct'}] — 3년 창의 모든 해(years 를 주면 그 해들). n 이 None 이면 아직 공개 전, 0 이면 목록이 덮는데 단지가 없다.
          part 는 덜 찬 해의 기간('1~3분기', 시도만) — 그 해의 pct 는 같은 기간 적정물량과 견준 값이다(sido_share).
    total: 3년 합계 {'label','n','pct'}. 창 안에 공개 전인 해가 있으면 None(합계를 말할 수 없다).
    extra: 창 밖에 공개된 입주 [(기간, 세대)] — 도시 목록만. 올해 남은 달은 달을 밝힌다(한 해 물량이 아니다).
    """
    f = city(data, name)
    ys = [str(y) for y in (years or _future_years(data))]
    if f:
        by = {y: int(n) for y, n in (f.get('by_year') or {}).items()}
        rows = []
        for y in ys:
            n = by.get(y, 0 if _listed(f, y) else None)
            rows.append({'y': y, 'part': '', 'n': n, 'pct': None if n is None else int(round(n / float(f['need']) * 100))})
        try:
            total = {'label': '3년 합계', 'n': city_moveins3_n(data, f, name), 'pct': city_share3(data, f, name)}
        except TableError:
            total = None
        extra = []
        for y in sorted(by):
            if y not in ys:
                yms = sorted(r['ym'] for r in (f.get('rows') or []) if r['ym'].startswith(y))
                extra.append((_month_span(yms) if yms and y < ys[0] else '%s년' % y, by[y]))
        return {'name': name, 'sido': False, 'need': int(f['need']), 'rows': rows, 'total': total, 'extra': extra,
                'src': _city_note(f), 'need_src': '적정물량은 %s(인구 %s년 %d월)' % (
                    f.get('need_note') or '인구로 잡은 값', f['pop_prd'][:4], int(f['pop_prd'][4:]))}
    if not _is_zone(name) or region_key(data, name) not in _zones(data):
        return None
    key = region_key(data, name)
    by = {r[0]: int(r[1].replace(',', '')) for r in moveins(data, key)[1] if r[0] != '합계'}
    rows = [{'y': y, 'part': part_quarters(data, key, y) if y in by else '', 'n': by.get(y),
             'pct': int(sido_share(data, key, y).rstrip('%')) if y in by else None} for y in ys]
    import sido_zones as SZ
    try:
        fut = [p for p, _v, e in _series_rows(data['occupancy'], key) if e]
        total = {'label': '앞으로 3년(%s~%s)' % (SZ.quarter_text(fut[0]), SZ.quarter_text(fut[-1])),
                 'n': _sido_fut3(data, key)[0], 'pct': sido_share3(data, key)} if fut else None
    except TableError:
        total = None
    return {'name': SZ.disp(key), 'sido': True, 'need': int(round(_zones(data)[key]['ref'] * 4)), 'rows': rows, 'total': total, 'extra': [],
            'src': '국토교통부 준공 실적 · 앞으로의 분기는 착공 실적에서 추정', 'need_src': '적정물량은 시도 리포트와 같은 값'}


PRICE_WEEKS = 12      # 시세 세 칸의 누적 칸이 재는 주 수(시도 리포트·/weekly/ 의 12주 누적과 같다)


def price_cells(data, name):
    """시세 세 칸 — [{'k','v','d','s'}]: 매매·전세는 최신 조사 주의 변동률과 이어진 주 수, 셋째는 12주 누적 매매와 견줄 지역.

    d 는 표시값의 방향('up'·'dn'·''). 한 지역으로 풀리는 이름(시도·시군구 하나)만 받는다 — 구가 여럿인 시는 None(구를 평균 내지 않는다).
    값이 없는 칸은 뺀다. 매매도 전세도 없으면 None.
    """
    import sido_zones as SZ
    import weekly_moves as WM
    zone = _is_zone(name)
    if not zone and len(sgg_codes(data, name)) != 1:
        return None
    out = []
    for k, kind in (('매매', 'ma'), ('전세', 'je')):
        vals = [v for _p, v in _weekly_series(data, name, kind)]
        while vals and vals[-1] is None:      # 최신 주가 빈 지역은 값이 있는 마지막 주를 말한다(streak 과 같은 규칙)
            vals.pop()
        if not vals:
            continue
        t = pct(vals[-1])
        out.append({'k': k, 'v': t + '%', 'd': 'up' if t.startswith('+') else 'dn' if t.startswith('-') else '',
                    's': streak(data, name, k).split('(')[0]})
    if not out:
        return None
    try:
        v, _, late = cum(data, name, '매매', PRICE_WEEKS).partition('(')
        up = '전국' if zone else WM.sgg_zone(sgg_codes(data, name)[0][0])
        side = ''
        if late:
            side = late.rstrip(')')                                  # 기준 주를 원천이 걸러 앞 회차로 물러섰다 — 어느 주까지인지 밝힌다
        elif up and up != (region_key(data, name) if zone else None):
            side = '%s %s' % (SZ.disp(up), cum(data, up, '매매', PRICE_WEEKS).split('(')[0])
        out.append({'k': '%d주 매매' % PRICE_WEEKS, 'v': v, 'd': 'up' if v.startswith('+') else 'dn' if v.startswith('-') else '', 's': side})
    except (TableError, ValueError):
        pass
    return out


# ── 그림 ────────────────────────────────────────────────────────────────────
# 숫자만 여기서 모으고 그림(인라인 SVG)은 make_content_pages 가 그린다 — 표와 같은 나눔이다. 그래야
# llms-full.txt 처럼 글자로만 나가는 곳이 같은 함수에서 대체 텍스트를 받아 쓸 수 있다(요청 ①, 총괄 10-27).
CHART_WEEKS = 26          # 주간 꺾은선이 담는 주 수


def _chart_moveins(data, name, year=None):
    f = city(data, name)
    part = set()                            # 창 경계의 덜 찬 해(분기가 4개 미만) — 시도 표의 구분이 '(일부 분기)'다
    if f:
        by = {y: v for y, v in (f.get('by_year') or {}).items()}
        need, note = f['need'], _city_note(f)
    else:                                   # 시도는 사이트 데이터의 입주물량(연도별 실적+예정)
        head, rows, note = moveins(data, region_key(data, name))
        by = {r[0]: int(r[1].replace(',', '')) for r in rows if r[0] != '합계'}
        part = {r[0] for r in rows if r[0] != '합계' and '일부 분기' in r[2]}
        need = None
    covered = covered_years(data, f) if f else []
    if not by and not covered:
        raise TableError('%r 의 연도별 입주물량이 없다' % name)
    year = str(year or _first_year(data))
    # 덜 찬 해를 한 해 물량처럼 그리지 않는다 — 창이 끝나는 해(예: 2029)는 분기 몇 개만 들어와 있다(백로그 59).
    pts = year_span(by, covered) if f else [(y, by[y]) for y in sorted(by) if y not in part]
    if pts and all(v is None for _, v in pts):
        # 막대가 하나도 없는 그림은 '없음' 글자와 적정물량 선만 남아 깨진 그림처럼 보였다(2026-11-29 시안 확인). 같은 말을
        # 연도별 표가 '입주 예정 없음' 줄로 분명하게 한다.
        raise TableError('%r 는 목록이 덮는 해(%s년)에 입주 예정이 하나도 없다 — 막대 없는 그림 대신 표 '
                         '{{table:moveins:%s}} 를 쓸 것' % (name, '·'.join(y for y, _ in pts), name))
    cards = []
    if year in by and year not in part:
        # 카드 이름에 도시를 적는다 — 단지·GTX 글에서 '2027년 입주 640세대'가 그 단지 세대수로 읽혔다(2026-10-30 디자인 리뷰).
        cards.append(('%s %s년 입주' % (name, year), num(by[year]) + '세대'))
        if need:
            cards.append(('적정물량 대비', '%d%%' % int(round(by[year] / float(need) * 100))))
    elif year in covered:
        cards.append(('%s %s년 입주' % (name, year), NO_MOVEIN))   # 목록이 덮는데 단지가 없다 — 0 으로 꾸미지 않는다
    for what in ('전세', '매매'):           # 전세 계열이 없는 도시는 매매로 대신한다
        try:
            # 카드에는 짧은 형태만 — '(10월 19일 조사)' 까지 넣으면 좁은 화면에서 카드가 세 줄이 된다.
            cards.append(('%s 흐름' % what, streak(data, name, what).split('(')[0]))
            break
        except TableError:
            continue
    alt = '%s 연도별 입주 물량 막대그래프. %s.' % (
        name, ', '.join(('%s년 %s세대' % (y, num(v))) if v is not None else '%s년 %s' % (y, NO_MOVEIN) for y, v in pts))
    if part:
        alt += ' 창 경계의 덜 찬 해(%s)는 막대에서 뺐다.' % ', '.join('%s년' % y for y in sorted(part))
    if need:
        alt += ' 한 해 적정물량은 %s세대.' % num(need)
    # 3년 합계 한 줄. 카드로 넣지 않는 까닭: 카드는 세 칸까지라(좁은 화면에서 줄이 늘어난다) 넷째가
    # 들어가면 '흐름' 카드가 밀려난다. 각주 아래 한 줄로 두면 그림을 글자로만 내보내는 곳
    # (llms-full.txt)도 같은 문장을 받는다. 자료가 아직 얇은 도시는 이 줄만 빠지고 그림은 그대로 나온다.
    foot3 = None
    try:
        f3 = city(data, name)
        if f3:
            foot3 = '3년 합계(%s~%s년) %s세대 · 적정물량 대비 %s' % (
                _future_years(data)[0], _future_years(data)[-1],
                num(city_moveins3_n(data, f3, name)), city_share3(data, f3, name))
        else:
            k = region_key(data, name)
            foot3 = '앞으로 3년 %s · 적정물량 대비 %s' % (sido_moveins3(data, k), sido_share3(data, k))
    except TableError:
        foot3 = None
    if foot3:
        alt += ' ' + foot3 + '.'
    return {'kind': 'bars', 'title': '%s 해마다 입주 물량' % name, 'alt': alt, 'note': note,
            'series': [{'name': '입주 세대', 'points': pts}],
            'rule': (need, '적정 %s세대' % num(need)) if need else None,
            'cards': cards[:3], 'foot': foot3}


def _chart_weekly(data, name):
    out, got = [], False
    for what, kind in (('매매', 'ma'), ('전세', 'je')):     # 계열 키는 streak 과 같은 것을 쓴다
        pts = [(p, v) for p, v in _weekly_series(data, name, kind)[-CHART_WEEKS:] if v is not None]
        if pts:
            out.append({'name': what, 'points': pts})
            got = True
    if not got:
        raise TableError('%r 의 주간 시세 계열에 값이 없다' % name)
    last = {s['name']: s['points'][-1] for s in out}
    alt = '%s 최근 %d주 주간 변동률 꺾은선. %s.' % (name, CHART_WEEKS, ', '.join(
        '%s 최신 %s%%' % (k, pct(v)) for k, (_, v) in sorted(last.items())))
    return {'kind': 'lines', 'title': '%s 최근 %d주 변동률' % (name, CHART_WEEKS), 'alt': alt,
            'note': '한국부동산원 주간 아파트가격동향 · %s 조사 · 전주 대비 변동률'
                    % _dt(sorted(last.values())[-1][0]),
            'series': out, 'rule': (0.0, None), 'cards': []}


def chart(data, kind, args):
    """그림에 쓸 숫자 묶음. 그리는 일은 부르는 쪽이 한다(make_content_pages·llms)."""
    if kind == 'moveins':
        if not 1 <= len(args) <= 2:
            raise TableError('chart:moveins 는 지역[:연도] 꼴이다')
        return _chart_moveins(data, args[0], args[1] if len(args) > 1 else None)
    if kind == 'weekly':
        if len(args) != 1:
            raise TableError('chart:weekly 는 지역 하나를 받는다')
        return _chart_weekly(data, args[0])
    raise TableError('그림으로 그릴 수 없는 자리표다: %r (쓸 수 있는 것: moveins, weekly)' % kind)


# ── 자리표 치환의 한 입구 ───────────────────────────────────────────────────
# 왜 여기에 모았나. 요약과 FAQ 는 페이지에만 실리지 않는다 — OG·JSON-LD·섹션 목록·feed.xml·llms.txt 가
# 같은 글을 가져다 쓴다. 생성기마다 따로 치환하면 어느 한 곳이 빠진 채 '{{v:...}}' 가 그대로 발행된다.
# 2026-10-27 첫 19편에서 실제로 그랬다(페이지 7곳·feed 19건·llms 9건). 그래서 원고를 읽는 생성기는
# 모두 fill_meta 를 통과시키고, 본문을 글자로 내보내는 쪽은 fill_markdown 을 쓴다.
PH = re.compile(r'\{\{(table|v|chart):([^}]+)\}\}')


def _args(m):
    parts = [p.strip() for p in m.group(2).split(':')]
    if not parts or not parts[0]:
        raise TableError('자리표가 비었다: %s' % m.group(0))
    return parts[0], parts[1:]


def fill_inline(text, data):
    """한 줄 글(제목·요약·FAQ)의 자리표를 채운다. 표 자리표는 한 줄에 들어갈 수 없으므로 거부한다."""
    def sub(m):
        kind, args = _args(m)
        if m.group(1) != 'v':
            raise TableError('%s 자리표는 본문에만 쓴다(제목·요약·FAQ 는 한 줄이다): %s'
                             % (m.group(1), m.group(0)))
        return value(data, kind, args)
    return no_leftover(PH.sub(sub, text or ''))


# 채운 뒤에도 남은 '{{' — 꼴이 어긋난 자리표다('{{ v:need:수원 }}'·'{{value:…}}'·'{{V:…}}'·닫는 괄호 하나). PH 에 걸리지 않아
# 글자 그대로 발행됐고, 검사기와 게이트 시험이 같은 정규식을 써서 아무도 잡지 못했다(2026-11-13 전수 리뷰).
LEFTOVER = re.compile(r'\{\{[^\n]{0,60}')


def no_leftover(text):
    m = LEFTOVER.search(text or '')
    if m:
        raise TableError("자리표 꼴이 어긋났다 — '{{v:종류:인자}}'·'{{table:…}}'·'{{chart:…}}' 꼴로(빈칸·대문자·다른 접두 없이): %s"
                         % m.group(0).split('}}')[0][:50])
    return text


def city_codes(data, name):
    """프런트매터 city 한 곳 → [(코드, 이름표)]. 이름표(홈 SGG_QNAME)에 없으면 TableError — 허브 지역 칩과 시세 지도 링크가
    그 이름으로 만들어지므로 오타를 통과시키지 않는다(2026-11-05 콘텐츠 구조 개편)."""
    got = sgg_codes(data, name)
    if not got:
        raise TableError("city %r 를 시군구 이름표에서 찾지 못했다 — '성남 분당구'·'수원 영통구'·'남양주' 꼴로" % name)
    return got


def check_lengths(meta):
    """자리표를 **채운 뒤** 글자 수 상한(content_md.TITLE_MAX 등)을 다시 잰다. 원고 검사는 자리표를 빼고 쟀으므로
    '적정의 {{v:share:수원:2027}}' 이 채워져 12자를 넘는 일은 여기서만 잡힌다."""
    import content_md as CM
    checks = [('title', meta.get('title') or '', CM.TITLE_MAX), ('audience', meta.get('audience') or '', CM.AUDIENCE_MAX)]
    checks += [('tldr %d번째 줄' % (i + 1), x, CM.TLDR_MAX) for i, x in enumerate(meta.get('tldr') or [])]
    key = meta.get('key') if isinstance(meta.get('key'), dict) else {}
    checks += [('key.%s' % k, key.get(k) or '', CM.KEY_MAX) for k in ('label', 'value')]
    for what, text, lim in checks:
        if len(text.strip()) > lim:
            raise TableError('%s 가 자리표를 채우면 %d자다 — %d자 이하(채운 글: %s)' % (what, len(text.strip()), lim, text.strip()))
    return meta


def fill_meta(meta, data):
    """프런트매터의 글에 자리표를 채워 **새 dict** 로 돌려준다. 실패하면 TableError 를 올린다."""
    out = dict(meta)
    data = for_post(data, meta)
    for k in ('title', 'summary', 'audience'):
        if isinstance(out.get(k), str):
            out[k] = fill_inline(out[k], data)
    if isinstance(out.get('tldr'), list):
        out['tldr'] = [fill_inline(x, data) if isinstance(x, str) else x for x in out['tldr']]
    if isinstance(out.get('key'), dict):
        out['key'] = dict((k, fill_inline(v, data) if isinstance(v, str) else v) for k, v in out['key'].items())
    if isinstance(out.get('sources'), list):
        out['sources'] = [fill_inline(x, data) if isinstance(x, str) else x for x in out['sources']]
    faq = out.get('faq')
    if isinstance(faq, list):
        out['faq'] = [dict((kk, fill_inline(vv, data) if isinstance(vv, str) else vv)
                           for kk, vv in f.items()) if isinstance(f, dict) else f for f in faq]
    return out


def md_table(head, rows, note=None):
    """표를 마크다운 파이프 표로. llms-full.txt 처럼 HTML 이 아닌 글자로 내보내는 곳이 쓴다."""
    out = ['| %s |' % ' | '.join(head), '| %s |' % ' | '.join('---' for _ in head)]
    out += ['| %s |' % ' | '.join(r) for r in rows]
    if note:
        out.append('')
        out.append(note)
    return '\n'.join(out)


def fill_markdown(body, data):
    """본문 마크다운의 자리표를 채운다 — 값은 그대로, 표는 마크다운 표로 바꾼다."""
    def sub(m):
        kind, args = _args(m)
        if m.group(1) == 'v':
            return value(data, kind, args)
        if m.group(1) == 'chart':
            # 글자로만 나가는 곳(llms-full.txt)에서는 그림을 대체 텍스트 한 문장으로 싣는다.
            return '\n' + chart(data, kind, args)['alt'] + '\n'
        return '\n' + md_table(*table(data, kind, args)) + '\n'
    return no_leftover(PH.sub(sub, body or ''))
