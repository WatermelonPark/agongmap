# -*- coding: utf-8 -*-
"""시도 리포트의 위치 축과 절 이동 줄(2026-12-01 대표 요청 — 참고 사이트 두 곳 검토).

재현하는 실제 상태(2026-11-30 라이브, 375px): 서울 리포트는 8,300px 인데 장 안에서 옮겨 다닐 길이 없었고, 판정 문장의 '4.2배'가 다른 시도보다
큰지 그 장에서는 알 수 없었다. '숫자로 보면'은 칸이 다섯이라 어느 폭에서도 마지막 줄이 비었다.
픽스처: 생성기를 먼저 돌린 저장소의 구워진 리포트(게이트와 같은 순서)와 합성 판정.
"""
import io
import os
import re
import sys

import pytest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'tests'))
import _css as C  # noqa: E402
import _js as J  # noqa: E402
import make_sido_pages as M  # noqa: E402
import sido_zones as SZ  # noqa: E402
import weekly_moves as WM  # noqa: E402


def _page(z):
    f = os.path.join(ROOT, 'zone', z, 'index.html')
    if not os.path.exists(f):
        pytest.skip('구워진 페이지가 없다: %s' % z)
    return io.open(f, encoding='utf-8').read()


def _css():
    return io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read()


def _calc():
    rows = [dict(z='전국', agg=True, ratio=0.6, ctxt='1세대 부족(1년 적정물량의 1.8배)', cdir='부족'),
            dict(z='서울', agg=False, ratio=1.4, ctxt='2세대 부족(1년 적정물량의 4.2배)', cdir='부족'),
            dict(z='충남', agg=False, ratio=-0.6, ctxt='3세대 여유(1년 적정물량의 1.8배)', cdir='여유'),
            dict(z='경기', agg=False, ratio=0.26, ctxt='4세대 부족(1년 적정물량의 0.8배)', cdir='부족')]
    return {'H': 12, 'zones': rows}


def test_strip_marks_this_region_among_the_others_on_the_hub_axis():
    """위치 축은 허브 막대와 같은 축(_gx·gauge_bg)이다: 다른 시도는 눈금(집계는 빼고), 이 지역은 표지와 이름·배수·방향. 부족할수록 왼쪽이다.
    변이(각각 확인): ticks 에서 agg 를 거르지 않으면 눈금 수, _gx 대신 100-_gx 를 쓰면 방향, me 를 눈금에도 찍으면 수 단정이 빨개진다.
    픽스처: 집계 하나와 부족·여유·균형 세 시도의 합성 판정."""
    c = _calc()
    s = M.position_strip('서울', c)
    ticks = [float(x) for x in re.findall(r'<i style="left:([\d.]+)%"></i>', s)]
    mark = float(re.search(r'class="zp-m" style="left:([\d.]+)%', s).group(1))
    assert sorted(ticks) == sorted(round(M._gx(r), 1) for r in (-0.6, 0.26)), ticks
    assert mark == round(M._gx(1.4), 1) and mark < min(ticks), '부족이 클수록 왼쪽이다'
    assert '>서울 4.2배 부족</b>' in s and M.gauge_bg() in s
    far = M.position_strip('충남', c)
    assert float(re.search(r'class="zp-m" style="left:([\d.]+)%', far).group(1)) > mark and '>충남 1.8배 여유</b>' in far


def test_strip_of_an_aggregate_compares_instead_of_ranking_among():
    """전국·수도권·지방은 시도 가운데 하나가 아니다 — 집계 장은 'N개 시도와 견준 위치'이고 시도가 모두 눈금이다. 시도 장은 'N개 시도 가운데 위치'.
    N 은 막대에 찍힌 시도 수 — 판정한 시도(SZ.graded)다(2026-12-11 판정 보류 지역은 막대에 없다, test_no_grade).
    변이(확인): agg 갈래를 빼면, 막대 제목의 수를 N_SIDO 로 되돌리면(2026-12-11) 빨개진다. 픽스처: 위 합성 판정의 전국과 서울."""
    agg, one = M.position_strip('전국', _calc()), M.position_strip('서울', _calc())
    assert len(re.findall(r'<i style="left:', agg)) == 3, '집계 장에서는 시도가 모두 눈금이다'
    n = '%d개 시도' % len(SZ.graded(_calc()['zones']))
    assert '<h3>%s와 견준 위치</h3>' % n in agg and 'aria-label="%s와 견준 전국의 자리' % n in agg
    assert '<h3>%s 가운데 위치</h3>' % n in one and 'aria-label="%s 가운데 서울의 자리' % n in one


def test_strip_names_the_cuts_and_is_read_aloud():
    """눈금 이름은 등급 컷(cut_mult)에서 나오고(손 숫자 없음), 그림의 읽어 줄 글에 세대수와 방향이 있다. 순위 숫자는 적지 않는다(축은 배수, 순위는
    zone_order 라 어긋날 수 있다). 비율이 없는 장은 그리지 않는다.
    변이(각각 확인): cuts 를 손 글자('3배')로 바꾸면, aria-label 에서 ctxt 를 빼면, 이름표를 '3위 서울 4.2배'로 바꾸면 빨개진다.
    픽스처: 위 합성 판정, 비율이 빈 서울."""
    s = M.position_strip('서울', _calc())
    for c in SZ.GRADE_CUTS:
        if c:
            assert '>%s</small>' % SZ.cut_mult(c, 12) in s
    assert '2세대 부족(1년 적정물량의 4.2배)' in re.search(r'aria-label="([^"]*)"', s).group(1)
    assert not re.search(r'\d+\s*(위|번째|등)', re.sub(r'<[^>]+>', ' ', s)), s
    c = _calc()
    c['zones'][1]['ratio'] = None
    assert M.position_strip('서울', c) == ''


@pytest.mark.parametrize('z', [z for z in SZ.ORDER])
def test_jump_row_follows_the_first_paragraph_and_every_target_exists(z):
    """절 이동 줄은 <main> 첫 요소(숫자 문단, D3) 바로 뒤에 하나 있고, 줄의 칸은 모두 그 장에 있는 절이며 화면 순서와 같다.
    변이(각각 확인): _JUMP_SLOT 을 summary_html 앞으로 옮기면(첫 요소 규칙), JUMP 에 없는 절을 더하면(있는 절만 싣는 거르기를 빼고), 순서를 바꾸면
          빨개진다. 픽스처: 구워진 리포트 19장."""
    s = _page(z)
    m = re.search(r'<main id="main"><section class="zsum">.*?</section><nav class="zjump" aria-label="[^"]+"><div class="wrap">(.*?)</div></nav>', s, re.S)
    assert m and s.count('class="zjump"') == 1 and M._JUMP_SLOT not in s
    ids = re.findall(r'<a href="#([\w-]+)">', m.group(1))
    at = [s.index('id="%s"' % i) for i in ids]
    assert ids[0] == 'calc' and ids[-1] == 'others' and at == sorted(at), ids
    assert len(ids) >= 3 and s.count('class="zpos"') == (0 if z in SZ.NO_GRADE else 1)   # 판정 보류 장에는 위치 막대가 없다


def test_jump_row_lists_only_what_is_on_the_page_and_calls_it_by_its_heading():
    """없는 절의 칸은 만들지 않는다. 시군구가 하나뿐인 장(세종)의 시군구 절은 제목이 '주간 아파트 시세'라 칸 이름도 '주간'이다(전수리뷰 Z1-7 — 세종에는
    '시군구'를 쓰지 않는다). 변이(각각 확인): jump_nav 의 if 를 빼면, lab 갈래를 빼면 빨개진다.
    픽스처: 절 둘만 있는 글, 제목이 다른 시군구 절 둘, 구워진 세종 장."""
    html = M.jump_nav('<section id="calc"></section><section id="others"></section>')
    assert re.findall(r'href="#([\w-]+)"', html) == ['calc', 'others']
    sec = '<section class="zwk" id="weekly-sgg"><div class="wrap"><h2>%s</h2></div></section>'
    assert '<a href="#weekly-sgg">시군구</a>' in M.jump_nav(sec % '서울 시군구 주간·월간 아파트 시세')
    assert '<a href="#weekly-sgg">주간</a>' in M.jump_nav(sec % '세종 주간 아파트 시세')
    nav = re.search(r'<nav class="zjump".*?</nav>', _page('세종'), re.S).group(0)
    assert '시군구' not in nav, nav


def _jump_dom(js, posts):
    """zone.js 를 합성 DOM 에 올린다 — 절 이동 줄(셋)과 절(세로 자리 500·1500·3000, 글 묶음은 900). 줄은 400 에서 시작해 위에 붙는다."""
    return r'''
function A(h){ this.h=h; this.a={}; this.offsetLeft=0; this.offsetWidth=40; }
A.prototype.getAttribute=function(k){ return k==='href'?this.h:(this.a[k]===undefined?null:this.a[k]); };
A.prototype.setAttribute=function(k,v){ this.a[k]=v; };
A.prototype.removeAttribute=function(k){ delete this.a[k]; };
A.prototype.insertAdjacentHTML=function(p,t){ if(p!=='afterend') throw new Error(p); links.splice(links.indexOf(this)+1,0,new A(/href='([^']+)'/.exec(t)[1])); };
var links=[new A('#calc'),new A('#quarter'),new A('#others')], Y=0, AT={calc:500,quarter:1500,others:3000}, q=[], win={};
var posts=%s?{id:'',getBoundingClientRect:function(){ return {top:900-Y}; }}:null;
var bar={clientWidth:300,scrollLeft:0};
var J={querySelector:function(s){ return s==="a[href='#calc']"?links[0]:null; },querySelectorAll:function(){ return links; },
  getBoundingClientRect:function(){ return {bottom:Math.max(0,400-Y)+48}; },firstElementChild:bar};
var document={querySelectorAll:function(){ return []; },querySelector:function(s){ return s==='.zjump'?J:s==='.zposts'?posts:null; },
  getElementById:function(i){ if(i==='posts') return posts&&posts.id==='posts'?posts:null;
    return AT[i]?{getBoundingClientRect:function(){ return {top:AT[i]-Y}; }}:null; }};
var window={addEventListener:function(t,f){ win[t]=f; }}, setTimeout=function(f){ q.push(f); return q.length; };
%s
function now(y){ Y=y; win.scroll(); win.scroll(); var n=q.length; q.splice(0).forEach(function(f){ f(); });
  return [links.filter(function(a){ return a.a['aria-current']==='true'; }).map(function(a){ return a.h; }),n]; }
var start=links.filter(function(a){ return a.a['aria-current']; }).length;
process.stdout.write(JSON.stringify({links:links.map(function(a){ return a.h; }),start:start,at:[440,860,1460,2960,0].map(now)}));
''' % ('true' if posts else 'false', js)


def test_script_adds_the_posts_chip_and_marks_the_section_being_read():
    """zone.js: 글 묶음이 있는 장에서만 '글' 칸을 '숫자' 뒤에 끼우고(글은 뒤 단계가 채운다), 줄 밑에 닿은 절 가운데 마지막 것 하나에
    aria-current 를 단다. 맨 위로 돌아가면 표시가 없다. 스크롤 한 번에 한 번만 센다(앞 부름이 끝나기 전 부름은 버린다).
    변이(각각 확인): PS.id="posts" 를 빼면(글 칸의 표시가 서지 않는다), aria-current 를 다는 줄을 class 로 바꾸면, removeAttribute 를 빼면(표시가
          둘), if(!JT) 를 빼면 빨개진다. 픽스처: 위 합성 DOM(글 묶음이 있는 장·없는 장)."""
    got = J.node(_jump_dom(M.zone_js(), True))
    assert got['links'] == ['#calc', '#posts', '#quarter', '#others'] and got['start'] == 0, got
    assert [x[0] for x in got['at']] == [['#calc'], ['#posts'], ['#quarter'], ['#others'], []], got
    assert [x[1] for x in got['at']] == [1] * 5, '스크롤마다 겹쳐 센다: %s' % got
    none = J.node(_jump_dom(M.zone_js(), False))
    assert none['links'] == ['#calc', '#quarter', '#others'] and [x[0] for x in none['at']][:2] == [['#calc'], ['#calc']], none


def test_pressed_chip_is_the_marked_chip_and_focus_is_not_hidden():
    """칸을 누르면 그 절이 줄 밑 scroll-padding 자리에 서고, 판정선(줄 아래끝 + zone.js 의 여유)이 그 자리보다 아래라 누른 칸이 켜진다 — 넓은 화면에서
    판정선이 3px 모자라 '분기표'를 누르면 '글'에 표시됐다(2026-12-01 리뷰). 자리는 붙은 줄(넓은 화면은 위 내비까지)보다 아래라 제목도, Shift+Tab 으로
    올라온 초점도 줄 밑에 숨지 않는다(절마다 scroll-margin 을 두던 때는 초점이 40px 전부 가려졌다).
    변이(각각 확인): zone.js 의 여유를 +12 로 줄이면(넓은 화면), scroll-padding 을 40px·96px 로 줄이면, 넓은 화면 선택자를 html:has(.zjump) 로 되돌리면
          (desk.css 가 이긴다), 절마다 scroll-margin 을 되살리면 빨개진다.
    픽스처: 저장소 app.css 의 줄 높이·붙는 자리와 zone.js 의 글자."""
    css = _css()
    bar = int(re.search(r'min-height:(\d+)px', [b for m, _s, b in C.find(css, '.zjump a') if not m][0]).group(1)) + 1
    top = {m: int(re.search(r'top:(\d+)(?:px)?', b).group(1)) for m, _s, b in C.find(css, '.zjump') if 'top:' in b}
    wide = ('@media(min-width:1024px)',)
    pad = {m: int(re.search(r'scroll-padding-top:(\d+)px', b).group(1))
           for s in ('html:has(.zjump)', 'html:has(body[data-desk] .zjump)') for m, _s, b in C.find(css, s)}
    # 넓은 화면의 기본 자리(68px)는 뒤에 오는 desk.css 에 있다 — 같은 무게의 선택자면 그쪽이 이겨 절 제목이 줄 밑에 숨는다(2026-12-01 실측)
    desk = io.open(os.path.join(ROOT, 'desk.css'), encoding='utf-8').read()
    assert [s for _m, s, b in C.rules(desk) if 'scroll-padding-top' in b] == ['html:has(body[data-desk])']
    assert [m for m, _s, _b in C.find(css, 'html:has(body[data-desk] .zjump)')] == [wide]
    assert set(pad) == {(), wide} and top[()] == 0 and top[wide] > 0, (pad, top)
    slack = int(re.search(r'getBoundingClientRect\(\)\.bottom\+(\d+)', M.zone_js()).group(1))
    for m in ((), wide):
        end = top[m] + bar
        assert end < pad[m] <= end + slack, (m, end, pad[m], slack)
    assert 'scroll-margin-top' not in ''.join(b for _m, s, b in C.rules(css) if 'section[id]' in s), '자리를 두 번 더한다'


def test_number_cells_leave_no_hole():
    """'숫자로 보면' 첫 칸(답과 식)은 한 줄을 다 써서, 남은 네 칸이 두 열·네 열 어느 쪽에서도 줄을 채운다. 변이(확인): 규칙을 지우면 빨개진다.
    픽스처: 저장소 app.css 와 구워진 서울 장."""
    assert '#calc .zgrid .zcell:first-child{grid-column:1/-1}' in _css()
    s = _page('서울')
    grid = re.search(r'<section id="calc">.*?<div class="zgrid">(.*?)</section>', s, re.S).group(1)
    assert (grid.count('<div class="zcell">') - 1) % 2 == 0, '칸 수가 바뀌었다 — 남는 칸이 짝수가 아니면 375px 마지막 줄이 빈다'


def test_region_sentence_names_every_tied_place():
    """시군구 요약 문장은 표시값이 같은 곳을 모두 적는다(지역을 꼽는 문장 규칙) — 같은 회차에 홈 '이번 주' 묶음은 '군포·용인 기흥구'인데 전국 리포트는
    '군포'만 적었다(2026-12-01 리뷰). 이름 줄은 같은 함수(weekly_moves.who_text)다. 조사는 이름 줄의 끝 글자로 센다.
    변이(각각 확인): tied 대신 rows[0]['name'] 을 쓰면, 12주 누적에서 hi·lo 를 한 곳만 적으면, 두 끝이 같은 갈래를 빼면 빨개진다.
    픽스처: 1위·꼴찌·12주 누적 1위의 표시값이 각각 같은 두 곳(0.524·0.516 은 둘 다 +0.52%)인 합성 표 줄."""
    def row(name, ma, ma12):
        return dict(name=name, ma=ma, ma12=ma12, sma=1, oma=0, je=0.0, je12=0.0, sje=0, oje=0)
    rows = [row('가구', 0.524, 2.004), row('나군', 0.516, 2.001), row('다구', -0.3, 0.1), row('라구', -0.304, -1.0)]
    s = M._wk_lead('서울', rows)
    assert '가장 많이 오른 곳은 가구·나군(+0.52%), 가장 많이 내린 곳은 라구·다구(-0.30%)입니다.' in s, s
    assert '가구·나군(+2.00%)이 가장 높고 라구(-1.00%)가 가장 낮습니다.' in s, s
    # 두 끝의 표시값이 같으면 높고 낮은 곳이 없다 — '서귀포·제주가 가장 높고 제주·서귀포가 가장 낮습니다'(제주 2026-04-13 회차, 재검토)
    same = M._wk_lead('제주', [row('가시', 0.1, -0.431), row('나시', -0.1, -0.429)])
    assert '최근 %d주 누적 매매는 2곳 모두 -0.43%%입니다.' % WM.CUM_WEEKS in same and '가장 높고' not in same, same
