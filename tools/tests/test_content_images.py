# -*- coding: utf-8 -*-
"""글 그림(2026-12-01): 우리가 그린 그림만 싣고, 누르면 글 위 확대 창으로 열린다.

재현하는 실제 상태
- 단지·GTX 글 31편이 다른 서비스의 지도·앱 화면 65장을 싣고 있었다(원고 규칙은 11-07 에 앱 시세 화면만 막고 지도 화면은 두었다).
- 그림을 누르면 새 탭에 원본 파일만 열려, 휴대폰에서는 닫을 자리가 없었다(대표 지적).
"""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _css as CSS                 # noqa: E402
import _js as J                    # noqa: E402
import content_check as CK         # noqa: E402
import content_md as CM            # noqa: E402
import make_content_pages as MC    # noqa: E402


@pytest.mark.parametrize('src,ours', [
    ('img/eunma-daechi-table-type.png', True), ('img/byeokjeokgol8-yeongtong-table-price.png', True), ('img/areum4-imae-trades.png', True),
    ('img/eunma-daechi-thumb.png', True), ('img/eunma-daechi-place.svg', True), ('img/x-chart-jeonse.svg', True), ('/share/post-a.png', True),
    ('img/eunma-daechi-map.png', False), ('img/eunma-daechi-academy.png', False), ('img/seongsan-siyeong-mapo-price.png', False),
    ('img/gtx-b-byeollae-price-xi.png', False), ('img/x-location.png', False), ('/content/danji/img/a-table-type.png', True),
])
def test_only_our_drawings_are_allowed(src, ours):
    """파일 이름 꼬리로 우리가 그린 그림만 고른다. 지금까지 쓴 지도(-map)·학원가(-academy)·시세 화면(-price)은 모두 걸리고 표 그림의
    '-table-price' 는 걸리지 않는다.
    변이(확인): OWN_IMG 의 꼬리 목록에 map 을 더하면, '/share/' 예외를 빼면 빨개진다."""
    assert (not CM.foreign_images('![a](%s)' % src)) is ours, src


def test_outside_addresses_are_not_ours():
    """바깥 서버의 그림은 이름이 우리 꼴이어도 싣지 않는다(남의 서버 그림을 끌어다 쓰지 않는다).
    변이(확인): OWN_IMG 를 주소 머리에서 묶지 않으면(`^` 를 빼면) 빨개진다."""
    assert CM.foreign_images('![a](https://example.com/img/a-table.png)')
    assert CM.foreign_images('![a](//example.com/content/danji/img/a-table.png)') and CM.foreign_images('![a](https://example.com/a.png)')


def test_generator_drops_what_is_not_ours():
    """생성기는 우리 것이 아닌 그림을 빼고 굽는다 — 원고가 검사 전에 배치에 먼저 걸려도 화면에 나가지 않는다. 그림 하나만 있던 줄은 줄째로
    빠지고, 문장 속 그림은 그림만 빠진다.
    변이(확인): build_page 에서 drop_foreign_images 를 빼면, 줄째로 빼는 갈래를 빼면(빈 문단) 빨개진다."""
    md = '앞 문단\n\n![위치](img/a-map.png)\n\n![평형별 시세](img/a-table-type.png)\n\n글 ![x](img/a-academy.png) 끝\n'
    got = CM.drop_foreign_images(md)
    assert got == '앞 문단\n\n\n![평형별 시세](img/a-table-type.png)\n\n글  끝\n'
    assert CM.drop_foreign_images('그대로\n\n![t](img/a-table-x.png)\n') == '그대로\n\n![t](img/a-table-x.png)\n'
    src = open(MC.__file__.replace('.pyc', '.py'), encoding='utf-8').read()
    assert 'fill_placeholders(CM.drop_foreign_images(strip_lead_thumb(body_md))' in src


def test_manuscript_check_stops_at_the_line(tmp_path):
    """원고 검사는 그 줄을 ✗ 로 짚는다(발행 워크플로가 멈추는 자리) — 생성기가 빼고 구워도 원고와 파일은 남기 때문이다.
    변이(확인): check_post 에서 foreign_images 반복을 빼면 빨개진다."""
    body = ('---\ntitle: 시흥 아파트 입주물량, 시험 글입니다\nsummary: 시흥 아파트 입주물량을 말하는 시험 원고입니다. 요약은 마흔 자를 넘겨야 검사를 지나갑니다.\ndate: 2026-11-29\nupdated: 2026-11-29\nsection: city\n---\n\n'
            '## 첫 절\n\n문단.\n\n![위치](img/a-map.png)\n')
    p = tmp_path / 'content' / 'city'
    p.mkdir(parents=True)
    f = p / 'a.md'
    f.write_text(body, encoding='utf-8')
    probs, _waits, _rel = CK.check_post(str(f), CK.CT.load(), root=str(tmp_path), lenient=True)
    hit = [(ln, why) for ln, why in probs if 'img/a-map.png' in why]
    assert hit == [(13, hit[0][1])] and '우리가 그린 그림만' in hit[0][1], probs


# ── 확대 창 ───────────────────────────────────────────────────────────────────
def test_view_script_is_only_where_a_picture_is():
    """확대 창 스크립트는 그림이 있는 글에만 실린다. 링크는 원본(target=_blank) 그대로라 스크립트가 없어도 열린다.
    변이(확인): VIEW_JS 를 조건 없이 붙이면, 링크의 target 을 빼면 빨개진다."""
    src = open(MC.__file__.replace('.pyc', '.py'), encoding='utf-8').read()
    assert "VIEW_JS if 'class=\"cimg\"' in body_html else ''" in src
    got = MC.content_img_src('<p><img src="img/a-table-x.png" alt="표" loading="lazy"></p>', 'danji')
    assert got.count('target="_blank" rel="noopener"') == 2 and 'class="cimg"' in got


DOM = r'''
var LOG=[], WIN={}, DOC={};
function El(t){ this.tag=t; this.kids=[]; this.on={}; this.cls={}; this.style={}; this.at={}; this.open=false; this.hidden=false; this.complete=true; this.naturalWidth=1080; this.clientWidth=360; this.offsetWidth=1080; this.offsetHeight=462; var me=this;
  this.classList={add:function(c){me.cls[c]=1},remove:function(c){delete me.cls[c]},contains:function(c){return !!me.cls[c]},toggle:function(c,on){ if(on) me.cls[c]=1; else delete me.cls[c]; }}; }
El.prototype.appendChild=function(k){ this.kids.push(k); k.up=this; return k; };
El.prototype.addEventListener=function(n,f){ (this.on[n]=this.on[n]||[]).push(f); };
El.prototype.fire=function(n,e){ (this.on[n]||[]).forEach(function(f){ f(e||{}); }); };
El.prototype.setAttribute=function(k,v){ this.at[k]=v; };
El.prototype.focus=function(){ LOG.push('focus '+this.name); };
El.prototype.getBoundingClientRect=function(){ return {left:0,top:0,width:360,height:154}; };
El.prototype.showModal=function(){ this.open=true; };
El.prototype.close=function(){ this.open=false; this.fire('close'); };
El.prototype.all=function(){ return this.kids.reduce(function(a,k){ return a.concat([k],k.all()); },[]); };
var body=new El('body'), html=new El('html');
var document={createElement:function(t){return new El(t)},body:body,documentElement:html,on:{},addEventListener:function(n,f){ (this.on[n]=this.on[n]||[]).push(f); }};
var window={HTMLDialogElement:%(dlg)s,on:{},addEventListener:function(n,f){ (this.on[n]=this.on[n]||[]).push(f); }};
var HTMLDialogElement=window.HTMLDialogElement;
var history={pushState:function(){ LOG.push('push'); },back:function(){ LOG.push('back'); (window.on.popstate||[]).forEach(function(f){ f({}); }); }};
var fig=new El('figure'), a=new El('a'), img=new El('img'); a.name='그림 링크'; a.href='https://x/content/danji/img/a-table.png'; img.alt='평형별 시세';
a.closest=function(s){ return s==='.cfig'?fig:a; }; fig.querySelector=function(){ return img; };
function press(o){ var e=Object.assign({target:{closest:function(){ return a; }},button:0,prevented:false,preventDefault:function(){ this.prevented=true; }},o||{}); (document.on.click||[]).forEach(function(f){ f(e); }); return e; }
%(src)s
function part(c){ return body.all().filter(function(k){ return k.className===c; })[0]; }
var out={};
%(run)s
process.stdout.write(JSON.stringify(out));
'''


def _view(run, dialog=True):
    src = re.sub(r'^<script>|</script>$', '', MC.VIEW_JS)
    dlg = 'function(){}' if dialog else 'undefined'
    js = DOM % {'dlg': dlg, 'src': src, 'run': run}
    js = js.replace('var HTMLDialogElement=window.HTMLDialogElement;', 'var HTMLDialogElement=window.HTMLDialogElement; if(HTMLDialogElement) HTMLDialogElement.prototype.showModal=function(){};')
    return J.node(js)


def test_view_opens_over_the_article_and_closes_four_ways():
    """누르면 새 탭이 아니라 글 위 창이 열리고(그림·이름), 닫기 단추·그림 밖·뒤로 가기·Esc(dialog 의 close) 로 닫힌다. 닫으면 열 때 넣은
    방문 기록을 되돌리고(한 번만), 눌렀던 링크로 초점이 돌아간다.
    변이(확인): preventDefault 를 빼면 첫째, popstate 처리기를 빼면 '뒤로', close 의 HIST 되돌리기를 빼면 'x', W 의 바깥 누름을 빼면 '밖',
    FROM.focus 를 빼면 초점 단정이 빨개진다."""
    out = _view('''
      out.prevent=press().prevented; var D=part('cview'); out.open=D.open; out.src=part('cview-w').kids[0].src; out.cap=part('cview-c').textContent; out.label=D.at['aria-label']; out.lock=html.classList.contains('cview-on');
      part('cview-x').fire('click'); out.x=[D.open,html.classList.contains('cview-on'),LOG.slice()]; LOG.length=0;
      press(); history.back(); out.back=[D.open,LOG.slice()]; LOG.length=0;
      press(); part('cview-w').fire('click',{target:part('cview-w')}); out.outside=D.open; LOG.length=0;
      press(); D.close(); out.esc=[D.open,LOG.slice()];
    ''')
    assert out['prevent'] and out['open'] and out['src'].endswith('/a-table.png') and out['cap'] == '평형별 시세'
    assert out['label'] == '평형별 시세 크게 보기' and out['lock']
    assert out['x'] == [False, False, ['push', 'back', 'focus 그림 링크']]
    assert out['back'] == [False, ['push', 'back', 'focus 그림 링크']]
    assert out['outside'] is False and out['esc'] == [False, ['push', 'back', 'focus 그림 링크']]


def test_view_leaves_new_tab_presses_and_old_browsers_alone():
    """Ctrl·Shift·가운데 단추로 누르면(새 탭으로 열려는 것) 가로채지 않는다. 창을 못 여는 브라우저에서는 원본 링크 그대로다.
    변이(확인): 수식 키 조건을 빼면, 맨 앞의 showModal 확인을 빼면 빨개진다."""
    out = _view("out.r=[press({ctrlKey:true}).prevented,press({shiftKey:true}).prevented,press({metaKey:true}).prevented,press({button:1}).prevented];")
    assert out['r'] == [False, False, False, False]
    assert _view("out.r=press().prevented;", dialog=False)['r'] is False


def test_view_zooms_only_when_there_is_more_to_see():
    """그림을 누르면 원본 크기로, 다시 누르면 화면에 맞게. 이미 다 보이는 그림에는 '크게' 단추를 두지 않는다.
    그림을 받기 전에는 '크게'가 숨어 있어 창을 열 때 초점이 닫기에 간다(숨기면서 초점을 잃던 것).
    변이(확인): zoom 의 toggle 을 빼면 앞, fit 의 naturalWidth 비교를 빼면 뒤, 여는 자리의 Z.hidden=true 를 빼면 마지막 단정이 빨개진다."""
    out = _view('''
      press(); var D=part('cview'), I=part('cview-w').kids[0], Z=part('cview-z'); out.z0=[Z.hidden,D.classList.contains('z'),Z.textContent];
      I.fire('click',{clientX:300,clientY:100}); out.z1=[D.classList.contains('z'),Z.textContent,part('cview-w').scrollLeft>0];
      I.fire('click',{clientX:10,clientY:10}); out.z2=[D.classList.contains('z'),Z.textContent];
      I.naturalWidth=300; I.fire('load'); out.small=Z.hidden; I.fire('click',{clientX:10,clientY:10}); out.small2=D.classList.contains('z');
    ''')
    assert out['z0'] == [False, False, '크게'] and out['z1'] == [True, '화면에 맞춤', True] and out['z2'] == [False, '크게']
    assert out['small'] is True and out['small2'] is False
    late = _view('''El.prototype.showModal=function(){ this.open=true; out.seen=part('cview-z').hidden; }; press();''')
    assert late['seen'] is True, '창이 열리는 순간 크게 단추가 보이면 초점이 그리로 갔다가 숨으면서 사라진다'


def test_view_styles_hold_the_floor():
    """닫기·크게 단추는 44px, 이름 줄은 14px, 노치 밑으로 들어가지 않고, 창이 열린 동안 글이 뒤에서 밀리지 않는다.
    변이(확인): min-height 를 40px 로 줄이면, padding 의 safe-area 를 빼면, overflow:hidden 을 빼면 빨개진다."""
    css = MC.EXTRA_CSS
    btn = CSS.find(css, '.cview-b button')[0][2]
    assert 'min-height:44px' in btn and 'font-size:15px' in btn
    assert 'font-size:14px' in CSS.find(css, '.cview-c')[0][2]
    assert 'env(safe-area-inset-top' in CSS.find(css, '.cview')[0][2]
    assert 'overflow:hidden' in CSS.find(css, 'html.cview-on')[0][2]
    assert 'max-width:none' in CSS.find(css, '.cview.z .cview-w img')[0][2]
