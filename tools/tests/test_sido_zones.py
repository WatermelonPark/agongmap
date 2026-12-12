# -*- coding: utf-8 -*-
"""시도 공급 지표 산식 — sido_zones.calc의 계약을 못 박는다."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import home_src as HS  # noqa: E402  (홈 스크립트 읽기 입구 — 백로그 10)
import sido_zones as M
import adv_io as AIO  # noqa: E402  (data.js 읽기 정본 — 백로그 61-A)


def _months(y0, m0, n):
    out = []
    y, m = y0, m0
    for _ in range(n):
        out.append('%04d.%02d' % (y, m))
        m += 1
        if m > 12:
            y += 1; m = 1
    return out


def _stats(done, start, regions=('전국', '서울'), y0=2010, m0=1, demol=None):
    """월별 시리즈를 만든다. done/start는 지역별 월 값 리스트."""
    n = len(done[regions[0]])
    dates = _months(y0, m0, n)
    mk = lambda src: {'dates': dates, 'series': {r: list(src[r]) for r in regions}}
    s = {'준공': mk(done), '착공': mk(start)}
    if demol:
        s['아파트멸실'] = {'dates': [str(y0)], 'series': {r: [demol.get(r, 0)] for r in regions}}
    return s


def test_none은_결측이_아니라_0이다():
    """KOSIS가 값 0을 '-'로 준다 — 건너뛰면 그 분기가 사라져 창이 어긋난다."""
    q = M._series({'준공': {'dates': ['2020.01', '2020.02', '2020.03'],
                            'series': {'서울': [100, None, 50]}}}, '준공', '서울')
    i = M.qidx(2020, 1)
    assert q[i] == (150, 3), 'None을 0으로 세고 월 수는 3으로 잡아야 한다'


def test_덜_찬_분기는_실적에서_빠진다():
    """4·5월만 있는 분기를 실적으로 쓰면 그 지역만 공급이 낮게 잡힌다."""
    s = {'준공': {'dates': ['2020.04', '2020.05'], 'series': {'서울': [10, 20]}}}
    assert M.quarterly(s, '준공', '서울') == {}
    assert M.quarterly(s, '준공', '서울', full_only=False) == {M.qidx(2020, 2): 30}


def test_적정물량_합이_맞는다():
    loc = sum(v for k, v in M.REF_Q.items()
              if k not in M.AGG and k not in ('서울', '경기', '인천'))
    assert M.REF_Q['서울'] + M.REF_Q['경기'] + M.REF_Q['인천'] == M.REF_Q['수도권'] == 50000
    assert loc == M.REF_Q['지방'] == 45000
    assert M.REF_Q['수도권'] + M.REF_Q['지방'] == M.REF_Q['전국'] == 95000


def test_미래공급은_3년전_착공에_전환율을_곱한다():
    # 2011.01 ~ 2026.12 = 192개월. 준공은 2026.06까지만 채워 L=2026Q2를 만든다.
    n = (2026 - 2011) * 12 + 12
    done = {'전국': [0] * n, '서울': [0] * n}
    start = {'전국': [0] * n, '서울': [0] * n}
    # 착공 2023Q3(=2023.07~09)에 서울 300 → 준공 2026Q3에 300*0.958이 잡혀야 한다
    for k, ym in enumerate(_months(2011, 1, n)):
        if ym in ('2023.07', '2023.08', '2023.09'):
            start['서울'][k] = 100
            start['전국'][k] = 100
    # 준공·착공 모두 2026.06까지만 유효하게 자른다
    cut = (2026 - 2011) * 12 + 6
    s = _stats({k: v[:cut] for k, v in done.items()},
               {k: v[:cut] for k, v in start.items()}, y0=2011, m0=1)
    r = M.calc(s)
    seoul = [z for z in r['zones'] if z['z'] == '서울'][0]
    assert r['L'] == '2026Q2' and r['S'] == '2026Q2'
    assert r['H'] == 12, '착공 끝 + 12분기 − 준공 끝 = 12분기(3년)'
    assert seoul['fut'] == round(300 * M.CONV)


def test_재고창은_오늘이_아니라_준공_마지막_분기_기준():
    """오늘을 기준점으로 삼으면 아직 안 끝난 분기의 준공 0이 들어가 재고가 깎인다."""
    cut = (2026 - 2011) * 12 + 6
    z = [0] * cut
    s = _stats({'전국': list(z), '서울': list(z)},
               {'전국': list(z), '서울': list(z)}, y0=2011, m0=1)
    r = M.calc(s)
    seoul = [x for x in r['zones'] if x['z'] == '서울'][0]
    # 준공 0, 멸실 0이면 재고는 정확히 −(적정 × 16분기)
    assert seoul['inow'] == -M.REF_Q['서울'] * M.BACKLOG_WINDOW
    # 미래공급 0이면 순부족은 적정 × H − 0 − 재고
    assert seoul['tot'] == M.REF_Q['서울'] * r['H'] - seoul['inow']


def test_등급_경계():
    assert M.grade(1.5) == 'g4' and M.grade(1.4999) == 'g3'
    assert M.grade(1.0) == 'g3' and M.grade(0.9999) == 'g2'
    assert M.grade(0.5) == 'g2' and M.grade(0.4999) == 'g1'
    assert M.grade(0.0) == "g1" and M.grade(-0.0001) == "g0"


def test_순서는_등급_먼저_그다음_순부족():
    rows = [
        {'z': 'A', 'grade': 'g2', 'tot': 100, 'agg': False},
        {'z': 'B', 'grade': 'g3', 'tot': 10, 'agg': False},
        {'z': 'C', 'grade': 'g2', 'tot': 200, 'agg': False},
        {'z': '전국', 'grade': 'g4', 'tot': 999, 'agg': True},
    ]
    assert [x['z'] for x in M.zone_order(rows)] == ['B', 'C', 'A'], '집계는 빠지고 등급이 먼저'


def test_기간_표기():
    assert M.qlabel(M.qidx(2017, 4)) == '17Q4'
    assert M.qlabel(M.qidx(2017, 4), 'y') == '2017'
    assert M.mlabel(2017, 1) == '17.1'


def test_실데이터가_있으면_모든_지역이_나온다():
    """⚠️ 예전엔 `except Exception: return` 이라 data-rest.json 이 깨지거나(JSON 오류·STATS 키 없음)
    읽기 코드가 고장 나도 **통과**했다(2026-09-23 전체 점검). 파일이 없을 때만 건너뛰고(CI 에서는
    conftest 가 건너뜀을 실패로 바꾼다), 그 밖의 오류는 그대로 터지게 한다.
    변이: sido_zones._load_stats 가 읽는 키를 'STATS' → 'STATSX' 로 바꾸면 KeyError 로 빨개진다
          (예전엔 조용히 return 해 초록이었다 — 실제로 바꿔 확인).
    """
    import pytest
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        'data-rest.json')
    if not os.path.exists(path):
        pytest.skip('data-rest.json 없음')
    s = M._load_stats()
    r = M.calc(s)
    got = {z['z'] for z in r['zones']}
    assert got == set(M.ORDER), '빠진 지역: %s' % (set(M.ORDER) - got)
    assert r['H'] > 0
    # ⚠️ 이름 집합과 H만 보면 손상된 데이터가 그대로 통과한다 — 감사에서 세 가지
    # 손상 주입이 전부 PASS했다(2026-08-07). 프로젝트가 핵심 불변식으로 못 박은
    # '전국 = Σ16시도'를 **calc 출력**에 대해서도 본다.
    assert r['missing'] == [], '실데이터에 빠진 지역이 있다: %s' % r['missing']
    assert r['agg_warn'] == [], '집계 항등식이 깨졌다: %s' % r['agg_warn']
    byz = {z['z']: z for z in r['zones']}
    cap = sum(byz[z]['inow'] for z in ('서울', '경기', '인천'))
    assert abs(cap - byz['수도권']['inow']) <= 3, '수도권 ≠ 서울+경기+인천'
    assert abs((byz['전국']['inow'] - byz['수도권']['inow']) - byz['지방']['inow']) <= 3


def test_미분양은_점수에_안_들어간다():
    """미분양은 결과값이라 재고에서 차감하면 부호가 반대고 이중계상된다.
    맥락으로만 싣는지 — 같은 통계를 넣고 빼도 tot가 흔들리지 않아야 한다."""
    cut = (2026 - 2011) * 12 + 6
    z = [0] * cut
    base = _stats({'전국': list(z), '서울': list(z)},
                  {'전국': list(z), '서울': list(z)}, y0=2011, m0=1)
    a = M.calc(base)
    with_un = dict(base)
    with_un['미분양'] = {'dates': ['2026.06'], 'series': {'전국': [9999], '서울': [9999]}}
    b = M.calc(with_un)
    ga = [x for x in a['zones'] if x['z'] == '서울'][0]
    gb = [x for x in b['zones'] if x['z'] == '서울'][0]
    assert ga['tot'] == gb['tot'] and ga['grade'] == gb['grade'], '미분양이 점수를 바꿨다'
    assert gb['unsold'] == 9999 and ga['unsold'] is None


def test_모순_표시는_부족_판정에만_붙는다():
    """공급 여유인데 미분양이 많은 건 모순이 아니라 일관이다(충남). 부족 판정의 경고(uwarn)는 **화면이 'N.N배'로 적는 값**부터 켠다 —
    배수 표기(make_sido_pages.umx)와 경고가 한 함수(SZ.um_times)를 쓴다(전수리뷰 Z1-6).

    재현한 상태: 예전 uwarn 은 반올림 전 원값 1.0 으로 갈라, 미분양이 분기 적정물량의 0.96·0.99995 배인 부족 지역은 카드·경고문
    자리에 '1.0배'로 찍히는데 ⚠ 문단이 없고, 1.0 배인 곳은 같은 '1.0배'에 경고가 붙었다. 0.94 배는 '94%'로 찍히고 경고가 없다.
    변이(실제로 확인): calc 의 uwarn 을 옛 `um >= 1.0`(반올림 전 원값)으로 되돌리면 0.96·ref−1 갈래가 빨개진다. umx 의 '배'/'%'
    갈림을 원값 `v >= 1` 로 바꾸면 표기 대조가 빨개진다.
    픽스처: 합성 서울(부족 판정)에 미분양 ref·ref−1(원값 0.99995 → 저장 1.0)·0.96 ref·0.94 ref 를 차례로 싣는다.
    """
    import make_sido_pages as P
    cut = (2026 - 2011) * 12 + 6
    z = [0] * cut
    s = _stats({'전국': list(z), '서울': list(z)},
               {'전국': list(z), '서울': list(z)}, y0=2011, m0=1)
    ref = M.REF_Q['서울']
    for un, shown, warn in ((ref, '1.0배', True), (ref - 1, '1.0배', True), (0.96 * ref, '1.0배', True),
                            (0.94 * ref, '94%', False)):
        s['미분양'] = {'dates': ['2026.06'], 'series': {'전국': [0], '서울': [un]}}
        row = [x for x in M.calc(s)['zones'] if x['z'] == '서울'][0]
        assert row['grade'] in ('g4', 'g3', 'g2'), row['grade']
        assert P.umx(row['um']) == shown and row['uwarn'] is warn and M.um_times(row['um']) is warn, (un, row['um'], row['uwarn'])


def test_전_기간_None인_지역은_missing으로_빠진다():
    """quarterly()가 비어 있지 않다는 것만으로는 부족하다 — 전 기간 None이어도
    분기 키는 생기므로 그 지역이 준공 0 = 완전 공급절벽으로 1위가 된다."""
    cut = (2026 - 2011) * 12 + 6
    z = [0] * cut
    s = _stats({'전국': list(z), '서울': list(z)},
               {'전국': list(z), '서울': list(z)}, y0=2011, m0=1)
    assert '서울' not in M.calc(s)['missing']
    s['준공']['series']['서울'] = [None] * cut
    r = M.calc(s)
    assert '서울' in r['missing'], '전 기간 None을 못 잡았다'
    assert not [x for x in r['zones'] if x['z'] == '서울']


def _full_stats(per_sido=10000):
    """20개 지역이 전부 있고 전국 = Σ시도가 성립하는 합성 STATS.

    집계 항등식 검사를 시험하려면 애초에 항등식이 성립하는 fixture가 있어야 한다.
    """
    cut = (2026 - 2011) * 12 + 6
    sido = [z for z in M.ORDER if z not in M.AGG]
    cap = ('서울', '경기', '인천')
    def mk(v):
        d = {z: [v] * cut for z in sido}
        d['전국'] = [v * len(sido)] * cut
        d['수도권'] = [v * len(cap)] * cut
        d['지방'] = [v * (len(sido) - len(cap))] * cut
        return d
    return _stats(mk(per_sido), mk(0), regions=tuple(M.ORDER), y0=2011, m0=1)


def test_부분_결측은_집계_항등식_경고로_드러난다():
    """한 지역의 특정 월만 None이면 missing에 안 걸리지만 Σ시도 ≠ 전국이 된다."""
    s = _full_stats()
    assert M.calc(s)['agg_warn'] == [], '정상 fixture에서는 항등식이 성립해야 한다'
    # 허용오차가 |전국|의 0.1%라, 결측분이 그보다 커야 경고가 뜬다.
    # per_sido=10,000이면 3개월 결측 = 30,000 > 6,640(0.1%)이다.
    s['준공']['series']['경기'][-3:] = [None, None, None]
    r = M.calc(s)
    assert r['missing'] == [], '부분 결측은 missing이 아니다'
    assert r['agg_warn'], '집계 항등식 경고가 안 떴다'
    assert any('inow' in w for w in r['agg_warn'])


def test_멸실은_분기의_연도에_맞춘다():
    """최신 1개 연도를 창 전체에 쓰면 창 안의 실측을 버린다."""
    cut = (2026 - 2011) * 12 + 6
    z = [0] * cut
    s = _stats({'전국': list(z), '서울': list(z)},
               {'전국': list(z), '서울': list(z)}, y0=2011, m0=1)
    s['아파트멸실'] = {'dates': ['2023', '2024'],
                    'series': {'전국': [0, 0], '서울': [40000, 0]}}
    by = M.demol_q(s, '서울')
    assert by == {2023: 10000.0, 2024: 0.0}
    assert M.demol_of(by, 2023) == 10000.0, '그 해 값을 써야 한다'
    assert M.demol_of(by, 2026) == 0.0, '창 밖은 가장 가까운 해로 채운다'
    row = [x for x in M.calc(s)['zones'] if x['z'] == '서울'][0]
    # 창 2022Q3~2026Q2 = 16분기: 2022(2) 2023(4) 2024(4) 2025(4) 2026(2).
    # 2022는 가장 가까운 2023 값(10,000), 2025·2026은 2024 값(0)으로 채운다.
    # → 2×10,000 + 4×10,000 = 60,000이 재고에서 빠진다.
    assert row['inow'] == -M.REF_Q['서울'] * M.BACKLOG_WINDOW - 60000


# ---------------------------------------------------------------------------
# 창 너머 신호 — 최근 12개월 인허가 vs 적정연간 (2026-08-11)
# ---------------------------------------------------------------------------

def test_permit_trail12_handles_yearly_reset():
    """인허가는 '연내 누계'라 1월마다 리셋된다. 최근 12개월 = 누계를 월별로 푼 값(permit_monthly)의 12개월 합이다.
    그냥 합산하면 이중계상으로 수십만이 나온다(실제로 그렇게 계산했다가 잡은 전례, 2026-08-11).

    픽스처: 2025.01~2026.06 월별 누계(매달 10호씩 쌓이고 1월에 리셋). 최근 12개월(2025.07~2026.06) = 120.
    전수 리뷰 #11 로 함수가 permit_monthly 위에서 다시 쓰였다 — 예전 픽스처는 세 달(06·12·06)만 둔 성긴 계열이었다.
    변이: 월 값을 누계 그대로 더하면(이중계상) 빨개진다.
    """
    dates = ['%d.%02d' % (y, m) for y in (2025, 2026) for m in range(1, 13)][:18]
    cum = [10.0 * int(d[5:]) for d in dates]
    stats = {'인허가': {'dates': dates, 'series': {'서울': cum}}}
    v, ym = M.permit_trail12(stats, '서울')
    assert v == 120 and ym == '2026.06'


def test_permit_trail12_refuses_partial_data():
    """작년 조각이 없으면 반쪽 계산으로 오탐을 내지 말고 접는다."""
    stats = {'인허가': {'dates': ['2026.06'], 'series': {'서울': [30]}}}
    assert M.permit_trail12(stats, '서울') == (None, None)


def test_pwarn_threshold_avoids_knife_edge():
    """문턱 0.95 — 수도권이 100% 언저리에 있어(실측), 1.0으로 자르면 매달 켜졌다
    꺼졌다 한다. 깜빡이는 경고는 무시된다.

    ⚠️ 이 테스트는 원래 `assert M.permit_trail12`(함수 객체 → 항상 참)여서
    아무것도 검사하지 않았다(2026-08-15 리뷰). 그 뒤에도 상수만 다시 읽어서, calc() 안의
    `sig['pbr'] < PWARN_CUT` 를 `< 1.0` 으로 바꿔도 초록이었다(2026-09-23 전체 점검).
    이제 **calc 출력**으로 본다.

    변이: calc 의 pwarn 식을 `sig['pbr'] < 1.0` 으로 바꾸면 수도권(0.968)이 켜져 빨개진다.
          split_text 의 thin 을 `< 1.0` 으로 바꿔도 빨개진다(둘 다 실제로 바꿔 확인).
    픽스처: 2026-09 실데이터의 두 경계 지역 — 수도권 pbr 0.968(경고 없음), 인천 0.941(경고).
    """
    assert M.PWARN_CUT == 0.95
    edge = _edge_row('수도권', k=0.968)
    assert abs(edge['pbr'] - 0.968) < 1e-9, '픽스처가 의도한 신호를 못 만들었다: %s' % edge['pbr']
    assert edge['pwarn'] is False, '100%% 언저리(0.968)에서 경고가 켜졌다 — 문턱이 1.0으로 돌아갔다'
    thin = _edge_row('인천', k=0.941)
    assert abs(thin['pbr'] - 0.941) < 1e-9
    assert thin['pwarn'] is True, '문턱 아래(0.941)인데 경고가 꺼졌다'


def test_pwarn_fires_on_live_data_where_expected():
    """실데이터의 인허가 신호(pbr): 실린 곳마다 온전한 수이고(유한한 0 이상, 단위 사고 막이 PBR_SANE 미만 — 24개월 인허가 평균 ×
    착공 전환율 ÷ 1년 적정물량), 빈 곳은 배치 기록 ⚠️ 줄(batch_notes.permit_gaps)이 그대로 알린다. 생성기 계약대로 빈 곳 자체로는
    게이트를 막지 않는다(그 지역 리포트의 '… 너머' 칸만 빠진다 — test_zone_lights).

    ⚠️ 지역 사이 **순서**는 단정하지 않는다(전수리뷰 T3-9). 예전엔 '경남·대구·서울 < 대전·충남'을 배포 게이트에 박아 두었는데,
       pbr 은 시장값이라 원천이 깨끗해도 순서가 바뀐다 — 같은 코드로 달마다 잘라 재면 165개월 중 77개월이 뒤집혔고(충남은
       2026.01 1.62 → 08 1.29 로 내려가는 중), 주석에 적힌 변이(permit_monthly 가 누계를 풀지 않음)는 순서를 보존해 잡지도
       못했다. 계열 오염은 감시·게이트의 시도합=전국 검사(check_freshness.check_sido_sum)가 맡는다.
    ⚠️ 위쪽 한계도 시장값이 닿는 자리에 두지 않는다. 한때 둔 '5 미만'은 세종이 지금 적정물량·전환율로 2013~2017년 인허가를
       다시 받으면 4.6~6.9(24개월 창 최고 8.8, 2014.08)가 되는 값이라, 세종 인허가가 지금의 약 2.6배로 늘면 그날부터 게이트가
       데이터 커밋을 막는다(전수리뷰 G2b 재검토). PBR_SANE(20)은 그 역대 최고의 두 배를 넘는 단위 사고 막이다(백분율로 저장하는
       ×100 같은 사고). 누계를 풀지 않는 변이(약 6.5배)는 이 시험이 아니라 test_split_permit 의 합성 픽스처
       (test_permit_is_de_cumulated_before_use)와 저장값 = 산식 대조(test_stored_split_matches_the_function)가 맡는다.
    ⚠️ 전국·수도권·부산처럼 경고 컷(PWARN_CUT 0.95) 언저리 지역의 경고 여부도 단정하지 않는다(2026-08-15 리뷰) — 시장이
       정상적으로 움직인 날 배치 전체가 커밋을 못 하게 된다.
    변이(실제로 확인): permit_signal 이 pbr 을 백분율(×100)로 돌려주게 바꿔 ADV.sido 를 다시 구우면(update_adv_data --seed-sido)
          세종 196 등이 PBR_SANE 을 넘어 빨개진다. ⚠️ 이 시험은 **저장된** ADV.sido 를 읽으므로 코드만 바꿔서는 안 빨개지고 다시
          구운 뒤에 걸린다. permit_gaps 가 빈 곳을 빠뜨리면(조건을 `is None and False` 로) 합성 갈래가 빨개진다. 저장된 세종 pbr 을
          6.89(2013년 모양)로 둔 사본에서 예전 '5 미만' 단정은 빨갛고 이 시험은 초록이다.
    픽스처: 저장소 data.js 의 ADV.sido. 값이 빈 지역이 없으면 그 사본에서 한 곳을 비운 합성 행으로 빈 갈래도 본다.
    """
    import math
    import copy
    import io, json, re, os
    import batch_notes as N
    root = os.path.join(os.path.dirname(__file__), '..', '..')
    src = io.open(os.path.join(root, 'data.js'), encoding='utf-8').read()
    adv = AIO.adv_of(src)
    zones = adv['sido']['zones']
    have = [z for z in zones if z.get('pbr') is not None]
    assert have or N.permit_gaps(adv) == [z['z'] for z in zones], '인허가 신호가 하나도 없는데 배치 기록이 알리지 않는다'
    PBR_SANE = 20
    bad = [(z['z'], z['pbr']) for z in have
           if not (isinstance(z['pbr'], (int, float)) and math.isfinite(z['pbr']) and 0 <= z['pbr'] < PBR_SANE)]
    assert not bad, '인허가 신호가 온전한 수가 아니다(0 이상 %d 미만) — 단위·자릿수가 바뀌었다: %s' % (PBR_SANE, bad)
    gaps = [z['z'] for z in zones if z.get('pbr') is None]
    if not gaps:                      # 빈 갈래를 늘 지나게 — 실데이터 사본에서 한 곳을 비운다
        adv = copy.deepcopy(adv)
        adv['sido']['zones'][-1]['pbr'] = None
        gaps = [adv['sido']['zones'][-1]['z']]
    assert N.permit_gaps(adv) == gaps, '빈 인허가 신호를 배치 기록이 빠뜨렸다'

    # ⚠️ 전국·수도권·부산은 **일부러 경고 여부를 단정하지 않는다.** 실측 pmr이 전국 0.853,
    # 부산 0.925, 수도권 1.000으로 컷(0.95)에서 0.03~0.10밖에 안 떨어져 있다.
    # 값이 실려 있고 범위가 온전한지만 확인한다(2026-08-15 리뷰).
    by = {z['z']: z for z in zones}
    for z in ('전국', '수도권', '부산'):
        assert isinstance(by[z]['pmr'], float) and 0 < by[z]['pmr'] < 5, z


def test_table_footer_shows_unsold_and_permits_everywhere():
    """표 하단 참고 2행(2026-08-11 사용자, 텍스트 줄→표 행으로 승격) — 배지(경고)와
    달리 전 지역에 항상 붙는다. 표만 보고 떠나는 사람이 함께 봐야 할 값이라서다.
    스크롤 기본값이 맨 아래라 이 두 행이 첫 화면에 들어온다."""
    import io, os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
    import make_sido_pages as M
    root = os.path.join(os.path.dirname(__file__), '..', '..')
    for z in ('서울', '대전', '충남'):     # 배지가 뜨는 곳과 안 뜨는 곳 모두
        h = io.open(os.path.join(root, 'zone', z, 'index.html'), encoding='utf-8').read()
        assert '<tfoot><tr class="zref" data-ref="un"><td><button' in h, z
        assert '<tr class="zref" data-ref="pm"><td><button' in h, z
        assert '>미분양<' in h and '>인허가 1년<' in h, z
        assert 'id="zrefnote"' in h, '%s: 참고 행 탭 안내 자리가 없다' % z
        # 표 동작 스크립트는 20장이 같아 /zone/zone.js로 뺐다(인라인 20벌 → 1벌).
        # 페이지는 링크만 갖고, 실제 동작은 그 파일에 있어야 한다.
        assert 'src="/zone/zone.js?v=' in h and 'defer' in h, \
            '%s: 공유 스크립트를 안 부른다' % z
        # 해시 쿼리가 있어야 문구만 고친 회차에도 HTML이 바뀌어 lastmod가 움직이고,
        # cache-first 캐시도 갈린다(2026-08-15 리뷰). 손으로 떼면 둘 다 깨진다.
        assert M.zone_js_src() in h, '%s: 스크립트 URL 해시가 현재 내용과 다르다' % z
    js = io.open(os.path.join(root, 'zone', 'zone.js'), encoding='utf-8').read()
    assert 'scrollTop=e.scrollHeight' in js, '표 기본 화면이 맨 아래가 아니다'
    # 탭 안내(2026-08-11 사용자) — 모바일엔 호버가 없어 행을 누르면 설명이 열린다
    assert 'ZREFNOTE' in js, '참고 행 탭 안내가 없다'


def test_home_table_has_both_reference_rows():
    """홈 표 tfoot도 같은 2행(미분양+인허가 1년)이어야 한다 — 지역 페이지와 홈이
    다른 참고 값을 보여주면 사용자가 둘 중 하나를 오독한다. 탭 안내·기본 스크롤
    맨 아래(2026-08-11 사용자)도 함께 잠근다."""
    import io, os
    root = os.path.join(os.path.dirname(__file__), '..', '..')
    src = HS.home_source()
    assert src.count('<tr class="tb-un" data-ref=') == 2, 'tfoot 참고 행은 정확히 2개'
    assert "refBtn('인허가 1년')" in src and "refBtn('미분양')" in src
    assert 'pm[z.z]=z.pm12' in src, '인허가 값이 TB_BCACHE에 실리지 않았다'
    assert 'TB_REFNOTE' in src and 'id="tb-refnote"' in src, '참고 행 탭 안내가 없다'
    assert 'sc.scrollTop=sc.scrollHeight' in src, '표 모드 기본 화면이 맨 아래가 아니다'
    assert "querySelector('#tb-main tbody tr.now')" in src, \
        '굵은 줄 클램프가 없다 — 월 모드(미래 36행)에서 현재가 시야 밖으로 나간다'


def test_refnote_copy_is_identical_on_home_and_zone():
    """참고 행 안내 문구는 make_sido_pages.REFNOTE가 정본이고 홈은 거울이다.
    홈이 정적 파일이라 생성기가 주입할 수 없어, 등급 JS 미러처럼 테스트로 묶는다 —
    한쪽만 고치면 같은 표의 같은 줄이 두 화면에서 다른 말을 하게 된다."""
    import io, json, os, re, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
    import make_sido_pages as M
    root = os.path.join(os.path.dirname(__file__), '..', '..')

    src = HS.home_source()
    body = re.search(r'var TB_REFNOTE=\{(.*?)\n\};', src, re.S).group(1)
    home = dict(re.findall(r"(\w+):'((?:[^'\\]|\\.)*)'", body))
    assert set(home) == set(M.REFNOTE), '홈과 정본의 항목이 다르다: %s' % sorted(home)
    for k in M.REFNOTE:
        assert home[k] == M.REFNOTE[k], '%s 문구가 갈렸다\n홈  : %s\n정본: %s' % (
            k, home[k], M.REFNOTE[k])

    # 지역 쪽은 정본을 JSON으로 실어 나른다 — 옮겨 적기 자체가 없어야 한다.
    # 20장이 같은 코드라 /zone/zone.js 하나로 뺐고, 구운 문구도 그 파일에 있다.
    js = io.open(os.path.join(root, 'zone', 'zone.js'), encoding='utf-8').read()
    baked = json.loads(re.search(r'var ZREFNOTE=(\{.*?\});', js, re.S).group(1))
    assert baked == M.REFNOTE, '지역 스크립트에 구운 문구가 정본과 다르다'


def test_unsold_ratio_reads_the_same_everywhere():
    """같은 미분양 배수가 카드와 표에서 다르게 보이면 안 된다(2026-08-12 리뷰:
    0.38배 / 0.4배). 1 미만은 둘째 자리까지 — 0.01배를 '0.0배'로 뭉개면 0과
    구별이 안 된다.

    페이지 대조는 미분양 배수가 있는 **모든** 시도 리포트에서 카드·표의 표기를 '배'·'%'·'1% 미만' 모두로 모아, 각각 하나 이상
    잡혔는지와 umx(um) 하나로 같은지를 본다. 예전엔 '배' 표기만 잡아 1 미만(% 표기) 지역에서 아무것도 못 모으고 늘 참이었다
    — 원래 사고(0.38배 / 0.4배)가 바로 1 미만 구간의 일이다(전수리뷰 #102). 대상 지역은 데이터(ADV.sido 의 um)에서 고른다.
    변이(실제로 확인): make_sido_pages 표 칸을 `umx(um) if um >= 1 else '%.2f배' % um` 으로 바꾸면 1 미만 지역(2026-09 전국
    71% 등 — 표가 0.71배로 갈린다)에서 빨개진다. 글 묶음 빼기를 지우고 묶음에 '분기 적정물량의 43%' 제목을 넣으면 빨개진다.
    픽스처: 배치가 구운 zone/<지역>/index.html 과 저장소 data.js 의 ADV.sido(um 이 1 이상·미만인 지역이 섞인 현재 상태)."""
    import io, os, re, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
    import make_sido_pages as M
    # 2026-09-15 점검후속 ⑤: 1 미만은 퍼센트로 쓴다('0.05배'는 읽기 어렵다).
    assert M.umx(0.384) == '38%' and M.umx(0.01) == '1%' and M.umx(0.004) == '1% 미만'
    assert M.umx(2.44) == '2.4배' and M.umx(1.0) == '1.0배'
    # 경계: 첫째 자리로 1.0이 되는 값은 1.0배로 — 0.996이 '1.00배'로 나와
    # 1.0의 '1.0배'와 자릿수가 갈리면 안 된다(2026-08-13 리뷰).
    assert M.umx(0.996) == '1.0배' and M.umx(0.95) == '95%'

    root = os.path.join(os.path.dirname(__file__), '..', '..')
    V = r'(\d+(?:\.\d+)?배|1% 미만|\d+%)'
    adv, _ = M.load()
    zs = [z for z in adv['sido']['zones'] if z.get('um') is not None and z.get('unsold') is not None]
    assert zs, '미분양 배수가 있는 지역이 없다 — 대조할 페이지가 없다'
    for z in zs:
        h = io.open(os.path.join(root, 'zone', z['z'], 'index.html'), encoding='utf-8').read()
        # '이 지역 글' 묶음(ZONE_POSTS 표식 사이)은 원고 제목이라 대조에서 뺀다 — 제목의 '…적정물량의 43%'가
        # 카드 표기로 잡혀 게이트가 빨개졌다(2026-12-02 부산).
        h = re.sub(r'<!--ZONE_POSTS_START-->.*?<!--ZONE_POSTS_END-->', '', h, flags=re.S)
        card = set(re.findall(r"분기 적정물량(?:\([\d,]+세대\))?의 " + V, h))   # 단위 세대(백로그 36-2)
        table = set(re.findall(r'data-ref="un">.*?</td><td>[\d,]+</td><td>' + V, h))
        assert card and table, '%s: 카드(%s)·표(%s)에서 미분양 배수 표기를 못 찾았다' % (z['z'], card, table)
        assert card == table == {M.umx(z['um'])}, '%s: 같은 배수가 여러 표기로 보인다 카드 %s · 표 %s · 정본 %s' % (
            z['z'], sorted(card), sorted(table), M.umx(z['um']))


def test_reference_rows_are_keyboard_reachable():
    """클릭 전용이면 키보드 사용자는 설명에 닿을 길이 없다(2026-08-12 리뷰).
    라벨이 진짜 <button>이라야 Tab 도달·Enter/Space 실행을 브라우저가 해준다."""
    import io, os
    root = os.path.join(os.path.dirname(__file__), '..', '..')
    src = HS.home_source()
    assert 'aria-controls="tb-refnote"' in src and 'class="rbtn"' in src
    assert 'aria-live="polite"' in src, '열린 설명이 읽히지 않는다'
    assert 'tbRefSync' in src, 'aria-expanded가 상태를 따라가지 않는다'
    # 열릴 때 nearest 스크롤 — 탭한 행이 화면 맨 밑이면 설명이 폴드 아래
    # 열려 아무 일도 없는 것처럼 보인다(2026-08-13 리뷰, 모바일).
    assert 'scrollIntoView' in src, '열린 설명이 시야 밖에 남을 수 있다'
    for z in ('서울', '세종'):
        h = io.open(os.path.join(root, 'zone', z, 'index.html'), encoding='utf-8').read()
        assert h.count('<button type="button" class="rbtn"') == 2, z
        assert 'aria-controls="zrefnote"' in h and 'aria-live="polite"' in h, z
    # 스크롤 동작은 공유 스크립트로 옮겼다(홈은 정적 파일이라 위처럼 본문에 남는다).
    zjs = io.open(os.path.join(root, 'zone', 'zone.js'), encoding='utf-8').read()
    assert 'scrollIntoView' in zjs, '지역: 열린 설명이 시야 밖에 남을 수 있다'


def test_home_css_avoids_reviewed_regressions():
    """2026-08-12 리뷰 4건 재발 방지 — CSS 쪽 세 가지를 문자열로 잠근다.
    ① tfoot 두 행이 모두 bottom:0이면 sticky가 같은 자리에 포개진다,
    ② 표 밖 모드에서 참고 설명(#tb-refnote)이 남는다,
    ③ 2px 구분선이 행 사이에도 그어져 참고 블록이 안 묶인다."""
    import io, os
    root = os.path.join(os.path.dirname(__file__), '..', '..')
    css = io.open(os.path.join(root, 'app.css'), encoding='utf-8').read()
    assert '#tb-main tfoot tr:first-child td' in css, 'tfoot 첫 행 띄우기(스택)가 없다'
    assert '#sec-score:not(.vm-table) #tb-refnote' in css, \
        '지도·그래프 모드에서 참고 설명이 숨지 않는다'
    stuck = [l for l in css.splitlines()
             if '#tb-main tfoot td' in l and 'border-top:2px' in l]
    assert not stuck, '2px 구분선이 tfoot 전체에 걸려 있다(첫 행 한정이어야 한다)'


def test_grade_never_bends_to_unsold():
    """등급은 미분양으로 깎지 않는다(2026-08-15 마케팅 요청 #3 검토 결론).

    미분양은 이미 벌어진 하락의 흉터다 — 17시도 × 20년 패널에서 **이전** 12개월
    가격변동과는 r=-0.31인데 **이후** 12개월과는 r=-0.07, 24개월에선 +0.07로
    부호가 뒤집힌다. 3년 앞 공급을 재는 등급에 섞으면 지나간 가격을 미래 판정에
    넣는 것이다. 어긋남은 uwarn으로 드러낼 뿐 순위는 건드리지 않는다.

    말로만 정해두면 다음 사람이 되돌린다 — 미분양을 흔들어도 등급이 안 변하는지
    실제로 계산해서 잠근다.
    """
    import copy, io as _io, json, re
    root = os.path.join(os.path.dirname(__file__), '..', '..')
    src = _io.open(os.path.join(root, 'data.js'), encoding='utf-8').read()
    stats = AIO.stats_of(src)
    calc = M.calc(stats)
    base = {z['z']: (z['grade'], z['ratio']) for z in calc['zones']}

    st2 = copy.deepcopy(stats)
    D = st2.get('미분양')
    assert D, '미분양 계열이 없다 — 이 테스트가 무의미해졌다'
    for r, v in D['series'].items():           # 미분양을 10배로 부풀린다
        D['series'][r] = [None if x is None else x * 10 for x in v]

    calc2 = M.calc(st2)
    after = {z['z']: (z['grade'], z['ratio']) for z in calc2['zones']}
    assert after == base, '미분양이 등급·순부족비를 움직였다 — 순위 산식에 샜다'

    # 반대로 표시용 값은 따라 움직여야 한다(계산이 실제로 돌았다는 증거).
    um0 = {z['z']: z['um'] for z in calc['zones'] if z['um'] is not None}
    um1 = {z['z']: z['um'] for z in calc2['zones'] if z['um'] is not None}
    assert um0 and um1 and any(um1[k] > um0[k] for k in um0), \
        '미분양을 10배로 했는데 um이 그대로다 — 테스트가 헛돌고 있다'


def test_label_ladder_stays_one_notch_up_without_moving_the_cuts():
    """2026-08-15 PM 결정 — 라벨은 한 칸 올리되 컷은 그대로.

    사용자 지적("전국·수도권·지방이 상세는 벌건데 '다소 부족'")의 해법으로 컷을
    0.55로 내리는 안이 있었으나, 그걸 정당화할 근거가 "집계 3곳을 올리고 싶어서"
    뿐이었다. 컷은 가격 실측(밴드별 이후 16분기 실질 상승률: 0.5~1.0 +2.58% vs
    1.0+ +10.22%)에 묶여 있고 그 4배 차이는 실제 정보다. 결함은 컷이 아니라
    이름이었다 — 0.60은 3년 적정물량의 60%가 순부족인데 '심하진 않습니다'라고
    불렀다.

    둘은 한 몸으로 움직이기 쉽다("정리" 커밋이 라벨을 되돌리거나, 다음 사람이
    라벨에 맞춰 컷을 옮기거나). 양쪽을 같이 잠근다. 사다리 밖 이름은 판정 보류(NO_GRADE_KEY) 하나다
    (2026-12-11 — GRADE_LABS 에서 그 줄을 빼면 사다리 밖 단정이 빨개지는 것을 실제로 빼서 확인).

    요구가 실제로 충족되는지는 결정 당시 집계 3곳의 순부족비(0.58~0.62)가 calc 를 거쳐 '부족'으로
    읽히는지로 본다. ⚠️ 실데이터 ADV.sido 의 등급은 단정하지 않는다(2026-09-26 데이터 감사 #6). 예전엔
    저장소 data.js 의 집계 3곳이 g2 이상인지 봤는데, 집계가 컷 0.5 아래로 정직하게 내려간 날(2024Q2 전국
    0.473 이 실제로 그랬다) 게이트가 그 판정과 그날의 모든 데이터 커밋을 막는다. 배포 게이트에 실데이터
    값을 단정하지 않는다(test_cycle_payload 의 규칙).

    변이: grade() 의 `if ratio >= c[2]: return 'g2'` 를 `c[1]` 로 바꾸면 0.60 이 '균형'으로 읽혀 빨개진다
          (실제로 바꿔 확인 — 컷·라벨 두 잠금은 초록인 채로). 라벨 g2 를 '다소 부족'으로 되돌리면 잠금이 빨개진다.
    픽스처: 2026-08-15 결정 때의 모양 — 전국 0.60·수도권 0.58·지방 0.62(_edge_stats: 재고 0, 순부족비 =
            1 − k×CONV), 그리고 컷 0.5 바로 위·아래 0.51·0.49(정확히 0.5 는 부동소수 오차로 양쪽에 걸칠 수
            있어 피한다).
    """
    assert M.GRADE_CUTS == (1.5, 1.0, 0.5, 0.0), \
        '컷이 움직였다 — 가격 실측 근거를 대체할 새 근거가 문서에 있는지 확인할 것'
    assert {k: M.GRADE_LABS[k] for k in M.GRADE_KEYS} == {'g4': '심각한 부족', 'g3': '매우 부족', 'g2': '부족',
                                                          'g1': '균형', 'g0': '공급 여유'}, '라벨 사다리가 되돌아갔다'
    assert set(M.GRADE_LABS) - set(M.GRADE_KEYS) == {M.NO_GRADE_KEY}, '사다리 밖 이름은 판정 보류 하나다(2026-12-11)'

    for z, ratio, lab in (('전국', 0.60, '부족'), ('수도권', 0.58, '부족'), ('지방', 0.62, '부족'),
                          ('수도권', 0.51, '부족'), ('수도권', 0.49, '균형')):
        row = _edge_row(z, k=(1 - ratio) / M.CONV)
        assert abs(row['ratio'] - ratio) < 1e-4, (z, ratio, row['ratio'])
        assert M.GRADE_LABS[row['grade']] == lab, \
            '%s 순부족비 %.2f 가 %s 로 읽힌다(%s 여야 한다)' % (z, ratio, M.GRADE_LABS[row['grade']], lab)


# ---------------------------------------------------------------------------
# 전체 점검 시험 보강(2026-09-23) — calc() 의 경계 동작을 합성 픽스처로 잠근다.
# 모양: 2011.01~2026.06 월별(L = S = 2026Q2). 지역 z 의 과거 16분기 준공은 적정과 같아
# 재고(inow)가 0이고, 착공은 월 k × 적정/3 으로 평평해 미래공급 = H × k × 적정 × CONV,
# 순부족비 = 1 − k × CONV 가 된다. 인허가는 월 p = pmul × 적정/3 을 연내 누계로 싣는다
# (저장소와 같은 '호 (연내 누계)' 모양). 이러면 착공 전환율 = k/pmul 이라
# 3년 너머 신호 pbr = 12p × (k/pmul) ÷ (4 × 적정) = k, 12개월 원값 pmr = pmul 이다.
# ---------------------------------------------------------------------------
_EDGE_CUT = (2026 - 2011) * 12 + 6


def _edge_stats(z, k, pmul=1.0, start_cut=_EDGE_CUT, unsold=None):
    ref = M.REF_Q[z]
    dates = _months(2011, 1, _EDGE_CUT)
    done = [ref / 3.0] * _EDGE_CUT
    start = [k * ref / 3.0] * start_cut
    p = pmul * ref / 3.0
    cum = [p * int(d[5:7]) for d in dates]
    regs = ('전국', z) if z != '전국' else ('전국',)
    s = {'준공': {'dates': dates, 'series': {r: list(done) for r in regs}},
         '착공': {'dates': dates[:start_cut], 'series': {r: list(start) for r in regs}},
         '인허가': {'dates': dates, 'series': {r: list(cum) for r in regs}}}
    if unsold is not None:
        s['미분양'] = {'dates': unsold[0], 'series': {r: list(unsold[1]) for r in regs}}
    return s


def _edge_row(z, k, **kw):
    r = M.calc(_edge_stats(z, k, **kw))
    return [x for x in r['zones'] if x['z'] == z][0]


def test_미래_시야는_착공_끝에서_유도한다():
    """착공표가 준공표보다 한 분기 늦게 도착한 회차(2026-08-07 '착공만 늦게 도착' 사고)에는
    H = S + 12 − L = 11 이어야 한다. 이 값을 보고 make_sido_pages 가 ABORT 한다.

    변이: calc 의 `H = S + LEAD_Q - L` 을 `H = LEAD_Q` 로 바꾸면 H 가 12로 나와 빨개진다
          (실제로 바꿔 확인). H 를 12로 박으면 착공이 없는 분기(2026Q2 착공 → 2029Q2)까지
          미래공급 0으로 세어 부족이 부풀고, ABORT 게이트도 영영 안 걸린다.
    픽스처: 준공은 2026.06(L=2026Q2)까지, 착공은 2026.03(S=2026Q1)까지만 들어온 상태.
    """
    z = '서울'
    ref = M.REF_Q[z]
    r = M.calc(_edge_stats(z, k=0.5, start_cut=_EDGE_CUT - 3))
    assert (r['L'], r['S']) == ('2026Q2', '2026Q1')
    assert r['H'] == M.LEAD_Q - 1 == 11, r['H']
    row = [x for x in r['zones'] if x['z'] == z][0]
    assert row['need'] == ref * 11
    assert row['fut'] == round(11 * 0.5 * ref * M.CONV)


def test_창_너머_얇음과_경고는_같은_문턱을_쓴다():
    """리포트 세 번째 줄의 강조(split_text 의 thin)와 홈·허브의 pwarn 은 같은 것(24개월 인허가
    환산이 적정물량에 못 미침)을 잰다. 다른 문턱을 쓰면 한 화면에서 강조는 없는데 경고는 켜진다.
    CLAUDE.md '같은 대상을 재는 코드는 같은 상수를 쓰고 일치를 시험으로 고정한다'.

    변이: split_text 의 `thin = sig['pbr'] < PWARN_CUT` 를 `< 1.0` 으로 바꾸면 0.968 에서
          thin 만 켜져 빨개지고, calc 의 pwarn 식만 `< 1.0` 으로 바꿔도 빨개진다(둘 다 확인).
    픽스처: 문턱 양옆의 실측값 — 수도권 0.968, 인천 0.941(2026-09), 그리고 한참 위·아래.
    """
    for z, k in (('수도권', 0.968), ('인천', 0.941), ('경기', 1.26), ('대구', 0.226)):
        row = _edge_row(z, k=k)
        thin = row['split']['ref'][3]
        assert thin == row['pwarn'] == (k < 0.95), (z, k, thin, row['pwarn'])


def test_pwarn_compares_the_printed_percent():
    """'못 미칩니다' 강조(split_text 의 thin)와 홈·허브 경고(pwarn)는 화면에 찍는 퍼센트 정수로 문턱(95%)과 견준다(전수리뷰
    B3). 원값으로 견주면 0.9496 은 '적정물량의 95%' 인데 '못 미칩니다'가 붙고 0.9504 는 같은 '95%' 인데 안 붙었다.

    변이(실제로 확인): pbr_thin 을 옛 `pbr < PWARN_CUT` 로 되돌리면 0.9496 에서 thin·pwarn 이 켜져 빨개진다.
    픽스처: 문턱 경계 양옆의 신호 0.9496·0.9504(둘 다 '95%'), 그리고 한 칸 아래 0.944('94%') — _edge_row 로 calc 를 돈다.
    """
    for k, pct, want in ((0.9496, 95, False), (0.9504, 95, False), (0.944, 94, True)):
        row = _edge_row('인천', k=k)
        lab, l3, dec, thin = row['split']['ref']
        assert '적정물량의 %d%%' % pct in l3, (k, l3)
        assert thin is want and row['pwarn'] is want, (k, l3, thin, row['pwarn'])


def test_permit_window_words_follow_the_window_constants(monkeypatch):
    """리포트 셋째 줄의 '최근 2년'·'최근 1년'은 창 상수(PERMIT_WIN 24·PDEC_WIN 12)에서 나온다(전수리뷰 B7 — 손으로 적혀
    있어 창을 바꿔도 문장이 따라오지 않았다).

    변이(실제로 확인): split_text 의 win_years(PERMIT_WIN) 을 옛 '2년' 리터럴로 되돌리면 36개월 창에서 빨개진다.
    픽스처: 지금 창(24·12)과 바꾼 창(36·6)에서 같은 신호로 split_text 를 부른다.
    """
    sig = {'pbr': 1.2, 'pdec': 0.25}
    ref = M.split_text(0, 10, 10, 1, sig, False)['ref']
    assert ref[1].startswith('최근 2년 인허가') and ref[2].startswith('최근 1년 인허가'), ref
    monkeypatch.setattr(M, 'PERMIT_WIN', 36)
    monkeypatch.setattr(M, 'PDEC_WIN', 6)
    ref = M.split_text(0, 10, 10, 1, sig, False)['ref']
    assert ref[1].startswith('최근 3년 인허가') and ref[2].startswith('최근 0.5년 인허가'), ref


def test_모순_표시는_g2_부족에도_붙고_균형_여유에는_안_붙는다():
    """uwarn 은 판정이 '부족' 쪽(g2 이상)인데 미분양이 분기 적정물량 이상일 때만 켠다.
    기존 시험은 g4 픽스처 하나라 g2 를 빼도(`in ('g4', 'g3')`) 초록이었다.

    변이: uwarn 조건에서 'g2' 를 빼면 지방이 꺼져 빨개지고, 'g1'·'g0' 을 넣으면 경기·충남이
          켜져 빨개진다(각각 확인).
    픽스처: 2026-09 실데이터의 두 모양 — 지방 g2·미분양 1.082배(표시), 충남 g0·2.541배(미표시).
            g1 은 실데이터에 미분양 1배 이상인 곳이 없어 경기(g1)에 2.0배를 얹어 만든다.
    """
    def row(z, k, um):
        ref = M.REF_Q[z]
        return _edge_row(z, k=k, unsold=(['2026.06'], [um * ref]))
    g2 = row('지방', 0.3 / M.CONV, 1.082)          # 순부족비 0.7
    assert g2['grade'] == 'g2' and g2['um'] == 1.082
    assert g2['uwarn'] is True, 'g2 부족 + 미분양 1배 이상인데 모순 표시가 없다'
    g1 = row('경기', 0.8 / M.CONV, 2.0)            # 순부족비 0.2
    assert g1['grade'] == 'g1' and g1['uwarn'] is False
    g0 = row('충남', 1.2 / M.CONV, 2.541)          # 순부족비 −0.2
    assert g0['grade'] == 'g0' and g0['uwarn'] is False


def test_최신_미분양은_아직_안_나온_달을_건너뛴다():
    """미분양 표는 다음 달 칸이 먼저 생기고 값(None)이 뒤에 채워진다. 마지막 칸만 보면 그 지역의
    미분양이 통째로 사라진다(표시·모순 표시·기준월 전부).

    변이: unsold_latest 의 `if ser[i] is not None` 을 지워 마지막 칸을 그대로 돌려주면
          unsold 가 None 이 되어 빨개진다(확인).
    픽스처: 2026.06까지 발표, 2026.07 칸은 비어 있는 상태.
    """
    z = '대구'
    r = M.calc(_edge_stats(z, k=0.5, unsold=(['2026.05', '2026.06', '2026.07'], [9000, 8700, None])))
    row = [x for x in r['zones'] if x['z'] == z][0]
    assert row['unsold'] == 8700
    assert r['unsold_prd'] == '2026.06'
    assert M.unsold_latest({'미분양': {'dates': ['2026.06', '2026.07'],
                                       'series': {z: [8700, None]}}}, z) == (8700, '2026.06')


def test_미분양_기준월은_지역_순서가_아니라_전_지역_최신_달이다():
    """리포트의 '기준 · 분기 적정물량' 날짜(calc['unsold_prd'])는 ORDER 의 마지막 지역(제주) 것이 아니라
    전 지역에서 값이 있는 가장 최신 달이어야 한다. 원천(KOSIS)이 시도 행을 채우는 회차에 제주 행만
    늦으면, 예전 코드는 그 지역 값으로 기준월을 덮어 모든 리포트의 날짜를 한 달 뒤로 밀어 놓았고,
    감시(check_freshness)는 같은 값(ADV.sido.unsold_prd)과 견주므로 그 스테일을 잡지 못했다(백로그 59).

    변이(실제로 확인): 대입 조건을 옛 `if un_p: un_prd = un_p` 로 되돌리면 제주(ORDER 마지막)의
          2026.06 이 남아 빨개진다.
    픽스처: 원천이 지역별로 도착 시점이 다른 회차 — 서울은 2026.07 까지, 제주는 2026.06 까지 값이 있다.
            제주는 ORDER 의 마지막 지역이라 예전 코드에서 그 값이 최종 기준월이 됐다.
    """
    st = _edge_stats('서울', k=0.9)
    for k in ('준공', '착공', '인허가'):
        st[k]['series']['제주'] = list(st[k]['series']['서울'])   # 제주를 결측 목록에서 빼고 ORDER 끝에 둔다
    st['미분양'] = {'dates': ['2026.06', '2026.07'],
                   'series': {'전국': [1000, None], '서울': [900, 950], '제주': [700, None]}}
    r = M.calc(st)
    assert r['unsold_prd'] == '2026.07', r['unsold_prd']


def test_인허가_두_창은_계열_전체의_마지막_달에서_끝난다():
    """'인허가 1년'(permit_trail12)과 '3년 너머'(permit_signal)는 같은 기준 달(permit_ref_month — 인허가 계열 전체에서 값이 있는
    마지막 달)로 창을 잡는다. 한 지역의 최신 달이 비면 두 값 모두 None 이고 배치 기록(batch_notes.permit_gaps)이 ⚠️ 줄로 알린다(전수리뷰
    Z1-4). 재현한 상태: permit_signal 만 그 지역 permit_monthly 의 마지막 달로 창을 잡아, '인허가 1년' 행이 접힌 지역도 리포트가 몇 달
    물러난 창을 '최근 2년 인허가를 착공으로 환산하면 …'이라 말했고 permit_gaps 는 조용했다(경기 2026.06~08 을 비운 사본: 126%).
    변이(실제로 확인): permit_signal 의 창 끝을 옛 `ks[-1]`(그 지역 마지막 달)로 되돌리면 비운 지역의 pbr·'… 너머' 줄이 살아나 빨개진다.
    픽스처: _edge_stats 합성(2011.01~2026.06, 전국과 서울 두 계열) — 서울 인허가 누계의 마지막 한 달, 그리고 마지막 석 달을 비운다
    (누계가 쌓인 뒤의 빈칸 = 원천이 그 지역 행만 비운 모양). 전국은 그대로라 기준 달은 2026.06 이다.
    """
    import batch_notes as N
    for gap in (1, 3):
        st = _edge_stats('서울', k=0.9)
        ser = st['인허가']['series']['서울']
        ser[-gap:] = [None] * gap
        assert M.permit_ref_month(st) == '2026.06'
        r = M.calc(st)
        by = {x['z']: x for x in r['zones']}
        assert r['permit_prd'] == '2026.06'
        assert by['서울']['pbr'] is None and by['서울']['pm12'] is None and by['서울']['split']['ref'] is None, (gap, by['서울']['pbr'])
        assert by['전국']['pbr'] is not None and by['전국']['split']['ref'] is not None, '비우지 않은 계열까지 접혔다'
        assert N.permit_gaps({'sido': r}) == ['서울'], N.permit_gaps({'sido': r})
    # 빈칸이 없으면 두 창 모두 같은 달에서 끝난다(전국·서울 모두 값이 있다)
    r = M.calc(_edge_stats('서울', k=0.9))
    assert all(x['pbr'] is not None and x['pm12'] is not None for x in r['zones']) and r['permit_prd'] == '2026.06'


def test_인허가_1년은_연간_적정물량과_견준다():
    """표 아래 '인허가 1년' 행의 배수(pmr)는 최근 12개월 인허가 ÷ **연간** 적정(분기 × 4)이다.

    변이: pmr 분모를 `ref * 3` 으로 바꾸면 1.014 가 1.352 로 나와 빨개진다(확인).
    픽스처: 수도권 2026-09 실측 pmr 1.014 — 12개월 인허가가 연 적정물량과 거의 같은 상태.
    """
    z = '수도권'
    row = _edge_row(z, k=0.968, pmul=1.014)
    assert row['pm12'] == round(12 * 1.014 * M.REF_Q[z] / 3.0)
    assert row['pmr'] == 1.014, row['pmr']
