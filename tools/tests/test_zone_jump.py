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
import _js as J  # noqa: E402
import make_sido_pages as M  # noqa: E402
import sido_zones as SZ  # noqa: E402


def _page(z):
    f = os.path.join(ROOT, 'zone', z, 'index.html')
    if not os.path.exists(f):
        pytest.skip('구워진 페이지가 없다: %s' % z)
    return io.open(f, encoding='utf-8').read()


def _calc():
    rows = [dict(z='전국', agg=True, ratio=0.6, ctxt='1세대 부족(1년 적정물량의 1.8배)', cdir='부족'),
            dict(z='서울', agg=False, ratio=1.4, ctxt='2세대 부족(1년 적정물량의 4.2배)', cdir='부족'),
            dict(z='충남', agg=False, ratio=-0.6, ctxt='3세대 여유(1년 적정물량의 1.8배)', cdir='여유'),
            dict(z='경기', agg=False, ratio=0.26, ctxt='4세대 부족(1년 적정물량의 0.8배)', cdir='부족')]
    return {'H': 12, 'zones': rows}


def test_strip_marks_this_region_among_the_others_on_the_hub_axis():
    """위치 축은 허브 막대와 같은 축(_gx·gauge_bg)이다: 다른 시도는 눈금(집계는 빼고), 이 지역은 표지와 이름·배수·방향. 부족할수록 왼쪽이다.
    변이(각각 확인): ticks 에서 agg 를 거르지 않으면 눈금 수, _gx 대신 100-_gx 를 쓰면 방향, me 를 눈금에도 찍으면 수 단정이 빨개진다."""
    c = _calc()
    s = M.position_strip('서울', c)
    ticks = [float(x) for x in re.findall(r'<i style="left:([\d.]+)%"></i>', s)]
    mark = float(re.search(r'class="zp-m" style="left:([\d.]+)%', s).group(1))
    assert sorted(ticks) == sorted(round(M._gx(r), 1) for r in (-0.6, 0.26)), ticks
    assert mark == round(M._gx(1.4), 1) and mark < min(ticks), '부족이 클수록 왼쪽이다'
    assert '>서울 4.2배 부족</b>' in s and M.gauge_bg() in s
    far = M.position_strip('충남', c)
    assert float(re.search(r'class="zp-m" style="left:([\d.]+)%', far).group(1)) > mark and '>충남 1.8배 여유</b>' in far
    agg = M.position_strip('전국', c)
    assert len(re.findall(r'<i style="left:', agg)) == 3, '집계 장에서는 시도가 모두 눈금이다'


def test_strip_names_the_cuts_and_is_read_aloud():
    """눈금 이름은 등급 컷(cut_mult)에서 나오고(손 숫자 없음), 그림의 읽어 줄 글에 세대수와 방향이 있다. 순위 숫자는 적지 않는다(축은 배수, 순위는
    zone_order 라 어긋날 수 있다). 비율이 없는 장은 그리지 않는다.
    변이(확인): cuts 를 손 글자('3배')로 바꾸고 GRADE_CUTS 를 고치면, aria-label 에서 ctxt 를 빼면, '번째' 문구를 넣으면 빨개진다."""
    s = M.position_strip('서울', _calc())
    for c in SZ.GRADE_CUTS:
        if c:
            assert '>%s</small>' % SZ.cut_mult(c, 12) in s
    assert '2세대 부족(1년 적정물량의 4.2배)' in re.search(r'aria-label="([^"]*)"', s).group(1)
    assert '번째' not in s and '위<' not in s
    c = _calc()
    c['zones'][1]['ratio'] = None
    assert M.position_strip('서울', c) == ''


@pytest.mark.parametrize('z', [z for z in SZ.ORDER])
def test_jump_row_follows_the_first_paragraph_and_every_target_exists(z):
    """절 이동 줄은 <main> 첫 요소(숫자 문단, D3) 바로 뒤에 하나 있고, 줄의 칸은 모두 그 장에 있는 절이며 화면 순서와 같다.
    변이(각각 확인): _JUMP_SLOT 을 summary_html 앞으로 옮기면(첫 요소 규칙), JUMP 에 없는 절을 더하면(있는 절만 싣는 거르기를 빼고), 순서를 바꾸면
          빨개진다."""
    s = _page(z)
    m = re.search(r'<main id="main"><section class="zsum">.*?</section><nav class="zjump" aria-label="[^"]+"><div class="wrap">(.*?)</div></nav>', s, re.S)
    assert m and s.count('class="zjump"') == 1 and M._JUMP_SLOT not in s
    ids = re.findall(r'<a href="#([\w-]+)">', m.group(1))
    at = [s.index('id="%s"' % i) for i in ids]
    assert ids[0] == 'calc' and ids[-1] == 'others' and at == sorted(at), ids
    assert len(ids) >= 3 and s.count('class="zpos"') == 1


def test_jump_row_lists_only_what_is_on_the_page():
    """없는 절의 칸은 만들지 않는다(세종은 시군구 표가 다르고, 시세 자료가 없으면 '시세'가 없다). 변이(확인): jump_nav 의 if 를 빼면 빨개진다."""
    html = M.jump_nav('<section id="calc"></section><section id="others"></section>')
    assert re.findall(r'href="#([\w-]+)"', html) == ['calc', 'others']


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
          둘), if(!JT) 를 빼면 빨개진다."""
    got = J.node(_jump_dom(M.zone_js(), True))
    assert got['links'] == ['#calc', '#posts', '#quarter', '#others'] and got['start'] == 0, got
    assert [x[0] for x in got['at']] == [['#calc'], ['#posts'], ['#quarter'], ['#others'], []], got
    assert [x[1] for x in got['at']] == [1] * 5, '스크롤마다 겹쳐 센다: %s' % got
    none = J.node(_jump_dom(M.zone_js(), False))
    assert none['links'] == ['#calc', '#quarter', '#others'] and [x[0] for x in none['at']][:2] == [['#calc'], ['#calc']], none


def test_number_cells_leave_no_hole():
    """'숫자로 보면' 첫 칸(답과 식)은 한 줄을 다 써서, 남은 네 칸이 두 열·네 열 어느 쪽에서도 줄을 채운다. 변이(확인): 규칙을 지우면 빨개진다."""
    css = io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read()
    assert '#calc .zgrid .zcell:first-child{grid-column:1/-1}' in css
    s = _page('서울')
    grid = re.search(r'<section id="calc">.*?<div class="zgrid">(.*?)</section>', s, re.S).group(1)
    assert (grid.count('<div class="zcell">') - 1) % 2 == 0, '칸 수가 바뀌었다 — 남는 칸이 짝수가 아니면 375px 마지막 줄이 빈다'
