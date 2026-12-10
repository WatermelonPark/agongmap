# -*- coding: utf-8 -*-
"""그래프 아래 범위 막대 — 기간을 직접 고른다 (2026-12-04 대표 요청).

시장동향(주간·월간)과 기본통계 그래프가 같은 한 벌(rangeBar)을 쓴다. 단추(1년·3년·…)는 그대로 두고, 손잡이를 끌면 그 구간을
그린다. 같이 고친 것: 주간 '3년'과 '전체'가 같은 그림이던 것 — '전체'는 보이는 다른 단추와 같은 구간이면 감춘다.
끌기 자체(포인터 이벤트)는 브라우저가 있어야 해 여기서는 규칙 함수와 배선을 본다.

무엇을 깨뜨리면 빨개지나(각각 실제로 확인):
  - trPeriodHidden 의 dup 줄을 false 로 바꾸면 시군구(156주)에 '전체'가 다시 보여 빨개진다.
  - rangeIdx 의 'key(a)<r.from' 을 '<=' 로 바꾸면 시작 시점이 한 칸 밀려 빨개지고, 'b-a>=1?[a,b]:null' 을 늘 [a,b] 로
    돌려주게 하면(겹치지 않는 구간도 맨 앞 두 칸을 그린다, 2026-12-06 코드 리뷰) 빨개진다.
  - trSetPeriod 에서 TRR[k]=null 을 지우면(단추를 눌러도 직접 고른 구간이 남는다) 빨개진다.
  - rangeIdx 의 'const end=keyEnd||key' 를 'const end=key' 로 바꾸면(연간 계열이 해 전체를 덮지 않는다) 빨개진다.
  - app.css .rb-h 의 width:44px 를 24px 로 줄이면 빨개진다.
"""
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import _js as J  # noqa: E402
import home_src as HS  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')


def _read(p):
    return io.open(os.path.join(ROOT, p), encoding='utf-8').read()


def _periods(src, k):
    m = re.search(r"^  %s:\{.*?periods:(\[\[.*?\]\])" % k, src, re.M)
    return json.loads(m.group(1).replace("'", '"'))


def _run(src, expr):
    out = J.node('\n'.join([J.fn(src, 'trPeriodHidden'), J.fn(src, 'rangeIdx'), J.fn(src, 'trRangeIdx'),
                            'process.stdout.write(JSON.stringify(%s));' % expr]))
    return json.loads(out) if isinstance(out, str) else out


def test_all_button_hides_when_it_repeats_another_button():
    """시군구 주간(156주)은 '3년'이 곧 전 기간이라 '전체'를 감추고, 시도 주간(길다)·월간(120달)은 '전체'를 보인다.

    재현한 상태(2026-12-04 대표 지적): 시군구 주간에서 '3년'과 '전체'가 같은 그림이었다. 픽스처의 행 수는 실제 값이다 — 시군구 156주,
    시도 747주(과거분 붙이기 직후), 월간 120달, 그리고 경계 150주(3년의 95%)·300주(10년 미만).
    변이(실제로 확인): trPeriodHidden 의 dup 을 false 로 바꾸면 156주에 '전체'가 다시 보여 빨개진다.
    """
    src = HS.home_source()
    wk, mo = _periods(src, 'week'), _periods(src, 'month')
    assert [p[0] for p in wk] == ['3개월', '1년', '3년', '10년', '전체'], wk
    shown = lambda ps, have: [p[0] for p, h in zip(ps, _run(src, 'trPeriodHidden(%s,%d)' % (json.dumps(ps), have))) if not h]
    assert shown(wk, 156) == ['3개월', '1년', '3년'], shown(wk, 156)
    assert shown(wk, 150) == ['3개월', '1년', '3년'], '3년의 95% 이상이면 3년이 전 기간을 덮는다'
    assert shown(wk, 747) == ['3개월', '1년', '3년', '10년', '전체']
    assert shown(wk, 300) == ['3개월', '1년', '3년', '전체'], '10년에 못 미치면 10년만 감춘다'
    assert shown(mo, 120) == ['3개월', '1년', '3년', '전체']


def test_picked_range_resolves_by_date_and_stays_inside():
    """고른 구간은 시점 글자로 들고 있다 — 행 수가 다른 지역으로 바꿔도 같은 기간을 가리키고, 없는 쪽은 끝에 붙는다.

    픽스처: 주간 시점 다섯(2020-01-06~02-03, 실제 주간 행의 월요일 날짜 꼴). 2013~2016 을 고른 채 시군구(2023~)로 바꾸면 엉뚱한 첫 두
    주를 그리던 상태(2026-12-06 코드 리뷰)를 '겹치지 않는 구간' 줄이 재현한다.
    변이(실제로 확인): rangeIdx 의 'end(a)<r.from' 을 '<=' 로 바꾸면, 'b-a>=1?[a,b]:null' 을 늘 [a,b] 로 돌려주게 하면 빨개진다.
    """
    src = HS.home_source()
    rows = [{'p': '2020-01-%02d' % d} for d in (6, 13, 20, 27)] + [{'p': '2020-02-03'}]
    q = lambda f, t: _run(src, 'trRangeIdx(%s,{from:"%s",to:"%s"})' % (json.dumps(rows), f, t))
    assert q('2020-01-13', '2020-01-27') == [1, 3]
    assert q('2020-01-10', '2020-01-30') == [1, 3], '사이 날짜는 안쪽 시점으로'
    assert q('2012-05-14', '2030-01-01') == [0, 4]
    assert q('2030-01-01', '2030-06-01') is None, '자료와 겹치지 않는 구간은 null — 단추 규칙으로 돌아간다'
    assert q('2010-01-01', '2020-01-06') is None, '한 시점만 겹쳐도 null(그래프는 두 시점 이상)'
    assert q('2010-01-01', '2020-01-13') == [0, 1]


def test_three_charts_have_the_bar_and_buttons_clear_it():
    """세 그래프(주간·월간·기본통계)에 띠 자리가 있고, 단추를 누르면 직접 고른 구간을 지운다.

    배선 시험이라 픽스처는 실제 홈 소스 그대로다. 재현하는 상태: 손잡이로 고른 뒤 단추를 눌러도 고른 구간이 남아 단추가 안 듣는 것.
    변이(실제로 확인): trSetPeriod 에서 TRR[k]=null 을 지우면, 기본통계 단추에서 ST.range=null 을 지우면 빨개진다.
    """
    html = src = HS.home_source()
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
    """손잡이 누름 면은 44px 이다(누름 면 하한 40px, 화면 규칙). 손잡이 위에서도 세로 스크롤은 된다.

    픽스처는 실제 app.css 그대로다. 변이(실제로 확인): .rb-h 의 width:44px 를 24px 로, touch-action:pan-y 를 none 으로 바꾸면 빨개진다.
    """
    css = _read('app.css')
    m = re.search(r'\.rb-h\{[^}]*\}', css)
    assert m and 'width:44px' in m.group(0), '손잡이 누르는 자리 44px'
    assert re.search(r'\.rb-track\{[^}]*height:44px', css)
    assert 'touch-action:pan-y' in m.group(0), '손잡이 위에서도 세로 스크롤은 돼야 한다'


def test_picked_period_survives_a_short_region(tmp_path=None):
    """사용자가 누른 기간(TRP)은 감춰진 칸이 있는 지역(시군구 156주)을 거쳐도 그대로다 — 실제로 켜는 칸은 TRPE 에만 적는다.

    재현한 상태(2026-12-06 코드 리뷰): 시도(757주)에서 '전체'를 누르고 시군구(156주)를 보고 오면 '3년'으로 바뀌어 있었다.
    변이(실제로 확인): renderTrPeriods 에서 'TRPE[k]=e;' 를 'TRP[k]=e;TRPE[k]=e;' 로 바꾸면 빨개진다.
    """
    src = HS.home_source()
    js = '\n'.join([
        "const TREND={week:{periods:[['3개월',13],['1년',52],['3년',156],['10년',520],['전체',0]]}};",
        "const TRP={week:4}, TRR={week:null}, TRPE={week:1}; const __el={innerHTML:''};",
        "const document={getElementById:()=>__el}; function trendData(){ return null; }",
        J.fn(src, 'trPeriodHidden'), J.fn(src, 'renderTrPeriods'),
        "renderTrPeriods('week',156); const a=[TRP.week,TRPE.week,__el.innerHTML.indexOf('전체')>=0];",
        "renderTrPeriods('week',757); const b=[TRP.week,TRPE.week];",
        "process.stdout.write(JSON.stringify([a,b]));"])
    out = J.node(js)
    a, b = json.loads(out) if isinstance(out, str) else out
    assert a == [4, 2, False], a     # 시군구: '전체' 감춤, 켜는 칸은 '3년', 누른 칸은 그대로
    assert b == [4, 4], b            # 시도로 돌아오면 다시 '전체'


def test_basic_stats_drag_and_size_pivot_rules():
    """기본통계: 끄는 동안은 표를 다시 짓지 않고 차트 애니메이션이 없다. 규모별·짧은 계열·겹치지 않는 계열은 이번 그리기만 단추
    규칙으로 그리고 고른 구간(ST.range)은 남긴다 — 지우면 그 화면을 한 번 보고 돌아올 때 고른 기간이 사라졌다(2026-12-07 코드 리뷰
    22차, 리드타임은 18차). 연간 시점은 해 전체. 기간 줄(#prange)은 그래프 라이브러리를 기다리기 전에 적는다(22차).

    변이(실제로 확인): drawStat 의 'if(!dragging){ buildTable' 을 조건 없이 부르게 하면, statChart 옵션의 animation:false 를 지우면,
          겹치지 않을 때 'else rng=null;' 을 옛 'else ST.range=null;' 로 되돌리면, 규모별 갈래에 'ST.range=null;' 을 되살리면,
          #prange 쓰기를 needChart 뒤로 옮기면 각각 빨개진다.
    """
    d = J.fn(HS.home_source(), 'drawStat')
    assert 'if(!dragging){ buildTable(D,labels,vals,idx,parsed,all); buildMatrix(D,idx,parsed); }' in d
    assert 'maintainAspectRatio:false,animation:false' in d
    size = d[d.index("if(ST.ds==='규모별'){"):d.index('drawSizePivot();return;')]
    assert 'ST.range=null' not in size
    assert 'ST.range=null' not in d, '쓸 수 없는 화면에서도 고른 구간은 지우지 않는다(22차)'
    assert 'let rng=NP<3?null:ST.range;' in d and 'rangeIdx(NP,kLo,rng,kHi)' in d and 'else rng=null;' in d
    assert "x.classList.toggle('on',!rng&&+x.dataset.y===ST.years)" in d
    assert 0 <= d.index("getElementById('prange')") < d.index("if(needChart(statRedraw,'stat'))")
    tr = J.fn(HS.home_source(), 'drawTrendChart')
    assert 'else renderTrPeriods(k,N,true);' in tr and 'TRR[k]=null' not in tr, '시장동향도 겹치지 않으면 TRR 을 남긴다(22차)'
    assert '(noRange||!TRR[k])&&TRPE[k]===i' in J.fn(HS.home_source(), 'renderTrPeriods')
    assert 'kLo=i=>isYr(parsed[i])?parsed[i].y*12+1:pk(parsed[i])' in d, '연간 시점의 시작은 그 해 1월'
    assert 'ST.range={from:kLo(x),to:kHi(y)}' in d


def test_handle_events_are_counted_only_when_the_range_moves():
    """끌기 없이 누르기만 하면 기록하지 않고, 키는 멈춘 뒤 한 번만 기록한다(2026-12-06 코드 리뷰 — 키 30번에 30건이 쌓였다).

    변이(실제로 확인): end 의 'if(el._moved)' 갈래를 지워 늘 기록하게 하면 빨개진다.
    """
    bar = J.fn(HS.home_source(), 'rangeBar')
    assert 'if(el._moved)el._o.done(); };' in bar
    assert 'el._kt=setTimeout(()=>el._o.done(),800)' in bar and 'el._o.done();\n    const hd' not in bar
    # 끌기가 남으면 기본통계 표가 멈춘다 — 주 단추만 받고, 포인터를 놓쳐도 끝낸다(코드 리뷰 2차)
    assert "if(e.button!==0)return;" in bar and "addEventListener('lostpointercapture',end)" in bar
    # 기간 단추는 기다리던 키 기록을 지운다
    src = HS.home_source()
    assert "rbCancelLog(k+'-range');" in J.fn(src, 'trSetPeriod')
    assert "ST.range=null; rbCancelLog('stat-range');" in src


def test_annual_years_count_when_the_range_touches_them():
    """연간 계열(해=1~12월)은 고른 구간과 조금이라도 겹치는 해를 넣는다 — 월간에서 2015.06~2020.03 을 고르고 연간으로 바꾸면
    2015~2020 이 나와야 한다. 예전엔 끝 달(해×12+12)로만 견줘 2020년이 빠졌다(2026-12-06 코드 리뷰 2차).

    변이(실제로 확인): rangeIdx 의 'const end=keyEnd||key' 를 'const end=key' 로 바꾸면 빨개진다.
    """
    src = HS.home_source()
    ys = list(range(2013, 2023))
    lo = 'i=>%s[i]*12+1' % json.dumps(ys)
    hi = 'i=>%s[i]*12+12' % json.dumps(ys)
    got = _run(src, 'rangeIdx(%d,%s,{from:2015*12+6,to:2020*12+3},%s)' % (len(ys), lo, hi))
    assert [ys[got[0]], ys[got[1]]] == [2015, 2020], got
    # 연간에서 고른 2016~2018 은 월간으로 가도 해 전체(1월~12월)
    mo = [y * 12 + m for y in range(2015, 2020) for m in range(1, 13)]
    got = _run(src, 'rangeIdx(%d,i=>%s[i],{from:2016*12+1,to:2018*12+12})' % (len(mo), json.dumps(mo)))
    assert [mo[got[0]], mo[got[1]]] == [2016 * 12 + 1, 2018 * 12 + 12], got


def test_leadtime_hides_the_bar_and_narrow_presets_keep_their_width():
    """리드타임은 범위 막대가 없다 — 앞 데이터셋의 막대가 남으면 끌 때 drawStat 이 없는 STATS['리드타임']을 읽다 멈췄다.
    단추가 최소 폭보다 좁게 고른 구간(월간 '3개월' = 3시점)은 그 폭을 최소로 본다 — 예전엔 손잡이를 안쪽으로 옮기면 반대쪽이
    바깥으로 밀렸다(2026-12-06 코드 리뷰 3차).

    최소 폭은 구간이 손잡이 밖에서 바뀔 때만 정한다 — 움직일 때마다 지금 폭으로 다시 재면 한 번 넓힌 뒤 단추 폭으로 돌아갈 수
    없었다(코드 리뷰 5차).

    변이(실제로 확인): drawLeadtime 의 'rb.hidden=true' 를 지우면, min 을 옛 'el._o.n>40?4:1' 로 되돌리면, drawLeadtime 에
    'ST.range=null;' 을 되살리면(고른 기간이 지워지던 것, 코드 리뷰 18차) 빨개진다.
    """
    src = HS.home_source()
    lead = J.fn(src, 'drawLeadtime')
    assert 'rb.hidden=true' in lead and 'ST.range=null' not in lead   # 고른 구간은 리드타임을 다녀와도 남는다(18차)
    bar = J.fn(src, 'rangeBar')
    assert 'const min=()=>el._floor;' in bar
    assert 'if(el._floor==null||o.a!==el._a||o.b!==el._b)el._floor=Math.min(N>40?4:1,Math.max(1,o.b-o.a));' in bar


def test_overlapping_handles_pick_by_press_point():
    """두 손잡이의 누름 면(44px)이 겹치면 위에 놓인 끝 손잡이만 잡혀, 오른쪽 끝에서는 시작 손잡이를 끌 수 없었다(월간 '3개월',
    2026-12-06 코드 리뷰 4차). 겹치면 누른 자리로 고른다 — 시작 왼쪽은 시작, 끝 오른쪽은 끝, 사이는 가까운 쪽. 거의 붙었을 때(8px 미만)만
    첫 움직임 방향으로 고른다. 4차 때는 늘 방향으로 골라, 휴대폰 '1년'(사이 약 23px)에서 끝 손잡이를 왼쪽으로 끌면 시작이 움직여
    구간을 좁힐 수 없었다(코드 리뷰 5차). 픽스처: 시작 100px·끝 123px(휴대폰 주간 1년), 붙은 두 손잡이 200·205px.

    사이의 가운데는 구간 옮기기('w')다 — 가까운 손잡이로만 보내면 좁은 구간을 옆으로 옮길 수 없었다(코드 리뷰 6차).
    변이(실제로 확인): pickHandle 의 마지막 'return \'w\'' 를 가까운 쪽으로 바꾸면, 손잡이 6px 줄을 지우면, 겹칠 때 pickHandle 을
    부르지 않으면 빨개진다.
    """
    src = HS.home_source()
    bar = J.fn(src, 'rangeBar')
    assert 'h=pickHandle(x,xa,xb); }' in bar and 'if(xb-xa<44)' not in bar, '손잡이를 누르면 늘 누른 자리로 판정한다(코드 리뷰 9차)'
    assert "if(d.h==='?'){ if(i===d.i0)return; d.h=i<d.i0?'a':'b'; }" in bar
    out = J.node('\n'.join([J.fn(src, 'pickHandle'), 'process.stdout.write(JSON.stringify(['
                            'pickHandle(90,100,123),pickHandle(104,100,123),pickHandle(111,100,123),pickHandle(121,100,123),'
                            'pickHandle(130,100,123),pickHandle(202,200,205),'
                            'pickHandle(310,300,350),pickHandle(325,300,350),pickHandle(340,300,350),'
                            'pickHandle(415,400,500),pickHandle(430,400,500),pickHandle(450,400,500)]));']))
    got = json.loads(out) if isinstance(out, str) else out
    # 가운데(111px)는 구간 옮기기 — 휴대폰 '1년'에서 구간을 옆으로 옮길 수 없던 것(코드 리뷰 6차)
    assert got[:6] == ['a', 'a', 'w', 'b', 'b', '?'], got
    # 사이 50px(휴대폰 월간 '3년')도 가운데는 옮기기, 손잡이 가까이(12.5px 안)는 그 손잡이(코드 리뷰 9차)
    assert got[6:9] == ['a', 'w', 'b'], got
    # 사이가 넓으면(100px) 손잡이 누름 면 반쪽(22px)까지 손잡이
    assert got[9:] == ['a', 'w', 'w'], got


def test_drag_end_redraws_only_after_a_move():
    """끌기가 끝날 때 움직였을 때만 다시 그리고, 기다리던 프레임 그리기를 지운다 — 누르기만 하거나 막대 위에서 세로로 밀면
    (pointercancel) 기본통계 표와 그래프를 통째로 다시 지었다(2026-12-06 코드 리뷰 8차). 배선 시험이라 픽스처는 실제 소스다.

    변이(실제로 확인): end 의 'if(el._moved){ el._o.draw();' 를 조건 없이 그리게 하면, cancelAnimationFrame 줄을 지우면 빨개진다.
    """
    bar = J.fn(HS.home_source(), 'rangeBar')
    end = bar[bar.index('const end=e=>'):bar.index("addEventListener('pointerup',end)")]
    assert 'if(raf){ cancelAnimationFrame(raf); raf=0; }' in end
    assert 'if(el._moved||el._stale){ el._stale=false; el._o.draw(); }' in end   # 건너뛴 그리기가 있으면 움직이지 않아도(13차)
    assert end.count('el._o.draw()') == 1


def test_drag_ends_even_without_pointer_capture_and_size_view_drops_the_key_log():
    """잡기(setPointerCapture)가 실패해도 막대 밖에서 손을 떼면 끌기가 끝난다 — 창에서도 pointerup 을 받는다. 남으면 기본통계 표가
    멈췄다. 규모별로 바꾸면 키로 옮긴 뒤 기다리던 '직접' 기록을 지운다(2026-12-06 코드 리뷰 9차). 배선 시험이라 픽스처는 실제 소스다.

    변이(실제로 확인): 창의 pointerup 줄을 지우면, 규모별 갈래의 rbCancelLog 를 지우면 빨개진다.
    """
    src = HS.home_source()
    bar = J.fn(src, 'rangeBar')
    assert "window.addEventListener('pointerup',wEnd);" in bar
    d = J.fn(src, 'drawStat')
    size = d[d.index("if(ST.ds==='규모별'){"):d.index('drawSizePivot();return;')]
    assert "rbCancelLog('stat-range');" in size and 'rbEl._drag=null;' in size


def test_drag_needs_a_real_sideways_move_and_one_pointer():
    """끌기는 가로로 6px 넘게, 세로보다 크게 움직여야 시작한다 — 막대 위에서 세로로 스크롤할 때 1~2px 흔들림만으로 구간이 밀리고
    '직접' 기록이 남았다. 끄는 중에는 다른 손가락을 무시하고, 잡은 손가락이 뗄 때만 끝낸다. Home·End 는 손잡이를 끝까지 보낸다
    (2026-12-06 코드 리뷰 10차). 배선 시험이라 픽스처는 실제 소스다 — 흔들림 문턱은 휴대폰 폭 실제 터치로 따로 확인했다(커밋 메시지).

    변이(실제로 확인): 문턱 줄('if(!d.go){ …')을 지우면, pointerdown 의 'if(el._drag)return;' 을 지우면, Home·End 를 표에서 빼면 빨개진다.
    """
    bar = J.fn(HS.home_source(), 'rangeBar')
    assert 'if(!d.go){ const dx=Math.abs(e.clientX-d.x0), dy=Math.abs(e.clientY-d.y0); if(dx<6||dx<dy)return; d.go=true; }' in bar
    assert 'if(el._drag)return;' in bar and "if(!d||e.pointerId!==d.id)return;" in bar
    assert 'e.pointerId!==el._drag.id' in bar
    assert 'Home:-n,End:n' in bar


def test_handles_follow_the_move_and_the_bar_reports_its_real_limits():
    """손잡이는 움직인 만큼만 따라간다(손가락 자리로 튀지 않는다). 창의 귀는 잡은 손가락이 끝날 때 뗀다. 그래프 라이브러리를 기다리는
    동안은 끄는 중에 다시 그리지 않는다. 슬라이더는 실제로 갈 수 있는 범위를 알린다. 주간 눈금은 한 해(52주)를 넘으면 '연.월'.
    초점 고리는 형광(--mark)이 아니라 남색(--brand) — 형광은 결론 숫자에만 쓴다(2026-12-06 코드 리뷰 11차).
    배선 시험이라 픽스처는 실제 소스다 — 손잡이 따라가기는 휴대폰 폭 실제 터치로 따로 확인했다(커밋 메시지).

    변이(실제로 확인): 'a' 갈래를 옛 'set(Math.min(i,d.b-M),d.b)' 로 되돌리면, 다시 그리기 예약의 Chart 조건을 빼면, 끝 손잡이
    aria-valuemin 을 0 으로 두면, 눈금 문턱을 70 으로 되돌리면, 초점 고리를 --mark 로 되돌리면 빨개진다.
    """
    src = HS.home_source()
    bar = J.fn(src, 'rangeBar')
    assert 'set(Math.min(d.a+(i-d.i0),d.b-M),d.b)' in bar and 'set(d.a,Math.max(d.b+(i-d.i0),d.a+M))' in bar
    assert "window.removeEventListener('pointerup',wEnd);" in bar and '{once:true}' not in bar
    assert "if(!raf&&(typeof Chart!=='undefined'||!el._drag))raf=requestAnimationFrame(()=>{ raf=0; if(!el.hidden)el._o.draw(); });" in bar, '키 이동은 늘 그리고, 숨은 막대는 그리지 않는다(코드 리뷰 12차)'
    pos = J.fn(src, 'rbPos')
    assert "['.rb-hb',b,'끝',Math.min(N-1,a+F),N-1]" in pos and "hd.setAttribute('aria-valuemin',lo)" in pos
    tr = J.fn(src, 'drawTrendChart')   # 주간 눈금은 해를 넘기면 '연.월' — 수(n>52)로 가르면 1년 보기(52주)가 '월/일'로 남았다(20차)
    assert "if(k==='week'&&spansYear)return" in tr and 'const spansYear=n>=40&&String(rows[0].p).slice(0,4)!==String(rows[n-1].p).slice(0,4);' in tr   # 짧은 구간은 '월/일'(21차)
    css = _read('app.css')
    assert '.rb-h:focus-visible::before{box-shadow:0 0 0 3px var(--brand)}' in css


def test_hiding_the_bar_aborts_the_drag_completely():
    """막대를 감추는 쪽(리드타임·규모별)은 끌기를 끊는 함수(_abort)를 부른다 — 끌기만 지우면 기다리던 프레임 그리기가 옛 데이터셋의
    drawStat 을 불러 STATS['리드타임'](없음)을 읽다 멈췄고 창의 귀도 남았다(2026-12-06 코드 리뷰 12차). 배선 시험이라 픽스처는 실제 소스다.

    변이(실제로 확인): _abort 의 cancelAnimationFrame 을 지우면, drawLeadtime 이 _abort 를 부르지 않으면 빨개진다.
    """
    src = HS.home_source()
    bar = J.fn(src, 'rangeBar')
    ab = bar[bar.index('el._abort=()=>'):]
    ab = ab[:ab.index('};') + 2]
    assert 'cancelAnimationFrame(raf)' in ab and "window.removeEventListener('pointerup',wEnd)" in ab and 'clearTimeout(el._kt)' in ab
    assert 'if(rb._abort)rb._abort();' in J.fn(src, 'drawLeadtime')
    d = J.fn(src, 'drawStat')
    assert 'if(rbEl._abort)rbEl._abort();' in d[d.index("if(ST.ds==='규모별'){"):d.index('drawSizePivot();return;')]


def test_held_bar_redraws_what_it_skipped_and_hiding_aborts():
    """손잡이를 쥔 채(움직이지 않고) 다른 계열이 도착하면, 끌기 중이라 건너뛴 표·막대를 손을 뗄 때 다시 그린다 — 예전엔 움직였을
    때만 그려 옛 계열의 표와 띠가 남았다. 시점 수가 바뀌면 끌기를 끊고 다시 짓는다. 시장동향 막대를 감출 때도 끌기·키 기록을
    끊고, 마우스로 누른 손잡이는 초점을 받아 화살표가 듣는다(2026-12-07 코드 리뷰 13차). 배선 시험이라 픽스처는 실제 소스다.

    변이(실제로 확인): drawStat 의 'else rbEl._stale=true;' 를 지우면, renderTrRange 의 _abort 호출을 지우면, pointerdown 의
    focus 줄을 지우면 빨개진다.
    """
    src = HS.home_source()
    d = J.fn(src, 'drawStat')
    assert 'const dragging=!!(rbEl&&rbEl._drag&&rbEl._o&&rbEl._o.n===NP);' in d and 'else rbEl._stale=true;' in d
    bar = J.fn(src, 'rangeBar')
    assert 'if(el._drag){ rbPos(el,o.a,o.b); el._stale=true; return; }' in bar
    assert 'if(el._drag&&el._o&&el._o.n!==N&&el._abort)el._abort();' in bar
    assert 'el.hidden=N<3; if(el.hidden){ if(el._abort)el._abort(); return; }' in bar
    assert "hd.focus({preventScroll:true})" in bar[bar.index("addEventListener('pointerdown'"):bar.index("addEventListener('pointermove'")]
    assert 'if(hide){ el.hidden=true; if(el._abort)el._abort();' in J.fn(src, 'renderTrRange')


def test_chart_wait_is_one_per_screen():
    """그래프 라이브러리를 기다리는 동안 같은 화면이 스무 번 다시 그려도, 도착하면 마지막 한 번만 다시 그린다 — 범위 막대를 키로
    옮길 때마다 기다림이 쌓여 표까지 스무 번 다시 지었다(2026-12-07 코드 리뷰 13차). 이름(key) 없는 호출은 예전처럼 하나씩 건다.

    변이(실제로 확인): needChart 의 'if(key==null)' 를 'if(true)' 로 바꿔 이름을 무시하면(옛 동작) 빨개진다.
    """
    src = HS.home_source()
    js = '\n'.join([
        "let __res; const __p=new Promise(r=>{__res=r;}); const window={}; function loadChart(){ return __p; }",
        "const CHART_WAIT={};", J.fn(src, 'needChart'),
        "const got=[]; for(let i=0;i<20;i++)needChart(()=>got.push(i),'stat');",
        "needChart(()=>got.push('x')); needChart(()=>got.push('y'));",
        "__res(); setTimeout(()=>process.stdout.write(JSON.stringify(got)),0);"])
    out = J.node(js)
    got = json.loads(out) if isinstance(out, str) else out
    assert sorted(map(str, got)) == ['19', 'x', 'y'], got
    assert 'const CHART_WAIT={};' in src


def test_basic_stats_and_leadtime_share_one_chart_wait():
    """기본통계와 리드타임은 같은 그래프 자리(statChart)라 기다림 이름도 같다 — 라이브러리를 받는 동안 '매매지수 → 리드타임 →
    매매지수'로 바꾸면, 이름 없는 리드타임 기다림이 마지막에 돌아 단추는 매매지수인데 리드타임 표·그래프가 남았다(2026-12-07 코드
    리뷰 14차). 배선 시험이라 픽스처는 실제 소스다(이름별 하나만 거는 동작은 test_chart_wait_is_one_per_screen 이 잰다).

    변이(실제로 확인): drawLeadtime 의 ,'stat' 을 지우면, statRedraw 를 늘 drawStat 으로 바꾸면 빨개진다.
    """
    src = HS.home_source()
    assert "if(needChart(statRedraw,'stat'))" in J.fn(src, 'drawStat')
    assert "if(needChart(statRedraw,'stat'))" in J.fn(src, 'drawLeadtime')
    # 도착 때 그때 고른 데이터셋으로 그린다 — 기다림을 건 쪽으로 그리면 '리드타임 → 규모별' 뒤 리드타임이 덮였다(코드 리뷰 15차)
    assert J.fn(src, 'statRedraw').count("ST.ds==='리드타임'") == 1
