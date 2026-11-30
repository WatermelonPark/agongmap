# -*- coding: utf-8 -*-
"""홈의 이번 주 묶음·지도 값·지도 옆 목록·모드 단추 값(2026-12-01 대표 요청 — 참고 사이트 두 곳 검토).

재현하는 실제 상태(2026-11-30 라이브): 홈 주간 구역은 결론 한 줄('경기 +0.17%, 가장 크게 올랐습니다') 아래가 링크 둘뿐이었고,
공급 지도는 이름만 있어 크기를 색 짙기로만, 부족·여유를 색으로만 말했다. 1024px 이상에서는 지도 좌우가 비어 있었다. 세 모드 단추는
눌러야 그 주기의 값을 볼 수 있었다.

원칙: 값·순위·연속·방향 전환은 weekly_moves 한 곳이 세고 split_data 가 ADV.brief 로 한 번 굽는다. 홈은 읽기만 한다. 판정 배수는
sido_zones.map_mult, 목록 순서는 zone_order 다. 지도와 다른 회차의 묶음(옛 캐시)은 그리지 않는다.
"""
import io
import json
import os
import re
import shutil
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import home_src as HS  # noqa: E402
import _js as J  # noqa: E402
import make_weekly_page as MW  # noqa: E402
import sido_zones as SZ  # noqa: E402
import split_data as S  # noqa: E402
import weekly_moves as WM  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

# ── 합성 다섯 주: 칸마다 규칙의 한 갈래(오래된 주 → 최신 주). 표시 반올림(half-up)에서 갈리는 값을 쓴다 ──
PS = ['2030-01-07', '2030-01-14', '2030-01-21', '2030-01-28', '2030-02-04']
CASES = {
    'x1': ('가', [0.10, 0.20, 0.30, 0.40, 0.524]),      # 표시 +0.52 — 'x2' 와 같은 1위. 첫 주부터 오름 → '5주 이상'
    'x2': ('나', [-0.10, 0.20, 0.30, 0.40, 0.516]),     # 표시 +0.52 — 4주 연속
    'x3': ('다', [0.10, 0.10, 0.10, -0.10, 0.20]),      # 하락 → 상승 전환
    'x4': ('라', [0.10, 0.10, 0.10, 0.004, 0.10]),      # 보합(표시 0.00) → 상승 전환
    'x5': ('마', [-0.30, -0.30, -0.30, -0.30, -0.30]),  # 첫 주부터 내림 → '5주 이상'
    'x6': ('바', [0.10, 0.10, 0.10, 0.10, -0.50]),      # 상승 → 하락 전환, 가장 크게 내림
    'x7': ('사', [0.10, 0.10, 0.10, 0.10, 0.004]),      # 표시 0.00 = 보합(원값은 +)
    'x8': ('아', [None, None, -0.05, -0.05, -0.05]),    # 앞은 이력 밖 → '3주 이상'
    'zz': ('', [9, 9, 9, 9, 9]),                        # 이름표에 없는 코드 — 어디에도 나오면 안 된다
}
NAMES = {c: n for c, (n, _v) in CASES.items() if n}


def _sgg():
    codes = list(CASES)
    return {'codes': codes, 'rows': [{'p': p, 'ma': [CASES[c][1][k] for c in codes], 'je': [0.0] * len(codes)}
                                     for k, p in enumerate(PS)]}


def _facts(b):
    return {f['k']: f for f in b['facts']}


def test_week_brief_counts_ties_turns_and_streaks():
    """오른·내린·보합 수는 표시값으로 세고, 1위는 표시값이 같은 곳을 모두, 오래는 (주 수, 이력 끝)이 같은 곳을 모두 적는다. 전환은 앞 회차가
    다른 방향이거나 보합일 때만. 이름표에 없는 코드는 세지 않는다.
    변이(각각 실제로 확인): week_brief 의 top 을 원값으로 견주면(동률이 사라져 '가'만) 첫 이름 단정, opened 를 빼면 '이상' 단정, counts 를
          원값 부호로 세면(보합 0) 수 단정, turn 에서 t[2]==1 조건을 빼면 전환 단정이 빨개진다.
    픽스처: 위 합성 다섯 주(실데이터와 겹치지 않는 먼 월요일)."""
    b = WM.week_brief(_sgg(), NAMES)
    assert b['p'] == PS[-1] and b['cnt'] == [4, 3, 1], b['cnt']
    f = _facts(b)
    assert [x['k'] for x in b['facts']] == ['cnt', 'turn', 'up', 'dn', 'su', 'sd']
    assert f['up']['who'] == '가·나' and f['up']['c'] == 'x1' and f['up']['v'] == 0.524
    assert f['dn']['who'] == '바' and f['dn']['v'] == -0.5
    assert f['turn']['n'] == [2, 1] and f['turn']['w'] == ['다·라', '바']
    assert (f['su']['who'], f['su']['t']) == ('가', '5주 이상 연속 상승')
    assert (f['sd']['who'], f['sd']['t']) == ('마', '5주 이상 연속 하락')
    assert b['up'][0][:2] == ['x1', '가'] and [x[0] for x in b['dn']] == ['x6', 'x5', 'x8']
    assert b['su'][:2] == [['x1', '가', 5, 1], ['x2', '나', 4, 0]] and b['sd'][0] == ['x5', '마', 5, 1]
    assert all('zz' != x[0] for k in ('up', 'dn', 'su', 'sd') for x in b[k])
    assert f['up']['s'] == [0.1, 0.2, 0.3, 0.4, 0.524], '작은 막대는 오래된 주 → 최신 주'


def test_week_brief_drops_the_cells_that_do_not_exist():
    """모두 내린 주에는 '오른 곳' 칸이 없다(가장 덜 내린 곳을 '오른 곳'이라 적지 않는다). 연속이 STREAK_MIN 주에 못 미치면 '가장 오래' 칸도
    없다. 행이 하나뿐이거나 값이 없으면 묶음 전체가 없다.
    변이(확인): up 이 빈 갈래의 continue 를 지우면 첫 단정이, STREAK_MIN 조건을 지우면 둘째 단정이 빨개진다."""
    codes = ['a', 'b']
    S2 = {'codes': codes, 'rows': [{'p': PS[0], 'ma': [0.1, 0.1]}, {'p': PS[1], 'ma': [-0.1, -0.2]}]}
    b = WM.week_brief(S2, {'a': '갑', 'b': '을'})
    ks = [x['k'] for x in b['facts']]
    assert 'up' not in ks and 'dn' in ks, ks
    assert 'su' not in ks and 'sd' not in ks, '2주도 안 된 연속을 가장 오래라 적었다: %s' % ks
    assert WM.week_brief({'codes': codes, 'rows': S2['rows'][:1]}, {'a': '갑'}) is None
    assert WM.week_brief({'codes': [], 'rows': []}, {}) is None and WM.week_brief(None, {}) is None


def test_who_text_counts_what_it_cannot_name():
    """같은 순위가 BRIEF_NAMES 곳을 넘으면 나머지는 수로 적는다. 변이(확인): 'len(ns) - BRIEF_NAMES' 를 len(ns) 로 바꾸면 빨개진다."""
    assert WM.who_text(['가']) == '가' and WM.who_text('가나다') == '가·나·다'
    assert WM.who_text('가나다라마') == '가·나·다 외 2곳'


def test_brief_agrees_with_the_tables_on_live_data():
    """실데이터: 묶음의 상위 곳·수·연속이 시세 탭 TOP 10·/weekly/ 표와 같은 함수의 답이다(값을 박지 않는다 — 두 경로의 일치만 본다).
    변이(확인): month_brief 의 top_split 을 order[:BRIEF_TOP] 으로 바꾸면(모두 오른 주에 하락 목록이 빈다) 빨개진다."""
    W, names = MW.load()
    b = WM.week_brief(W.get('sgg'), names)
    assert b and b['p'] == W['sgg']['rows'][-1]['p']
    order, _ = WM.sgg_ranks(W['sgg']['codes'], W['sgg']['rows'][-1], names)
    up, dn = WM.top_split(order, WM.BRIEF_TOP)
    assert [x[0] for x in b['up']] == [c for c, _ in up] and [x[0] for x in b['dn']] == [c for c, _ in dn]
    assert sum(b['cnt']) == len(order) and tuple(b['cnt']) == MW.counts([v for _c, v in order])
    idx = {c: i for i, c in enumerate(W['sgg']['codes'])}
    for key, sgn in (('su', 1), ('sd', -1)):
        for c, _n, n, o in b[key]:
            vals = [r['ma'][idx[c]] if idx[c] < len(r['ma']) else None for r in W['sgg']['rows']]
            assert WM.streak(vals) == sgn * n and WM.opened(vals, n) == o


@pytest.fixture(scope='module')
def split(tmp_path_factory):
    """저장소 data.js 사본에 split 을 돌린다(저장소에는 쓰지 않는다)."""
    d = tmp_path_factory.mktemp('split_brief')
    src = d / 'data.js'
    shutil.copyfile(os.path.join(ROOT, 'data.js'), src)
    paths = {'SRC': src, 'OUT': d / 'data-core.js', 'REST': d / 'data-rest.json', 'TREND': d / 'data-trend.json',
             'SGG': d / 'data-sgg.json', 'SIZE': d / 'data-size.json'}
    with pytest.MonkeyPatch.context() as mp:
        for k, v in paths.items():
            mp.setattr(S, k, str(v))
        S.main()
    core = io.open(paths['OUT'], encoding='utf-8').read()
    return (json.loads(re.search(r'const ADV=(\{.*?\});\nconst STATS', core, re.S).group(1)),
            json.loads(paths['TREND'].read_text(encoding='utf-8'))['ADV'])


def test_split_bakes_the_brief_the_order_and_the_map_labels(split):
    """코어에 ADV.brief(주간·월간), 지도 옆 목록 순서(ADV.sido.ord = zone_order), 지도 이름표 배수(cmap)가 실린다. 통계 탭 파일에는 brief 가
    없다(CORE_ONLY_ADV — loadFullData 가 덮지 않는다).
    변이(각각 확인): split_data 에서 core_adv['brief'] 줄을 지우면, ord 를 DISPLAY_ORDER 로 바꾸면, zone_texts 에서 cmap 을 빼면 빨개진다."""
    core, trend = split
    assert core['brief']['week']['p'] == core['weekly']['rows'][-1]['p'] and 'brief' not in trend
    assert core['brief']['month']['p'] == core['monthly']['sgg']['rows'][-1]['p']
    zs = core['sido']['zones']
    assert core['sido']['ord'] == [z['z'] for z in SZ.zone_order(zs)] and not set(core['sido']['ord']) & set(SZ.AGG)
    assert all(z['cmap'] == SZ.map_mult(z['ratio'], core['sido']['H']) for z in zs)
    assert len(json.dumps(core['brief'], ensure_ascii=False)) < 6000, '홈 코어에 싣는 묶음이 커졌다'


@pytest.mark.parametrize('ratio,want', [(1.4, '−4.2배'), (-0.6, '+1.8배'), (0.01, '0배'), (0.0, '0배'), (-0.01, '0배'), (0.02, '−0.1배'),
                                        (1.499, '−4.4배')])
def test_map_label_speaks_direction_by_sign_and_never_crosses_a_cut(ratio, want):
    """지도 이름표의 배수: 모자람은 −, 남음은 +, 0.1배에 못 미치면 방향을 말하지 않는다. 크기는 카드와 같은 need_mult 라 등급 컷(4.5배)에
    못 미친 비율이 '4.5배'로 찍히지 않는다. 변이(확인): map_mult 가 need_mult 대신 abs(ratio)*3 을 반올림하면 마지막 줄이 빨개진다."""
    assert SZ.map_mult(ratio, 12) == want


# ── 홈 스크립트 ────────────────────────────────────────────────────────────────────────────────────────
def _home():
    return HS.home_source()


def _ui(extra=''):
    h = _home()
    return '\n'.join([
        re.search(r'^var TB_GRADE=.*$', h, re.M).group(0), re.search(r'^var BRIEF_LAB=.*$', h, re.M).group(0),
        J.fns(h, 'pv2r', 'pv2', 'pvSign', 'wkPct', 'zn', 'aggLights', 'sideSupply', 'sideCount', 'sideList', 'sidePrice', 'sparkBars',
              'briefCell', 'renderBrief'), extra])


def test_home_draws_six_cells_only_for_the_same_survey():
    """renderBrief: 구운 칸을 순서대로 그리고, 조사일이 지금 주간 값과 다르면(옛 캐시) 비운다. 시군구 칸은 그 지역 그래프 주소
    (#stats-market-week~코드)를 연다.
    변이(각각 확인): B.p!==row.p 조건을 지우면 둘째 단정, briefCell 의 href 에서 '~'+f.c 를 빼면 셋째 단정이 빨개진다.
    픽스처: 위 합성 다섯 주로 구운 묶음."""
    b = WM.week_brief(_sgg(), NAMES)
    js = _ui() + ('''
var EL={innerHTML:'',dataset:{},addEventListener:function(){}};
var document={getElementById:function(i){return i==='home-brief'?EL:null}};
function onTrendLink(){}
var ADV={zname:{},brief:{week:%s},weekly:{rows:[{p:%s}]}}, out=[];
renderBrief(); out.push(EL.innerHTML);
ADV.weekly.rows[0].p='2031-01-01'; renderBrief(); out.push(EL.innerHTML);
process.stdout.write(JSON.stringify(out));''' % (json.dumps(b, ensure_ascii=False), json.dumps(b['p'])))
    html, stale = J.node(js)
    labs = re.findall(r'<span class="wb-l">([^<]+)</span>', html)
    assert labs == ['오른 곳과 내린 곳', '이번 주 방향이 바뀐 곳', '가장 크게 오른 곳', '가장 크게 내린 곳', '가장 오래 오르는 곳', '가장 오래 내리는 곳']
    assert stale == '', '지난 회차 묶음을 지금 값처럼 그렸다'
    assert html.count('href="#stats-market-week~') == 4 and 'href="#stats-market-week~x1" data-code="x1"' in html
    assert '시군구 8곳' in html and '상승 <b class="u">4</b>' in html and '보합 <b>1</b>' in html and '하락 <b class="d">3</b>' in html
    assert '가·나' in html and '+0.52%' in html and '−0.50%' in html and '5주 이상 연속 상승' in html
    assert '막대 = 최근 5주 매매 변동' in html, '막대 설명의 주 수는 실린 값에서 센다'


def test_spark_baseline_follows_the_signs():
    """작은 막대의 0선: 모두 오르면 바닥, 모두 내리면 천장, 섞이면 가운데. 빈 주는 건너뛰고, 모두 0 이면 그리지 않는다. 마지막 주만 진하다.
    변이(확인): z 식의 (dn?0:H) 를 H 로 바꾸면 내린 칸 단정이 빨개진다."""
    js = _ui() + '''process.stdout.write(JSON.stringify([sparkBars([1,2]),sparkBars([-1,-2]),sparkBars([1,-2]),sparkBars([0,0]),sparkBars([1,null,2])]));'''
    up, dn, mix, zero, gap = J.node(js)
    assert 'M0 26H' in up and 'M0 0H' in dn and 'M0 13H' in mix and zero == ''
    assert up.count('class="u l"') == 1 and dn.count('class="d l"') == 1 and gap.count('<rect') == 2


def test_side_list_follows_the_baked_order_and_the_same_survey():
    """지도 옆 목록: 공급은 ADV.sido.ord 순서 그대로 판정이 바뀔 때만 제목을 달고, 시세는 지도와 같은 회차의 묶음만 그린다. 순서 재료(ord)가
    없는 옛 캐시는 비운다.
    변이(각각 확인): sideSupply 가 S.zones 순서로 돌면, sidePrice 의 B.p!==M.sgg.p 조건을 지우면 빨개진다."""
    zs = [dict(z='서울', grade='g3', cnum='3세대', cdir='부족', cmap='−4.2배'), dict(z='제주', grade='g4', cnum='1세대', cdir='부족', cmap='−5.2배'),
          dict(z='대구', grade='g3', cnum='2세대', cdir='부족', cmap='−3.0배'), dict(z='충남', grade='g0', cnum='4세대', cdir='여유', cmap='+1.8배')]
    S2 = {'ord': ['제주', '서울', '대구', '충남'], 'zones': zs}
    b = WM.week_brief(_sgg(), NAMES)
    js = _ui() + ('''var ADV={zname:{}};
var S=%s, B=%s, M={k:'week',unit:'전주 대비',sgg:{p:B.p}}, old={k:'week',unit:'전주 대비',sgg:{p:'2031-01-01'}};
process.stdout.write(JSON.stringify([sideSupply(S),sideSupply({zones:S.zones}),sidePrice(M,B),sidePrice(old,B),sidePrice(null,B)]));'''
                  % (json.dumps(S2, ensure_ascii=False), json.dumps(b, ensure_ascii=False)))
    sup, none, price, stale, nom = J.node(js)
    assert re.findall(r'<b>([^<]+)</b>', sup) == ['제주', '서울', '대구', '충남']
    assert re.findall(r'class="sc-tier (g\d)"', sup) == ['g4', 'g3', 'g0'], '판정 제목은 바뀔 때만'
    assert '3세대 부족' in sup and '<span class="ms-m">4.2배</span>' in sup and '<span class="ms-m">1.8배</span>' in sup
    assert none == '' and stale == '' and nom == ''
    assert '시군구 8곳' in price and '많이 오른 곳' in price and '오래 내린 곳' in price and '5주 이상' in price


def test_mode_buttons_show_the_three_answers():
    """모드 단추 값: 공급은 전국 판정과 배수, 시세는 전국 변동률(재료가 없으면 비운다). 두 번 불러도 한 번만 붙는다.
    변이(확인): priceOk 조건을 빼면 월간(재료 없음) 단정이, querySelector('.mm-v') 가드를 빼면 횟수 단정이 빨개진다."""
    h = _home()
    js = _ui(J.fns(h, 'modeVals')) + '''
var ADV={zname:{},sido:{zones:[{z:'전국',grade:'g2',cmap:'\\u22122.0배'}]}};
var got={};
function priceOk(m){return m==='weekly'} function priceModel(m){return m==='weekly'?{v:{'전국':0.05}}:null}
var document={querySelector:function(q){var m=/data-m="(\\w+)"/.exec(q)[1];got[m]=got[m]||[];
  return {querySelector:function(){return got[m].length?{}:null},insertAdjacentHTML:function(p,t){got[m].push(t)}};}};
modeVals(); modeVals();
process.stdout.write(JSON.stringify(got));'''
    got = J.node(js)
    assert got['supply'] == ['<span class="mm-v">부족 2.0배</span>']
    assert got['weekly'] == ['<span class="mm-v u">+0.05%</span>'] and got['monthly'] == []


def test_boot_draws_them_after_the_map_material():
    """부팅 순서: 카드(시세 단추를 잠근다) → 모드 단추 값 → N 배지 → 지도 → 목록 → 여섯 칸. 모드 전환은 목록도 다시 그린다.
    변이(확인): boot 에서 renderBrief() 를 빼거나 mapMode 에서 renderMapSide 호출을 빼면 빨개진다."""
    h = _home()
    boot = re.sub(r'/\*.*?\*/', '', J.fn(h, 'boot'), flags=re.S)
    at = [boot.index(x) for x in ('renderAggCards();', 'modeVals();', 'markFresh();', 'renderSidoMap();', 'renderMapSide();', 'renderBrief();')]
    assert at == sorted(at)
    assert 'renderMapSide()' in J.fn(h, 'mapMode')
    idx = h[:h.index('</html>')]
    assert idx.index('id="map-wrap"') < idx.index('id="map-side"') < idx.index('id="graph-wrap"') < idx.index('id="wk-h2"') < idx.index('id="home-brief"')


def test_side_list_is_desktop_only_and_the_home_stays_one_column():
    """지도 옆 목록은 1024px 이상에서만 보인다 — 1023px 이하는 지도만 있는 한 단 그대로다(홈이 길어지지 않는다). 지도 보기에서만 선다.
    변이(확인): .map-side{display:none} 을 지우거나 1024px 블록 밖에 display:block 을 두면 빨개진다."""
    css = re.sub(r'/\*.*?\*/', '', io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read(), flags=re.S)
    assert re.search(r'(?:^|[}\s])\.map-side\{display:none\}', css)
    shows = re.findall(r'([^{}]*\.map-side[^{}]*)\{[^}]*display:block', css)
    assert shows and all('.vm-map' in x for x in shows), shows
    i = css.index('#sec-score.vm-map .map-side{display:block')
    assert css.rfind('@media(min-width:1024px){', 0, i) > css.rfind('}\n  }', 0, i) - 400
