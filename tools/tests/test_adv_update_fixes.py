# -*- coding: utf-8 -*-
"""update_adv_data.py 전체 점검(2026-09-23)에서 확인한 결함 여섯 건의 회귀 시험.

원천 호출 없이 돈다 — kosis·http_json·각 fetch 함수를 픽스처로 바꿔 끼운다. 각 시험의 독스트링에
① 무엇을 깨뜨리면 빨개지는지(실제로 깨뜨려 확인했다)와 ② 픽스처가 재현하는 실제 상태를 적었다.
지역 이름은 모델(sido_zones)·정본 상수(merge_regions.SRC/DST)에서 가져온다 — 손 목록을 두면
모델이 바뀔 때 이 시험만 낡는다.
"""
import copy
import datetime
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import update_adv_data as U  # noqa: E402
import sido_zones as SZ      # noqa: E402
from merge_regions import SRC, DST, W_GJ  # noqa: E402

MODEL = list(SZ.ORDER)
SIDO = [z for z in SZ.ORDER if z not in SZ.AGG]
KOSIS_AGG = {'전국': '총계', '수도권': '수도권소계', '지방': '지방소계'}   # BASIC_REGMAP의 역


# ── 1. 아파트 인허가 표(ADV.permits) ────────────────────────────────────────
def _permit_rows(cum):
    """DT_MLTM_1948 응답 모양. cum = {원천 지역명: 누계}."""
    return [{'C1_NM': KOSIS_AGG.get(r, r), 'C2_NM': '아파트', 'C4_NM': '아파트', 'DT': str(v)}
            for r, v in cum.items()]


def _cum(scale, merged):
    """모델 지역 전부에 값을 준 누계. merged=False면 통합 지역 대신 옛 두 이름으로 준다."""
    out = {}
    for i, z in enumerate(MODEL):
        if z == DST and not merged:
            out[SRC[0]] = 100 * scale
            out[SRC[1]] = 250 * scale
        else:
            out[z] = (i + 1) * 10 * scale
    return out


def test_permit_regions_follow_the_model():
    """인허가 표 지역 = 모델 전체(옛 두 이름 없음).

    변이: PERMIT_REGIONS 를 옛 REG15 파생(['전국','수도권','지방','서울','경기','인천'] + 광주·전남이 따로
          있는 15곳)으로 되돌리면 빨개진다(확인).
    픽스처: 없음 — 2026-09-23 저장분의 permits.regions 가 광주·전남을 따로 가진 20곳이었다.
    """
    assert set(U.PERMIT_REGIONS) == set(MODEL)
    assert not set(SRC) & set(U.PERMIT_REGIONS)


def test_permits_merge_old_names_by_sum_and_take_merged_row_after_the_switch(monkeypatch):
    """원천 전환기를 그대로 재현한다: 2026.06 누계까지는 광주·전남 두 행, 2026.12 누계는 전남광주 한 행.

    전남광주 = 광주 + 전남(물량 합, merge_regions 와 같은 규칙). 하반기 = 12월 누계 − 6월 누계가 두 바탕을
    가로질러도 맞아야 한다.

    변이: _fetch_apt_permits 의 필터를 예전처럼 `if reg not in PERMIT_REGIONS: continue` 로 되돌리면
          옛 두 이름이 버려져 2025·2026H1 전남광주가 None 이 되어 빨개진다(확인).
    픽스처: DT_MLTM_1948 이 2026.07분부터 '전남광주' 한 행만 내고 2026.06까지는 광주·전남을 따로 낸
            실제 상태(원천 최종변경일 2026-08-31). 2025년은 두 이름만 있는 온전한 해다.
    """
    book = {'202506': _cum(1, False), '202512': _cum(3, False),
            '202606': _cum(2, False), '202612': _cum(5, True)}

    def fake(params):
        prd = params['startPrdDe']
        if prd not in book:
            raise RuntimeError('KOSIS err 30: 데이터 없음')
        return _permit_rows(book[prd])

    monkeypatch.setattr(U, 'kosis', fake)
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    rows = {r['p']: dict(zip(U.PERMIT_REGIONS, r['v'])) for r in U.fetch_permits()}
    g, j = 100, 250
    assert rows['2025H1'][DST] == (g + j) * 1
    assert rows['2025H2'][DST] == (g + j) * 3 - (g + j) * 1
    assert rows['2026H1'][DST] == (g + j) * 2
    # 12월 누계는 원천 통합 행(모델 순서 값) − 6월 누계(두 조각의 합)
    merged_dec = (MODEL.index(DST) + 1) * 10 * 5
    assert rows['2026H2'][DST] == merged_dec - (g + j) * 2
    assert all(v is not None for p in rows for v in rows[p].values()), '빈칸이 생겼다'
    ref = U.permit_ref(U.PERMIT_REGIONS, U.fetch_permits())
    assert DST in ref, '통합 지역의 저점·고점(ref)이 없다 — 색·참조선이 빠진다'


def test_permits_fold_needs_both_pieces_and_prefers_the_source_row():
    """한 조각만으로는 합치지 않고, 원천이 통합 행을 주면 그 값을 쓴다.

    변이: _fold_old_permits 의 `all(...)` 을 `any(...)` 로 바꾸고 None 을 0 으로 세면 첫 단정이,
          `_GJ_NEW not in out` 조건을 지우면 둘째 단정이 빨개진다(둘 다 확인).
    픽스처: 원천 순단으로 한 조각만 온 달 · 전환 달에 원천이 통합 행과 옛 행을 함께 준 경우.
    """
    assert DST not in U._fold_old_permits({SRC[0]: 100})
    assert U._fold_old_permits({SRC[0]: 100, SRC[1]: 250, DST: 999})[DST] == 999


# ── 2. 규모별(STATS['규모별']) ──────────────────────────────────────────────
def _size_rows(levels):
    """KOSIS 규모별 표 응답 모양. levels = {원천 지역명: {PRD_DE: 수준}} — 6구간에 같은 값."""
    out = []
    for i, (reg, mp) in enumerate(levels.items()):
        for p, v in mp.items():
            for si in range(6):
                out.append({'C2_NM': reg, 'C2': 'a%02d' % i, 'C3': str(si + 1),
                            'PRD_DE': p, 'DT': str(v)})
    return out


def _levels(pieces_months, merged_months=()):
    base = {}
    for i, z in enumerate(MODEL):
        if z == DST:
            continue
        base[z] = {p: 100.0 + i + k for k, p in enumerate(pieces_months)}
    base[SRC[0]] = {p: 100.0 + 2 * k for k, p in enumerate(pieces_months)}
    base[SRC[1]] = {p: 90.0 + 1 * k for k, p in enumerate(pieces_months)}
    if merged_months:
        base[DST] = {p: 200.0 + 3 * k for k, p in enumerate(merged_months)}
    return base


def test_size_series_builds_the_merged_region_from_old_names():
    """KOSIS 규모별 표가 광주·전남만 주는 달에도 전남광주가 생기고, 지수는 W_GJ 가중평균 수준의 전월비다.

    변이: _size_levels 의 `and reg not in _GJ_OLD` 를 지우면(옛 이름을 버리면) 전남광주가 사라져 빨개진다(확인).
    픽스처: 2026-09-23 저장분 data-size.json 이 18곳(광주·전남·전남광주 모두 없음)이던 상태를 만든 응답 —
            원천은 광주·전남을 따로 주는데 수집 필터가 모델 이름(전남광주)만 받았다.
    """
    ps = ['202604', '202605', '202606']
    got = U._size_series(_size_rows(_levels(ps)), True)
    assert set(got) == set(MODEL)
    lv = {p: 100.0 + 2 * k for k, p in enumerate(ps)}
    lj = {p: 90.0 + k for k, p in enumerate(ps)}
    mix = {p: lv[p] * W_GJ + lj[p] * (1 - W_GJ) for p in ps}
    want = round((mix['202606'] / mix['202605'] - 1) * 100, 2)
    assert got[DST]['202606'] == [want] * 6
    conv = U._size_series(_size_rows(_levels(ps)), False)
    assert conv[DST]['202606'] == [round(mix['202606'], 2)] * 6, '전환율(수준)도 같은 가중평균이어야 한다'


def test_size_change_never_mixes_source_and_weighted_bases():
    """원천 통합 행이 중간부터 생기면, 그 첫 달 전월비는 가중평균끼리, 그 다음 달부터는 원천끼리 잰다.

    변이: _size_fold_old 에서 수준을 먼저 합쳐(lv = 가중평균, 원천으로 덮기) 한 번에 _size_changes 를
          돌리면 전환 달(202606) 값이 '원천 200 ÷ 가중평균 ~98' 로 +100% 남짓이 되어 빨개진다(확인).
    픽스처: R-ONE 이 2026.06부터 통합 지수를 함께 내기 시작한 것과 같은 모양 — 원천 통합 행은 06·07,
            옛 두 행은 04~07. 원천 통합 수준(200대)과 가중평균 수준(~98)이 크게 다르다.
    """
    ps = ['202604', '202605', '202606', '202607']
    got = U._size_series(_size_rows(_levels(ps, ['202606', '202607'])), True)[DST]
    lv = {p: 100.0 + 2 * k for k, p in enumerate(ps)}
    lj = {p: 90.0 + k for k, p in enumerate(ps)}
    mix = {p: lv[p] * W_GJ + lj[p] * (1 - W_GJ) for p in ps}
    assert got['202606'] == [round((mix['202606'] / mix['202605'] - 1) * 100, 2)] * 6
    assert got['202607'] == [round((203.0 / 200.0 - 1) * 100, 2)] * 6, '원천 통합값이 있으면 그걸로 잰다'


def test_size_guard_requires_every_model_region():
    """지역이 하나라도 빠지면 채택하지 않는다 — 직전의 80%만 넘으면 통과하던 비율 가드를 대체.

    변이: build_size 의 `lack` 검사를 지우면(예전 0.8 비율 가드만 남기면) 한 곳만 빠진 응답이 통과해 빨개진다(확인).
    픽스처: 2026-09-23 저장분과 같은 상태 — 모델에서 통합 지역 하나가 빠진 지표 넷.
    """
    ps = ['202604', '202605', '202606']
    metrics = {}
    for name, _, is_idx in U.SIZE_TBLS:
        m = U._size_series(_size_rows(_levels(ps)), is_idx)
        m.pop(DST)
        metrics[name] = m
    prev = {'dates': ['2026.05', '2026.06'], 'regions': MODEL}
    with pytest.raises(RuntimeError, match=DST):
        U.build_size(metrics, prev)
    for name, _, is_idx in U.SIZE_TBLS:
        metrics[name] = U._size_series(_size_rows(_levels(ps)), is_idx)
    out = U.build_size(metrics, prev)
    assert set(out['regions']) == set(MODEL)


def test_size_note_discloses_the_weighted_bridge():
    """화면 각주(※ D.note)가 통합 지역을 어떻게 이었는지와 그 가중치를 정본 값으로 밝힌다(계산법 공개). 지역은 화면 이름
    (SZ.disp — 백로그 46)이고 판정 단위 키는 각주에 나오지 않는다(전수리뷰 H2-12 — 홈 규모별 출처 줄에 '전남광주는'이 그대로 찍혔다).

    변이(각각 확인): build_size 의 note 를 예전 문구('지수 3종은 … 수준(%)')로 되돌리면, note 의 SZ.disp(_GJ_NEW) 를 _GJ_NEW 로
    되돌리면 빨개진다.
    픽스처: 모델 지역이 다 있는 평상 응답 — 각주는 가드를 통과한 회차에만 실린다.
    """
    ps = ['202605', '202606']
    metrics = {name: U._size_series(_size_rows(_levels(ps)), is_idx) for name, _, is_idx in U.SIZE_TBLS}
    note = U.build_size(metrics, {})['note']
    assert SZ.disp(DST) in note and ('%.3f' % W_GJ) in note
    assert not any(k in note for k in SZ.DISPLAY_NAME if SZ.disp(k) != k), note


# ── 2-1. 규모별: 직전 값과 칸 단위 병합(전수리뷰 A-3) ─────────────────────────
def _resp(months, pieces_until=None, merged_from=None):
    """규모별 표 응답 수준 — 통합 지역을 뺀 모델 지역은 months 전부, 옛 두 조각은 pieces_until 까지, 원천 통합 행은 merged_from 부터."""
    base = {}
    for i, z in enumerate(MODEL):
        if z != DST:
            base[z] = {p: 100.0 + i + k for k, p in enumerate(months)}
    if pieces_until:
        base[SRC[0]] = {p: 100.0 + 2 * k for k, p in enumerate(months) if p <= pieces_until}
        base[SRC[1]] = {p: 90.0 + k for k, p in enumerate(months) if p <= pieces_until}
    if merged_from:
        base[DST] = {p: 200.0 + 3 * k for k, p in enumerate(months) if p >= merged_from}
    return base


def _metrics(levels_of):
    """{지표: _size_series(..)} — levels_of(지표 이름) 이 그 표의 응답 수준."""
    return {name: U._size_series(_size_rows(levels_of(name)), is_idx) for name, _, is_idx in U.SIZE_TBLS}


PREV_MONTHS = ['202601', '202602', '202603', '202604', '202605', '202606']
NEW_MONTHS = PREV_MONTHS[1:] + ['202607']


def _prev():
    """09-27 의 저장 상태 — 옛 두 조각이 전 기간 있는 응답으로 만든 페이로드."""
    return U.build_size(_metrics(lambda n: _resp(PREV_MONTHS, pieces_until=PREV_MONTHS[-1])), {})


def _count(D, name, reg):
    return sum(v is not None for v in D['series'][name][reg])


def test_size_history_survives_when_the_source_drops_the_old_pieces():
    """원천이 옛 두 행(광주·전남)을 빼고 통합 행을 새 달에만 내도(2026-09-28 전환율 N0009 의 모양) 통합 지역 이력이 남는다.

    변이(실제로 확인): build_size 의 칸 병합을 예전처럼 응답만으로(`(was or {}).get(lab)` 대신 None) 만들면 전환율 전남광주가
          1칸만 남아 빨개진다.
    픽스처: 전환율 표는 새 축 전 달에 다른 지역이 있고 전남광주는 2026.07 원천 통합 행 하나뿐(옛 조각 없음), 가격 세 표는 옛 모양으로
            2026.06 까지(2026.07 없음 — 실제로 멈춰 있던 상태). 직전 페이로드는 옛 조각이 전 기간 있던 09-27 상태.
    """
    prev = _prev()

    def levels(name):
        if name == '전환율':
            return _resp(NEW_MONTHS, merged_from=NEW_MONTHS[-1])
        return _resp(NEW_MONTHS[:-1], pieces_until=NEW_MONTHS[-2])
    got = U.build_size(_metrics(levels), prev)
    other = next(z for z in MODEL if z != DST)
    assert _count(got, '전환율', DST) == _count(got, '전환율', other) == len(got['dates']), \
        '통합 지역 전환율 이력이 줄었다'
    i_prev = got['dates'].index('2026.06')
    assert got['series']['전환율'][DST][i_prev] == prev['series']['전환율'][DST][prev['dates'].index('2026.06')]
    assert got['series']['전환율'][DST][-1] == [200.0 + 3 * (len(NEW_MONTHS) - 1)] * 6, '새 달은 원천 통합 값'


def test_size_keeps_a_region_the_source_stops_sending_and_records_it():
    """가격 표까지 같은 모양(옛 두 행 없음, 통합 행은 새 달 하나)이면 통합 지역이 응답에서 통째로 빠진다 — 규모별 전체를 멈추지 않고
    직전 값을 지키며(새 달 칸은 빈다), failed 에 '규모별:<지역> 응답 빠짐(직전 값 유지)'을 남긴다. 직전 값도 없으면 예전처럼 가드다.

    변이(실제로 확인): `if new is None and not was:` 를 `if new is None:` 으로 되돌리면(직전 값을 보지 않으면) 가드
          RuntimeError 로 빨개진다. failed.append 줄을 지우면 기록 단정이 빨개진다.
    픽스처: 표 넷 모두 전남광주를 2026.07 통합 행 하나로만 낸 회차(첫 달은 같은 바탕의 전달 수준이 없어 지수 변동률이 안 나온다).
    """
    prev = _prev()
    failed = []
    got = U.build_size(_metrics(lambda n: _resp(NEW_MONTHS, merged_from=NEW_MONTHS[-1])), prev, failed)
    assert got['series']['매매'][DST][-1] is None, '통합 첫 달 변동률은 비어야 한다(바탕이 다른 두 수준을 나누지 않는다)'
    assert _count(got, '매매', DST) == len(got['dates']) - 1
    assert '규모별:%s 응답 빠짐(직전 값 유지)' % DST in failed, failed
    with pytest.raises(RuntimeError, match=DST):
        U.build_size(_metrics(lambda n: _resp(NEW_MONTHS, merged_from=NEW_MONTHS[-1])), {'dates': prev['dates']})


# ── 3. merge_basic: 늦게 도착한 옛 달 ───────────────────────────────────────
def test_late_month_is_sorted_into_place_with_all_series():
    """불완비로 버린 달이 다음 달보다 늦게 들어와도 dates 는 시간순이고, 지역 값이 같은 칸을 따라간다.

    변이: merge_basic 끝의 `_sort_by_date(D)` 를 지우면 dates 가 [..06, 08, 07] 로 남아 빨개진다(확인).
    픽스처: 미분양 실제 경로 — 2026.07 은 원천이 광주·전남을 빠뜨려 _drop_incomplete 가 버리고(2026-09-10 실측)
            2026.08 만 붙는다. 다음 회차에 07 이 완비되어 들어온다.
    """
    D = {'dates': ['2026.05', '2026.06'], 'series': {z: [1.0, 2.0] for z in SIDO}}
    first = {(2026, 7): {z: 7.0 for z in SIDO if z != DST},       # 한 지역 결측 → 버려진다
             (2026, 8): {z: 8.0 for z in SIDO}}
    U._drop_incomplete(first, SIDO, '미분양')
    assert list(first) == [(2026, 8)]
    U.merge_basic(D, first)
    U.merge_basic(D, {(2026, 7): {z: 7.0 for z in SIDO}})
    assert D['dates'] == ['2026.05', '2026.06', '2026.07', '2026.08']
    for z in SIDO:
        assert D['series'][z] == [1.0, 2.0, 7.0, 8.0], z
    stats = {'미분양': D}
    assert SZ.unsold_latest(stats, SIDO[0]) == (8.0, '2026.08'), '최신이 마지막 칸이 아니다'


def test_annual_years_are_sorted_with_values_aligned():
    """연도 축(merge_annual)도 원천이 저장분보다 앞선 연도를 내면 시간순으로 끼워 넣고, 모든 계열의 값이 같은 칸을
    따라간다(2026-10 리뷰 C4). 예전엔 새 연도를 끝에 붙이기만 해 [2010, 2011, 2024, 2008, 2009] 가 되었고, '마지막 칸 =
    최신'으로 읽는 소비처(감시의 dates[-1], 멸실 3년 창)가 2009 를 최신으로 봤다.

    변이(실제로 확인): merge_annual 끝의 `_sort_by_date(D, key=_label_year)` 를 지우면 dates 가 끝에 붙은 채 남아
    빨개진다. key 를 빼면(_label_ym 은 '2008' 을 못 읽어 None) 정렬을 건너뛰어 빨개진다.
    픽스처: 저장분 [2010, 2011, 2024](지역마다 값이 다름), 원천이 소급 공개한 2008·2009 와 기존 연도 2025 — 받은 값은
    연도 숫자에 지역 순번을 더해 칸이 어긋나면 드러나게 했다. 한 지역은 새 연도 값이 없어(None) 그 칸이 비어야 한다.
    """
    regs = SIDO[:3]
    D = {'dates': ['2010', '2011', '2024'],
         'series': {r: [2010 + k, 2011 + k, 2024 + k] for k, r in enumerate(regs)}}
    fetched = {y: {r: int(y) + k for k, r in enumerate(regs[:2])} for y in ('2008', '2009', '2025')}
    n = U.merge_annual(D, fetched, 0)
    assert n == 6
    assert D['dates'] == ['2008', '2009', '2010', '2011', '2024', '2025']
    for k, r in enumerate(regs[:2]):
        assert D['series'][r] == [int(y) + k for y in D['dates']], r
    assert D['series'][regs[2]] == [None, None, 2012, 2013, 2026, None], '값을 받지 않은 지역의 칸이 어긋났다'


# ── 4. update_basic: 실패가 기록에 닿는다 ───────────────────────────────────
def _boom(*a, **k):
    raise RuntimeError('KOSIS err 99: 픽스처')


def test_basic_failures_are_recorded(monkeypatch):
    """준공·규모별·공급·연간 계열이 죽으면 그 이름이 failed 에 남는다(.fetch_failed 로 간다).

    변이: update_basic 의 계열 루프에서 `failed.append(name)` 을 지우면 첫 단정이, update_supply 의
          `failed.append(name)` 을 지우면 공급 단정이 빨개진다(둘 다 확인).
    픽스처: KOSIS 가 준공 표에만 오류를 내고 규모별·연간 표도 오류, R-ONE 공급 표도 오류인 회차 —
            예전엔 전부 print 로만 끝나 배치 기록이 ✅였다.
    """
    stats = {n: {'dates': [], 'series': {}} for n in U.BASIC_CONF}
    monkeypatch.setattr(U, 'read_current_stats', lambda: stats)
    monkeypatch.setattr(U, 'write_stats', lambda s: None)
    monkeypatch.setattr(U, 'ECOS_KEY', '')
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)

    def basic(name, *a, **k):
        if name == '준공':
            raise RuntimeError('KOSIS err 99')
        return {}, {}
    monkeypatch.setattr(U, '_fetch_basic_one', basic)
    monkeypatch.setattr(U, 'kosis', _boom)
    monkeypatch.setattr(U, '_fetch_supply_one', _boom)
    failed = []
    U.update_basic(failed)
    assert '준공' in failed and '착공' not in failed
    assert '규모별' in failed
    assert set(U.SUPPLY_CONF) <= set(failed)
    # 연간 계열은 STATS 에 없으면 조용히 건너뛰는 설계라 여기 픽스처(연간 없음)에서는 안 남는다


def test_main_records_soft_failures_without_changing_rc(monkeypatch, tmp_path):
    """부분 실패는 .fetch_failed 에 실리지만 rc=3 판정에는 들어가지 않는다. rc=3 은 주요 지표 MAIN_SOURCES 다섯
    (weekly·monthly·permits·holidays·bubble)이 **모두** failed 이고 바뀐 것이 없을 때다(update_adv_data.main 의
    `set(MAIN_SOURCES) <= set(failed) and not changed` — 예전 개수 문턱 `len(failed) >= 5` 가 아니다).

    변이(각각 실제로 확인): MAIN_SOURCES 에서 bubble 을 빼면 픽스처의 네 실패가 주요 지표를 다 덮어 SystemExit(3) 으로 빨개지고,
          rc 판정을 개수 문턱 `len(failed + soft_failed) >= 5` 로 바꿔도 빨개진다. .fetch_failed 에 `failed` 만 쓰면 둘째 단정이
          빨개진다.
    픽스처: R-ONE(주간·월간)·인허가·공휴일이 죽고(주요 다섯 중 넷 — ECOS 키가 없어 bubble 은 시도하지 않아 failed 에 없다) 새
            데이터가 하나도 없는 회차에, 기본통계 계열 여섯이 KOSIS 오류로 죽은 상태. 주요 지표가 다 죽지는 않았으므로 rc=0 이어야 한다.
    """
    src = io.open(U.DATA, encoding='utf-8').read()
    data = tmp_path / 'data.js'
    data.write_text(src, encoding='utf-8')
    monkeypatch.setattr(U, 'DATA', str(data))
    monkeypatch.setattr(U, 'ROOT', str(tmp_path))
    monkeypatch.setattr(U, 'KEY', 'x')
    monkeypatch.setattr(U, 'ECOS_KEY', '')
    for fn in ('fetch_weekly', 'fetch_monthly', 'fetch_permits', 'fetch_holidays'):
        monkeypatch.setattr(U, fn, _boom)
    soft = list(U.BASIC_CONF)

    def basic(failed=None, permits=None):
        failed.extend(soft)
        return []
    monkeypatch.setattr(U, 'update_basic', basic)
    import sido_zones
    adv = U.read_current_adv()
    monkeypatch.setattr(sido_zones, 'calc', lambda st: adv['sido'])
    monkeypatch.setattr(sido_zones, 'supply_rows',
                        lambda st: {k: adv['occupancy'].get(k) for k in ('rows',)})
    monkeypatch.setattr(sys, 'argv', ['update_adv_data.py', '--update'])
    U.main()
    rec = (tmp_path / '.fetch_failed').read_text(encoding='utf-8').split(',')
    assert set(soft) <= set(rec), '기본통계 실패가 .fetch_failed 에 없다'
    assert {'weekly', 'monthly', 'permits', 'holidays'} <= set(rec)


# ── 4-1. 모델 밖 원천 집계 행(대표 결정 2026-10-18 D2, 전수리뷰 A-5) ─────────────────────
def test_raw_aggregate_rows_leave_the_model_series_for_good(monkeypatch):
    """지역 축이 판정 모델인 계열(전세가율·인허가·착공·준공·분양·미분양)에서 모델 밖 원천 집계 행을 빼고, 다음 회차에 원천이 그 행을
    또 줘도 다시 들어오지 않는다. KAB 실거래가격지수(매매·전세지수)의 원천 권역 행은 결정 밖이라 남는다. 뺀 회차는 바뀐 것으로 쓴다.

    변이(각각 실제로 확인): update_basic 의 drop_raw_aggregates 호출을 지우면 집계 행이 남아, MODEL_REGION_SERIES 에 flat 계열까지
          넣으면(모드 거르기를 빼면) 매매지수 권역 행이 지워져 빨개진다.
    픽스처: 2026.07 광주·전남 통합 때 원천이 같은 이름 집계 행의 구성을 바꾼 상태 — 저장 계열에 집계 행 하나(이름은 합성), 원천
            응답(2026.07)에도 같은 행. 매매지수에는 원천 권역 행 하나(합성 이름).
    """
    stats = {n: {'dates': ['2026.06'], 'series': {z: [1.0] for z in MODEL}} for n in list(U.BASIC_CONF) + list(U.SUPPLY_CONF)}
    for n in U.MODEL_REGION_SERIES:
        stats[n]['series']['합성집계'] = [70.0]
    flat = [n for n, c in U.BASIC_CONF.items() if c['mode'] == 'flat']
    assert flat and set(U.MODEL_REGION_SERIES) >= {n for n, c in U.BASIC_CONF.items() if c['mode'] != 'flat'}
    for n in flat:
        stats[n]['series']['합성권역'] = [99.0]
    written = []
    monkeypatch.setattr(U, 'read_current_stats', lambda: stats)
    monkeypatch.setattr(U, 'write_stats', lambda st: written.append(True))
    monkeypatch.setattr(U, 'ECOS_KEY', '')
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    monkeypatch.setattr(U, '_fetch_basic_one', lambda name, *a, **k: ({(2026, 7): {'합성집계': 71.0, MODEL[0]: 2.0}}, {}))
    for fn in ('update_size', 'update_supply', 'update_annual'):
        monkeypatch.setattr(U, fn, lambda *a, **k: [])
    changed = U.update_basic([])
    for n in U.MODEL_REGION_SERIES:
        assert '합성집계' not in stats[n]['series'], n
    for n in flat:
        assert '합성권역' in stats[n]['series'], '결정 밖 원천 권역 행까지 뺐다'
    assert any(t.startswith('집계행정리') for t in changed) and written, changed
    assert U.drop_raw_aggregates(stats) == {}, '두 번째 회차에도 뺄 것이 남았다'


# ── 5. _merge_hist: 열 목록이 바뀐 회차 ─────────────────────────────────────
def test_history_is_realigned_by_name_when_columns_change():
    """최신 응답의 열 목록이 바뀌어도 옛 행 값이 한 칸씩 밀리지 않고, 응답에서 빠진 열도 이력이 있으면 남는다
    (이번 구간은 None). 이력이 한 칸도 없는 옛 열만 빠진다.

    변이: _merge_hist 의 `older = _align_rows(...)` 줄을 지우면 옛 행이 옛 열 순서 그대로 붙어 열 목록과 길이가
          갈리고 값이 전부 비어 빨개진다(확인). _merge_hist 의 `if gone:` 합집합 블록을 지우면(2026-09-23 판처럼
          사라진 열의 과거를 버리면) '나구' 열과 그 과거가 사라져 빨개진다(확인 — 데이터 감사 #8).
    픽스처: 2026-07 인천 행정구역 개편처럼 구 하나가 응답에서 빠지고 새 구가 생긴 회차. 옛 열 [가구, 나구, 다구],
            새 열 [가구, 다구, 라구]. 저장분 두 주 + 새 응답 한 주. 시군구 블록('codes')도 같은 방어를 탄다.
            '마구'는 저장분에서도 값이 한 번도 없던 열이다.
    """
    cur = {'regions': ['가구', '나구', '다구', '마구'],
           'rows': [{'p': '2026-06-29', 'ma': [1.0, 2.0, 3.0, None], 'je': [4.0, 5.0, 6.0, None]},
                    {'p': '2026-07-06', 'ma': [1.1, 2.1, 3.1, None], 'je': [4.1, 5.1, 6.1, None]}]}
    new = {'regions': ['가구', '다구', '라구'],
           'rows': [{'p': '2026-07-13', 'ma': [1.2, 3.2, 9.2], 'je': [4.2, 6.2, 9.9]}]}
    soft = []
    out = U._merge_hist(new, cur, 156, '시험', soft)
    assert out['regions'] == ['가구', '나구', '다구', '라구']
    by = {r['p']: r for r in out['rows']}
    assert by['2026-06-29']['ma'] == [1.0, 2.0, 3.0, None]
    assert by['2026-07-06']['je'] == [4.1, 5.1, 6.1, None]
    assert by['2026-07-13']['ma'] == [1.2, None, 3.2, 9.2]
    assert soft == ['시험 열 빠짐(나구·마구)']
    # 시군구 블록은 열 이름이 'codes' 다 — 같은 방어가 거기서도 돌아야 한다
    cur_s = {'codes': ['a1', 'a2'], 'rows': [{'p': '2026-06', 'ma': [1.0, 2.0]}]}
    new_s = {'codes': ['a2', 'a3'], 'rows': [{'p': '2026-07', 'ma': [2.5, 3.5]}]}
    out_s = U._merge_hist(new_s, cur_s, 120)
    assert out_s['codes'] == ['a1', 'a2', 'a3']
    assert [r['ma'] for r in out_s['rows']] == [[1.0, 2.0, None], [None, 2.5, 3.5]]
    # 이력이 keep 밖으로 다 밀려나면 그 열은 이제 빠진다(정말로 없어진 구)
    assert U._merge_hist(new_s, cur_s, 1)['codes'] == ['a2', 'a3']


def test_history_untouched_when_columns_are_the_same():
    """열 목록이 같으면 옛 행을 그대로 둔다(평상 회차의 동작이 바뀌지 않는다).

    변이: _align_rows 의 '같으면 그대로' 조기 반환에서 열 비교를 지우면, 같은 열인데도 모든 행을 새로
          만들고 경고를 찍어 빨개진다(확인).
    픽스처: 2026-09-23 저장분처럼 서울 25구 열이 매주 같은 평상 회차.
    """
    cols = ['가구', '나구']
    old = [{'p': '1', 'ma': [1, 2]}]
    assert U._align_rows(old, cols, list(cols)) is old


# ── 6. 공휴일: 한 해만 실패한 회차 ──────────────────────────────────────────
def test_holidays_keep_saved_year_when_that_year_fails(monkeypatch):
    """내년 조회만 실패하면 내년분은 저장 목록을 그대로 쓰고, 실패는 기록에 남는다.

    변이: fetch_holidays 의 `out += kept` 를 지우면 내년 공휴일이 저장 목록에서 사라져 빨개진다(확인).
    픽스처: 공공데이터포털 특일 API 가 올해분은 주고 내년분 조회에서 순단으로 예외가 난 회차.
            저장분에는 두 해가 다 있다.
    """
    yr = datetime.date.today().year
    prev = ['%d-01-01' % yr, '%d-12-25' % yr, '%d-01-01' % (yr + 1), '%d-03-01' % (yr + 1)]

    def fake(url, tries=3):
        if 'solYear=%d' % (yr + 1) in url:
            raise RuntimeError('timeout')
        return {'response': {'body': {'items': {'item': [
            {'locdate': int('%d0101' % yr)}, {'locdate': int('%d1225' % yr)},
            {'locdate': int('%d1009' % yr)}]}}}}

    monkeypatch.setattr(U, 'DATAGO_KEY', 'x')
    monkeypatch.setattr(U, 'http_json', fake)
    failed = []
    got = U.fetch_holidays(prev, failed)
    assert '%d-10-09' % yr in got, '성공한 해의 새 값이 안 들어왔다'
    assert '%d-01-01' % (yr + 1) in got and '%d-03-01' % (yr + 1) in got, '실패한 해의 저장분이 사라졌다'
    assert failed == ['holidays:%d' % (yr + 1)]


def test_holidays_keep_last_year_from_the_saved_list(monkeypatch):
    """새해 첫 회차에도 작년 공휴일은 저장 목록에서 이어 둔다(원천은 다시 묻지 않는다). 1월 초에는 아직 12월 조사 주가 최신이라
    발표 지연 판정(weekly_release.status 의 hedge)이 작년 연휴(월요일 성탄)를 봐야 한다 — 예전엔 목록을 올해·내년으로 갈아 끼워
    홈 '반영 대기'·감시 주간 나이 상한이 그 주에 헛경보를 낼 수 있었다(전수리뷰 A overflow).

    변이(실제로 확인): fetch_holidays 의 작년 이어 두기(`out = [d for d in (prev or []) if …(yr - 1)]`)를 `out = []` 로 되돌리면 빨개진다.
    픽스처: 해가 바뀐 뒤 첫 회차 — 저장 목록은 두 해 전·작년·올해, 원천은 올해·내년을 정상으로 준다(날짜는 오늘에서 만든다).
    """
    yr = datetime.date.today().year
    prev = ['%d-12-25' % (yr - 2), '%d-12-25' % (yr - 1), '%d-01-01' % yr]

    def fake(url, tries=3):
        y = yr + 1 if 'solYear=%d' % (yr + 1) in url else yr
        return {'response': {'header': {'resultCode': '00'},
                             'body': {'items': {'item': [{'locdate': int('%d0101' % y)}]}, 'totalCount': 1}}}
    monkeypatch.setattr(U, 'DATAGO_KEY', 'x')
    monkeypatch.setattr(U, 'http_json', fake)
    failed = []
    got = U.fetch_holidays(prev, failed)
    assert not failed
    assert got == ['%d-12-25' % (yr - 1), '%d-01-01' % yr, '%d-01-01' % (yr + 1)], got


def test_holidays_empty_200_response_counts_as_failure(monkeypatch):
    """HTTP 200 인데 items 가 빈 응답(키 만료 때 공공데이터포털이 실제로 주는 모양)도 실패로 다룬다.

    변이: fetch_holidays 의 `if len(out) == n0: raise` 두 줄을 지우면 내년 저장분이 사라져 빨개진다(확인).
    픽스처: 올해는 정상, 내년 조회는 200 + 빈 body 인 회차. 저장분에는 두 해가 다 있다.
    """
    yr = datetime.date.today().year
    prev = ['%d-01-01' % yr, '%d-01-01' % (yr + 1), '%d-03-01' % (yr + 1)]

    def fake(url, tries=3):
        if 'solYear=%d' % (yr + 1) in url:
            return {'response': {'body': {'items': ''}}}
        return {'response': {'body': {'items': {'item': [{'locdate': int('%d0101' % yr)}]}}}}

    monkeypatch.setattr(U, 'DATAGO_KEY', 'x')
    monkeypatch.setattr(U, 'http_json', fake)
    failed = []
    got = U.fetch_holidays(prev, failed)
    assert '%d-03-01' % (yr + 1) in got, '빈 응답이 저장분을 지웠다'
    assert failed == ['holidays:%d' % (yr + 1)]


def test_holidays_next_year_not_yet_published_is_not_a_failure(monkeypatch):
    """내년 조회가 오류 없는 정상 응답(resultCode 00)으로 0건(totalCount 0)이고 저장분에도 내년이 없으면 '아직 발표
    전'이다 — 실패로 세지 않는다. 올해가 같은 모양이면, 또는 저장분에 내년이 이미 있으면 예전대로 실패다.

    변이: fetch_holidays 의 '아직 발표 전' 분기(`if (y == yr + 1 and not had and …): continue`)를 지우면 첫 단정이
          ['holidays:내년'] 으로 빨개지고(확인 — 1월부터 발표 때까지 매 회차 ℹ️ 줄에 실린다), 그 조건에서 `not had` 를
          지우면 셋째 경우에 저장된 내년 공휴일이 사라져 빨개진다(확인).
    픽스처: 공공데이터포털 특일 API 가 발표 전 해에 주는 정상 무자료 응답(header 00 · items '' · totalCount 0)과
            올해 정상 응답. 저장분은 올해만 있는 연초 상태 · 내년까지 있는 연중 상태 두 가지.
    """
    yr = datetime.date.today().year
    empty = {'response': {'header': {'resultCode': '00', 'resultMsg': 'NORMAL SERVICE.'},
                          'body': {'items': '', 'numOfRows': 50, 'pageNo': 1, 'totalCount': 0}}}

    def fake_for(blank_year):
        def fake(url, tries=3):
            if 'solYear=%d' % blank_year in url:
                return empty
            y = yr if blank_year != yr else yr + 1
            return {'response': {'header': {'resultCode': '00'},
                                 'body': {'items': {'item': [{'locdate': int('%d0101' % y)}]}, 'totalCount': 1}}}
        return fake

    monkeypatch.setattr(U, 'DATAGO_KEY', 'x')
    monkeypatch.setattr(U, 'http_json', fake_for(yr + 1))
    failed = []
    got = U.fetch_holidays(['%d-01-01' % yr], failed)
    assert failed == [] and got == ['%d-01-01' % yr]
    # 올해가 0건이면 발표 전일 수 없다 — 실패
    monkeypatch.setattr(U, 'http_json', fake_for(yr))
    failed = []
    U.fetch_holidays(['%d-01-01' % yr], failed)
    assert failed == ['holidays:%d' % yr]
    # 저장분에 내년이 이미 있으면(발표 뒤 빈 응답) 실패로 세고 저장분을 지킨다
    monkeypatch.setattr(U, 'http_json', fake_for(yr + 1))
    failed = []
    got = U.fetch_holidays(['%d-01-01' % yr, '%d-03-01' % (yr + 1)], failed)
    assert failed == ['holidays:%d' % (yr + 1)] and '%d-03-01' % (yr + 1) in got


def test_align_rows_keeps_rows_when_new_block_has_no_columns():
    """그 주 응답에 서울 구 행이 하나도 없으면 새 블록의 열 목록이 None 이다. 여기서 죽으면 주간 섹션
    전체를 잃는다(예전 코드는 죽지 않았다 — 2026-09-23 재검토에서 TypeError 재현).

    변이: _align_rows 의 조기 반환에서 `not new_cols` 를 지우면 TypeError 로 빨개진다(확인).
    픽스처: 옛 블록은 정상 열, 새 블록은 열 목록이 없는 빈 응답.
    """
    old = [{'p': '2026-01-05', 'v': [1, 2]}]
    assert U._align_rows(old, ['가구', '나구'], None) is old


def test_size_token_only_when_the_payload_changes(monkeypatch):
    """update_size 는 규모별 페이로드가 실제로 바뀐 회차에만 '규모별(N)' 토큰을 낸다(전수리뷰 #2).

    변이: update_size 의 같은 값 비교 `if json.dumps(old, …) == json.dumps(…): return []` 를 지우면(예전처럼 성공하면 늘 토큰)
          첫 단정이 빨개진다(확인) — 그 토큰이 changed 를 채워 원천 전면 장애 rc=3 판정(`and not changed`)을 무디게 했다.
    픽스처: 저장 STATS 의 규모별 페이로드를 KOSIS 가 그대로 다시 준 조용한 회차, 그리고 한 칸이 바뀐 회차.
    """
    st = copy.deepcopy(U.read_current_stats())
    saved = copy.deepcopy(st['규모별'])
    monkeypatch.setattr(U, 'kosis', lambda p: [])
    monkeypatch.setattr(U, '_rone_size_rows', lambda tbl: [])
    monkeypatch.setattr(U, '_size_series', lambda rows, is_idx: {})
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    monkeypatch.setattr(U, 'build_size', lambda metrics, prev, failed=None: copy.deepcopy(saved))
    assert U.update_size(st) == []
    changed = copy.deepcopy(saved)
    changed['dates'] = changed['dates'] + ['9999.12']
    monkeypatch.setattr(U, 'build_size', lambda metrics, prev, failed=None: copy.deepcopy(changed))
    assert U.update_size(st) == ['규모별(%d)' % len(changed['dates'])]

def test_supply_seed_failure_keeps_the_stored_history(monkeypatch):
    """--seed-supply(months=0)는 원천 조회가 실패한 계열의 저장 이력을 지우지 않는다. 예전엔 조회 **앞**에서
    stats.pop(name, None) 을 해서, 한 계열이 실패한 회차에 그 계열의 26년 이력이 통째로 사라졌다(백로그 59).

    변이(실제로 확인): 갈아 끼우기를 조회 앞으로 되돌리면(옛 pop 또는 선(先) 대입) 실패 계열이 사라져 빨개진다.
    픽스처: 저장 이력이 있는 두 공급 계열 + 원천이 예외를 내는 시딩 회차.
    """
    st = {'준공': {'dates': [], 'series': {}},
          '분양': {'dates': ['2020.01'], 'unit': '세대', 'series': {'전국': [100]}, 'source': 'R-ONE'},
          '미분양': {'dates': ['2020.01'], 'unit': '세대', 'series': {'전국': [7]}, 'source': 'KOSIS'}}

    def boom(*a, **k):
        raise RuntimeError('원천 장애')
    monkeypatch.setattr(U, 'fetch_supply', boom)
    monkeypatch.setattr(U, 'SUPPLY_STALLED', [])
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    failed = []
    U.update_supply(st, months=0, failed=failed)
    assert st['분양']['dates'] == ['2020.01'] and st['분양']['series']['전국'] == [100]
    assert st['미분양']['dates'] == ['2020.01'] and st['미분양']['series']['전국'] == [7]
    assert set(failed) == set(U.SUPPLY_CONF), failed
