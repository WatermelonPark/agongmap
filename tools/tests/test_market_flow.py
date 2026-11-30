# -*- coding: utf-8 -*-
"""시세 탭 시장동향: 지난 회차로 넘겨 보기와 순위 흐름(2026-12-01 대표 요청 — 참고 사이트 두 곳 검토).

재현하는 실제 상태(2026-11-30 라이브): 시군구 지도·순위는 최신 회차 하나뿐이라 지난주와 견주려면 지역마다 그래프를 열어야 했고, TOP 10 은
'계속 오르던 곳인가, 이번에 튀었나'를 말하지 못했다. 데스크톱 지도는 오른쪽이 비어 있었다.
픽스처: 합성 네 회차(원값 순위와 표시값 부호가 갈리는 값). 홈 스크립트 원문을 node 로 돌린다.
"""
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import home_src as HS  # noqa: E402
import _js as J  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
PS = ['2030-01-07', '2030-01-14', '2030-01-21', '2030-01-28']
NAMES = {'a': '가', 'b': '나', 'c': '다', 'd': '라', 'e': '마'}
#        오래된 회차 →                 최신
MA = {'a': [0.10, 0.20, 0.30, 0.40], 'b': [0.40, 0.30, 0.20, 0.10], 'c': [-0.10, -0.20, 0.004, 0.30], 'd': [-0.30, -0.10, -0.20, -0.50],
      'e': [0.0, -0.004, 0.0, 0.0]}      # 원값은 내렸지만 표시는 0.00 — 하락 표에 없다


def _S(n=4):
    return {'codes': list(NAMES), 'rows': [{'p': PS[k], 'ma': [MA[c][k] for c in NAMES], 'je': [0.0] * len(NAMES)} for k in range(n)]}


def _js(body):
    h = HS.home_source()
    return '\n'.join([J.fns(h, 'pv2r', 'pv2', 'pvSign', '_md', '_ymP', '_ymS', 'sggRanks', 'flowTables', 'mapNav', 'mapStep', 'setRankView', 'trendData'),
                      re.search(r'^const FLOW_N=.*$', h, re.M).group(0), 'const SGG_QNAME=%s;' % json.dumps(NAMES, ensure_ascii=False), body])


def _cells(html):
    """표 하나의 [[줄마다 열마다 (코드, 값, 이동)]]."""
    out = []
    for tr in re.findall(r'<tr><td>\d+</td>(.*?)</tr>', html):
        row = []
        for td in re.findall(r'<td(?: class="([^"]*)")?>(.*?)</td>', tr):
            m = re.search(r'data-code="(\w+)">[^<]*</a><span class="(?:up|dn)">([^<]+)</span> (.*)$', td[1])
            row.append((m.group(1), m.group(2), re.sub('<[^>]+>', '', m.group(3)), td[0]) if m else None)
        out.append(row)
    return out


def test_flow_lists_each_round_newest_first_with_the_same_rank_rules():
    """회차마다 한 열(최신이 왼쪽). 상승 표에는 표시값이 오른 곳만, 하락 표에는 내린 곳만(±0.004 → 0.00 은 어느 표에도 없다). 이동은 그 표의 순위로
    센다(하락 표는 많이 내린 순). 최신 열에 없는 이름은 old 로 옅다.
    변이(각각 확인): 열을 rows 순서로 뽑으면 머리 단정, 부호 거르기를 원값으로 바꾸면('다' 0.004 · '마' -0.004) 상승 셋째 줄·하락 칸 단정, dn 이동 식을 up 과 같게 하면
          하락 이동 단정, now 판정을 첫 회차로 바꾸면 old 단정이 빨개진다."""
    h = J.node(_js('process.stdout.write(JSON.stringify(flowTables(%s,"week")));' % json.dumps(_S())))
    assert re.findall(r'<th scope="col">([^<]+)</th>', h) == ['1/28', '1/21', '1/14', '1/7'] * 2
    up, dn = h.split('class="rank-box"')[1:]
    u, d = _cells(up), _cells(dn)
    assert [c and c[0] for c in u[0]] == ['a', 'a', 'b', 'b'] and [c and c[0] for c in u[1]] == ['c', 'b', 'a', 'a']
    assert [c and c[0] for c in u[2]] == ['b', None, None, None] and len(u) == 3, '표시 0.00(다 0.004)이 상승 표에 들었다: %s' % u
    assert u[0][0][:3] == ('a', '+0.40%', '–') and u[1][0][:3] == ('c', '+0.30%', '▲1'), u
    assert u[0][3][2] == '', '맨 앞 회차는 견줄 회차가 없다'
    assert u[0][2][3] == 'fl', '최신 열에도 있는 이름은 옅지 않다'
    assert [r[0] and r[0][0] for r in d] == ['d', None] and [r[2] and r[2][0] for r in d] == ['c', 'd'], '표시 0.00(마 -0.004)이 하락 표에 들었다: %s' % d
    assert d[0][1][:3] == ('d', '-0.20%', '▲1'), '하락 표는 많이 내린 순의 이동이다: %s' % (d[0][1],)
    assert d[0][2][3] == 'fl old', '지금 하락 표에 없는 이름은 옅다'


def test_flow_survives_an_empty_direction():
    """한쪽이 모두 빈 회차 묶음이면 사유 한 줄. 변이(확인): len 가드를 빼면 빨개진다."""
    S = {'codes': ['a'], 'rows': [{'p': PS[0], 'ma': [0.1]}, {'p': PS[1], 'ma': [0.2]}]}
    h = J.node(_js('process.stdout.write(JSON.stringify(flowTables(%s,"week")));' % json.dumps(S)))
    assert '내린 시군구가 없다' in h and '오른 시군구가 없다' not in h


def test_step_buttons_stop_at_both_ends_and_come_back():
    """지난 회차 단추: 맨 앞·맨 뒤에서 꺼지고, 지난 회차를 보는 동안만 '최신으로'가 있다. 이력이 한 회차뿐이면(코어만 온 때) 단추가 없다.
    변이(각각 확인): disabled 조건 둘, '최신으로' 조건, rows.length<2 갈래를 빼면 빨개진다."""
    js = _js('''var S=%s, C='<p>칩</p>';
process.stdout.write(JSON.stringify([mapNav(S,0,C,'week'),mapNav(S,3,C,'week'),mapNav(S,1,C,'month'),mapNav({rows:[1]},0,C,'week')]));''' % json.dumps(_S()))
    first, last, mid, one = J.node(js)
    assert re.search(r'data-step="1"[^>]*>‹', first) and re.search(r'data-step="-1"[^>]* disabled>›', first) and '최신으로' not in first
    assert re.search(r'data-step="1"[^>]* disabled>‹', last) and not re.search(r'data-step="-1"[^>]* disabled', last) and '최신으로' in last
    assert '지난 달 보기' in mid and 'disabled' not in mid
    assert one == '<p>칩</p>'


def test_step_moves_one_round_and_never_past_the_history():
    """mapStep: 지난 쪽 +1, 최신 쪽 −1, 0 은 최신. 이력 밖으로 나가지 않는다. 변이(확인): Math.min/Math.max 를 빼면 빨개진다."""
    js = _js('''var ADV={weekly:{sgg:%s}}, TREND={week:{map:'m'}}, drawn=[];
function drawNationMap(k){ drawn.push(TREND[k].off); }
var document={getElementById:function(){return null}};
mapStep('week',1);mapStep('week',1);mapStep('week',1);mapStep('week',1);mapStep('week',-1);mapStep('week',0);mapStep('week',-1);
process.stdout.write(JSON.stringify(drawn));''' % json.dumps(_S()))
    assert J.node(js) == [1, 2, 3, 3, 2, 0, 0]


def test_map_ranks_and_date_speak_of_one_round():
    """지난 회차를 볼 때 지도·순위·기준 줄이 같은 회차를 말한다: drawNationMap 이 그 회차까지 자른 S 하나로 셋을 그린다. 최신 회차에서만 '시군구'
    머리말(시도보다 늦은 날짜) 판정을 한다. 변이(확인): rankTables 에 S0 를 넘기거나 gap 의 !off 를 빼면 빨개진다."""
    body = J.fn(HS.home_source(), 'drawNationMap')
    assert 'S0.rows.slice(0,S0.rows.length-off)' in body and 'const gap=!off&&natP!==row.p;' in body
    assert 'flowTables(S,k):rankTables(S,T.unit,k)' in body and 'mapNav(S0,off,mapDateChip(row.p,' in body
    assert 'const row=S.rows[S.rows.length-1];' in body


def test_wide_map_view_shows_the_ranks_beside_it_and_phones_do_not():
    """1200px 이상 지도 보기에서만 같은 회차의 TOP 10 이 지도 옆에 선다. 그보다 좁으면 지도 보기에서 순위는 숨는다(순위 단추가 맡는다).
    변이(확인): 1200px 블록을 빼거나 .gsec.gm-m .map-rank 숨김을 지우면 빨개진다."""
    css = re.sub(r'/\*.*?\*/', '', io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read(), flags=re.S)
    assert re.search(r'\.gsec\.gm-m \.map-rank,[^{]*\{display:none\}', css) and '.gsec.gm-m .rk-seg{display:none}' in css
    i = css.index('#stats-market .gsec.gm-m .tilemap>.map-rank:not(.flow){display:grid')
    assert '@media(min-width:1200px){' in css[i - 1400:i]
