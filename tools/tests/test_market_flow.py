# -*- coding: utf-8 -*-
"""시세 탭 시장동향: 지난 회차로 넘겨 보기와 순위 흐름(2026-12-01 대표 요청 — 참고 사이트 두 곳 검토).

재현하는 실제 상태(2026-11-30 라이브): 시군구 지도·순위는 최신 회차 하나뿐이라 지난주와 견주려면 지역마다 그래프를 열어야 했고, TOP 10 은
'계속 오르던 곳인가, 이번에 튀었나'를 말하지 못했다. 데스크톱 지도는 오른쪽이 비어 있었다.
픽스처: 합성 네 회차(원값 순위와 표시값 부호가 갈리는 값, 중간 회차부터 값이 있는 곳). 홈 스크립트 원문을 node 로 돌린다.
"""
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import home_src as HS  # noqa: E402
import _css as C  # noqa: E402
import _js as J  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
PS = ['2030-01-07', '2030-01-14', '2030-01-21', '2030-01-28']
NAMES = {'a': '가', 'b': '나', 'c': '다', 'd': '라', 'e': '마', 'f': '바'}
#        오래된 회차 →                 최신
MA = {'a': [0.10, 0.20, 0.30, 0.40], 'b': [0.40, 0.30, 0.20, 0.10], 'c': [-0.10, -0.20, 0.004, 0.30], 'd': [-0.30, -0.10, -0.20, -0.50],
      'e': [0.0, -0.004, 0.0, 0.0],      # 원값은 내렸지만 표시는 0.00 — 하락 표에 없다
      'f': [None, None, 0.05, 0.02]}     # 셋째 회차부터 값이 있다 — 그 회차에 NEW


def _S(n=4):
    return {'codes': list(NAMES), 'rows': [{'p': PS[k], 'ma': [MA[c][k] for c in NAMES], 'je': [0.0] * len(NAMES)} for k in range(n)]}


FNS = ('pv2r', 'pv2', 'pvSign', '_md', '_ymP', '_ymS', 'rowDay', 'sggRanks', 'rankTables', 'flowTables', 'mapNav', 'mapStep', 'setRankView',
       'rankReset', 'trendData', 'drawNationMap')


def _js(body):
    h = HS.home_source()
    return '\n'.join([J.fns(h, *FNS), re.search(r'^const FLOW_N=.*$', h, re.M).group(0), 'const RANKMET={}, WK_MAP_REF=0.5, MO_MAP_REF=1;',
                      'const SGG_QNAME=%s;' % json.dumps(NAMES, ensure_ascii=False), body])


def _cells(html):
    """흐름 표 하나의 [[줄마다 열마다 (코드, 이름, 값, 이동, td class)]]."""
    out = []
    for tr in re.findall(r'<tr><td>\d+</td>(.*?)</tr>', html):
        row = []
        for cls, td in re.findall(r'<td(?: class="([^"]*)")?>(.*?)</td>', tr):
            m = re.search(r'data-code="(\w+)"><b>([^<]+)</b><span class="(?:up|dn)">([^<]+)</span> (.*?)</a>$', td)
            row.append((m.group(1), m.group(3), re.sub('<[^>]+>', '', m.group(4)), cls) if m else None)
        out.append(row)
    return out


def test_flow_lists_each_round_newest_first_with_the_same_rank_rules():
    """회차마다 한 열(최신이 왼쪽). 상승 표에는 표시값이 오른 곳만, 하락 표에는 내린 곳만(±0.004 → 0.00 은 어느 표에도 없다). 이동은 그 표의 순위로
    센다(하락 표는 많이 내린 순). 앞 회차에 값이 없던 곳은 NEW, 맨 앞 회차는 견줄 회차가 없어 비운다. 최신 열에 없는 이름은 old 로 옅다.
    변이(각각 확인): 열을 rows 순서로 뽑으면 머리 단정, 부호 거르기를 원값으로 바꾸면('다' 0.004 · '마' -0.004) 상승·하락 칸 단정, dn 이동 식을 up 과
          같게 하면 하락 이동 단정, now 판정을 첫 회차로 바꾸면 old 단정, NEW 갈래를 지우면 NEW 단정이 빨개진다."""
    h = J.node(_js('process.stdout.write(JSON.stringify(flowTables(%s,"week")));' % json.dumps(_S())))
    assert re.findall(r'<th scope="col">([^<]+)</th>', h) == ['1/28', '1/21', '1/14', '1/7'] * 2
    up, dn = h.split('class="rank-box"')[1:]
    u, d = _cells(up), _cells(dn)
    col = lambda t, j: [r[j] and r[j][0] for r in t]      # noqa: E731
    assert [col(u, j) for j in range(4)] == [['a', 'c', 'b', 'f'], ['a', 'b', 'f', None], ['b', 'a', None, None], ['b', 'a', None, None]], u
    assert [r[0][1:3] for r in u] == [('+0.40%', '–'), ('+0.30%', '▲2'), ('+0.10%', '▼1'), ('+0.02%', '▼1')], u
    assert u[2][1][:3] == ('f', '+0.05%', 'NEW') and u[0][3][2] == '', '맨 앞 회차는 견줄 회차가 없다'
    assert u[0][2][3] == 'fl', '최신 열에도 있는 이름은 옅지 않다'
    assert [col(d, j) for j in range(4)] == [['d', None], ['d', None], ['c', 'd'], ['d', 'c']], d
    assert d[0][1][:3] == ('d', '-0.20%', '▲1'), '하락 표는 많이 내린 순의 이동이다: %s' % (d[0][1],)
    assert d[0][2][3] == 'fl old', '지금 하락 표에 없는 이름은 옅다'


def test_flow_says_what_it_shows():
    """흐름은 매매 변동률이다 — 두 표 제목에 '매매'를 적고, 화살표와 옅은 이름의 뜻을 표 아래 한 줄로 밝힌다(전세로 정렬하던 사람이 흐름을 누르면 말없이
    매매로 바뀌던 것, 2026-12-01 리뷰). 한쪽이 모두 빈 회차 묶음이면 사유 한 줄. 칸 전체(이름+값)가 링크라 누름 면이 40px 이상이다.
    변이(각각 확인): 제목에서 '매매'를 빼면, rk-note 줄을 빼면, len 가드를 빼면, 링크 최소 높이를 24px 로 되돌리면, margin:0 을 빼면 빨개진다."""
    h = J.node(_js('process.stdout.write(JSON.stringify(flowTables(%s,"week")));' % json.dumps(_S())))
    assert [re.sub('<[^>]+>', '', x) for x in re.findall(r'<div class="rank-h">(.*?)</div>', h)] == ['▲ 매매 상승 TOP 10 흐름', '▼ 매매 하락 TOP 10 흐름']
    note = re.search(r'<p class="rk-note">([^<]+)</p>', h).group(1)
    assert '화살표' in note and '옅은 이름' in note
    S = {'codes': ['a'], 'rows': [{'p': PS[0], 'ma': [0.1]}, {'p': PS[1], 'ma': [0.2]}]}
    h = J.node(_js('process.stdout.write(JSON.stringify(flowTables(%s,"week")));' % json.dumps(S)))
    assert '내린 시군구가 없다' in h and '오른 시군구가 없다' not in h
    css = io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read()
    b = [b for _m, _s, b in C.find(css, '.rank-tbl.flow td.fl a.rk-go')]
    assert b and int(re.search(r'min-height:(\d+)px', b[0]).group(1)) >= 40, b
    assert 'margin:0' in b[0].split(';'), '순위 표 링크의 margin:-4px 0 을 물려받아 이웃 줄과 누름 면이 7px 겹쳤다: %s' % b


def test_first_round_has_no_rank_changes():
    """이력의 맨 앞 회차(앞 회차가 없다)는 순위 변화 칸을 비운다 — 예전엔 스무 곳이 모두 NEW 였다(지난 회차로 넘기면서 드러났다). 앞 회차에 값이 없던 곳만
    NEW 다. 빈 표 문구는 회차의 날짜로 말한다(지난 회차도 보므로 '이번 주'가 아니다).
    변이(각각 확인): dcell 의 if(!pr) 줄을 빼면, 빈 표 문구를 '이번 주'로 되돌리면 빨개진다."""
    js = _js('process.stdout.write(JSON.stringify([rankTables(%s,"전주 대비","week"),rankTables(%s,"전주 대비","week"),rankTables(%s,"전월 대비","month")]));'
             % (json.dumps(_S(1)), json.dumps(_S(3)),
                json.dumps({'codes': ['a'], 'rows': [{'p': '2030-01', 'ma': [0.2], 'je': [0.1], 'wo': [0.0]}]})))
    first, third, month = J.node(js)
    assert 'NEW' not in first and 'rk-up' not in first and 'rk-same' not in first
    assert third.count('NEW') == 1
    assert '30.1 기준 내린 시군구가 없다' in month and '이번' not in month, month


def test_step_buttons_stop_at_both_ends_and_come_back():
    """지난 회차 단추: 맨 앞·맨 뒤에서 꺼지고, 지난 회차를 보는 동안만 '최신으로'가 있다. 이력이 한 회차뿐이면(코어만 온 때) 단추가 없다. 단추 이름에 지금
    회차가 들어 있어, 누른 뒤 초점이 돌아온 단추가 바뀐 회차를 읽어 준다.
    변이(각각 확인): disabled 조건 둘, '최신으로' 조건, rows.length<2 갈래, aria-label 의 지금 회차를 빼면 빨개진다."""
    js = _js('''var S=%s, C='<p>칩</p>';
process.stdout.write(JSON.stringify([mapNav(S,0,C,'week'),mapNav(S,3,C,'week'),mapNav(S,1,C,'month'),mapNav({rows:[1]},0,C,'week')]));''' % json.dumps(_S()))
    first, last, mid, one = J.node(js)
    assert re.search(r'data-step="1"[^>]*>‹', first) and re.search(r'data-step="-1"[^>]* disabled>›', first) and '최신으로' not in first
    assert re.search(r'data-step="1"[^>]* disabled>‹', last) and not re.search(r'data-step="-1"[^>]* disabled', last) and '최신으로' in last
    assert '지난 달 보기, 지금 1/21' in mid and 'disabled' not in mid and '지난 주 보기, 지금 1/28' in first and '다음 주 보기, 지금 1/7' in last
    assert one == '<p>칩</p>'


def test_step_moves_one_round_and_never_past_the_history():
    """mapStep: 지난 쪽 +1, 최신 쪽 −1, 0 은 최신. 이력 밖으로 나가지 않는다. 변이(확인): Math.min/Math.max 를 빼면 빨개진다."""
    js = _js('''var ADV={weekly:{sgg:%s}}, TREND={week:{map:'m'}}, drawn=[];
drawNationMap=function(k){ drawn.push(TREND[k].off); };
var document={getElementById:function(){return null}};
mapStep('week',1);mapStep('week',1);mapStep('week',1);mapStep('week',1);mapStep('week',-1);mapStep('week',0);mapStep('week',-1);
process.stdout.write(JSON.stringify(drawn));''' % json.dumps(_S()))
    assert J.node(js) == [1, 2, 3, 3, 2, 0, 0]


DRAW = '''
var ADV={weekly:{rows:[{p:'2030-01-28'}],sgg:%s}}, TREND={week:{map:'m',unit:'전주 대비'}}, maps=[], cls={}, left=0, focused=[], foc=null, saved=[];
function sggMapSvg(v,o){ maps.push(v[0]); return '<svg></svg>'; } function permitKey(){ return ''; } function mapDateChip(p,u,gap){ return '<i>'+p+(gap?' 시군구':'')+'</i>'; }
function syncSwipe(){} function linkHot(){} function onTrendLink(){}
function Scroll(){ this.scrollLeft=0; }
var HOST={_h:'',sc:null,dataset:{},classList:{toggle:function(c,v){ cls[c]=!!v; }},addEventListener:function(){},querySelectorAll:function(){ return []; },
  querySelector:function(q){ if(q==='.map-scroll') return this.sc; var me=this, m=/data-rk="(\\w+)"/.exec(q);
    return m&&me._h.indexOf('data-rk="'+m[1]+'"')>=0?{focus:function(){ focused.push(m[1]); }}:null; }};
Object.defineProperty(HOST,'innerHTML',{get:function(){ return this._h; },set:function(v){ this._h=v; this.sc=new Scroll(); }});
var document={getElementById:function(){ return HOST; }};
function shot(){ var h=HOST._h; return {p:/<i>([^<]+)<\\/i>/.exec(h)[1],map:maps[maps.length-1].a,flow:cls['rv-flow'],seg:(h.match(/data-rk="\\w+"[^>]*>[^<]*/g)||[]).map(function(x){ return x.replace(/^.*>/,''); }),
  on:(h.match(/data-rk="(\\w+)" class="on"/)||[])[1]||null,order:['map-top','map-scroll','rk-seg','rank-tbl'].map(function(x){ return h.indexOf(x); }),
  top:(h.match(/data-code="(\\w+)"/)||[])[1],tabs:[(h.match(/class="map-rank"/g)||[]).length,(h.match(/class="map-rank flow"/g)||[]).length]}; }
%s
'''


def test_map_ranks_and_date_speak_of_one_round():
    """지난 회차를 볼 때 지도·순위·기준 줄이 같은 회차를 말한다. 맨 앞 회차(한 회차뿐)에는 흐름 단추가 없다. 흐름을 켜도 TOP 10 은 함께 굽는다 — 지도 보기
    (1200px 이상)의 옆자리는 늘 TOP 10 이고, 흐름을 켠 채 지도로 가면 오른쪽이 비던 것(2026-12-01 리뷰). 순위는 지도 뒤에 둔다(초점 순서). 좁은 화면에서
    지도를 민 자리는 다시 그려도 지킨다. 최신 회차에서만 '시군구' 머리말(시도보다 늦은 날짜)을 판정한다.
    변이(각각 확인): rankTables 에 S0 를 넘기면, 흐름일 때 rankTables 를 빼면, nF>1 조건을 빼면, 순위를 지도 앞에 두면, scrollLeft 를 옮기지 않으면, gap 의
          !off 를 빼면 빨개진다."""
    js = _js(DRAW % (json.dumps(_S()), '''
var out={};
drawNationMap('week'); out.last=shot();
TREND.week.rv='flow'; HOST.sc.scrollLeft=145; drawNationMap('week'); out.flow=shot(); out.left=HOST.sc.scrollLeft;
TREND.week.off=2; drawNationMap('week'); out.past=shot();
TREND.week.off=3; drawNationMap('week'); out.first=shot();
ADV.weekly.rows=[{p:'2030-02-04'}]; TREND.week.off=0; drawNationMap('week'); out.late=shot(); TREND.week.off=1; drawNationMap('week'); out.late1=shot();
process.stdout.write(JSON.stringify(out));'''))
    g = J.node(js)
    assert (g['last']['p'], g['last']['map'], g['last']['top'], g['last']['flow'], g['last']['on']) == ('2030-01-28', 0.4, 'a', False, 'now'), g['last']
    assert g['last']['seg'] == ['TOP 10', '4주 흐름'] and g['last']['tabs'] == [1, 0]
    assert g['flow']['flow'] and g['flow']['tabs'] == [1, 1] and g['flow']['on'] == 'flow' and g['left'] == 145, (g['flow'], g['left'])
    assert (g['past']['p'], g['past']['map'], g['past']['top']) == ('2030-01-14', 0.2, 'b') and g['past']['seg'] == ['TOP 10', '2주 흐름'], g['past']
    assert (g['first']['p'], g['first']['seg'], g['first']['flow'], g['first']['tabs']) == ('2030-01-07', [], False, [1, 0]), g['first']
    assert g['last']['order'] == sorted(g['last']['order']) and g['last']['order'][0] >= 0, '지도 → 전환 단추 → 순위 순서다'
    assert g['late']['p'] == '2030-01-28 시군구' and g['late1']['p'] == '2030-01-21'


def test_view_switch_keeps_focus_and_the_entry_resets():
    """'TOP 10 | 흐름'을 누르면 안을 갈아 끼우므로 누른 단추로 초점을 돌려놓는다. 'TOP 10 보기' 입구(rankReset)는 지난 회차·흐름을 최신 TOP 10 으로
    되돌리고, 이미 최신 TOP 10 이면 다시 그리지 않는다.
    변이(각각 확인): setRankView 의 focus 를 빼면, rankReset 에서 off 나 rv 를 되돌리지 않으면, 첫 줄의 돌아가기를 빼면 빨개진다."""
    js = _js(DRAW % (json.dumps(_S()), '''
var out={}; setRankView('week','flow'); setRankView('week','now'); out.focus=focused.slice();
TREND.week.off=2; TREND.week.rv='flow'; drawNationMap('week'); var n=maps.length; rankReset('week'); out.reset=[maps.length-n,TREND.week.off,shot().p,shot().on];
n=maps.length; rankReset('week'); out.idle=maps.length-n;
process.stdout.write(JSON.stringify(out));'''))
    g = J.node(js)
    assert g['focus'] == ['flow', 'now'] and g['reset'] == [1, 0, '2030-01-28', 'now'] and g['idle'] == 0, g


def test_wide_map_view_shows_the_ranks_beside_it_and_phones_do_not():
    """1200px 이상 지도 보기에서만 같은 회차의 TOP 10 이 지도 옆에 선다. 그보다 좁으면 지도 보기에서 순위는 숨는다(순위 단추가 맡는다). 옆에 붙어 따라오는 것은
    두 표가 다 드는 높은 창에서만이다. 순위 보기에서 흐름을 켜면 TOP 10 대신 흐름만, 지도 보기에서 흐름은 보이지 않는다.
    변이(각각 확인): 옆자리 규칙을 1200px 블록 밖으로 옮기면, .gsec.gm-m .map-rank 숨김을 지우면, sticky 를 낮은 창에도 걸면, rv-flow 규칙을 지우면 빨개진다.
    픽스처: 저장소 app.css(중괄호 짝으로 읽는다 — _css)."""
    css = io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read()
    side = '#stats-market .gsec.gm-m .tilemap>.map-rank:not(.flow)'
    got = C.find(css, side)
    assert [m for m, _s, b in got if 'display:grid' in b] == [('@media(min-width:1200px)',)], got
    stick = [m for m, _s, b in got if 'position:sticky' in b]
    assert len(stick) == 1 and re.search(r'min-height:(\d+)px', ' '.join(stick[0])), got
    for sel in ('.gsec.gm-m .map-rank', '.gsec.gm-m .rk-seg', '.gsec.gm-m .map-rank.flow', '.gsec.gm-r .tilemap.rv-flow>.map-rank:not(.flow)'):
        assert ((), 'display:none') in [(m, b) for m, _s, b in C.find(css, sel)], sel


def test_map_edge_cue_listens_to_the_window_once():
    """가로로 미는 지도 상자의 가장자리 흐림(scrollCue)은 창 크기 처리기를 하나만 둔다 — 회차를 넘길 때마다 상자가 새로 생겨 처리기가 쌓이면 떼어 낸 상자가
    붙들려 남는다(2026-12-01 리뷰 실측: 40번 넘기면 처리기 4→44개, DOM 2만 4천→11만 8천). 처리기는 지금 화면에 있는 상자만 다시 잰다.
    변이(확인): 상자마다 window 에 붙이면 빨개진다. 픽스처: 새로 그린 상자 셋(마지막 하나만 화면에 있다)."""
    js = J.fn(HS.home_source(), 'scrollCue') + '''
var n=0, hs=[], window={addEventListener:function(t,f){ n++; hs.push(f); }}, live=[], seen=[];
var document={querySelectorAll:function(){ return live; }};
function mk(i){ var w={classList:{contains:function(c){ return c==='cue'; },toggle:function(){ seen.push(i); }}}; return {parentNode:w,scrollWidth:500,clientWidth:300,scrollLeft:0,addEventListener:function(){}}; }
for(var i=0;i<3;i++){ var b=mk(i); scrollCue(b); live=[b]; }
seen=[]; hs.forEach(function(f){ f(); });
process.stdout.write(JSON.stringify([n,seen]));'''
    assert J.node(js) == [1, [2, 2]]
