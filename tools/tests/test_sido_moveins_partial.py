# -*- coding: utf-8 -*-
"""시도 입주물량 연도 표·그림의 '창 경계 해'는 덜 찬 분기 합이다(백로그 59).

앞으로 3년 창은 달력 1월에서 시작하지 않는다(예: 2026Q3~2029Q2). 그래서 마지막 해(2029)는 두 분기만 들어오는데,
표는 그 해를 그냥 '예정'으로, 그림은 한 해 막대처럼 보여 줬다. 이제 표의 구분에 '(일부 분기)'를 달고,
그림에서는 그 해를 뺀 사실을 읽어 줄 글에 적는다. 값 자체는 원천 합 그대로 둔다(비율로 쪼개지 않는다).

⚠️ 실데이터의 창 모양에 기대지 않는다 — 다음 분기 데이터가 들어오면 경계 해가 꽉 차서 이 시험이 빨개진다
(2026-11-22 CI 실패가 그랬다). 저장소 자료를 복사해 **마지막 해에서 마지막 분기들을 떼어** 덜 찬 해를 만든다.
"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import content_check as CK   # noqa: E402
import content_tables as CT  # noqa: E402


def _partial_data():
    """저장소 자료의 복사본에서 서울의 마지막 해를 '덜 찬 해'(분기 1개)로 만든다 — 날짜·창 모양과 무관하다."""
    data = copy.deepcopy(CT.load())
    occ = data['occupancy']
    rows = occ['rows']
    last = max(r['p'] for r in rows)
    last_y = str(last)[:4]
    last_year = [r['p'] for r in rows if str(r['p']).startswith(last_y)]
    if len(last_year) >= 2:                 # 마지막 한 분기만 남기고 뗀다
        drop = set(last_year[1:])
        occ['rows'] = [r for r in rows if r['p'] not in drop]
    return data


def _quarters(data, key):
    """시도 키의 연도별 분기 수 — 창 경계 해를 데이터에서 찾는다(날짜를 박지 않는다)."""
    qn = {}
    for p, _v, _e in CT._series_rows(data['occupancy'], key):
        y = str(p)[:4]
        qn[y] = qn.get(y, 0) + 1
    return qn


def test_partial_boundary_year_is_marked_in_the_table():
    """분기가 4개 미만인 해만 '(일부 분기)'로 적고, 꽉 찬 해는 예전 표기 그대로 둔다.

    변이(실제로 확인): moveins 의 `if qn[y] < 4` 표시를 지우면 이 시험이 빨개진다.
    픽스처: 저장소 자료를 복사해 서울의 마지막 해에서 마지막 분기들을 떼어 만든 덜 찬 해.
    """
    data = _partial_data()
    qn = _quarters(data, '서울')
    _head, rows, note = CT.moveins(data, '서울')
    part = [r for r in rows if '일부 분기' in r[2]]
    assert part, '복사본에 덜 찬 해를 만들지 못했다 — 시험이 헛돈다'
    for r in part:
        assert qn[r[0]] < 4, (r, qn[r[0]])
    full = [r for r in rows if '일부 분기' not in r[2]]
    assert full and all(qn[r[0]] == 4 for r in full), '꽉 찬 해를 일부로 표시했다'
    assert '들어온 분기만 합산' in note, note


def test_chart_drops_the_partial_year_and_says_so():
    """그림 막대에서는 덜 찬 해를 빼고, 뺐다는 사실을 읽어 줄 글에 적는다 — 반쪽 해를 한 해처럼 그리지 않는다.

    변이(실제로 확인): _chart_moveins 의 `if y not in part` 를 지우면 이 시험이 빨개진다.
    픽스처: 같은 복사본의 시도 차트.
    """
    data = _partial_data()
    qn = _quarters(data, '서울')
    ch = CT._chart_moveins(data, '서울')
    ys = [p[0] for p in ch['series'][0]['points']]
    part = [y for y, n in qn.items() if n < 4]
    assert part, '복사본에 덜 찬 해가 없다 — 시험이 헛돈다'
    assert ys and all(qn[y] == 4 for y in ys), (ys, part)
    assert all(y not in ys for y in part), (ys, part)
    assert '덜 찬 해' in ch['alt'] and all(y in ch['alt'] for y in part), ch['alt']
    assert ch['cards'], '카드가 비었다 — 그림 부품이 통째로 빠졌다'


# ── 덜 찬 해의 값 자리표(2026-12-01) ─────────────────────────────────────────────────────────────
# 1~3분기 입주를 한 해 적정물량으로 나눠 부산 2029년이 43% 대신 33%, 인천이 100% 대신 75%로 발행됐다(글 아홉 편, 제목 두 편).

def _ends(data, key):
    """(덜 찬 해, 꽉 찬 해) — 복사본에서 찾는다."""
    qn = _quarters(data, key)
    part = [y for y, n in sorted(qn.items()) if n < 4]
    full = [y for y, n in sorted(qn.items()) if n == 4]
    assert part and full, '복사본에 덜 찬 해나 꽉 찬 해가 없다 — 시험이 헛돈다'
    return part[-1], full[-1]


def test_share_of_a_partial_year_uses_the_quarters_that_are_in():
    """덜 찬 해의 share 는 들어온 분기만큼의 적정물량과 견준다. 꽉 찬 해는 예전처럼 한 해(분기 × 4)다.

    변이(실제로 확인): sido_share 의 len(quarters_in(…)) 를 4 로 되돌리면 첫 단정이 빨개진다.
    픽스처: 서울의 마지막 해가 분기 하나뿐인 복사본.
    """
    data = _partial_data()
    part, full = _ends(data, '서울')
    ref = float(CT._zones(data)['서울']['ref'])
    by = {r[0]: int(r[1].replace(',', '')) for r in CT.moveins(data, '서울')[1]}
    assert CT.value(data, 'share', ['서울', part]) == '%d%%' % int(round(by[part] / ref * 100)), part
    assert CT.value(data, 'share', ['서울', part]) != '%d%%' % int(round(by[part] / (ref * 4) * 100)), '두 셈이 같은 값이라 시험이 헛돈다'
    assert CT.value(data, 'share', ['서울', full]) == '%d%%' % int(round(by[full] / (ref * 4) * 100)), full


def test_values_of_a_partial_year_say_which_quarters():
    """세대 수에는 '(1분기)'가 붙고 span 은 '2029년 1분기'라고 말한다. 꽉 찬 해에는 둘 다 붙지 않는다(새 분기가 들어오면 저절로 사라진다).

    변이(실제로 확인): value 의 moveins 갈래에서 part 를 빼면 첫 단정이, sido_span 이 part 를 빼고 돌려주면 둘째가,
          part_quarters 가 네 분기에도 글자를 내면 셋째가 빨개진다.
    """
    data = _partial_data()
    part, full = _ends(data, '서울')
    assert CT.value(data, 'moveins', ['서울', part]).endswith('세대(1분기)'), CT.value(data, 'moveins', ['서울', part])
    assert CT.value(data, 'span', ['서울', part]) == '%s년 1분기' % part
    assert CT.value(data, 'span', ['서울', full]) == '%s년' % full and CT.value(data, 'moveins', ['서울', full]).endswith('세대')
    assert CT.value(data, 'moveins', ['서울']).endswith('세대'), '연도를 적지 않은 자리표까지 바뀌었다'


def test_quarter_span_names_the_first_and_last_quarter():
    """'1~3분기'(끝 해), '3~4분기'(첫 해), '2분기'(한 분기). 변이(실제로 확인): part_quarters 가 q[-1] 대신 len(q) 를 쓰면 빨강."""
    def lab(*qs):
        d = {'occupancy': {'regions': ['서울'], 'rows': [{'p': '2029Q%d' % q, 'v': [10]} for q in qs]}}
        return CT.part_quarters(d, '서울', '2029')
    assert (lab(1, 2, 3), lab(3, 4), lab(2), lab(1, 2, 3, 4), lab()) == ('1~3분기', '3~4분기', '2분기', '', '')


def test_span_is_for_sidos_and_known_years_only():
    """도시 이름·자료에 없는 해·꼴이 다른 인자는 거부한다 — 도시 목록은 분기로 잘리지 않는다.

    변이(실제로 확인): value 의 span 갈래에서 _is_zone 막이를 지우면 첫 단정(도시 이름이 기다림으로 떨어져 글이 영영 안 구워진다)이,
          sido_span 의 빈 해 막이를 지우면 둘째가, table 의 값 전용 목록에서 span 을 빼면 셋째가 빨개진다.
    """
    data = _partial_data()
    for args in (['수원', '2029'], ['서울', '1999'], ['서울'], ['서울', '29']):
        with pytest.raises(CT.TableError) as e:
            CT.value(data, 'span', args)
        assert not isinstance(e.value, CT.Pending), (args, str(e.value))
    with pytest.raises(CT.TableError) as e:
        CT.table(data, 'span', ['서울', '2029'])
    assert '표가 아니라 값' in str(e.value)


def test_manuscript_check_asks_for_the_span_once_per_region_and_year():
    """덜 찬 해를 말하면서 span 이 없는 글은 ※ 한 줄(처음 나온 줄). span 이 있거나 꽉 찬 해·도시면 조용하다.

    변이(실제로 확인): part_notes 의 span 확인을 지우면 둘째 단정이, seen 을 지우면 첫 단정(줄 수)이, `if part` 를 지우면 셋째가 빨개진다.
    """
    data = _partial_data()
    part, full = _ends(data, '서울')
    ph = '{{v:share:서울:%s}}' % part
    text = '첫 줄\n%s 그리고 {{v:moveins:서울:%s}}\n다시 %s\n' % (ph, part, ph)
    got = CK.part_notes(text, data)
    assert [ln for ln, _ in got] == [2] and '{{v:span:서울:%s}}' % part in got[0][1], got
    assert CK.part_notes(text + '{{v:span:서울:%s}} 입주\n' % part, data) == []
    assert CK.part_notes('{{v:share:서울:%s}} {{v:share:수원:2029}}\n' % full, data) == []
