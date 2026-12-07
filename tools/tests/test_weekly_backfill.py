# -*- coding: utf-8 -*-
"""시도 주간 시계열을 원천의 첫 주까지 늘린다 (2026-12-04 대표 요청).

통계 탭 주간 그래프의 '3년'과 '전체'가 같은 그림이었다 — 보관 상한(weeks_hist)이 156주였기 때문이다. 상한을 올리고,
과거분은 수동 작업(data-heal.yml backfill-weekly → update_adv_data --backfill-weekly)이 한 번 받아 앞에 붙인다.
원천 호출은 시험하지 못하므로(키) 붙이는 규칙(prepend_older_rows)과 배선만 본다.
"""
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import update_adv_data as U  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')


def _row(p, ma, je):
    return {'p': p, 'ma': ma, 'je': je}


def test_older_rows_go_in_front_and_stored_rows_stay():
    """저장분보다 옛 주만 앞에 붙고, 저장된 행(겹치는 주 포함)은 그대로다. 열은 이름으로 맞춘다.

    변이(실제로 확인): r['p'] < first 를 <= 로 바꾸면 겹치는 주가 두 번 들어가 빨개지고,
          _align_rows 줄을 지우면 '경기' 값이 '서울' 칸에 들어가 빨개진다.
    """
    cur = {'regions': ['전국', '서울', '경기'], 'rows': [_row('2023-11-27', [1, 2, 3], [4, 5, 6]), _row('2023-12-04', [7, 8, 9], [1, 1, 1])]}
    new = {'regions': ['전국', '경기', '서울'],
           'rows': [_row('2012-05-14', [None, None, None], [None, None, None]),
                    _row('2012-05-21', [0.1, 0.3, 0.2], [0.4, 0.6, 0.5]),
                    _row('2023-11-27', [9, 9, 9], [9, 9, 9])]}
    rows = U.prepend_older_rows(cur, new, 1040, '시험')
    assert [r['p'] for r in rows] == ['2012-05-21', '2023-11-27', '2023-12-04'], '값이 하나도 없는 맨 앞 주는 버린다'
    assert rows[0]['ma'] == [0.1, 0.2, 0.3] and rows[0]['je'] == [0.4, 0.5, 0.6], rows[0]
    assert rows[1] == cur['rows'][0] and rows[2] == cur['rows'][1], '저장된 행이 바뀌었다'


def test_keep_cuts_from_the_old_end_and_nothing_to_add_is_a_noop():
    """보관 상한을 넘으면 옛 쪽부터 자르고, 붙일 옛 주가 없으면 저장분 그대로다.

    변이(실제로 확인): 끝의 [-keep:] 를 [:keep] 으로 바꾸면 최신 주가 잘려 빨개진다.
    """
    cur = {'regions': ['전국'], 'rows': [_row('2024-01-08', [1], [1])]}
    new = {'regions': ['전국'], 'rows': [_row('2023-12-%02d' % d, [d], [d]) for d in (4, 11, 18, 25)]}
    assert [r['p'] for r in U.prepend_older_rows(cur, new, 3, '')] == ['2023-12-18', '2023-12-25', '2024-01-08']
    assert U.prepend_older_rows(cur, {'regions': ['전국'], 'rows': [_row('2024-01-08', [5], [5])]}, 9, '') == cur['rows']


def test_history_cap_is_longer_than_three_years_only_for_sido():
    """시도는 3년보다 길게(그래프 '전체'), 시군구는 용량 때문에 156주 그대로.

    변이(실제로 확인): weeks_hist 를 156 으로 되돌리면 빨개진다(다음 정기 배치가 붙인 과거분을 156주로 잘라 낸다).
    """
    assert U.CONF['weekly']['weeks_hist'] >= 780, '원천 첫 주(2012-05)부터 담기에 모자라다'
    # 앞으로 30년 동안도 원천 첫 주를 자르지 않는다(코드 리뷰 11차 — 20년이면 2032-05 부터 잘랐다)
    import datetime
    weeks_to_2056 = (datetime.date(2056, 12, 31) - datetime.date(2012, 5, 7)).days // 7 + 1
    assert U.CONF['weekly']['weeks_hist'] >= weeks_to_2056, '2056년까지 원천 첫 주를 담기에 모자라다'
    assert U.CONF['weekly']['sgg_hist'] == 156


def test_manual_job_runs_the_backfill_behind_the_same_gate():
    """수동 작업에 backfill-weekly 가 있고, heal 과 같은 게이트·커밋 단계를 탄다.

    변이(실제로 확인): 게이트 단계의 if 에서 backfill-weekly 를 빼면 빨개진다(시험 없이 데이터가 커밋되거나, 커밋이 안 된다).
    """
    t = io.open(os.path.join(ROOT, '.github', 'workflows', 'data-heal.yml'), encoding='utf-8').read()
    assert '          - backfill-weekly' in t
    assert 'python3 tools/update_adv_data.py --backfill-weekly' in t
    assert t.count("|| inputs.job == 'heal-price' || inputs.job == 'backfill-weekly'") == 2, '게이트·커밋 두 단계 모두에 걸려야 한다'
    src = io.open(os.path.join(ROOT, 'tools', 'update_adv_data.py'), encoding='utf-8').read()
    assert "if arg == '--backfill-weekly':" in src and 'prepend_older_rows(cur, new, keep' in src
    assert 'new = fetch_weekly_sido_history()' in src


def test_history_is_fetched_one_region_at_a_time(monkeypatch):
    """과거분은 표 전량이 아니라 지역 하나씩(CLS_ID) 받는다 — 전량 조회는 1시간 제한에 걸렸다(2026-12-05 실사고).

    가짜 원천: 최근 구간은 '전남광주' 통합 마디가 있는 계층, 옛 주(2012)는 두 조각만 값이 있다.
    변이(실제로 확인): need 에 _GJ_OLD 두 조각을 넣지 않으면 옛 주의 전남광주가 None 이라 빨개지고,
          fetch_weekly_sido_history 가 _rone_cls_rows 대신 전량 조회(_rone_recent_rows)로 값을 채우면 호출 기록 대조가 빨개진다.
    """
    names = {n: 100 + i for i, n in enumerate(U.WEEKLY_REGIONS) if n not in ('지방', '전남광주')}
    names.update({'지방권': 300, '전남광주': 301, '전남광주>광주': 302, '전남광주>전남': 303, '서울>강남구': 400})
    asked = []

    def recent(tbl, need, cycle='WK', since=None):
        assert since, '최근 구간만 받아 이름표를 읽는다'
        return [{'CLS_FULLNM': n, 'CLS_ID': c, 'WRTTIME_DESC': '2026-11-30', 'DTA_VAL': '1'} for n, c in names.items()]

    def cls_rows(tbl, cid, cycle='WK'):
        asked.append((tbl, cid))
        if cid == 301:      # 통합 마디는 최근 두 주만
            weeks = [('2026-11-23', 100.0), ('2026-11-30', 101.0)]
        else:
            weeks = [('2012-05-07', 100.0), ('2012-05-14', 102.0 if cid == 302 else 101.0), ('2026-11-23', 100.0), ('2026-11-30', 101.0)]
        return [{'WRTTIME_DESC': d, 'DTA_VAL': str(v)} for d, v in weeks]

    monkeypatch.setattr(U, '_rone_recent_rows', recent)
    monkeypatch.setattr(U, '_rone_cls_rows', cls_rows)
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    out = U.fetch_weekly_sido_history()
    assert out['regions'] == U.WEEKLY_REGIONS
    assert [r['p'] for r in out['rows']] == ['2012-05-14', '2026-11-23', '2026-11-30']
    gj, se = U.WEEKLY_REGIONS.index('전남광주'), U.WEEKLY_REGIONS.index('서울')
    old = out['rows'][0]
    assert old['ma'][se] == 1.0
    assert old['ma'][gj] == round((U.W_GJ * 102 + (1 - U.W_GJ) * 101) / 100.0 * 100 - 100, 4), '통합 마디가 없는 주는 두 조각 가중평균'
    assert out['rows'][-1]['ma'][gj] == 1.0
    ids = {c for _t, c in asked}
    assert 400 not in ids and {301, 302, 303, 300} <= ids, '시도 마디와 두 조각만 받는다(시군구는 받지 않는다)'
    assert len(asked) == 2 * (len(U.WEEKLY_REGIONS) + 2), asked


def test_region_filter_that_is_ignored_stops_the_run(monkeypatch):
    """서버가 CLS_ID 를 무시해 표 전량이 오면 멈춘다 — 조용히 받으면 다시 한 시간이다.

    픽스처: 165993 은 지역 필터가 듣지 않았을 때 주간 매매 표 전량이 오던 실측 건수다. 둘째 경우(1200행, 1000+200 두 쪽)는
    한 지역의 정상 분량을 쪽 나눠 받는 상태다.
    변이(실제로 확인): `if total > 5000` 검사를 지우면 첫 경우가 빨개진다.
    """
    import pytest
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    # 둘째 쪽은 비어 있다 — 검사를 지운 변이에서도 끝없이 돌지 않고 빨개지게(받은 1행을 돌려준다)
    full = iter([{'T': [{'head': [{'list_total_count': 165993}]}, {'row': [{}]}]},
                 {'T': [{'head': [{'list_total_count': 165993}]}, {'row': []}]}])
    monkeypatch.setattr(U, 'http_json', lambda url: next(full))
    with pytest.raises(RuntimeError):
        U._rone_cls_rows('T', 50008)
    pages = iter([{'T': [{'head': [{'list_total_count': 1200}]}, {'row': [{'n': i, 'CLS_ID': 50008} for i in range(1000)]}]},
                  {'T': [{'head': [{'list_total_count': 1200}]}, {'row': [{'n': i, 'CLS_ID': '50008'} for i in range(200)]}]}])
    monkeypatch.setattr(U, 'http_json', lambda url: next(pages))
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    assert len(U._rone_cls_rows('T', 50008)) == 1200


def test_region_rows_keep_only_the_asked_region(monkeypatch):
    """지역 필터가 반쯤만 들어 남의 지역 행이 섞여 와도 물은 지역(CLS_ID) 것만 돌려준다 — 섞인 행이 이 지역 과거분으로
    저장되면 다른 지역 숫자로 덮인다(2026-12-07 코드 리뷰 25차). 픽스처: 한 쪽에 50008 두 행과 50009 한 행.

    변이(실제로 확인): 마지막 거르기를 지우고 got 을 그대로 돌려주면 빨개진다.
    """
    pages = iter([{'T': [{'head': [{'list_total_count': 3}]},
                         {'row': [{'CLS_ID': 50008, 'DTA_VAL': '1'}, {'CLS_ID': 50009, 'DTA_VAL': '9'},
                                  {'CLS_ID': 50008, 'DTA_VAL': '2'}]}]}])
    monkeypatch.setattr(U, 'http_json', lambda url: next(pages))
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    assert [r['DTA_VAL'] for r in U._rone_cls_rows('T', 50008)] == ['1', '2']


def test_backfill_stops_when_a_region_is_missing_or_empty(monkeypatch):
    """시도 마디를 하나라도 못 찾거나 한 지역이 빈손이면 멈춘다 — 개수로만 보던 검사는 몇 곳이 빠져도 통과해, 붙인 수백 주가
    그 칸만 영구히 비었다(2026-12-06 코드 리뷰). 전남광주는 통합 마디가 없어도 되지만 두 조각은 늘 있어야 한다 — 통합 전 주에는
    조각만 있어, 통합 마디가 있어도 조각 하나가 빠지면 옛 주 칸이 빈다(코드 리뷰 2차).

    변이(실제로 확인): miss 검사를 지우면 첫 경우가, 'if not got' 검사를 지우면 둘째 경우가, 조각 검사 줄(miss += …)을 지우면
    셋째 경우가 빨개진다.
    """
    import pytest
    base = {n: 100 + i for i, n in enumerate(U.WEEKLY_REGIONS) if n not in ('지방', '전남광주')}
    base.update({'지방권': 300, '전남광주>광주': 302, '전남광주>전남': 303})
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    rows = lambda tbl, cid, cycle='WK': [{'WRTTIME_DESC': '2012-05-07', 'DTA_VAL': '1'}, {'WRTTIME_DESC': '2012-05-14', 'DTA_VAL': '1'}]

    def recent_of(names):
        return lambda tbl, need, cycle='WK', since=None: [
            {'CLS_FULLNM': n, 'CLS_ID': c, 'WRTTIME_DESC': '2026-11-30', 'DTA_VAL': '1'} for n, c in names.items()]

    monkeypatch.setattr(U, '_rone_cls_rows', rows)
    monkeypatch.setattr(U, '_rone_recent_rows', recent_of(base))
    assert len(U.fetch_weekly_sido_history()['rows']) == 1, '통합 마디 없이 두 조각만 있어도 된다'
    gone = dict(base); gone.pop('울산')
    monkeypatch.setattr(U, '_rone_recent_rows', recent_of(gone))
    with pytest.raises(RuntimeError, match='울산'):
        U.fetch_weekly_sido_history()
    monkeypatch.setattr(U, '_rone_recent_rows', recent_of(base))
    monkeypatch.setattr(U, '_rone_cls_rows', lambda tbl, cid, cycle='WK': [] if cid == base['세종'] else rows(tbl, cid))
    with pytest.raises(RuntimeError, match='세종'):
        U.fetch_weekly_sido_history()
    monkeypatch.setattr(U, '_rone_cls_rows', rows)
    half = dict(base); half['전남광주'] = 301; half.pop('전남광주>광주')
    monkeypatch.setattr(U, '_rone_recent_rows', recent_of(half))
    with pytest.raises(RuntimeError, match='광주'):
        U.fetch_weekly_sido_history()


def test_backfill_change_is_empty_across_a_missing_week(monkeypatch):
    """한 표에 빠진 주가 있으면 이웃 두 날짜가 2주 벌어진다 — 그 변동은 한 주 변동이 아니므로 빈칸(None)으로 둔다. 예전엔 2주
    변동을 한 주 변동으로 영구 기록에 넣어 '10년' 그래프에 튀는 점이 남을 참이었다(2026-12-08 코드 리뷰 29차).
    픽스처: 매매는 세 주(11-16·11-23·11-30), 전세는 11-23 이 빠진 두 주 — 교집합은 11-16·11-30 뿐이고, 12-07 은 정상 한 주.

    원천이 두 표 모두 건너뛴 명절 주(12-14)는 바로 앞 조사일이 맞으므로 값을 둔다(31차).

    변이(실제로 확인): week_apart 가 늘 True 를 돌려주면, 날짜 차가 7일인지로 보면(29차 꼴) 빨개진다.
    """
    names = {n: 100 + i for i, n in enumerate(U.WEEKLY_REGIONS) if n not in ('지방', '전남광주')}
    names.update({'지방권': 300, '전남광주': 301, '전남광주>광주': 302, '전남광주>전남': 303})
    calls = {'n': 0}

    def recent(tbl, need, cycle='WK', since=None):
        return [{'CLS_FULLNM': n, 'CLS_ID': c, 'WRTTIME_DESC': '2026-12-07', 'DTA_VAL': '1'} for n, c in names.items()]

    def cls_rows(tbl, cid, cycle='WK'):
        calls['n'] += 1
        days = ['2026-11-16', '2026-11-23', '2026-11-30', '2026-12-07', '2026-12-21']   # 12-14 는 두 표 모두 건너뛴 명절 주
        if tbl == U.RONE_TBL['jeonse']:
            days = [d for d in days if d != '2026-11-23']
        return [{'WRTTIME_DESC': d, 'DTA_VAL': str(100.0 + i)} for i, d in enumerate(days)]

    monkeypatch.setattr(U, '_rone_recent_rows', recent)
    monkeypatch.setattr(U, '_rone_cls_rows', cls_rows)
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    out = U.fetch_weekly_sido_history()
    se = U.WEEKLY_REGIONS.index('서울')
    by = {r['p']: r for r in out['rows']}
    assert by['2026-11-30']['ma'][se] is None and by['2026-11-30']['je'][se] is None, by['2026-11-30']
    assert by['2026-12-07']['ma'][se] is not None
    assert by['2026-12-21']['ma'][se] is not None, '두 표 모두 건너뛴 명절 주는 원천의 변동을 둔다(매주 받는 길과 같은 규칙, 31차)'
