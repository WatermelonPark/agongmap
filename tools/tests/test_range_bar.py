# -*- coding: utf-8 -*-
"""그래프 아래 범위 막대 — 기간을 직접 고른다 (2026-12-04 대표 요청).

시장동향(주간·월간)과 기본통계 그래프가 같은 한 벌(rangeBar)을 쓴다. 단추(1년·3년·…)는 그대로 두고, 손잡이를 끌면 그 구간을
그린다. 같이 고친 것: 주간 '3년'과 '전체'가 같은 그림이던 것 — '전체'는 보이는 다른 단추와 같은 구간이면 감춘다.
끌기 자체(포인터 이벤트)는 브라우저가 있어야 해 여기서는 규칙 함수와 배선을 본다.

무엇을 깨뜨리면 빨개지나(각각 실제로 확인):
  - trPeriodHidden 의 dup 줄을 false 로 바꾸면 시군구(156주)에 '전체'가 다시 보여 빨개진다.
  - trRangeIdx 의 'rows[a].p<r.from' 을 '<=' 로 바꾸면 시작 시점이 한 칸 밀려 빨개진다.
  - trSetPeriod 에서 TRR[k]=null 을 지우면(단추를 눌러도 직접 고른 구간이 남는다) 빨개진다.
  - app.css .rb-h 의 width:44px 를 24px 로 줄이면 빨개진다.
"""
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import _js as J  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')


def _read(p):
    return io.open(os.path.join(ROOT, p), encoding='utf-8').read()


def _periods(src, k):
    m = re.search(r"^  %s:\{.*?periods:(\[\[.*?\]\])" % k, src, re.M)
    return json.loads(m.group(1).replace("'", '"'))


def _run(src, expr):
    out = J.node('\n'.join([J.fn(src, 'trPeriodHidden'), J.fn(src, 'trRangeIdx'),
                            'process.stdout.write(JSON.stringify(%s));' % expr]))
    return json.loads(out) if isinstance(out, str) else out


def test_all_button_hides_when_it_repeats_another_button():
    """시군구 주간(156주)은 '3년'이 곧 전 기간이라 '전체'를 감추고, 시도 주간(길다)·월간(120달)은 '전체'를 보인다."""
    src = _read('home-stats.js')
    wk, mo = _periods(src, 'week'), _periods(src, 'month')
    assert [p[0] for p in wk] == ['3개월', '1년', '3년', '10년', '전체'], wk
    shown = lambda ps, have: [p[0] for p, h in zip(ps, _run(src, 'trPeriodHidden(%s,%d)' % (json.dumps(ps), have))) if not h]
    assert shown(wk, 156) == ['3개월', '1년', '3년'], shown(wk, 156)
    assert shown(wk, 150) == ['3개월', '1년', '3년'], '3년의 95% 이상이면 3년이 전 기간을 덮는다'
    assert shown(wk, 747) == ['3개월', '1년', '3년', '10년', '전체']
    assert shown(wk, 300) == ['3개월', '1년', '3년', '전체'], '10년에 못 미치면 10년만 감춘다'
    assert shown(mo, 120) == ['3개월', '1년', '3년', '전체']


def test_picked_range_resolves_by_date_and_stays_inside():
    """고른 구간은 시점 글자로 들고 있다 — 행 수가 다른 지역으로 바꿔도 같은 기간을 가리키고, 없는 쪽은 끝에 붙는다."""
    src = _read('home-stats.js')
    rows = [{'p': '2020-01-%02d' % d} for d in (6, 13, 20, 27)] + [{'p': '2020-02-03'}]
    q = lambda f, t: _run(src, 'trRangeIdx(%s,{from:"%s",to:"%s"})' % (json.dumps(rows), f, t))
    assert q('2020-01-13', '2020-01-27') == [1, 3]
    assert q('2020-01-10', '2020-01-30') == [1, 3], '사이 날짜는 안쪽 시점으로'
    assert q('2012-05-14', '2030-01-01') == [0, 4]
    a, b = q('2030-01-01', '2030-06-01')
    assert 0 <= a < b <= 4, '구간 밖을 가리켜도 두 시점은 남긴다'


def test_three_charts_have_the_bar_and_buttons_clear_it():
    """세 그래프(주간·월간·기본통계)에 띠 자리가 있고, 단추를 누르면 직접 고른 구간을 지운다. 판 표식도 함께 올랐다."""
    html, src = _read('index.html'), _read('home-stats.js')
    for i in ('week-range', 'month-range', 'stat-range'):
        assert '<div class="rbar" id="%s" hidden></div>' % i in html, i
    assert 'TRP[k]=i; TRR[k]=null;' in J.fn(src, 'trSetPeriod')
    assert 'ST.years=+b.dataset.y; ST.range=null;' in src
    draw = J.fn(src, 'drawTrendChart')
    assert 'renderTrPeriods(k,N)' in draw, '기간 단추는 고른 지역의 행 수로 감춘다(시도는 길고 시군구는 짧다)'
    assert 'renderTrRange(k,P,a,b,shortSgg)' in draw
    assert 'rangeBar(rbEl,' in J.fn(src, 'drawStat') and 'rangeBar(el,' in J.fn(src, 'renderTrRange')
    bar = J.fn(src, 'rangeBar')
    assert 'role="slider"' in bar and "addEventListener('keydown'" in bar, '손잡이는 키보드로도 움직인다'


def test_handles_are_touch_sized():
    css = _read('app.css')
    m = re.search(r'\.rb-h\{[^}]*\}', css)
    assert m and 'width:44px' in m.group(0), '손잡이 누르는 자리 44px'
    assert re.search(r'\.rb-track\{[^}]*height:44px', css)
    assert 'touch-action:pan-y' in m.group(0), '손잡이 위에서도 세로 스크롤은 돼야 한다'
