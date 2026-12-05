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
    cur = {'regions': ['전국'], 'rows': [_row('2024-01-08', [1], [1])]}
    new = {'regions': ['전국'], 'rows': [_row('2023-12-%02d' % d, [d], [d]) for d in (4, 11, 18, 25)]}
    assert [r['p'] for r in U.prepend_older_rows(cur, new, 3, '')] == ['2023-12-18', '2023-12-25', '2024-01-08']
    assert U.prepend_older_rows(cur, {'regions': ['전국'], 'rows': [_row('2024-01-08', [5], [5])]}, 9, '') == cur['rows']


def test_history_cap_is_longer_than_three_years_only_for_sido():
    """시도는 3년보다 길게(그래프 '전체'), 시군구는 용량 때문에 156주 그대로."""
    assert U.CONF['weekly']['weeks_hist'] >= 780, '원천 첫 주(2012-05)부터 담기에 모자라다'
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
    """서버가 CLS_ID 를 무시해 표 전량이 오면 멈춘다 — 조용히 받으면 다시 한 시간이다."""
    import pytest
    monkeypatch.setattr(U, 'http_json', lambda url: {'T': [{'head': [{'list_total_count': 165993}]}, {'row': [{}]}]})
    with pytest.raises(RuntimeError):
        U._rone_cls_rows('T', 50008)
    pages = iter([{'T': [{'head': [{'list_total_count': 1200}]}, {'row': [{'n': i} for i in range(1000)]}]},
                  {'T': [{'head': [{'list_total_count': 1200}]}, {'row': [{'n': i} for i in range(200)]}]}])
    monkeypatch.setattr(U, 'http_json', lambda url: next(pages))
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    assert len(U._rone_cls_rows('T', 50008)) == 1200
