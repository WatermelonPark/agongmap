# -*- coding: utf-8 -*-
"""판정 보류 지역(sido_zones.NO_GRADE, 2026-12-11 대표 결정 — 제주)의 등급·순위·화면.

재현하는 실제 상태: 제주는 추정 적정물량(분기 1,200세대)의 잣대로 2021Q4부터 20분기 연속 '심각한 부족' 1위였고, 홈 지도 옆 목록 맨
위에 가장 짙은 빨강 배지로 떴다. 대표 지적은 '공급 매우 부족 = 매수 시점'이 제주에는 성립하지 않는데 너무 강조되어 있다는 것이었고,
결정은 숫자는 그대로 싣되 등급과 순위를 매기지 않는 것이다(docs/superpowers/specs/2026-12-11-jeju-no-grade-design.md).

변이는 시험마다 독스트링에 적었고, 모두 실제로 되돌려 빨개지는 것을 확인했다(2026-12-11).
"""
import io
import json
import os
import re
import sys
import urllib.parse

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import home_src as HS  # noqa: E402  (홈 스크립트 읽기 입구)
import _js as J  # noqa: E402  (홈 스크립트 조각을 node 에 올리는 공용 도우미)
import make_sido_pages as M  # noqa: E402
import sido_zones as SZ  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
NG = SZ.NO_GRADE_KEY
JEJU = '제주'


def _href(z):
    return '/zone/%s/' % urllib.parse.quote(z)


def _row(z, grade, ratio, tot, agg=False):
    """시도 리포트·허브가 읽는 판정 한 행(합성). 화면 정수(적정 − 공급 − 재고)가 tot 와 맞게 재고를 잡고, 문구 필드는 정본 함수(zone_texts)로 굽는다."""
    ref, fut = 1200.0, 4289.0
    r = {'z': z, 'agg': agg, 'grade': grade, 'ratio': ratio, 'tot': tot, 'ref': ref, 'fut': fut,
         'inow': ref * 12 - fut - tot, 'est': z in SZ.EST, 'uwarn': False}
    r.update(SZ.zone_texts(r, 12))
    return r


def _calc():
    """제주(보류)와 부족·여유 두 시도, 집계 하나 — 제주의 비율·세대수는 2026Q3 실측(1.73·24,967)이라 사다리로 재면 '심각한 부족'이다."""
    return {'H': 12, 'L': '2026Q3', 'Ltxt': '2026년 3분기',
            'zones': [_row('전국', 'g2', 0.67, 764000, agg=True), _row('서울', 'g3', 1.41, 317321),
                      _row('충남', 'g0', -0.61, -25538), _row(JEJU, NG, 1.73, 24967)]}


# ── 정본(sido_zones) ──────────────────────────────────────────────────────────────────────────

def test_no_grade_zones_keep_their_numbers_and_lose_only_the_grade(monkeypatch):
    """calc 는 보류 지역의 숫자(ratio·tot·fut·inow·split)를 다른 지역과 같은 식으로 내고 등급만 'gn' 으로 둔다. 미분양 경고도 꺼진다.
    보류를 걷어도(NO_GRADE={}) 숫자는 한 자리도 다르지 않고, 다른 지역의 등급도 그대로다.
    변이(확인): calc 가 결과를 돌려주는 refresh_texts 의 NO_GRADE 갈래를 지우면 등급 단정이 빨개진다.
    픽스처: 저장소의 data-rest.json(날짜·값이 앞으로 가도 성립하는 단정만 둔다)."""
    held = dict(SZ.NO_GRADE)
    stats = SZ._load_stats()
    now = {x['z']: x for x in SZ.calc(stats)['zones']}
    monkeypatch.setattr(SZ, 'NO_GRADE', {})
    bare = {x['z']: x for x in SZ.calc(stats)['zones']}
    assert NG not in SZ.GRADE_KEYS and SZ.GRADE_LABS[NG] == '판정 보류'
    assert held and set(held) <= set(now)
    for z, row in now.items():
        if z in held:
            assert row['grade'] == NG and row['uwarn'] is False, (z, row['grade'], row['uwarn'])
            assert bare[z]['grade'] in SZ.GRADE_KEYS, '보류를 걷으면 사다리가 등급을 매긴다(숫자가 비어 보류된 것이 아니다)'
            for k in ('ratio', 'tot', 'fut', 'inow', 'ref', 'split', 'unsold'):
                assert row.get(k) == bare[z].get(k), (z, k)
        else:
            assert row['grade'] == bare[z]['grade'], z


def test_order_puts_no_grade_last_and_graded_leaves_it_out():
    """순위(zone_order)는 판정한 시도 → 보류 순이고, 보류 지역은 세대수가 커도 맨 뒤다. graded 는 집계와 보류를 뺀다. 모르는 등급은
    조용히 뒤로 보내지 않고 죽는다.
    변이(각각 확인): zone_order 의 NO_GRADE_KEY 갈래를 지우면 GRADE_KEYS.index('gn') 이 ValueError 로, graded 가 보류를 거르지 않으면
    둘째 단정이 빨개진다. 픽스처: 합성 판정(예전 순서라면 제주가 경북 뒤 둘째)."""
    rows = _calc()['zones'] + [_row('경북', 'g3', 1.2, 999999)]
    assert [x['z'] for x in SZ.zone_order(rows)] == ['경북', '서울', '충남', JEJU]
    assert [x['z'] for x in SZ.graded(rows)] == ['서울', '충남', '경북']
    with pytest.raises(ValueError):
        SZ.zone_order([dict(z='서울', agg=False, grade='gx', tot=1)])


def test_refresh_withdraws_a_grade_stored_before_the_decision():
    """다음 배치 전의 data.js 는 제주 등급을 'g4'·미분양 경고 켜짐으로 싣고 있다. 읽을 때 다시 굽는 refresh_texts 가 그 등급을 걷어야
    홈 목록(split_data 의 ord)과 리포트가 배치를 기다리지 않는다.
    변이(확인): refresh_texts 의 NO_GRADE 갈래를 지우면 빨개진다. 픽스처: 2026-12-11 라이브의 제주 행(g4·uwarn 켜짐)."""
    c = _calc()
    j = c['zones'][-1]
    j.update(grade='g4', uwarn=True)
    SZ.refresh_texts(c)
    assert (j['grade'], j['uwarn']) == (NG, False)
    assert [x['z'] for x in SZ.zone_order(c['zones'])][-1] == JEJU
    assert c['zones'][1]['grade'] == 'g3', '다른 지역 등급은 그대로다'


# ── 시도 리포트·허브(make_sido_pages) ─────────────────────────────────────────────────────────

def test_report_head_says_why_instead_of_a_grade():
    """제주 리포트: 제목은 등급 말 없이 '… 공급물량 전망', 머리 문장은 판정 규칙 대신 보류 이유, 첫 문단·설명 메타는 쌓인 부족 세대수를
    말하지 않는다. 위치 막대는 그리지 않는다.
    변이(각각 확인): page_title 의 보류 갈래를 지우면('… 적정물량 대비 판정 보류') 제목 단정, verdict_line 의 보류 갈래를 지우면 KeyError,
    summary_parts 의 보류 갈래를 지우면 세대수 단정, position_strip 의 보류 조건을 지우면 막대 단정이 빨개진다.
    픽스처: 위 합성 판정의 제주(2026Q3 실측 비율·세대수)."""
    c = _calc()
    j = c['zones'][-1]
    lab = M.GRADE_TXT[NG][0]
    t = M.page_title(JEJU, c, lab, '2026-12-08')
    assert t.endswith('%s 아파트 공급물량 전망' % SZ.disp(JEJU)) and '대비' not in t, t
    assert M.verdict_line(j, 12) == SZ.NO_GRADE[JEJU]
    text = M.summary_text(M.summary_parts(JEJU, j, c, lab))
    assert text.startswith('%s 아파트 공급은 판정을 보류합니다. ' % SZ.disp(JEJU)), text
    assert j['ctxt'] not in text and '세대 부족' not in text, text
    assert M.position_strip(JEJU, c) == ''


def test_other_reports_leave_the_no_grade_zone_off_the_strip_and_count_only_graded():
    """다른 리포트의 위치 막대: 보류 지역의 눈금을 찍지 않고, 막대 제목·읽어 줄 글의 시도 수는 판정한 곳만 센다(눈금과 같은 수).
    변이(각각 확인): ticks 를 graded 대신 calc['zones'] 로 돌리면 눈금 단정, 제목 수를 N_SIDO 로 되돌리면 수 단정이 빨개진다.
    픽스처: 위 합성 판정(판정한 시도 둘 + 보류 하나 + 집계 하나)."""
    c = _calc()
    s = M.position_strip('서울', c)
    ticks = [float(x) for x in re.findall(r'<i style="left:([\d.]+)%"></i>', s)]
    assert ticks == [round(M._gx(-0.61), 1)], ticks          # 충남 하나 — 제주(1.73)·집계는 없다
    n = len(SZ.graded(c['zones']))
    assert n == 2 and '<h3>%d개 시도 가운데 위치</h3>' % n in s and 'aria-label="%d개 시도 가운데 서울의 자리' % n in s
    agg = M.position_strip('전국', c)
    assert len(re.findall(r'<i style="left:', agg)) == n and '<h3>%d개 시도와 견준 위치</h3>' % n in agg


def test_hub_cell_shows_only_the_name_and_the_word():
    """허브(/zone/)의 보류 지역 칸은 이름과 '판정 보류'만 — 신호등·세대수·막대가 없다(리포트 '다른 지역' 칸도 같은 no_grade_cell).
    목록 순서(calc 가 낸 DISPLAY_ORDER)는 그대로다.
    변이(확인): build_hub 의 보류 갈래를 지우면 제주 칸에 세대수·막대가 실려 빨개진다. 픽스처: 위 합성 판정."""
    c = _calc()
    hub = M.build_hub(c)
    cell = re.search(r'<a href="%s">.*?</a>' % re.escape(_href(JEJU)), hub).group(0)
    assert cell == M.no_grade_cell(c['zones'][-1])
    assert '<i class="zv %s">%s</i>' % (NG, SZ.GRADE_LABS[NG]) in cell
    assert '세대' not in cell and 'class="zg' not in cell and 'class="zl' not in cell, cell
    names = re.findall(r'<a href="/zone/[^"]+/"><b>([^<]+)</b>', hub)
    assert names[-3:] == [SZ.disp(z) for z in ('서울', '충남', JEJU)], names


def test_baked_jeju_report_has_no_grade_badge_strip_or_unsold_warning():
    """구워진 제주 리포트(생성기가 지금 데이터로 구운 것): h1 은 '판정 보류', 배지는 gn, 위치 막대·미분양 경고 없음, 보류 이유가 머리에 있다.
    다른 리포트의 '다른 지역' 칸에서도 제주는 이름과 '판정 보류'뿐이다.
    변이(각각 확인 — 바꾸고 make_sido_pages 로 다시 구움): refresh_texts 의 보류 갈래를 지우면 h1 이 사다리 등급으로 돌아가 빨개진다.
    build_page 의 '다른 지역' 보류 갈래를 지우면 둘째 단정(신호등·세대수가 붙는다)이 빨개진다. 픽스처: 생성기가 구운 zone/제주·zone/서울(CI·배치는 시험 앞에서 굽는다)."""
    f, g = (os.path.join(ROOT, 'zone', z, 'index.html') for z in (JEJU, '서울'))
    if not (os.path.exists(f) and os.path.exists(g)):
        pytest.skip('구워진 리포트가 없다')
    s = io.open(f, encoding='utf-8').read()
    assert '<h1>%s 아파트 공급, %s</h1>' % (SZ.disp(JEJU), SZ.GRADE_LABS[NG]) in s
    assert 'class="sc-tier %s"' % NG in s and M.esc(SZ.NO_GRADE[JEJU]) in s
    assert 'class="zpos"' not in s and 'class="zwarn"' not in s
    other = re.search(r'<a href="%s">.*?</a>' % re.escape(_href(JEJU)), io.open(g, encoding='utf-8').read()).group(0)
    assert other == '<a href="%s"><b>%s</b><i class="zv %s">%s</i></a>' % (_href(JEJU), SZ.disp(JEJU), NG, SZ.GRADE_LABS[NG]), other


# ── 홈(home-app.js) ──────────────────────────────────────────────────────────────────────────

def _var(h, n):
    return re.search(r'^var %s=.*$' % n, h, re.M).group(0)


def test_home_map_does_not_color_or_label_the_no_grade_zone():
    """홈 지도: 보류 지역은 비율이 있어도 색을 매기지 않고('자료 없음'과 같은 mapFill(null) — 균형 회색 --bal 과 다르다), 배수 대신 흐린
    '판정 보류' 글자를 달며(색 없는 땅이 '자료 없음'으로 읽히지 않게 — 색만으로 뜻을 전하지 않는다), 읽어 주는 글은 '제주 — 판정 보류'다.
    다른 지역은 그대로 배수와 판정을 단다.
    변이(각각 확인): supplyFill 의 gn 갈래를 지우면 채움 단정(붉은 rgb), mapLabel 의 gn 조건을 지우거나(배수가 붙는다) '판정 보류' 글자를
    빼면(이름만 남는다) 이름표 단정, 읽어 줄 글의 gn 갈래를 지우면 aria 단정이 빨개진다. 픽스처: 2026Q3 실측 모양의 제주(1.73·−5.2배)와 서울(1.41·−4.2배)."""
    h = HS.home_source()
    consts = '\n'.join(_var(h, n) for n in ('TB_MIN', 'TB_BAL', 'TB_UP'))
    got = J.node(consts + '\n' + J.fns(h, 'tintA', 'mapFill', 'supplyFill')
                 + '\nprocess.stdout.write(JSON.stringify([supplyFill({grade:"gn",ratio:1.73}),supplyFill({grade:"g4",ratio:1.73}),'
                   'mapFill(null),supplyFill({grade:"g1",ratio:0.2})]));')
    assert got[0] == got[2] and got[0] != got[3] and got[1].startswith('rgb('), got
    a = h.find('var SMALL=')
    b = h.find("h+='</svg>'+mapKeyHtml(M)+act+'</div>';", a)
    assert a >= 0 and b > a, '홈 지도 루프를 찾지 못했다 — 구조가 바뀌었으면 이 시험도 고칠 것'
    geo = io.open(os.path.join(ROOT, 'sido-geo.js'), encoding='utf-8').read()
    geo = json.loads(re.search(r'SIDO_GEO\s*=\s*(\{.*\})\s*;?\s*$', geo, re.S).group(1))
    Z = {z: {'grade': 'g2', 'ratio': 0.6, 'tot': 1, 'cmap': '−1.0배', 'ctxt': '1세대 부족'} for z in SZ.ORDER}
    Z['서울'] = {'grade': 'g3', 'ratio': 1.41, 'tot': 2, 'cmap': '−4.2배', 'ctxt': '2세대 부족(1년 적정물량의 4.2배)'}
    Z[JEJU] = {'grade': NG, 'ratio': 1.73, 'tot': 3, 'cmap': '−5.2배', 'ctxt': '3세대 부족(1년 적정물량의 5.2배)'}
    zn = re.search(r'^function zn\(r\)\{.*\}$', h, re.M).group(0)
    js = ('var ADV={sido:{L:""},zname:%s},Z=%s,SIDO_GEO=%s,h="";%s\n%s\n'
          'function tbSigned(v){return String(v)}function mapFill(){return "#ccc"}function supplyFill(){return "#ccc"}'
          'var M=null;function wkFill(){return "#ccc"}function wkPct(){return ""}function mapKeyHtml(){return ""}function mapAria(){return ""}\n%s\n'
          'process.stdout.write(JSON.stringify(h));'
          % (json.dumps(SZ.DISPLAY_NAME, ensure_ascii=False), json.dumps(Z, ensure_ascii=False), json.dumps(geo, ensure_ascii=False),
             _var(h, 'TB_GRADE'), zn, h[a:b]))
    svg = J.node(js, timeout=30)

    def link(z):
        m = re.search(r'<a href="%s"[^>]*aria-label="([^"]*)">(.*?)</a>' % re.escape(_href(z)), svg, re.S)
        assert m, z
        return m.group(1), m.group(2)
    jl, jb = link(JEJU)
    sl, sb = link('서울')
    assert jl == '%s — %s' % (SZ.disp(JEJU), SZ.GRADE_LABS[NG]), jl
    assert 'class="mv gn">%s</text>' % SZ.GRADE_LABS[NG] in jb and '5.2배' not in jb, jb
    assert '>−4.2배</text>' in sb and SZ.GRADE_LABS['g3'] in sl, (sl, sb)


def test_home_side_list_ends_with_a_badge_only_row():
    """지도 옆 목록(1024px 이상): 보류 지역은 순서(ord)의 맨 뒤에 '판정 보류' 배지만 — 신호등·세대수·배수가 없다. 다른 줄은 그대로다.
    변이(확인): sideSupply 의 ng 갈래를 지우면 제주 줄에 '24,967세대 부족'과 배수·신호등이 실려 빨개진다.
    픽스처: 2026Q3 실측 모양의 서울·충남·제주 세 줄(ord 는 split_data 가 zone_order 로 굽는 순서)."""
    h = HS.home_source()

    def zone(z, g, num, d, m):
        return {'z': z, 'grade': g, 'cnum': num, 'cdir': d, 'cmap': m,
                'yl': [{'n': n, 'k': 'lo', 'pct': 10, 'lab': '적음'} for n in (1, 2, 3)]}
    S = {'ord': ['서울', '충남', JEJU], 'zones': [zone('서울', 'g3', '317,321세대', '부족', '−4.2배'),
                                               zone('충남', 'g0', '25,538세대', '여유', '+1.8배'),
                                               zone(JEJU, NG, '24,967세대', '부족', '−5.2배')]}
    js = ('%s\n%s\nvar ADV={zname:{},sido:{ylg:[]}};process.stdout.write(JSON.stringify(sideSupply(%s)));'
          % (_var(h, 'TB_GRADE'), J.fns(h, 'zn', 'aggLights', 'sideSupply'), json.dumps(S, ensure_ascii=False)))
    rows = re.findall(r'<li[^>]*>(.*?)</li>', J.node(js))
    assert len(rows) == 3 and '<b>%s</b>' % SZ.disp(JEJU) in rows[-1]
    assert '<span class="sc-tier %s">%s</span>' % (NG, SZ.GRADE_LABS[NG]) in rows[-1]
    assert '세대' not in rows[-1] and '5.2' not in rows[-1] and 'class="zl"' not in rows[-1], rows[-1]
    assert '317,321세대 부족' in rows[0] and '<span class="ms-m">4.2배</span>' in rows[0] and 'class="zl"' in rows[0]
