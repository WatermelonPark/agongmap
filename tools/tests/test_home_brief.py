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
import _css as C  # noqa: E402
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
    """오른·내린·보합 수는 표시값으로 세고, 1위는 표시값이 같은 곳을 모두, 오래는 (주 수, 이력 끝)이 같은 곳을 모두 적는다. 공동 순위면 막대·링크의
    주인(첫 곳)을 'n' 으로 싣는다. 전환은 앞 회차가 다른 방향이거나 보합일 때만. 이름표에 없는 코드는 세지 않는다.
    변이(각각 확인): week_brief 의 same 을 원값으로 견주면(동률이 사라져 '가'만) 첫 이름 단정, opened 를 빼면 '이상' 단정, counts 를
          원값 부호로 세면(보합 0) 수 단정, turn 에서 t[2]==1 조건을 빼면 전환 단정, owner 를 빈 딕셔너리로 두면 주인 단정이 빨개진다.
    픽스처: 위 합성 다섯 주(실데이터와 겹치지 않는 먼 월요일)."""
    b = WM.week_brief(_sgg(), NAMES)
    assert b['p'] == PS[-1] and b['cnt'] == [4, 3, 1], b['cnt']
    f = _facts(b)
    assert [x['k'] for x in b['facts']] == ['cnt', 'turn', 'up', 'dn', 'su', 'sd']
    assert f['up']['who'] == '가·나' and f['up']['c'] == 'x1' and f['up']['v'] == 0.524 and f['up']['n'] == '가'
    assert f['dn']['who'] == '바' and f['dn']['v'] == -0.5 and 'n' not in f['dn']
    assert f['turn'] == {'k': 'turn', 'n': [2, 1]}
    assert (f['su']['who'], f['su']['t']) == ('가', '5주 이상 연속 상승')
    assert (f['sd']['who'], f['sd']['t']) == ('마', '5주 이상 연속 하락')
    assert b['up'][0][:2] == ['x1', '가'] and [x[0] for x in b['dn']] == ['x6', 'x5', 'x8']
    assert b['su'][:2] == [['x1', '가', 5, 1], ['x2', '나', 4, 0]] and b['sd'][0] == ['x5', '마', 5, 1]
    assert all('zz' != x[0] for k in ('up', 'dn', 'su', 'sd') for x in b[k])
    assert f['up']['s'] == [0.1, 0.2, 0.3, 0.4, 0.524], '작은 막대는 오래된 주 → 최신 주'


def test_week_brief_drops_the_cells_that_do_not_exist():
    """모두 내린 주에는 '오른 곳' 칸이 없다(가장 덜 내린 곳을 '오른 곳'이라 적지 않는다). 연속이 STREAK_MIN 주에 못 미치면 '가장 오래' 칸도
    없다. 행이 하나뿐이거나 값이 없으면 묶음 전체가 없다.
    변이(확인): up 이 빈 갈래의 continue 를 지우면 첫 단정이, STREAK_MIN 조건을 지우면 둘째 단정이 빨개진다.
    픽스처: 두 주·두 곳 — 둘 다 이번 주에 내렸다(2023년 초 같은 한 방향 회차)."""
    codes = ['a', 'b']
    S2 = {'codes': codes, 'rows': [{'p': PS[0], 'ma': [0.1, 0.1]}, {'p': PS[1], 'ma': [-0.1, -0.2]}]}
    b = WM.week_brief(S2, {'a': '갑', 'b': '을'})
    ks = [x['k'] for x in b['facts']]
    assert 'up' not in ks and 'dn' in ks, ks
    assert 'su' not in ks and 'sd' not in ks, '2주도 안 된 연속을 가장 오래라 적었다: %s' % ks
    assert WM.week_brief({'codes': codes, 'rows': S2['rows'][:1]}, {'a': '갑'}) is None
    assert WM.week_brief({'codes': [], 'rows': []}, {}) is None and WM.week_brief(None, {}) is None


def test_week_brief_finds_the_top_by_raw_values():
    """1위의 표시값은 원값에서 센다 — 싣는 값은 넷째 자리로 줄인 것이라, 다섯째 자리부터 갈리는 값이면 아무 곳도 맞지 않아 묶음이 통째로 빠졌다.
    변이(확인): top = _pv2r(xs[0][2]) 로 되돌리면 IndexError 로 빨개진다. 픽스처: 0.52499999(표시 0.52, 넷째 자리로 줄이면 0.525 → 0.53)."""
    b = WM.week_brief({'codes': ['a', 'b'], 'rows': [{'p': PS[0], 'ma': [0.1, 0.1]}, {'p': PS[1], 'ma': [0.52499999, 0.1]}]},
                      {'a': '갑', 'b': '을'})
    assert _facts(b)['up']['who'] == '갑'


def test_who_text_counts_what_it_cannot_name():
    """같은 순위가 BRIEF_NAMES 곳을 넘으면 나머지는 수로 적는다. 변이(확인): 'len(ns) - BRIEF_NAMES' 를 len(ns) 로 바꾸면 빨개진다.
    픽스처: 한 곳·상한과 같은 곳 수·상한을 넘는 곳 수."""
    assert WM.who_text(['가']) == '가' and WM.who_text('가나다') == '가·나·다'
    assert WM.who_text('가나다라마') == '가·나·다 외 2곳'


def test_brief_agrees_with_the_tables_on_live_data():
    """실데이터: 묶음의 상위 곳·수·연속이 시세 탭 TOP 10·/weekly/ 표와 같은 함수의 답이다(값을 박지 않는다 — 두 경로의 일치만 본다).
    변이(확인): month_brief 의 up·dn 을 둘 다 order[:BRIEF_TOP] 으로 바꾸면 빨개진다. 픽스처: 저장소 data.js 의 주간 시군구 계열."""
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
    없다(CORE_ONLY_ADV — loadFullData 가 덮지 않는다). 조사일은 시군구 계열의 것이다 — 시군구가 시도보다 한 회차 늦을 수 있다.
    변이(각각 확인): split_data 에서 core_adv['brief'] 줄을 지우면, ord 를 DISPLAY_ORDER 로 바꾸면, zone_texts 에서 cmap 을 빼면 빨개진다.
    픽스처: 저장소 data.js 사본에 돌린 split_data."""
    core, trend = split
    assert core['brief']['week']['p'] == core['weekly']['sgg']['rows'][-1]['p'] and 'brief' not in trend
    assert core['brief']['month']['p'] == core['monthly']['sgg']['rows'][-1]['p']
    zs = core['sido']['zones']
    assert core['sido']['ord'] == [z['z'] for z in SZ.zone_order(zs)] and not set(core['sido']['ord']) & set(SZ.AGG)
    assert all(z['cmap'] == SZ.map_mult(z['ratio'], core['sido']['H']) for z in zs)
    assert len(json.dumps(core['brief'], ensure_ascii=False)) < 6000, '홈 코어에 싣는 묶음이 커졌다'


def test_split_survives_a_home_without_the_name_table(monkeypatch):
    """시군구 이름표를 못 읽으면(sgg_names 는 SystemExit) 묶음만 빼고 쪼갠다 — 수집 잡을 멈추지 않는다.
    변이(확인): _brief 의 except 에서 SystemExit 를 빼면 빨개진다. 픽스처: sgg_names 가 SystemExit 를 내는 생성기."""
    def boom():
        raise SystemExit('SGG_QNAME 을 못 찾았다')
    monkeypatch.setattr(S._MW, 'sgg_names', boom)
    assert S._brief({'sgg': _sgg()}, {}) == {}


@pytest.mark.parametrize('ratio,want', [(1.4, '−4.2배'), (-0.6, '+1.8배'), (0.01, '0배'), (0.0, '0배'), (-0.01, '0배'), (0.02, '−0.1배'),
                                        (1.499, '−4.4배')])
def test_map_label_speaks_direction_by_sign_and_never_crosses_a_cut(ratio, want):
    """지도 이름표의 배수: 모자람은 −, 남음은 +, 표시가 0.1배에 못 미치면 방향을 말하지 않는다. 크기는 카드와 같은 need_mult 라 등급 컷(4.5배)에
    못 미친 비율이 '4.5배'로 찍히지 않는다. 변이(확인): map_mult 가 need_mult 대신 abs(ratio)*3 을 반올림하면 마지막 줄이 빨개진다.
    픽스처: 부족·여유·0 근처·컷 바로 아래 비율."""
    assert SZ.map_mult(ratio, 12) == want


# ── 홈 스크립트 ────────────────────────────────────────────────────────────────────────────────────────
def _home():
    return HS.home_source()


def _ui(extra=''):
    h = _home()
    return '\n'.join([
        re.search(r'^var TB_GRADE=.*$', h, re.M).group(0), re.search(r'^var BRIEF_LAB=.*$', h, re.M).group(0),
        J.fns(h, 'pv2r', 'pv2', 'pvSign', 'wkPct', 'zn', 'aggLights', 'sideSupply', 'sideHead', 'cntBar', 'sideCount', 'sideList', 'sidePrice',
              'sparkBars', 'briefCell', 'renderBrief'), extra])


def test_home_draws_six_cells_only_for_the_same_survey():
    """renderBrief: 구운 칸을 순서대로 그리고, 조사일이 지금 주간 값과 다르면(옛 캐시) 비운다. 시군구 칸은 그 지역 그래프 주소
    (#stats-market-week~코드)를 연다. 공동 순위 칸에는 막대가 누구 것인지 적는다.
    변이(각각 확인): B.p!==row.p 조건을 지우면 둘째 단정, briefCell 의 href 에서 '~'+f.c 를 빼면 셋째 단정, wb-k 줄을 빼면 막대 단정이 빨개진다.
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
    assert labs == ['오른 곳과 내린 곳', '방향이 바뀐 곳', '가장 크게 오른 곳', '가장 크게 내린 곳', '가장 오래 오르는 곳', '가장 오래 내리는 곳']
    assert stale == '', '지난 회차 묶음을 지금 값처럼 그렸다'
    assert html.count('href="#stats-market-week~') == 4 and 'href="#stats-market-week~x1" data-code="x1"' in html
    assert '시군구 8곳' in html and '상승 <b class="u">4</b>' in html and '보합 <b>1</b>' in html and '하락 <b class="d">3</b>' in html
    assert '가·나' in html and '+0.52%' in html and '−0.50%' in html and '5주 이상 연속 상승' in html
    assert re.findall(r'<span class="wb-k">([^<]+)</span>', html) == ['막대 = 가'], '공동 순위 칸에만 막대의 주인을 적는다'
    assert '막대 = 최근 5주 매매 변동' in html, '막대 설명의 주 수는 실린 값에서 센다'


def test_count_bars_run_from_fall_to_rise():
    """수 막대와 그 아래 글자는 왼쪽 하락 → 보합 → 오른쪽 상승이다(화면 원칙 '가로 축은 오른쪽 = 많음' — 같은 카드의 범례와 같은 방향). 0 인 갈래는
    칸을 만들지 않는다. 변이(각각 확인): sideCount 의 순서를 뒤집으면, 방향 전환 칸의 순서를 뒤집으면, cntBar 의 0 거르기를 빼면 빨개진다.
    픽스처: 합성 묶음(오른 4·내린 3·보합 1, 전환 2·1)과 모두 오른 회차 [5, 0, 0]."""
    b = WM.week_brief(_sgg(), NAMES)
    js = _ui() + ('var ADV={zname:{}}; var B=%s; var F={}; B.facts.forEach(function(f){F[f.k]=f});\n'
                  'process.stdout.write(JSON.stringify([sideCount(B.cnt),briefCell(F.turn,B),sideCount([5,0,0])]));' % json.dumps(b, ensure_ascii=False))
    cnt, turn, all_up = J.node(js)

    def seg(h):
        return re.findall(r'<i class="(\w)" style="flex:(\d+)"', h)

    def words(h):
        return re.findall(r'<span>(하락 전환|상승 전환|하락|보합|상승) ', h)
    assert seg(cnt) == [('d', '3'), ('z', '1'), ('u', '4')] and seg(turn) == [('d', '1'), ('u', '2')] and seg(all_up) == [('u', '5')]
    assert words(cnt) == ['하락', '보합', '상승'] and words(turn) == ['하락 전환', '상승 전환']


def test_spark_baseline_follows_the_signs():
    """작은 막대의 0선: 모두 오르면 바닥, 모두 내리면 천장, 섞이면 가운데. 빈 주는 건너뛰고, 모두 0 이면 그리지 않는다. 마지막 주만 진하다.
    변이(확인): z 식의 (dn?0:H) 를 H 로 바꾸면 내린 칸 단정이 빨개진다. 픽스처: 한 방향·섞임·모두 0·빈 주가 낀 값."""
    js = _ui() + '''process.stdout.write(JSON.stringify([sparkBars([1,2]),sparkBars([-1,-2]),sparkBars([1,-2]),sparkBars([0,0]),sparkBars([1,null,2])]));'''
    up, dn, mix, zero, gap = J.node(js)
    assert 'M0 26H' in up and 'M0 0H' in dn and 'M0 13H' in mix and zero == ''
    assert up.count('class="u l"') == 1 and dn.count('class="d l"') == 1 and gap.count('<rect') == 2


def _zone(z, g, num, d, m, ys=(1, 2, 3)):
    return {'z': z, 'grade': g, 'cnum': num, 'cdir': d, 'cmap': m, 'yl': [{'n': n, 'k': 'lo', 'pct': 10, 'lab': '적음'} for n in ys]}


def test_side_list_follows_the_baked_order_and_the_same_survey():
    """지도 옆 목록: 공급은 ADV.sido.ord 순서 그대로, 판정 배지는 묶음의 첫 줄에만 보이고 나머지 줄은 읽어 주는 글로 싣는다. 해 수 머리는 실린 값에서
    센다. 시세는 지도와 같은 회차의 묶음만 그린다. 순서 재료(ord)가 없는 옛 캐시는 비운다.
    변이(각각 확인): sideSupply 가 S.zones 순서로 돌면, 해 수를 '1·2·3년 차'로 박으면, sidePrice 의 B.p!==M.sgg.p 조건을 지우면 빨개진다.
    픽스처: 판정 셋·네 시도(해 수 1·2), 합성 묶음."""
    zs = [_zone('서울', 'g3', '3세대', '부족', '−4.2배', (1, 2)), _zone('제주', 'g4', '1세대', '부족', '−5.2배', (1, 2)),
          _zone('대구', 'g3', '2세대', '부족', '−3.0배', (1, 2)), _zone('충남', 'g0', '4세대', '여유', '+1.8배', (1, 2))]
    S2 = {'ord': ['제주', '서울', '대구', '충남'], 'zones': zs}
    b = WM.week_brief(_sgg(), NAMES)
    js = _ui() + ('''var ADV={zname:{},sido:{ylg:[]}};
var S=%s, B=%s, M={k:'week',unit:'전주 대비',sgg:{p:B.p}}, old={k:'week',unit:'전주 대비',sgg:{p:'2031-01-01'}};
process.stdout.write(JSON.stringify([sideSupply(S),sideSupply({zones:S.zones}),sidePrice(M,B),sidePrice(old,B),sidePrice(null,B)]));'''
                  % (json.dumps(S2, ensure_ascii=False), json.dumps(b, ensure_ascii=False)))
    sup, none, price, stale, nom = J.node(js)
    assert re.findall(r'<b>([^<]+)</b>', sup) == ['제주', '서울', '대구', '충남']
    assert re.findall(r'class="sc-tier (g\d)"', sup) == ['g4', 'g3', 'g0'] and sup.count('class="ms-f"') == 3, '판정 배지는 바뀌는 줄에만'
    assert re.findall(r'<span class="sr-only">([^<]+)</span>', sup) == [SZ.GRADE_LABS['g3']], '배지가 없는 줄도 판정을 읽어 준다'
    assert '<span>1·2년 차</span>' in sup and '3세대 부족' in sup and '<span class="ms-m">4.2배</span>' in sup and '<span class="ms-m">1.8배</span>' in sup
    assert none == '' and stale == '' and nom == ''
    assert '시군구 8곳 · 매매 전주 대비' in price and '많이 오른 곳' in price and '오래 내린 곳' in price and '5주 이상' in price


SIDE = '''
var MAP_MODE='supply', hots=0, cls={}, EL={innerHTML:'',dataset:{},addEventListener:function(){}};
var BOX={classList:{toggle:function(c,v){ cls[c]=!!v; }}};
var document={getElementById:function(i){ return i==='map-side'?EL:i==='mapx'?BOX:null; }};
function priceModel(){ return null; } function onTrendLink(){} function linkHot(){ hots++; }
var MQ={matches:true,ls:[],addEventListener:function(t,f){ this.ls.push(f); }}, matchMedia=function(q){ MQ.q=q; return MQ; };
var out=[];
renderMapSide(); out.push([!!EL.innerHTML,cls['no-side']]);
MQ.matches=false; MQ.ls.forEach(function(f){ f(); }); out.push([!!EL.innerHTML,cls['no-side']]);
MQ.matches=true; ADV.sido={zones:[]}; renderMapSide(); out.push([!!EL.innerHTML,cls['no-side']]);
process.stdout.write(JSON.stringify({out:out,q:MQ.q,n:MQ.ls.length}));'''


def test_side_list_is_built_only_on_wide_screens():
    """목록은 1024px 이상에서만 만든다 — 좁은 화면에서는 요소를 만들지 않고(옛 app.css 와 섞여도 나오지 않는다), 창이 문턱을 넘으면 다시 그린다. 재료가
    없는 옛 코어면 목록 자리를 비우지 않고 한 단으로 둔다(.no-side). 창 감시는 한 번만 붙인다.
    변이(각각 확인): wide 조건을 빼면, change 감시를 빼면, no-side 토글을 빼면, 감시를 부를 때마다 붙이면 빨개진다.
    픽스처: 넓은 창 → 좁은 창 → 다시 넓은 창(ord 없는 옛 코어), 합성 시도 하나."""
    h = _home()
    adv = {'zname': {}, 'sido': {'ylg': [], 'ord': ['서울'], 'zones': [_zone('서울', 'g3', '3세대', '부족', '−4.2배')]}}
    got = J.node(_ui(J.fn(h, 'renderMapSide')) + 'var ADV=%s;' % json.dumps(adv, ensure_ascii=False) + SIDE)
    assert got['out'] == [[True, False], [False, False], [False, True]], got
    assert got['q'] == '(min-width:1024px)' and got['n'] == 1, got


def test_mode_buttons_show_the_three_answers_and_follow_newer_data():
    """모드 단추 값: 공급은 전국 판정과 배수, 시세는 전국 변동률(재료가 없으면 비운다). 다시 부르면 새 값으로 바뀌고 칸은 하나다 — 시세 탭이 더 새 회차를
    받아 온 뒤(lateBlock) 카드만 새 값이고 단추는 옛 값이던 것(2026-12-01 리뷰).
    변이(각각 확인): priceOk 조건을 빼면 월간 단정이, 이미 있으면 그냥 돌아가게 하면(옛 코드) 새 값 단정이, remove 를 빼면 재료가 빠진 뒤 단정이 빨개진다.
    픽스처: 월간은 그릴 수 없지만(priceOk 거짓) 모형은 값을 주는 상태 → 주간 값이 바뀐 상태 → 주간도 못 그리는 상태."""
    h = _home()
    js = _ui(J.fns(h, 'modeVals')) + '''
var ADV={zname:{},sido:{zones:[{z:'전국',grade:'g2',cmap:'\\u22122.0배'}]}}, OK={weekly:1}, V={weekly:0.05,monthly:0.33};
var B={}; ['supply','weekly','monthly'].forEach(function(m){ B[m]={kids:[],querySelector:function(){ return this.kids[0]||null; },
  appendChild:function(o){ var me=this; o.remove=function(){ me.kids=[]; }; this.kids.push(o); }}; });
function priceOk(m){return !!OK[m]} function priceModel(m){return {v:{'전국':V[m]}}}
var document={createElement:function(){ return {}; },querySelector:function(q){ return B[/data-m="(\\w+)"/.exec(q)[1]]; }};
function now(){ return ['supply','weekly','monthly'].map(function(m){ return B[m].kids.map(function(o){ return [o.className,o.textContent]; }); }); }
var out=[]; modeVals(); out.push(now()); V.weekly=-0.07; modeVals(); out.push(now()); OK.weekly=0; modeVals(); out.push(now());
process.stdout.write(JSON.stringify(out));'''
    first, newer, gone = J.node(js)
    assert first == [[['mm-v', '부족 2.0배']], [['mm-v u', '+0.05%']], []], first
    assert newer[1] == [['mm-v d', '−0.07%']] and gone == [[['mm-v', '부족 2.0배']], [], []], (newer, gone)


def test_boot_draws_them_after_the_map_material():
    """부팅 순서: 카드(시세 단추를 잠근다) → 모드 단추 값 → N 배지 → 지도 → 목록 → 여섯 칸. 모드 전환은 목록·단추 값·여섯 칸도 다시 그린다.
    변이(확인): boot 에서 renderBrief() 를 빼거나 mapMode 에서 세 부름 가운데 하나를 빼면 빨개진다. 픽스처: 저장소 홈 스크립트·마크업."""
    h = _home()
    boot = re.sub(r'/\*.*?\*/', '', J.fn(h, 'boot'), flags=re.S)
    at = [boot.index(x) for x in ('renderAggCards();', 'modeVals();', 'markFresh();', 'renderSidoMap();', 'renderMapSide();', 'renderBrief();')]
    assert at == sorted(at)
    mode = re.sub(r'/\*.*?\*/', '', J.fn(h, 'mapMode'), flags=re.S)
    for call in ('renderMapSide();', 'modeVals();', 'renderBrief();'):
        assert mode.count(call) == 1 and mode.index('renderSidoMap();') < mode.index(call), call
    idx = h[:h.index('</html>')]
    assert idx.index('id="map-wrap"') < idx.index('id="map-side"') < idx.index('id="graph-wrap"') < idx.index('id="wk-h2"') < idx.index('id="home-brief"')


LINKHOT = '''
var win={}, window={addEventListener:function(t,f){ (win[t]=win[t]||[]).push(f); }};
function A(h,vis){ this.h=h; this.c={}; var me=this; this.classList={add:function(x){ me.c[x]=1; },remove:function(x){ delete me.c[x]; }};
  this.getAttribute=function(){ return me.h; }; this.closest=function(){ return me; };
  this.matches=function(q){ if(q!==':focus-visible') throw new Error(q); if(vis==='throw') throw new SyntaxError('모르는 선택자'); return !!vis; }; }
var as=[new A('/a',1),new A('/a',0),new A('/b','throw')], ls={}, cls={};
var box={contains:function(){ return true; },classList:{toggle:function(c,v){ cls[c]=!!v; }},addEventListener:function(t,f){ ls[t]=f; },
  querySelectorAll:function(q){ return q==='a.hot'?as.filter(function(a){ return a.c.hot; }):as; }};
linkHot(box); linkHot(box);
var hot=function(){ return [as.map(function(a){ return !!a.c.hot; }),!!cls['has-hot']]; }, out=[];
ls.focusin({target:as[0]}); out.push(hot());                                   // 키보드 초점
ls.focusout({}); out.push(hot());
ls.focusin({target:as[1]}); out.push(hot());                                   // 눌러서 받은 초점
ls.focusin({target:as[2]}); out.push(hot());                                   // :focus-visible 을 모르는 브라우저
ls.pointerover({target:as[1],pointerType:'touch'}); out.push(hot());
ls.pointerover({target:as[1],pointerType:'mouse'}); out.push(hot());
win.pageshow.forEach(function(f){ f({persisted:true}); }); out.push(hot());    // 뒤로 가기로 되살아난 화면
process.stdout.write(JSON.stringify({out:out,n:win.pageshow.length}));'''


def test_highlight_never_stays_on_after_coming_back():
    """linkHot: 같은 주소의 링크를 함께 켠다 — 마우스와 **키보드** 초점에만. 손가락·마우스로 누른 링크의 초점에는 켜지 않고, 뒤로 가기로 되살아난 화면
    (bfcache)에서는 끈다. 휴대폰에서 지도의 경북을 눌러 리포트를 보고 돌아오면 나머지 칸이 켜진 채 옅어져 있었다(2026-12-01 리뷰 — 균형·옅은 여유 칸이
    흰색으로 보였다). 강조는 채도만 낮춘다 — 밝기를 올리면 칸 색이 범례와 달라진다.
    변이(각각 확인): focusin 에서 :focus-visible 을 보지 않으면, pageshow 처리기를 빼면, 터치 거르기를 빼면, CSS 에 brightness 를 되살리면 빨개진다.
    픽스처: 주소가 같은 링크 둘과 다른 링크 하나(:focus-visible 을 모르는 브라우저)의 합성 상자."""
    got = J.node(J.fn(_home(), 'linkHot') + LINKHOT)
    none, both = [[False] * 3, False], [[True, True, False], True]
    assert got['out'] == [both, none, none, none, none, both, none], got
    assert got['n'] == 1, '상자마다 한 번만 붙인다'
    css = io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read()
    assert [b for _m, _s, b in C.find(css, '.mapx.has-hot .map-box a:not(.hot) path')] == ['filter:saturate(.45)']


def test_map_labels_are_part_of_the_tap_target():
    """공급 지도의 이름표도 그 지역 링크의 누름 면이다 — 두 줄 글자가 도형 밖으로 나가는 작은 지역에서 글자를 누르면 이웃 리포트가 열렸다(375px 에서
    '인천 +0.2배'의 45%가 빈 곳, '경기 −0.8배'의 20%가 강원·충북). 이름표는 그 지역의 <a> 안에 있다.
    변이(확인): .map-box text 를 pointer-events:none 으로 되돌리면, mapLabel 부름을 '</a>' 뒤로 옮기면 빨개진다. 픽스처: 저장소 app.css·홈 스크립트."""
    css = io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read()
    body = [b for m, _s, b in C.find(css, '.map-box text') if not m]
    assert body and 'pointer-events:all' in body[0], body
    draw = J.fn(_home(), 'renderSidoMap')
    i = draw.index('mapLabel(a,key,z,small):')
    assert draw.index("'<a href=\"/zone/'") < i < draw.index("</title></a>'"), '이름표가 지역 링크 밖에 있다'


def test_side_list_is_desktop_only_and_the_home_stays_one_column():
    """지도 옆 목록은 1024px 이상에서만 보인다 — 1023px 이하의 지도 구역은 지도만 있는 한 단이다. 지도 보기에서만 선다. 줄은 누름 면 40px 이상이다.
    변이(각각 확인): .map-side{display:none} 을 지우면, 보이는 규칙을 1024px 블록 밖으로 옮기면, .ms-r 의 최소 높이를 34px 로 되돌리면 빨개진다.
    픽스처: 저장소 app.css(중괄호 짝으로 읽는다 — _css)."""
    css = io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read()
    assert [b for m, _s, b in C.find(css, '.map-side') if not m] == ['display:none']
    shows = [(m, s) for m, s, b in C.rules(css) if '.map-side' in s and re.search(r'display:(?!none)', b)]
    assert shows and all('@media(min-width:1024px)' in m and '.vm-map' in s for m, s in shows), shows
    row = [b for m, _s, b in C.find(css, '.ms-r') if not m]
    assert row and int(re.search(r'min-height:(\d+)px', row[0]).group(1)) >= 40, row
