# -*- coding: utf-8 -*-
"""콘텐츠 글 화면 조각(tools/content_blocks.py)과 그 자료(content_tables.glance·price_cells) — 2026-12-01 대표 승인 시안.

재현하는 실제 상태(2026-12-01, 글 110편 실측): 같은 숫자가 핵심 숫자 상자·숫자 카드·막대·연도 표에 네 번 나왔고, 막대 값 643개 중 330개가
휴대폰에서 숨었으며, 옆으로 밀어야 하는 표가 76개였다. 구현 중에는 표 칸을 천 단위 쉼표에서 나눠 '31억 8,000만' 이 '중위 000만' 으로 나갔다.

픽스처: 합성 도시 묶음(_city·_data)과 저장소의 실제 원고·자료. 실자료 값은 박지 않고 같은 자료에서 따로 세어 견준다.
"""
import html
import io
import os
import re
import sys

import pytest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'tests'))

import _css as C                   # noqa: E402
import _js as J                    # noqa: E402
import content_blocks as CB        # noqa: E402
import content_md as CM            # noqa: E402
import content_tables as CT        # noqa: E402
import make_content_pages as MC    # noqa: E402
import sido_zones as SZ            # noqa: E402

inline = MC._inline


def _city(by, occ_max='2028-06', rows=None, need=1000):
    return {'sido': '경기', 'start': '2026-11', 'occ_max': occ_max, 'as_of': '2026-11-29', 'pop': 125000, 'pop_prd': '202610',
            'need': need, 'need_note': '인구 ÷ 2.5 × 2%', 'by_year': by, 'by_year_gu': {}, 'rows': rows or []}


def _data(**cities):
    return {'cities': {'start': '2026-11', 'cities': cities}, 'from_year': 2027, 'weekly': {}, 'sgg': {}, 'sido': {}, 'sgg_names': {}}


@pytest.fixture(scope='module')
def pages():
    """지금 생성기로 메모리에서 구운 글 전부 — {slug: (섹션, 글 메타, HTML)}. 저장소의 구워진 파일(옛 판일 수 있다)에 기대지 않는다."""
    data = CT.load()
    posts = []
    for sec, slug, path in CM.posts(ROOT):
        try:
            meta, body = CM.read(path, sec, slug, lenient=True)
            posts.append((sec, CT.fill_meta(meta, data), body))
        except (CM.ContentError, CT.TableError):
            continue
    metas, boards, out = [m for _s, m, _b in posts], {}, {}

    def board(y0):
        return boards.setdefault(y0, MC.city_board(metas, data, [str(y0 + i) for i in range(CT.FUT_YEARS)]))
    for sec, meta, body in posts:
        try:
            out[meta['slug']] = (sec, meta, MC.build_page(meta, body, data, None, None, metas, board)[0])
        except (CM.ContentError, CT.TableError):
            continue                                    # 자료를 기다리는 글 — 생성기도 건너뛴다
    if not out:
        pytest.skip('원고가 없다')
    return out


def _text(h):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h)).strip()


# ── 한눈에: 자료 ────────────────────────────────────────────────────────────
def test_glance_tells_unknown_years_from_empty_ones():
    """3년 창의 모든 해가 있고, 목록이 덮는데 단지가 없는 해는 0, 덮지 않는 해는 None(공개 전)이다. 창 안에 모르는 해가 있으면 합계를 말하지 않는다.
    창 밖의 공개분은 따로 — 올해 남은 달은 달을 밝힌다.

    변이(실제로 확인): 빈 해를 _listed 없이 늘 None 으로 두면 첫 단정이, 합계의 except 를 지우면 둘째 단정 앞에서, 올해 달 풀이(_month_span)를
          빼면 셋째가 빨개진다.
    픽스처: 2028-06 까지 공개된 목록에 2027 이 비고 2029·2032 와 올해 12월 한 건이 있는 도시.
    """
    f = _city({'2026': 70, '2029': 650, '2032': 500}, rows=[{'ym': '2026-12', 'name': 'a', 'gu': '', 'n': 70}])
    g = CT.glance(_data(가시=f), '가시')
    assert [(r['y'], r['n'], r['pct']) for r in g['rows']] == [('2027', 0, 0), ('2028', None, None), ('2029', 650, 65)]
    assert g['total'] is None
    assert g['extra'] == [('2026년 12월', 70), ('2032년', 500)]


def test_glance_speaks_the_same_numbers_as_the_placeholders():
    """한눈에 그림의 세대·퍼센트·3년 합계는 본문 자리표(v:moveins·v:share·v:moveins3·v:share3)와 같다 — 도시와 시도 모두.

    변이(실제로 확인): glance 의 도시 pct 를 내림(int(n*100/need))으로 바꾸면, 시도 pct 의 sido_share 를 한 해 적정물량 나눗셈으로 바꾸면(덜 찬 해가
          갈린다), 합계를 rows 합으로 바꾸면(시도는 앞으로 12분기라 다르다) 빨개진다.
    픽스처: 저장소의 실제 자료 — 도시 글이 있는 모든 지역.
    """
    data = CT.load()
    seen = {'city': 0, 'sido': 0}
    for sec, slug, path in CM.posts(ROOT, section='city'):
        meta = CM.read(path, sec, slug, lenient=True)[0]
        d = CT.for_post(data, meta)
        name = meta.get('region')
        try:
            g = CT.glance(d, name)
        except CT.Pending:
            continue
        if not g:
            continue
        seen['sido' if g['sido'] else 'city'] += 1
        for r in g['rows']:
            if r['n'] is None:
                continue
            assert CT.value(d, 'share', [name, r['y']]) == '%d%%' % r['pct'], (name, r)
            assert CT.value(d, 'moveins', [name, r['y']]) == '%s세대%s' % (CT.num(r['n']), '(%s)' % r['part'] if r['part'] else ''), (name, r)
        if g['total']:
            assert CT.value(d, 'moveins3', [name]) == CT.num(g['total']['n']) + '세대', name
            assert CT.value(d, 'share3', [name]) == g['total']['pct'], name
        assert CT.value(d, 'need', [name]) == CT.num(g['need']) + '세대', name
    assert seen['city'] >= 10 and seen['sido'] >= 2, seen


# ── 한눈에: 그림 ────────────────────────────────────────────────────────────
def _g(rows, **kw):
    g = {'name': '가시', 'sido': False, 'need': 1000, 'total': None, 'extra': [], 'src': '출처', 'need_src': '적정',
         'rows': [{'y': y, 'part': '', 'n': n, 'pct': p} for y, n, p in rows]}
    g.update(kw)
    return g


def test_glance_figure_is_a_table_whose_bars_and_line_share_one_scale():
    """그림은 행 머리가 있는 표이고 값이 모두 글자로 있다. 세로선(100%)과 막대는 같은 자로 그린다 — 100%를 넘는 해가 있으면 선이 안으로 들어온다.

    변이(실제로 확인): 막대 폭을 min(pct,100) 으로 자르면, 세로선을 늘 100%에 두면, 퍼센트 칸(op)을 빼면 빨개진다.
    픽스처: 200%·50% 두 해.
    """
    h = CB.glance_html(_g([('2027', 2000, 200), ('2028', 500, 50)]))
    assert re.findall(r'<th scope="row">(\d+)</th>', h) == ['2027', '2028'] and '<thead>' in h
    assert re.findall(r'<i class="(\w+)" style="width:([\d.]+)%"></i>', h) == [('hi', '100.0'), ('lo', '25.0')]
    assert set(re.findall(r'<u style="left:([\d.]+)%">', h)) == {'50.0'}
    assert '2,000세대</td><td class="op">200%' in h and '500세대</td><td class="op">50%' in h
    assert h.count('aria-hidden="true"') == 2, '막대 칸은 읽는 장치에서 뺀다(값은 옆 칸에 있다)'


def test_glance_colours_follow_the_light_thresholds():
    """막대 색은 신호등 문턱(sido_zones OCC_LO_PCT·OCC_HI_PCT)이고 범례도 같은 곳에서 온다.

    변이(실제로 확인): _lv 를 `'lo' if pct < 100` 으로 바꾸면, light_keys 의 구간을 손 글자로 바꾸고 문턱을 옮기면 빨개진다.
    """
    lo, hi = SZ.OCC_LO_PCT, SZ.OCC_HI_PCT
    assert [CB._lv(p) for p in (lo - 1, lo, hi, hi + 1)] == ['lo', 'ok', 'ok', 'hi']
    keys = CB.light_keys()
    assert ['%d%% 미만' % lo, '%d~%d%%' % (lo, hi), '%d%% 초과' % hi] == re.findall(r'</i>([^<]+)</span>', keys)
    assert re.findall(r'<i class="(\w+)">', keys) == ['lo', 'ok', 'hi']


def test_glance_says_unknown_and_empty_in_words():
    """공개 전인 해와 입주 예정이 없는 해는 막대 없이 글자로 적는다(0 으로 꾸미지 않는다). 시도의 0세대는 값이다.

    변이(실제로 확인): 두 갈래를 합쳐 늘 '공개 전'으로 적으면, 막대 없는 갈래를 빼면(0% 막대), sido 조건을 빼면 빨개진다.
    """
    h = CB.glance_html(_g([('2027', 0, 0), ('2028', None, None)]))
    assert CT.NO_MOVEIN in h and '공개 전' in h and '<i class="lo" style' not in h and '0%</td>' not in h
    assert '0세대</td><td class="op">0%' in CB.glance_html(_g([('2027', 0, 0)], sido=True))


def test_glance_names_the_part_year_and_the_outside_years():
    """덜 찬 해는 해 밑에 기간을 적고 세로선 풀이에도 밝힌다. 합계·창 밖 공개분은 글자로 붙는다.

    변이(실제로 확인): th 의 small 을 빼면, oleg 의 part 풀이를 빼면, oext 를 빼면 빨개진다.
    """
    g = _g([('2027', 500, 50), ('2029', 300, 40)], sido=True, extra=[('2026년 12월', 70)], total={'label': '앞으로 3년', 'n': 800, 'pct': '45%'})
    g['rows'][1]['part'] = '1~3분기'
    h = CB.glance_html(g)
    assert '<th scope="row">2029<small>1~3분기</small></th>' in h and '2029년은 1~3분기 몫' in h
    assert '2026년 12월 70세대' in _text(h) and '앞으로 3년 800세대' in _text(h) and '<strong>45%</strong>' in h


def test_key_box_is_dropped_only_when_the_figure_already_says_it():
    """핵심 숫자 상자는 그 수가 그림에 있을 때만 뺀다. 다른 수(남은 미분양)나 자릿수만 겹치는 수는 남긴다.

    변이(실제로 확인): glance_says 를 부분 글자 비교(in)로 바꾸면 '4%' 가 '40%' 에 걸려 빨개지고, 합계를 빼면 둘째 단정이 빨개진다.
    """
    g = _g([('2027', 2984, 72), ('2028', 1352, 40)], total={'label': '3년 합계', 'n': 7020, 'pct': '57%'})
    assert all(CB.glance_says(g, v) for v in ('2,984세대', '적정물량의 72%', '7,020세대', '57%', '1,000세대'))
    assert not any(CB.glance_says(g, v) for v in ('6,928세대', '4%', '2%', '984세대', '왕숙', ''))


# ── 시세 세 칸 ──────────────────────────────────────────────────────────────
def _one_sgg(data):
    """구가 갈리지 않는 도시 하나(매매·전세 값이 있는) — 실자료에서 고른다."""
    for name in sorted((data.get('cities') or {}).get('cities') or {}):
        try:
            if not CT._is_zone(name) and len(CT.sgg_codes(data, name)) == 1 and len(CT.price_cells(data, name) or []) == 3:
                return name
        except CT.TableError:
            continue
    pytest.skip('시세 세 칸이 나오는 도시가 없다')


def test_price_cells_speak_the_placeholder_values_and_the_shown_sign():
    """세 칸의 값은 본문 자리표(v:weekly·v:streak·v:cum)와 같고, 색은 표시값의 부호다. 셋째 칸은 그 도시의 시도(시도 글은 전국)와 견준다.

    변이(실제로 확인): 방향(up·dn)을 맞바꾸면, 셋째 칸 주 수를 4로 바꾸면, 견줄 지역을 늘 '전국'으로 두면, streak 의 괄호를 남기면 빨개진다.
    픽스처: 실제 자료의 도시 하나와 부산.
    """
    data = CT.load()
    name = _one_sgg(data)
    for nm, up in ((name, None), ('부산', '전국')):
        cells = CT.price_cells(data, nm)
        assert [c['k'] for c in cells] == ['매매', '전세', '12주 매매']
        assert cells[0]['v'] == CT.value(data, 'weekly', [nm]) and cells[0]['s'] == CT.value(data, 'streak', [nm]).split('(')[0]
        assert cells[1]['s'] == CT.value(data, 'streak', [nm, '전세']).split('(')[0]
        assert cells[2]['v'] == CT.value(data, 'cum', [nm, '12']).split('(')[0]
        import weekly_moves as WM
        zone = up or WM.sgg_zone(CT.sgg_codes(data, nm)[0][0])
        assert cells[2]['s'] in ('%s %s' % (SZ.disp(zone), CT.value(data, 'cum', [zone, '12']).split('(')[0]),
                                 CT.value(data, 'cum', [nm, '12']).partition('(')[2].rstrip(')'))
        for c in cells:
            assert c['d'] == {'+': 'up', '-': 'dn'}.get(c['v'][0], ''), c
        h = CB.price_html(cells)
        assert [x for x in re.findall(r'<dt>([^<]+)</dt>', h)] == ['매매', '전세', '12주 매매'] and '(' not in _text(h)


def test_price_cells_refuse_to_average_districts():
    """구가 여럿인 시는 세 칸을 만들지 않는다(구 변동률을 평균 내면 원천이 발표하지 않은 수가 된다). 변이(실제로 확인): 길이 조건을 빼면 빨개진다."""
    data = CT.load()
    many = next(n for n in ('수원', '고양', '성남', '용인') if len(CT.sgg_codes(data, n)) > 1)
    assert CT.price_cells(data, many) is None


# ── 본문에서 겹치는 그림·표 빼기 ────────────────────────────────────────────
def _fill(body, head=None, data=None, key=None):
    data = data or CT.load()
    filled, blocks = MC.fill_placeholders(body, data, key=key, head=head)
    return MC.restore_tables(MC.markdown(filled), blocks), data


def _any_city(data):
    for n in sorted((data.get('cities') or {}).get('cities') or {}):
        f = CT.city(data, n)
        if f and f.get('by_year') and any(CT.glance(data, n)['rows'][i]['n'] for i in range(3)):
            return n
    pytest.skip('도시 자료가 없다')


def test_the_head_figure_replaces_the_bars_and_the_yearly_table():
    """글 머리에 한눈에 그림이 선 도시는 본문의 막대 그림과 연도 표를 뺀다. 한 해를 쪼갠 표는 남는다. 다른 도시의 막대 그림은 같은 그림으로 바꾸고 그
    연도 표를 뺀다.

    변이(실제로 확인): chart 갈래의 pk == head 를 빼면 첫 단정이, table 갈래의 pk == head 를 빼면 둘째가, `len(parts) == 2` 를 빼면 셋째가,
          named 짝 조건을 빼면 다섯째가 빨개진다.
    픽스처: 실제 자료의 도시 하나 — 구가 없어도 분기로 쪼갠 표가 나오는 첫 해.
    """
    data = CT.for_post(CT.load(), {'date': '2026-11-01'})
    n = _any_city(data)
    y = next(r['y'] for r in CT.glance(data, n)['rows'] if r['n'])
    body = '앞\n\n{{chart:moveins:%s}}\n\n{{table:moveins:%s}}\n\n{{table:moveins:%s:%s}}\n\n뒤\n' % (n, n, n, y)
    h, _ = _fill(body, head=n, data=data)
    assert 'cchart' not in h and 'class="one"' not in h
    assert '적정물량 대비</th>' not in h, '머리 그림과 같은 연도 표가 남았다'
    assert h.count('<table>') == 1 and '합계' in h or '세대</th>' in h, '한 해를 쪼갠 표까지 빠졌다'
    h, _ = _fill(body, head=None, data=data)
    assert h.count('class="one"') == 1 and 'cchart' not in h and '적정물량 대비</th></tr></thead><tbody><tr><th scope="row">%s</th><td>' % y not in h
    h, _ = _fill('{{table:moveins:%s}}\n' % n, data=data)
    assert '<div class="ctab">' in h, '그림이 없는 글의 연도 표는 남긴다'


def test_a_sido_keeps_its_history_but_not_the_repeated_numbers():
    """시도 글은 지난 해까지 담은 막대 그림을 남기되 머리 그림과 겹치는 숫자 카드·합계 줄을 빼고, 그림과 같은 숫자를 적은 긴 표는 접는다(글자는 남는다).

    변이(실제로 확인): pk == head 일 때 cards·foot 를 지우는 줄을 빼면 첫 단정이, FOLD_ROWS 조건을 지우면(접지 않으면) 둘째가 빨개진다.
    픽스처: 부산(실제 자료).
    """
    h, data = _fill('{{chart:moveins:부산}}\n\n{{table:moveins:부산}}\n', head='부산')
    assert 'cchart-svg' in h and 'ccards' not in h and 'cfoot3' not in h
    rows = CT.moveins(data, '부산')[1]
    if len(rows) >= MC.FOLD_ROWS:
        assert '<details class="cfold"><summary>%s</summary><div class="ctab">' % MC.FOLD_SUM['moveins'] in h and rows[0][1] in h
    assert 'ccards' in _fill('{{chart:moveins:부산}}\n')[0], '머리 그림이 없는 글에서는 숫자 카드를 남긴다'


def test_a_one_row_weekly_table_becomes_three_cells_above_the_chart():
    """한 줄짜리 주간 표는 세 칸이 되어 같은 지역 꺾은선 **위에** 선다(표는 사라진다). 꺾은선이 없으면 그 자리에. 글의 도시가 아니면 이름을 단다.

    변이(실제로 확인): 세 칸을 그림 뒤에 붙이면 첫 단정이, 한 줄 표를 그대로 두면 둘째가, 이름표 조건을 뒤집으면 셋째·넷째가 빨개진다.
    픽스처: 실제 자료의 도시 하나.
    """
    data = CT.load()
    n = _one_sgg(data)
    h, _ = _fill('{{chart:weekly:%s}}\n\n{{table:weekly:%s}}\n' % (n, n), head=n, data=data)
    assert 0 <= h.index('class="price"') < h.index('class="cchart"')
    assert 'class="ctab"' not in h and h.count('class="price"') == 1
    assert 'price-h' not in h
    h, _ = _fill('{{table:weekly:%s}}\n' % n, data=data)
    assert '<p class="price-h">%s 주간 시세</p><dl class="price">' % n in h and 'class="cnote"' in h


# ── 원고 표의 세 모양 ───────────────────────────────────────────────────────
def test_table_kind_follows_the_heads():
    """열 머리가 모양을 정한다. 변이(실제로 확인): CARD_ROWS 를 3 으로, STEP_HEADS 에서 한 쌍을, kv 의 '구분' 을 빼면 빨개진다."""
    k = CB.table_kind
    assert k(['시점', '단계'], [1]) == 'step' and k(['날짜', '내용'], [1]) == 'step'
    assert k(['항목', '값', '기준'], [1]) == 'kv' and k(['구분', '값'], [1]) == 'kv' and k(['항목', '정비계획'], [1]) == 'kv'
    assert k(['기간', '매매 건수'], [1]) == 'grid' and k(['항목', '이름', '거리'], [1]) == 'grid'
    five = ['평형', 'a', 'b', 'c', 'd']
    assert k(five, [1, 2]) == 'cards' and k(five, [1, 2, 3]) == 'tight' and k(five + ['e', 'f'], [1]) == 'tight'


def test_kv_list_keeps_the_column_name_and_every_cell():
    """이름·값 목록은 기준 칸을 작은 글로, 두 열 표의 머리('정비계획(안)(2026-09 재공람)')를 제목 줄로 남긴다.

    변이(실제로 확인): small 을 빼면, kv-h 를 빼면 빨개진다.
    """
    h = CB.kv_html(['항목', '값', '기준'], [['세대수', '4,424세대', '1979년 8월'], ['용적률', '204%', '']], inline)
    assert re.findall(r'<dt>([^<]+)</dt><dd>([^<]+)', h) == [('세대수', '4,424세대'), ('용적률', '204%')]
    assert h.count('<small>') == 1 and '1979년 8월' in h and 'kv-h' not in h
    h = CB.kv_html(['항목', '정비계획(안)(2026-09 재공람)'], [['규모', '32개 동']], inline)
    assert '<p class="kv-h">정비계획(안)(2026-09 재공람)</p>' in h and '32개 동' in h


def test_steps_tell_past_from_future():
    """앞으로의 단계(다음·예정·목표, 또는 갱신일보다 뒤)는 빈 점, 마지막으로 지난 단계에만 '최근'. '날짜·내용' 표에는 '최근'을 달지 않는다.

    변이(실제로 확인): _NEXT 에서 '예정'을 빼면, 날짜 견주기(w > (y, m))를 빼면, last 를 첫 단계로 바꾸면, head[1] 조건을 빼면 빨개진다.
    픽스처: 실제 원고의 시점 꼴들('26.9.23 ~ 10.30'·'2026-10'·'18'·'2030년 2분기'·'26.12(예정)').
    """
    def cls(rows, head=('시점', '단계'), updated='2026-11-19'):
        return re.findall(r'<li(?: class="(\w+)")?>', CB.step_html(list(head), rows, inline, updated))
    assert cls([['18', 'a'], ['26.9.23 ~ 10.30', 'b'], ['다음', 'c']]) == ['', 'now', 'next']
    assert cls([['2026-10', 'a'], ['26.11(예정)', 'b']]) == ['now', 'next']      # 갱신한 달과 같은 달이라 '예정' 낱말이 가른다
    assert cls([['26.6.19', 'a'], ['2030년 2분기', 'b'], ['2036년 3분기', 'c']]) == ['now', 'next', 'next']
    assert cls([['25.10.20', 'a'], ['26.9.29', 'b']], head=('날짜', '내용')) == ['', '']
    assert '<em>최근</em>' in CB.step_html(['시점', '단계'], [['26.9', 'a']], inline, '2026-11-19')
    assert CB._when('98.3.1', 2026) == (1998, 3) and CB._when('2024년', 2026) == (2024, 1) and CB._when('다음', 2026) is None


def _md_tables():
    """실제 원고의 표 전부 — (글, 갱신일, 열 머리, 줄들)."""
    out = []
    for sec, slug, path in CM.posts(ROOT):
        meta, body = CM.read(path, sec, slug, lenient=True)
        lines, i = body.split('\n'), 0
        while i < len(lines):
            s = lines[i].strip()
            if s.startswith('|') and i + 1 < len(lines) and re.match(r'^\|[\s:|-]+\|$', lines[i + 1].strip()):
                head, rows = [c.strip() for c in s.strip('|').split('|')], []
                i += 2
                while i < len(lines) and lines[i].strip().startswith('|'):
                    rows.append([c.strip() for c in lines[i].strip().strip('|').split('|')])
                    i += 1
                out.append((slug, meta['updated'], head, rows))
                continue
            i += 1
    return out


def _wide_cells():
    """실제 원고의 다섯 열 이상 표 칸 전부 — (글, 열 머리, 칸)."""
    return [(slug, h, c) for slug, _u, head, rows in _md_tables() if len(head) >= CB.TIGHT_COLS
            for row in rows for h, c in zip(head[1:], row[1:])]


_NUMS = re.compile(r'\d+(?:[.,]\d+)*')


def test_splitting_a_cell_never_loses_or_changes_a_number():
    """값 칸을 큰 글·작은 글로 나눠도 숫자는 하나도 사라지거나 바뀌지 않는다(천 단위 쉼표에서 자르면 '중위 000만' 이 나갔다).

    변이(실제로 확인): _V_TRADE 의 쉼표 뒤 빈칸(\\s+)을 \\s* 로 바꾸고 끝 덩어리를 [^,]*\\S 로 바꾸면(구현 중에 났던 결함) 빨개진다.
    픽스처: 실제 원고의 넓은 표 칸 전부와 그때 깨진 칸.
    """
    cells = _wide_cells()
    assert len(cells) > 500, len(cells)
    bad = [(s, c, CB.cell_parts(h, c)) for s, h, c in cells
           if sorted(_NUMS.findall(c)) != sorted(_NUMS.findall(' '.join(CB.cell_parts(h, c))))]
    assert not bad, bad[:5]
    p = CB.cell_parts
    med = '2026년 6~11월 건수(제외)·범위·중위값'
    assert p(med, '26건(1) 30억 2,000만~34억 8,000만, 31억 8,000만') == ('중위 31억 8,000만', '26건(1) 30억 2,000만~34억 8,000만')
    assert p('매매 실거래(5~10월)', '4건 9.8억~11.7억, 중위 10억 6,000') == ('중위 10억 6,000', '4건 9.8억~11.7억')
    assert p('전세(8~10월)', '중위 3억 7,500 (4건)') == ('중위 3억 7,500', '4건')


def test_every_number_and_word_of_a_manuscript_table_reaches_the_page(pages):
    """구운 표(이름·값 목록·단계 줄·카드·압축표·보통 표)에 원고 표의 숫자와 글자가 모두 남고, 페이지에 제어 문자가 없다. 칸을 나누고 묶는 규칙을 손볼 때
    '(중위 5억 5,000만)' 이 통째로 사라진 채 시험이 초록이었다(2026-12-02 화면 확인).

    변이(실제로 확인): rt_table 이 '(중위 …)' 를 묶을 때 안의 글자를 버리면, 작은 글(em)을 빼면, kv_html 이 '기준' 칸을 빼면, step_html 이 둘째 칸을 빼면,
          row_name 의 곁말을 빼면 빨개진다.
    픽스처: 실제 원고의 표 전부와 메모리에서 구운 글 전부.
    """
    from collections import Counter

    def plain(h):
        h = re.sub(r'<span class="s[tb]">', ' ', h)                        # 단계 줄의 시점·단계는 칸이다
        h = re.sub(r'</?(?:span|wbr|b|strong|a)\b[^>]*>', '', h)          # 낱말 안의 태그는 붙이고 나머지 태그는 칸 사이다
        return html.unescape(re.sub(r'<[^>]+>', ' ', h))
    seen, bad = Counter(), []
    for slug, updated, head, rows in _md_tables():
        kind = CB.table_kind(head, rows)
        h = CB.nobreak(MC._md_table(head, rows, updated))
        src = plain(' | '.join(inline(c) for r in rows for c in r))
        got = plain(h)
        lost = [Counter(f(src)) - Counter(f(got)) for f in (_NUMS.findall, re.compile(r'[가-힣A-Za-z0-9%㎡~→+]').findall)]
        seen[kind] += 1
        if any(lost):
            bad.append((slug, kind, head[:2], [dict(x) for x in lost]))
    assert not bad, bad[:3]
    assert all(seen[k] for k in ('kv', 'step', 'cards', 'tight')) and sum(seen.values()) > 100, seen
    for slug, (_sec, _meta, p) in pages.items():
        assert not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', p), slug


def test_only_medians_are_called_medians():
    """'중위' 는 그 열이나 칸이 중위값이라고 말할 때만 붙는다 — 호가 범위나 이주 기간 값에 붙이지 않는다.

    변이(실제로 확인): cell_parts 가 V_COUNT 갈래에서 늘 '중위 ' 를 붙이면 빨개진다.
    """
    p = CB.cell_parts
    assert p('세 낀 매물 호가', '10건, 29억 8,000만~34억') == ('29억 8,000만~34억', '10건')
    assert p('2026년 2~6월(이주 기간)', '50건(1), 6억 8,000만') == ('6억 8,000만', '50건(1)')
    assert p('전세 실거래 건수(제외)·중위값(2026년 5~11월)', '52건(9), 6억 9,500만') == ('중위 6억 9,500만', '52건(9)')
    assert p('매매 실거래(5~10월)', '7억 2,000 (5/30, 1건)') == ('7억 2,000', '5/30, 1건')
    assert p('세대수(등급)', '545(최소선)') == ('545(최소선)', '')


def test_tight_table_keeps_two_key_columns_next_to_the_name():
    """압축표는 이름 옆에 핵심 두 열(매매 실거래·필요 현금 …)을 남기고 나머지는 편다. 모르는 머리면 앞의 두 값 열이다.

    변이(실제로 확인): _KEYS 의 '필요 현금'을 빼면 첫 단정이, 채우기 반복을 빼면 마지막이 빨개진다.
    """
    gtx = ['단지', '매매 실거래(5~10월)', '필요 현금(실거주 매물 최저 기준)', '평형', '역 도보', '실거주 매물 호가', '전세(8~10월)']
    assert CB.key_cols(gtx) == [1, 2]
    assert CB.key_cols([h for h in gtx if not h.startswith('필요')]) == [1, 4]
    danji = ['평형', '대지지분(추정)', '2025년 상반기 건수(제외)·범위·중위값', '2026년 6~11월 건수(제외)·범위·중위값', '대지지분 1평당(2026)']
    assert CB.key_cols(danji) == [2, 3]
    assert CB.key_cols(['가', '나', '다', '라', '마']) == [1, 2]
    for _slug, hs in {(s, h) for s, h, _c in _wide_cells()}:
        assert CB.key_head(hs) and CB.short_head(hs)


def test_tight_table_reads_as_a_table_and_opens_with_a_button():
    """압축표는 역할(role)이 있는 표이고 접힌 칸의 이름은 data-th 에 있다. 펴는 단추는 스크립트가 달고 aria-expanded 를 바꾼다. 스크립트가 없는
    화면에서는 접지 않는다(html.js 규칙뿐이고 '옆으로 밀어' 줄이 보인다).

    변이(실제로 확인): rt_table 의 role 을 빼면, CSS 의 접기 규칙에서 `.js` 를 빼면, POST_JS 에서 aria-expanded 바꾸기를 빼면, 힌트 규칙의
          html:not(.js) 를 빼면 빨개진다.
    픽스처: 7열 두 줄 합성 표와 POST_JS 를 올린 가짜 DOM.
    """
    head = ['단지', '매매 실거래(5~10월)', '필요 현금(기준)', '평형', '역 도보', '입주', '용적률', '전세(8~10월)']
    h = CB.rt_table(head, [['가 아파트', '9건(제외 1건) 12.4억~14.9억, 중위 12억 6,000', '11억 3,000', '24평형', '10분', '2015', '171%', '중위 5억 100 (6건)']],
                    inline, 'tight')
    assert h.count('role="columnheader"') == 8 and h.count('role="cell"') == 7 and 'role="table"' in h and 'role="rowheader"' in h
    assert re.findall(r'<td role="cell" class="(\w+)"', h) == ['k1', 'k2'] + ['kx'] * 5
    assert 'data-th="전세(8~10월)"' in h and '<small class="dup">24평형 · 도보 10분</small>' in h
    assert '<span class="md">중위 </span>12억 6,000 <em><span class="cnt">9건(제외 1건) </span>12.4억~14.9억</em>' in h
    hide = [(m, sel) for m, sel, body in C.rules(MC.EXTRA_CSS) if 'kx' in sel and 'display:none' in body]
    assert hide and all('.js ' in x for _m, sel in hide for x in C._split(sel) if 'kx' in x), hide
    assert all(any('max-width:600px' in x for x in m) for m, _s in hide), hide
    hint = [(m, sel) for m, sel, body in C.rules(MC.EXTRA_CSS) if 'ctab-hint' in sel and 'display:block' in body]
    assert hint and all(sel == 'html:not(.js) .ctab-hint' for _m, sel in hint), hint
    js = re.search(r'<script>(.*)</script>', CB.POST_JS, re.S).group(1)
    out = J.node(r'''
var on=null, kids=[], cls={}, B={a:{},setAttribute:function(k,v){this.a[k]=v},addEventListener:function(t,f){on=f}};
var row={classList:{toggle:function(c){cls[c]=!cls[c];return cls[c]}},querySelector:function(){return {firstChild:{textContent:'가 아파트'},appendChild:function(x){kids.push(x)}}}};
var document={querySelector:function(){return null},querySelectorAll:function(s){return s.indexOf('tight')>=0?[row]:[]},createElement:function(){return B},
 getElementById:function(){return null},documentElement:{scrollHeight:1}};
var window={addEventListener:function(){},matchMedia:function(){return {matches:false}},innerHeight:1,scrollY:0,requestAnimationFrame:function(f){f()}};
''' + js + r'''
var r=[kids.length,B.a['aria-expanded'],B.a['aria-label']]; on(); r.push(B.a['aria-expanded'],cls.open); on(); r.push(B.a['aria-expanded'],cls.open);
console.log(JSON.stringify(r));''')
    assert out == [1, 'false', '가 아파트 자세히', 'true', True, 'false', False]


# ── 낱말 가운데서 꺾이지 않게 ───────────────────────────────────────────────
def test_nobreak_glues_particles_and_middle_dots_without_changing_the_text(pages):
    """'72%이고'·'조사)이고'·'매매·전세' 를 한 덩어리로 묶되 글자는 그대로이고, 태그 속성·스크립트·SVG 안은 건드리지 않는다. 긴 나열은 잘게 묶는다.

    돈('9억 8,000만')은 한 덩어리이고, 긴 범위와 표 안의 범위는 물결표 뒤에서만 줄을 바꾼다.

    변이(실제로 확인): _SKIP 에서 svg 를 빼면, 태그 건너뛰기를 빼면(속성이 깨진다), NB_MAX 를 100 으로 올리면, _MONEY 갈래를 빼면, 표 안인지 보는
          tab 을 0 으로 두면, 긴 범위를 나누는 갈래를 빼면 빨개진다.
    픽스처: 합성 조각과 구워진 글 전부(글자 보존).
    """
    n = CB.nobreak
    assert n('<p>적정물량의 72%이고</p>') == '<p>적정물량의 <span class="nb">72%이고</span></p>'
    assert '<span class="nb">조사)이고</span>' in n('<p>(11월 23일 조사)이고</p>')
    assert '<span class="nb">매매·전세</span>' in n('<p>매매·전세 시점</p>')
    keep = '<a href="/zone/a·b" title="72%이고">글</a><svg><text>72%이고</text></svg><script>var a="가·나"</script>'
    assert n(keep) == keep
    assert n('<p>중위 31억 8,000만 원</p>') == '<p>중위 <span class="nm">31억 8,000만</span> 원</p>'
    wide = n('<p>4건이 9억 8,000만~11억 7,000만 원</p>')
    assert wide == '<p>4건이 <span class="nm">9억 8,000만~</span><wbr><span class="nm">11억 7,000만</span> 원</p>', wide
    assert n('<p>9월 5~10월 거래</p>') == '<p>9월 <span class="nb">5~10월</span> 거래</p>'
    assert '<span class="nm">5~</span><wbr><span class="nm">10월</span>' in n('<table><tr><td>5~10월</td></tr></table><p>끝</p>')
    assert n('<table></table><p>5~10월</p>').endswith('<p><span class="nb">5~10월</span></p>')
    long = n('<p>청량리역·왕십리역·용산역·여의도역·삼성역</p>')
    assert long.count('class="nb"') == 4 and _text(long).replace(' ', '') == '청량리역·왕십리역·용산역·여의도역·삼성역'
    for slug, (_sec, _meta, p) in pages.items():
        body = re.search(r'<div class="cbody">(.*)</div><section class="csrc-s">', p, re.S)
        text = re.sub(r'<figure class="one">.*?</figure>', '', body.group(1) if body else '', flags=re.S)      # 그림 안의 묶음은 nobreak 가 아니다
        for t in re.findall(r'<span class="n[bm]">([^<]*)</span>', text):
            assert len(t) <= CB.NB_MAX, (slug, t)


# ── 절 이동 ─────────────────────────────────────────────────────────────────
def test_jump_labels_are_short_and_never_repeat_in_a_post():
    """절 이름표는 한 글 안에서 겹치지 않고 짧다(휴대폰 한 줄). 알려진 절은 정해진 이름을 쓴다.

    변이(실제로 확인): jump_labels 의 seen 갈래를 빼면(같은 이름 둘), re.sub 의 (?:…) 를 빼면('시세은 지금 어떤가요'), JUMP_MAX 를 30 으로 올리면 빨개진다.
    픽스처: 실제 원고의 절 제목 전부.
    """
    L = CB.jump_labels
    assert L(['2027년 시흥에는 어느 단지가 입주하나요', '2028년 이후 시흥에는 무엇이 들어오나요', '시흥 아파트값은 지금 어떤가요', '시흥 집값은 앞으로 어떻게 될까요', '고른 기준']) == \
        ['2027년 입주', '2028년 이후', '시세', '전망', '기준']
    assert L(['핵심 숫자', '정비 구역과 사업 단계', '평형별 대지지분과 시세', '학군과 생활 인프라']) == ['핵심 숫자', '사업 단계', '시세', '학군']
    assert L(['2027년 가시에는 어느 단지가 입주하나요', '2027년 나시에는 어느 단지가 입주하나요'])[1] != '2027년 입주'
    for sec, slug, path in CM.posts(ROOT):
        titles = re.findall(r'(?m)^## (.+)$', CM.read(path, sec, slug, lenient=True)[1])
        labs = L(titles)
        assert len(set(labs)) == len(labs), (slug, labs)
        assert all(0 < len(x) <= 13 for x in labs), (slug, labs)


def test_jump_row_and_toc_point_at_the_same_real_sections(pages):
    """글의 절 이동 줄과 목차는 같은 절을 같은 순서로 가리키고, 그 앵커가 모두 글에 있다(화면 순서). 본문 절·출처·질문이 빠지지 않고, 절이 셋이 안 되면
    둘 다 없다.

    변이(실제로 확인): _with_ids 의 앵커를 지우면, 출처 절의 id 를 지우면, items 에서 출처·질문을 빼면, 목차의 href 를 다른 값으로 바꾸면 빨개진다.
    픽스처: 메모리에서 구운 글 전부.
    """
    seen = 0
    for slug, (sec, _meta, p) in pages.items():
        nav, toc = (re.search(r'<nav class="%s"[^>]*>(.*?)</nav>' % c, p, re.S) for c in ('pjump', 'ptoc'))
        assert bool(nav) == bool(toc), slug
        if not nav:
            continue
        seen += 1
        a, b = (re.findall(r'href="#([\w-]+)"', x.group(1)) for x in (nav, toc))
        assert a == b and len(a) >= 3, (slug, a, b)
        at = [p.index('id="%s"' % i) for i in a]
        assert at == sorted(at), (slug, a)
        body = p[p.index('<div class="cbody">'):]
        assert len([i for i in a if re.match(r's\d+$', i)]) == len(re.findall(r'<h2 id="s\d+">', body)), slug
        assert ('src' in a) == ('>숫자의 출처</h2>' in body) and ('faq' in a) == ('>자주 묻는 질문</h2>' in body), (slug, a)
        assert 'aria-label' in nav.group(0) and p.count(CB.POST_JS) == 1, slug
    assert seen >= 50, seen
    assert CB.toc_html([('a', 'A', 'a'), ('b', 'B', 'b')]) == ('', '')


# ── 위치 축과 가까운 도시 ───────────────────────────────────────────────────
def _row(name, pct, zone='경기', sido=False, region=None, n=100):
    return {'slug': name, 'region': region or name, 'name': name, 'zone': zone, 'sido': sido, 'href': '/city/%s/' % name, 'title': name,
            'date': '2026-11-01', 'rows': [{'y': '2027', 'part': '', 'n': n, 'pct': pct}]}


def test_place_axis_runs_from_short_to_plenty_with_the_light_cuts():
    """축은 왼쪽 부족 → 오른쪽 여유이고 경계는 신호등 문턱이다. 눈금은 나를 뺀 나머지, 축 밖의 값은 끝에 모은다. 읽어 줄 글에 값과 구간별 곳수가 있다.

    변이(실제로 확인): _axis_x 를 100-x 로 뒤집으면, 눈금에서 나를 빼지 않으면, 상한(min)을 빼면, aria 의 곳수를 빼면 빨개진다.
    픽스처: 값이 0·72·205·556 인 네 도시.
    """
    rows = [('가', 0), ('나', 72), ('다', 205), ('라', 556)]
    h = CB.place_html('경기', ('나', 72), rows, [], '2027')
    ticks = [float(x) for x in re.findall(r'<i style="left:([\d.]+)%"></i>', h)]
    me = float(re.search(r'class="pl-m" style="left:([\d.]+)%', h).group(1))
    assert ticks == [0.0, 82.0, 100.0] and me == 28.8
    assert '--a:%.1f%%;--b:%.1f%%' % (SZ.OCC_LO_PCT * 100.0 / CB.AXIS_CAP, SZ.OCC_HI_PCT * 100.0 / CB.AXIS_CAP) in h
    aria = re.search(r'role="img" aria-label="([^"]*)"', h).group(1)
    assert '경기 4곳 가운데 나' in aria and '72%' in aria and '%d%% 미만 1곳' % SZ.OCC_LO_PCT in aria and '%d%% 초과 2곳' % SZ.OCC_HI_PCT in aria
    assert CB.place_html('경기', ('나', 72), rows[:2], [], '2027') == '', '견줄 곳이 셋이 안 되고 이웃도 없으면 싣지 않는다'


def test_neighbours_are_the_nearest_cities_by_real_distance():
    """가까운 도시는 시·군 중심 사이의 실제 거리로 고른다(전국 지도의 칸 거리는 실제 거리가 아니라 거제의 이웃이 무안이었다). 시도 글은 시도끼리
    관심 지역 순서다. 좌표가 없으면 이웃을 지어내지 않는다. 같은 도시의 글이 둘이면 새 글 하나만 선다.

    변이(실제로 확인): _km 의 정렬을 뒤집으면, sido 거르기를 빼면(도시 이웃에 시도가 낀다), 좌표 확인을 빼면(KeyError), _one_per_region 을
          빼면 빨개진다.
    픽스처: 위도만 다른 합성 좌표와 실제 좌표 파일(시흥·거제·춘천).
    """
    c = {'가': (37.0, 127.0), '나': (37.1, 127.0), '다': (37.5, 127.0), '라': (36.95, 127.0)}
    board = [_row(x, 50) for x in '가나다라'] + [_row('서울', 30, '서울', True, '서울'), _row('부산', 40, '부산', True, '부산')]
    names = lambda rows: [r['name'] for r in rows]      # noqa: E731
    assert names(MC.near_rows(board[0], board, c)) == ['라', '나', '다']
    assert names(MC.near_rows(board[0], board, c, n=1)) == ['라']
    assert MC.near_rows(board[0], board, {}) == [] and MC.near_rows(board[0], board, {'나': (37.1, 127.0)}) == []
    assert names(MC.near_rows(board[4], board, c)) == ['부산']
    old = dict(_row('나', 10), slug='old', date='2026-01-01')
    assert sorted(names(MC._one_per_region(board + [old]))) == sorted(names(board))
    real = MC._centers()
    near = lambda n: sorted((x for x in real if x != n), key=lambda x: MC._km(real[n], real[x]))[:3]     # noqa: E731
    assert '안산' in near('시흥') and '통영' in near('거제') and '무안' not in near('거제')


def test_every_city_name_has_a_center():
    """홈 시군구 이름표의 모든 시·군에 중심 좌표가 있다 — 이름이 늘면 python tools/make_city_centers.py 를 돌린다(사람).

    변이(실제로 확인): city_centers.json 에서 한 곳을 지우면 빨개진다.
    """
    import make_city_centers as MCC
    have = MC._centers()
    miss = [n for _z, n in MCC.wanted() if n not in have]
    assert not miss, '중심 좌표가 없는 시·군: %s — tools/make_city_centers.py 를 돌릴 것' % miss
    assert all(33 < la < 39 and 124 < lo < 132 for la, lo in have.values()), '좌표가 우리나라 밖이다'


# ── 도시 비교표 ─────────────────────────────────────────────────────────────
def test_city_list_is_one_comparable_table_in_the_sido_order():
    """/city/ 목록은 시도(관심 지역 순서)로 묶은 표 하나다: 글마다 한 줄, 첫 해가 부족한 순, 모르는 해는 '–', 덜 찬 해는 * 와 풀이.

    변이(실제로 확인): DISPLAY_ORDER 대신 이름순으로 묶으면, 정렬 열쇠를 이름으로 바꾸면, _pill 의 None 갈래를 '0%' 로 바꾸면, part 풀이를
          빼면 빨개진다.
    픽스처: 합성 board — 경기 둘·서울 하나(덜 찬 2029)·강원 하나(공개 전).
    """
    def metas(*ns):
        return [{'section': 'city', 'slug': n, 'region': n, 'title': '%s 아파트 입주물량, 문장 %s' % (n, n), 'date': '2026-11-0%d' % (i + 1),
                 'updated': '2026-11-09'} for i, n in enumerate(ns)]
    rows = {'가': ('경기', False, 90, 10), '나': ('경기', False, 20, 10), '서울': ('서울', True, 30, 25), '다': ('강원', False, None, None)}

    def glance(data, name, years=None):
        z, sido, a, b = rows[name]
        return {'name': name, 'sido': sido, 'rows': [
            {'y': '2027', 'part': '', 'n': a if a is None else a * 10, 'pct': a}, {'y': '2028', 'part': '', 'n': None, 'pct': None},
            {'y': '2029', 'part': '1~3분기' if sido else '', 'n': b if b is None else b * 10, 'pct': b}]}
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(CT, 'glance', glance)
        mp.setattr(MC, 'zone_of', lambda m: rows[m['region']][0])
        h = MC.city_index(metas('다', '가', '나', '서울'), {'from_year': 2027})
    finally:
        mp.undo()
    assert re.findall(r'<tbody data-z="([^"]+)">', h) == ['서울', '경기', '강원']
    assert re.findall(r'<b>([^<]+)<i class="zn">', h) == ['서울', '나', '가', '다']
    assert re.findall(r'<th scope="col">(\d+)</th>', h) == ['2027', '2028', '2029']
    first = re.search(r'<b>나<i.*?</tr>', h, re.S).group(0)
    assert re.findall(r'<td[^>]*><span[^>]*>([^<]+)', first) == ['20%', '–', '10%'] and 'class="pc lo"' in first
    assert '25%<sup>*</sup>' in h and '2029년은 1~3분기끼리' in _text(h)
    assert '문장 나' in h and '나 아파트 입주물량' not in h and '2027년 200세대' in h
    assert '<b>다' in h and '공개 전' in re.search(r'<b>다<i.*?</tr>', h, re.S).group(0)
    assert CB.tail_of('수원 2027년 입주는 적정물량의 34%, 오름세가 이어집니다', '수원') == '2027년 입주는 적정물량의 34%, 오름세가 이어집니다'
    assert CB.tail_of('2027년 안산 아파트 분양·입주물량, 한 단지로 적정의 22%입니다', '안산') == '한 단지로 적정의 22%입니다'


def test_city_list_falls_back_to_cards_when_the_table_cannot_be_made(monkeypatch):
    """비교표를 만들다 예외가 나거나 자료가 없는 글이 섞이면 카드 목록으로 굽는다 — 목록 때문에 발행이 멈추지 않는다.

    변이(실제로 확인): build_index 의 try 를 지우면 첫 부름에서 예외로, city_index 의 길이 비교를 지우면 둘째 단정이 빨개진다.
    """
    m = [{'section': 'city', 'slug': 'a', 'region': '수원', 'title': 't', 'date': '2026-11-01', 'updated': '2026-11-01', 'city': ['수원'], 'topic': 'moveins'}]

    def boom(*a):
        raise KeyError('x')
    monkeypatch.setattr(MC, 'city_index', boom)
    page, _ = MC.build_index('city', m, {'a': 1})
    assert 'class="kgrid klist ksec"' in page and '<table class="ct">' not in page
    monkeypatch.undo()
    monkeypatch.setattr(MC, 'city_board', lambda metas, data, years: [])
    assert MC.city_index(m, {'from_year': 2027}) is None


def test_city_list_script_sorts_and_filters():
    """정렬(지역별·부족한 순·최신 글)과 시도 거르기가 줄을 옮기고 숨긴다. 지역별로 돌아오면 처음 자리다. 공개 전인 줄은 부족한 순에서 맨 뒤다.

    변이(실제로 확인): 빈 값(1e9) 처리를 빼면(빈 값이 맨 앞), 날짜 비교를 뒤집으면, 되돌리는 줄(x.b.appendChild)을 빼면, flat 의 거르기를 빼면 빨개진다.
    픽스처: 두 시도 세 줄(90·빈 값·20)의 가짜 DOM.
    """
    js = re.search(r'<script>(.*)</script>', CB.CITY_JS, re.S).group(1)
    out = J.node(r'''
function El(c,a){this.c=c;this.a=a||{};this.rows=[];this.hidden=false;var me=this;
 this.classList={contains:function(x){return me.c.split(' ').indexOf(x)>=0},toggle:function(x,y){var l=me.c.split(' ').filter(function(k){return k&&k!==x});
  if(y===undefined)y=l.length===me.c.split(' ').filter(Boolean).length;if(y)l.push(x);me.c=l.join(' ')}};}
El.prototype.getAttribute=function(k){return this.a[k]===undefined?null:this.a[k]};El.prototype.setAttribute=function(k,v){this.a[k]=v};
El.prototype.appendChild=function(r){if(r.p)r.p.rows=r.p.rows.filter(function(x){return x!==r});r.p=this;this.rows.push(r)};
El.prototype.addEventListener=function(t,f){this.f=f};
Object.defineProperty(El.prototype,'className',{set:function(v){this.c=v},get:function(){return this.c}});
Object.defineProperty(El.prototype,'parentNode',{get:function(){return T.bodies.indexOf(this)>=0?T:null}});
function row(n,p,d){var r=new El('',{'data-p':p,'data-d':d});r.n=n;return r}
var g1=new El('g'),g2=new El('g'),A=new El('',{'data-z':'서울'}),B2=new El('',{'data-z':'경기'});
A.appendChild(g1);A.appendChild(row('가','90','2026-11-02'));B2.appendChild(g2);B2.appendChild(row('나','','2026-11-03'));B2.appendChild(row('다','20','2026-11-01'));
var T={bodies:[A,B2],c:'',classList:{toggle:function(x,y){T.isNew=y}},appendChild:function(b){if(T.bodies.indexOf(b)<0)T.bodies.push(b)},removeChild:function(b){T.bodies=T.bodies.filter(function(x){return x!==b})}};
Object.defineProperty(T,'tBodies',{get:function(){return T.bodies}});
var S=['zone','low','new'].map(function(k){return new El(k==='zone'?'on':'',{'data-s':k})}),F=['','서울','경기'].map(function(z){return new El(z?'':'on',{'data-z':z})});
var document={querySelector:function(){return T},querySelectorAll:function(s){return s.indexOf('cseg')>=0?S:F},createElement:function(){return new El('')}};
''' + js + r'''
function see(){var o=[];T.bodies.forEach(function(b){if(b.hidden)return;b.rows.forEach(function(r){if(!r.hidden&&r.n)o.push(r.n)})});return o.join('')}
var r=[see()];S[1].f();r.push(see());S[2].f();r.push(see(),T.isNew);F[2].f();r.push(see());S[0].f();r.push(see());F[0].f();r.push(see());F[1].f();r.push(see());F[1].f();r.push(see());
r.push(F[0].a['aria-pressed'],S[0].a['aria-pressed'],S[1].a['aria-pressed']);console.log(JSON.stringify(r));''')
    assert out == ['가나다', '다가나', '나가다', True, '나다', '나다', '가나다', '가', '가나다', 'true', 'true', 'false']


# ── 배치 ────────────────────────────────────────────────────────────────────
def test_posts_use_two_columns_unless_a_table_is_too_wide(pages):
    """글은 두 단(post)이고 열이 많은 표(MANY_COLS)가 있는 글만 한 단(read)이다. 한눈에 그림과 목차는 요약 뒤·본문 앞의 aside 에 있다(휴대폰에서 그 순서로
    읽는다). 도시 글은 이전·다음 글 대신 가까운 도시를 단다.

    변이(실제로 확인): build_page 의 desk= 를 빼면, _wide 가 늘 False 를 내면, aside 를 본문 뒤로 옮기면, prev 의 `not place` 를 빼면 빨개진다.
    픽스처: 메모리에서 구운 글 전부, 그리고 이웃 글을 준 도시 글·역세권 글 하나씩.
    """
    kinds = {}
    for slug, (_sec, _meta, p) in pages.items():
        wide = any(t.count('scope="col"') >= CB.MANY_COLS for t in re.findall(r'<thead.*?</thead>', p, re.S))
        assert '<body data-desk="%s">' % ('read' if wide else 'post') in p, slug
        assert p.index('<div class="phead">') < p.index('<aside class="pside"') < p.index('<div class="cbody">'), slug
        kinds[wide] = kinds.get(wide, 0) + 1
    assert kinds.get(True) and kinds.get(False), kinds
    city = [p for s_, m, p in pages.values() if s_ == 'city' and 'id="place"' in p]
    assert len(city) >= 10
    for p in city:
        assert p.index('class="ctldr"') < p.index('<aside class="pside" aria-label="한눈에"><figure class="one">') < p.index('<div class="cbody">')
        assert '<nav class="pjump"' in p and 'href="#place"' in p
    data = CT.load()
    near = {'slug': 'x', 'title': '옆 글'}
    metas = [m for _s, m, _p in pages.values()]
    for sec, want in (('city', False), ('gtx', True)):
        slug = next((k for k, (s_, _m, p) in pages.items() if s_ == sec and ('id="place"' in p) == (not want)), None)
        if not slug:
            pytest.skip('원고가 없다')
        meta = pages[slug][1]
        body = CM.read(next(p for s_, g, p in CM.posts(ROOT) if g == slug), sec, slug, lenient=True)[1]
        p = MC.build_page(meta, body, data, near, near, metas, lambda y0: MC.city_board(metas, data, [str(y0 + i) for i in range(3)]))[0]
        assert ('class="cnav-p"' in p) == want and ('class="cnav-n"' in p) == want and 'class="cnav-hub"' in p, (sec, slug)


# ── 화면 하한 ───────────────────────────────────────────────────────────────
def test_new_parts_keep_the_touch_and_text_floors():
    """누름 면 40px 이상(절 이동·가까운 도시·정렬 단추·목록 줄·펼치기), 글자 13px 이상. 오른쪽 요약 칸은 화면보다 길면 그 안에서 내려 읽는다.

    변이(실제로 확인): .cseg button 을 36px 로, .near a 를 30px 로, .oext 를 12px 로, desk.css 의 .pside max-height 를 빼면 빨개진다.
    """
    def px(sel, prop='min-height'):
        got = [re.search(r'(?:^|;)%s:(\d+)px' % prop, body) for _m, _s, body in C.find(MC.EXTRA_CSS, sel)]
        got = [int(m.group(1)) for m in got if m]
        assert got, (sel, prop)
        return min(got)
    for sel, want in (('.pjump a', 44), ('.near a', 44), ('.cseg button', 40), ('.ct a', 40), ('.js .ctab.tight .rt-b', 44), ('.cfold summary', 40)):
        assert px(sel) >= want, sel
    small = [(s, float(x)) for _m, s, body in C.rules(CB.BLOCK_CSS) for x in re.findall(r'font-size:([\d.]+)px', body) if float(x) < 13]
    assert not small, small
    desk = io.open(os.path.join(ROOT, 'desk.css'), encoding='utf-8').read()
    side = C.find(desk, 'body[data-desk=post] .pside')
    assert len(side) == 1 and any('min-width:1200px' in m for m in side[0][0]), side
    assert 'position:sticky' in side[0][2] and 'max-height:calc(100vh - 92px)' in side[0][2] and 'overflow-y:auto' in side[0][2]
    assert 'display:none' in C.find(desk, 'body[data-desk=post] .pjump')[0][2], '넓은 화면에서는 목차가 절 이동 줄을 대신한다'


def test_sources_under_tables_share_one_rule():
    """표·그림 밑 출처는 13px·위 여백 한 규칙이고(본문 문단 규칙 .cbody p 를 이기는 선택자), 표 상자 밖에 있다 — 예전에는 15px 로 붙어 선 곳이 336곳이었다.

    변이(실제로 확인): 선택자를 .cnote 하나로 되돌리면, _table_html 이 출처를 표 상자 안에 넣으면 빨개진다.
    """
    r = C.find(MC.EXTRA_CSS, '.cbody p.cnote')
    assert r and any('font-size:13px' in body for _m, _s, body in r)
    assert any('margin:-8px 0 18px' in body for _m, _s, body in C.find(MC.EXTRA_CSS, '.cbody .ctab+p.cnote'))
    h = MC._table_html(['연도', '세대'], [['2027', '1']], '출처 · 조사')
    assert h.endswith('</div><p class="cnote">출처 · 조사</p>'), h


# ── 그림 자리 ───────────────────────────────────────────────────────────────
def test_post_images_carry_their_size(tmp_path, monkeypatch):
    """글 그림은 파일에서 읽은 너비·높이를 적는다 — 늦게 받는 그림이 자리를 안 잡으면 그 아래 절로 옮길 때 엉뚱한 자리에 선다. 못 읽는 파일은 적지 않는다.

    변이(실제로 확인): content_img_src 의 sized 를 빼면, img_size 의 IHDR·머리 확인을 빼면(그림이 아닌 파일에 크기가 붙는다) 빨개진다.
    픽스처: 합성 PNG 머리와 그림이 아닌 파일.
    """
    import struct
    d = tmp_path / 'content' / 'danji' / 'img'
    d.mkdir(parents=True)
    (d / 'a.png').write_bytes(b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', 1200, 630) + b'\x08\x02\x00\x00\x00')
    (d / 'b.png').write_bytes(b'this is not a png file but is long enough')
    (d / 'c.png').write_bytes(b'\x89PNG')
    monkeypatch.setattr(MC, 'ROOT', str(tmp_path))
    got = MC.content_img_src(''.join('<p><img src="img/%s.png" alt="그림" loading="lazy"></p>' % x for x in 'abcd'), 'danji')
    assert '<img src="/content/danji/img/a.png" alt="그림" loading="lazy" width="1200" height="630">' in got and got.count('width=') == 1, got


def test_asking_rent_is_not_called_a_median():
    """'전세 매물'(지금 나온 매물의 호가)은 휴대폰 압축표에서 '전세 중위'라고 부르지 않고, 중위값 열이 있으면 그 열을 남긴다.
    단지 글 7편이 매물 한 건의 호가를 '전세 중위'로 보였다(여의도 시범 18평형 5억, 실제 중위 2억 6,000만 — 2026-12-25 전체 리뷰).
    변이(확인): key_head 의 조건을 '율' 검사로 되돌리면, _KEYS 의 (?! 매물) 을 지우면 빨개진다."""
    med = '전세 실거래 건수·중위값(2026년 9~11월)'
    assert CB.key_head('전세 매물') == '전세 매물' and CB.key_head('전세가율') == '전세가율'
    assert CB.key_head(med) == CB.key_head('전세(8~10월)') == '전세 중위'
    head = ['평형', '매물 호가', '전세 매물', med, '전세가율']
    assert [head[j] for j in CB.key_cols(head)] == ['매물 호가', med]


def test_a_range_under_a_median_header_says_it_is_a_range():
    """휴대폰 머리가 '중위'인 핵심 열에서 범위만 적은 칸은 작은 줄이 '범위'로 시작한다(양재 도곡우성 '25억~27억', 2026-12-26 리뷰). 중위값 칸과
    '중위'가 아닌 열(호가)은 그대로다. 변이(확인): rt_table 의 '범위' 줄을 지우면 빨개진다."""
    head = ['단지', '매매 실거래(6~11월)', '실거주 매물 호가']
    out = CB.rt_table(head, [['가', '2건 25억~27억', '3건, 5억~6억'], ['나', '9건 20억~22억, 21억', '1건, 7억']], lambda s: s, 'tight')
    assert '25억~27억 <em>범위 2건</em>' in out and out.count('범위') == 1, out


def test_a_cell_that_also_gives_the_median_is_not_called_a_range():
    """단지 이름이 앞에 붙어 나눠지지 않는 칸('삼성 7건(0) 22억~26억, 23억 8,000만')은 끝 수가 중위값이다 — '범위'를 붙이지 않는다(시범1구역 글,
    2026-12-26 리뷰). 변이(확인): rt_table 의 ', ' 조건을 지우면 빨개진다."""
    head = ['평형', '2025년 상반기 건수(제외)·범위·중위값', '2026년 6~11월 건수(제외)·범위·중위값']
    out = CB.rt_table(head, [['32평형', '삼성 7건(0) 22억 5,000만~26억 9,000만, 23억 8,000만', '삼성 2건(0) 25억~27억']], lambda s: s, 'tight')
    assert out.count('범위 </em>') + out.count('<em>범위') == 1 and '23억 8,000만 <em>' not in out, out
