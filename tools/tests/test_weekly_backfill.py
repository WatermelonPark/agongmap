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
