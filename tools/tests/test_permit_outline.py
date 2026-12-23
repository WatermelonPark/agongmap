# -*- coding: utf-8 -*-
"""시군구 지도의 금색 테두리 = 토지거래허가구역(규제지역) (2026-12-03 대표 요청).

목록·기간은 홈 NATION_TILE.pz 하나고, 홈(sggMapSvg·permitIn)과 파이썬 거울(make_weekly_page.sgg_map_svg·permit_in)이 같은 그림을
굽는다. 지도는 지난 회차도 그리므로 그 시점에 묶여 있던 칸만 두른다. 날짜·지역은 국토교통부 지정 공고의 것이라 시험에 적는다
(데이터 값이 아니라 제도 사실이다) — 연장·해제·추가 지정으로 pz 를 고치면 이 시험의 기대도 함께 고친다.

무엇을 깨뜨리면 빨개지나(각각 실제로 확인):
  - 파이썬 거울의 금색 변 좌표를 px - 1 에서 px - 1.5 로 바꾸면 두 구현 대조가 빨개진다.
  - 홈 permitIn 의 기간 비교에서 to 쪽(k<=cut(z.to))을 지우면 2027-07 지도에 서울이 남아 빨개진다.
  - priceTilesHtml 이 at:s.p 를 넘기지 않으면(테두리가 조용히 사라진다) 빨개진다.
  - pz 에서 수원 권선을 codes 에 넣으면 경기 15곳 대조가 빨개진다.
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import home_src as HS  # noqa: E402
import _js as J  # noqa: E402
import make_weekly_page as MW  # noqa: E402
import test_sgg_map as SM  # noqa: E402

GG15 = {'과천', '광명', '수정', '중원', '분당', '장안', '팔달', '영통', '동안', '수지', '의왕', '하남', '구리', '기흥', '동탄'}


def _names(at):
    """그 시점에 묶인 칸 → (서울 구 수, 경기 칸 이름 집합). 파이썬 거울로 읽는다(홈과 같은지는 아래 대조 시험이 본다)."""
    N = MW.nation_tile()
    f = MW.permit_in(at, N['pz'])
    if not f:
        return None
    seoul = [c for c, _n, _x, _y, h in N['t'] if c.startswith('a7') and not h and f(c)]
    gg = {n for c, n, _x, _y, _h in N['t'] if c.startswith('a8') and f(c)}
    return len(seoul), gg


def test_current_zones_are_all_of_seoul_and_fifteen_in_gyeonggi():
    """2026-07-05 부터: 서울 25개 구 전부 + 경기 15곳. 구 셋이 다 묶인 성남은 시 칸도 두른다(수원·용인·안양·화성 시 칸은 아니다)."""
    n, gg = _names('2026-11-23')
    assert n == 25
    assert gg == GG15 | {'성남'}, sorted(gg ^ (GG15 | {'성남'}))
    assert _names('2026-10') == (n, gg), '월간 지도(달 글자)도 같은 곳이어야 한다'


def test_the_fence_is_one_shape():
    """서울 전역과 경기 15곳이 금색 테두리 하나로 이어진다(2026-12-03 대표 요청 — '울타리처럼 한 도형 안에'). 칸 자리(NATION_TILE)를
    옮겨 묶인 칸이 서로 닿게 했다 — 닿은 칸끼리 따라가면 전부에 닿아야 한다.

    변이(실제로 확인): 군포를 원래 자리(5,7)로 되돌리고 의왕을 (4,7)에 두면 동안·의왕·동탄이 떨어져 빨개진다.
    """
    N = MW.nation_tile()
    f = MW.permit_in('2026-11-23', N['pz'])
    cells = {(x, y) for c, _n, x, y, _h in N['t'] if f(c)}
    seen, todo = set(), [next(iter(cells))]
    while todo:
        x, y = todo.pop()
        if (x, y) in seen or (x, y) not in cells:
            continue
        seen.add((x, y))
        todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    assert seen == cells, '금색 테두리가 %d칸과 %d칸으로 갈라졌다' % (len(seen), len(cells) - len(seen))
    pos = [(x, y) for _c, _n, x, y, _h in N['t']]
    assert len(pos) == len(set(pos)), '칸 자리가 겹친다'


def test_outline_follows_the_map_date():
    """지난 회차 지도는 그때 묶여 있던 곳만 — 지정 전에는 없고, 기간이 끝난 묶음은 빠진다."""
    assert _names('2024-12-30') is None and _names(None) is None and _names('') is None
    assert _names('2025-06-02') == (4, set())                       # 강남·서초·송파·용산
    assert _names('2025-10-13')[0] == 4 and _names('2025-10-20')[0] == 25
    assert _names('2025-10')[0] == 25, '월간은 그 달에 하루라도 걸치면 두른다'
    assert _names('2026-06-29')[1] == (GG15 - {'구리', '기흥', '동탄'}) | {'성남'}
    assert _names('2027-01-04') == (25, GG15 | {'성남'}), '서울 전역·경기 12곳은 2027-06-30 까지 이어진다(2026-12-18 국토교통부 발표)'
    assert _names('2027-06')[0] == 25, '월간은 끝나는 달까지 두른다'
    assert _names('2027-07-05') == (0, {'구리', '기흥', '동탄'}), 'to 가 지난 묶음이 남았다'
    assert _names('2027-07') == (0, {'구리', '기흥', '동탄'})
    assert _names('2028-01-03') is None


def test_python_mirror_draws_the_same_outline():
    """홈과 거울이 같은 금색 테두리를 굽는다 — 묶인 곳이 다른 세 시점, 2줄·3줄 지도 모두."""
    N = MW.nation_tile()
    codes = [t[0] for t in N['t']]
    v = {c: ((i % 9) - 4) / 10.0 for i, c in enumerate(codes)}
    for at, rows in (('2026-11-23', 2), ('2025-06', 3), ('2027-01-04', 2), ('2027-07-05', 2), ('2024-01-01', 2)):
        vals, names = [v] * rows, ['매매', '전세', '월세'][:rows]
        py = MW.sgg_map_svg(vals, names, 0.4, href=lambda c: '/x~' + c, at=at)
        js = SM._js_map(vals, names, 0.4, '/x~', at=at)
        assert (py == js), (at, SM._first_diff(py, js))
        assert py.count('data-pz="1"') == (0 if at.startswith('2024') else 1), at


def test_every_map_passes_its_date_and_says_what_gold_means():
    """지도를 그리는 네 곳이 모두 시점을 넘기고 범례에 뜻을 적는다 — 시점을 빼면 테두리가 소리 없이 사라진다."""
    h = HS.home_source()
    tiles = J.fn(h, 'priceTilesHtml')
    assert 'at:s.p' in tiles and 'permitKey(s.p)' in tiles
    stats = h   # 홈 스크립트는 home_src 로만 읽는다(CLAUDE.md)
    assert "at:row.p,href:c=>'#stats-market-'" in stats and 'permitKey(row.p)' in stats
    assert "at=srow['p']" in io_read('tools/make_weekly_page.py')
    sido = io_read('tools/make_sido_pages.py')
    assert "dim=tile['dim'], at=p)" in sido and 'MW.permit_key(p,' in sido
    out = J.node('\n'.join([re.search(r'^const NATION_TILE=.*$', h, re.M).group(0), J.fn(h, 'permitIn'), J.fn(h, 'permitKey'),
                            'process.stdout.write(JSON.stringify([permitKey("2026-11-23"),permitKey("2024-01-01")]));']))
    assert out == [MW.PERMIT_KEY, ''], out
    assert '토지거래허가구역' in MW.PERMIT_KEY and '#b8860b' in MW.PERMIT_KEY


def test_cropped_map_explains_gold_only_when_it_has_some():
    """시도 리포트의 잘라 낸 지도 — 묶인 칸이 없는 지역(부산 등)에는 범례 문구를 붙이지 않는다."""
    N = MW.nation_tile()
    assert MW.permit_key('2026-11-23', [t[0] for t in N['t'] if t[0].startswith('a7')]) == MW.PERMIT_KEY
    assert MW.permit_key('2026-11-23', [t[0] for t in N['t'] if t[0][:2] in ('b1', 'b2', 'c1')]) == ''


def io_read(p):
    return io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', p), encoding='utf-8').read()


def test_outline_and_legend_use_the_drawn_cells_and_the_given_tile():
    """금색 테두리와 그 범례는 같은 칸(그리는 칸 = drawn_tiles)으로 판정한다 — 묶인 칸이 모두 값이 없으면 테두리도 범례도 없다.
    받은 타일에 지정 목록(pz)이 있으면 그것을 쓴다 — 칸과 목록이 서로 다른 원천에서 오지 않게(2026-12-06 코드 리뷰 7차).
    픽스처: 머리 칸 하나와 시군구 두 칸의 작은 타일, 시군구 'x1' 만 묶인 지정 목록, 2026-11 시점.

    변이(실제로 확인): sgg_map_svg 의 permit_in 에 타일 목록을 넘기지 않으면, make_sido_pages 의 범례 칸을 옛 '모든 칸'으로 되돌리면
    빨개진다.
    """
    tile = {'cols': 3, 'rows': 1, 't': [['zz', '머리', 0, 0, 1], ['x1', '가', 1, 0, 0], ['x2', '나', 2, 0, 0]],
            'pz': [{'from': '2026-01-01', 'to': '2026-12-31', 'codes': ['x1']}]}
    on = [{'x1': 0.1, 'x2': 0.2}]
    off = [{'x2': 0.2}]
    assert [t[0] for t in MW.drawn_tiles(tile, off)] == ['zz', 'x2']
    assert 'data-pz' in MW.sgg_map_svg(on, ['매매'], 0.4, tile=tile, at='2026-11')
    assert 'data-pz' not in MW.sgg_map_svg(off, ['매매'], 0.4, tile=tile, at='2026-11')
    assert 'data-pz' not in MW.sgg_map_svg(on, ['매매'], 0.4, tile=dict(tile, pz=[]), at='2026-11')
    zones = tile['pz']
    assert MW.permit_in('2026-11', zones)('x1')
    sido = io_read('tools/make_sido_pages.py')
    assert "MW.permit_key(p, [t[0] for t in MW.drawn_tiles(tile, vals, tile['dim'])], tile=tile)" in sido


def test_stat_bar_hides_without_points_and_city_chip_answers_are_cached():
    """기본통계: 그릴 시점이 없으면 막대를 감추고(앞 데이터셋 막대가 남던 것, 코드 리뷰 7차), 시점이 셋 미만이면 이번 그림만 전체로 그리고
    고른 구간은 지우지 않는다(다른 데이터셋으로 돌아오면 구간이 살아 있게, 22차).
    콘텐츠 칩: 앞말 붙은 시 판정은 이름마다 기억한다(홈 소스를 수천 번 다시 읽던 것). 배선 시험이라 픽스처는 실제 소스다.

    변이(실제로 확인): drawStat 의 'else if(rbEl){ … rbEl.hidden=true; }' 를 지우면, prefixed_city 의 lru_cache 를 떼면 빨개진다.
    """
    d = J.fn(HS.home_source(), 'drawStat')
    assert 'else if(rbEl){ if(rbEl._abort)rbEl._abort(); else rbEl._drag=null; rbEl.hidden=true; }' in d and 'let rng=NP<3?null:ST.range;' in d   # 지우지 않고 이번만 단추 규칙(22차)
    import make_content_pages as MC
    assert hasattr(MC.prefixed_city, 'cache_clear')


def test_group_with_only_a_prefix_does_not_break_the_map():
    """codes 없이 pre 만 적은 묶음도 테두리를 그린다 — 예전엔 z.codes.indexOf / z['codes'] 에서 멈춰 시군구 지도와 주간·시도
    페이지 생성이 함께 멈췄다(2026-12-07 코드 리뷰 16차). 픽스처: 서울 전역 묶음 하나(pre a7), 시점 2027-03.

    변이(실제로 확인): permit_in 을 z['codes'] 로 되돌리면 빨개진다(KeyError).
    """
    import make_weekly_page as MW
    f = MW.permit_in('2027-03', [{'from': '2027-01-01', 'to': '2027-12-31', 'pre': ['a7']}])
    assert f('a7020202') and not f('a80101')
    assert "(z.codes||[]).indexOf(c)" in HS.home_source()


def test_group_with_an_unreadable_date_is_skipped_and_reported():
    """from 을 빠뜨린 묶음은 지도·생성기가 건너뛰고 감시가 알린다 — 예전엔 cut(z.from)·z['from'] 에서 멈춰 홈 지도와 발행 배치가
    함께 멈췄고 감시는 to 만 봐 조용했다(2026-12-07 코드 리뷰 19차). 픽스처: from 없는 묶음 하나와 정상 묶음 하나.

    변이(실제로 확인): permit_in 의 isinstance 검사를 지우면(KeyError), 감시의 from 읽기를 지우면 빨개진다.
    """
    import datetime
    import check_freshness as CF
    zones = [{'to': '2027-12-31', 'codes': ['a1']}, {'from': '2027-01-01', 'to': '2027-12-31', 'codes': ['a2']}]
    f = MW.permit_in('2027-03', zones)
    assert f('a2') and not f('a1')
    src = 'const NATION_TILE={cols:1,t:[],pz:%s};' % __import__('json').dumps(zones)
    w = CF.permit_zone_warnings(src, datetime.date(2026, 12, 20))
    assert len(w) == 1 and 'from' in w[0], w
    assert "strs(z.codes)&&strs(z.pre)&&ymd(z.from)&&ymd(z.to)&&" in HS.home_source()


def test_permit_key_reads_the_zone_list_of_the_drawn_tile():
    """금색 테두리 설명 줄은 지도를 그린 타일의 지정 목록(pz)을 읽는다 — 테두리는 받은 타일의 목록으로 긋는데 설명 줄은 늘 홈
    목록을 읽어, 둘이 다른 목록을 볼 수 있었다(2026-12-07 코드 리뷰 25차). 픽스처: 묶인 칸이 없는 타일 / 한 칸이 묶인 타일.

    변이(실제로 확인): permit_key 가 tile 을 무시하고 permit_in(at) 만 부르면 빨개진다.
    """
    on = {'pz': [{'from': '2026-01-01', 'to': '2026-12-31', 'codes': ['x1']}]}
    assert MW.permit_key('2026-11-23', tile={'pz': []}) == ''
    assert MW.permit_key('2030-01-05', tile=dict(on, pz=[dict(on['pz'][0], to='2030-12-31')])) == MW.PERMIT_KEY
    assert MW.permit_key('2026-11-23', ['x2'], tile=on) == ''
    src = io_read('tools/make_weekly_page.py')
    assert "pk = permit_key(sp, tile=nation_tile()) if 'data-pz' in svg else ''" in src


def test_map_and_watchdog_read_zone_dates_by_one_rule():
    """지도와 감시는 pz 날짜를 같은 규칙(YYYY-MM-DD 꼴만)으로 읽는다 — 지도는 숫자만 남겨 '2025.10.20'을 그리고 '미정'을 빈
    글자로 읽어 모든 지난 시점에 테두리를 그었는데, 감시는 둘 다 '지도가 건너뛴다'고 알렸다(2026-12-07 코드 리뷰 26차).
    픽스처: 점으로 적은 묶음, '미정' 묶음, 정상 묶음. 홈 permitIn 은 같은 정규식 글자를 지니는지로 본다.

    달력에 없는 날('2027-02-30')도 둘 다 건너뛰고 알린다 — 지도는 꼴만 봐 그렸는데 감시는 건너뛴다고 알렸다(28차).

    변이(실제로 확인): permit_in 의 ymd 를 isinstance 검사로 되돌리면, 감시의 _pz_date 가 꼴 검사 없이 fromisoformat 만 하면
    ('20251020' 꼴을 받는다), permit_in 의 ymd 에서 fromisoformat 확인을 지우면 빨개진다.
    """
    import datetime
    import check_freshness as CF
    zones = [{'from': '2025.10.20', 'to': '2027-12-31', 'codes': ['a1']},
             {'from': '미정', 'to': '2027-12-31', 'codes': ['a2']},
             {'from': '20251020', 'to': '2027-12-31', 'codes': ['a4']},
             {'from': '2027-01-01', 'to': '2027-02-30', 'codes': ['a5']},
             {'from': '2027-01-01', 'to': '2027-12-31', 'codes': ['a3']}]
    assert MW.permit_in('2024-01-01', zones) is None, "'미정'이 모든 지난 시점에 테두리를 긋지 않는다"
    f = MW.permit_in('2027-03', zones)
    assert f('a3') and not f('a1') and not f('a2') and not f('a4')
    assert not MW.permit_in('2027-02', zones)('a5'), '달력에 없는 날(2027-02-30)도 지도가 건너뛴다(28차)'
    src = 'const NATION_TILE={cols:1,t:[],pz:%s};' % __import__('json').dumps(zones, ensure_ascii=False)
    w = CF.permit_zone_warnings(src, datetime.date(2026, 12, 20))
    assert len(w) == 4 and all('건너뛴다' in x for x in w), w
    assert "return !isNaN(t)&&t.toISOString().slice(0,10)===s;" in HS.home_source()


def test_permit_legend_follows_the_drawn_outline_on_home_maps():
    """홈 두 지도(지도 구역 시세·통계 탭 시장동향)는 테두리를 실제로 그렸을 때만 금색 범례를 단다 — 묶인 칸이 모두 값이 없어
    그려지지 않으면 테두리 없이 범례만 섰다(2026-12-07 코드 리뷰 26차, 시도 리포트는 7차에 같은 것을 고쳤다). 배선 시험.

    변이(실제로 확인): 두 곳 가운데 하나를 'permitKey(...)' 만으로 되돌리면 빨개진다.
    """
    app, stats = io_read('home-app.js'), io_read('home-stats.js')
    assert "var pzk=svg.indexOf('data-pz')>=0?permitKey(s.p):'';" in app
    assert "const pzk=svg.indexOf('data-pz')>=0?permitKey(row.p):'';" in stats


def test_sido_zone_tile_carries_the_zone_list():
    """시도 리포트의 잘라 낸 타일도 지정 목록(pz)을 싣는다 — 없으면 테두리·범례가 프로세스가 처음 읽은 홈 목록으로 넘어가
    '받은 타일의 목록을 쓴다'(25차)가 시도 리포트에서 작동하지 않았다(2026-12-07 코드 리뷰 27차). 픽스처: 실제 전국 타일에 지정 목록만 바꿔 넣는다.

    변이(실제로 확인): zone_tile 의 'pz' 를 지우면 빨개진다.
    """
    import make_sido_pages as SP
    pz = [{'from': '2026-01-01', 'to': '2026-12-31', 'codes': ['zz']}]
    tile = SP.zone_tile(dict(MW.nation_tile(), pz=pz), '서울')
    assert tile is not None and tile['pz'] == pz


def test_default_zone_list_is_reread_when_the_home_source_changes(monkeypatch):
    """타일 없이 부르는 permit_in 은 홈 소스가 바뀌면 지정 목록을 다시 읽는다 — 처음 읽은 목록을 프로세스 내내 써 테두리(받은
    타일)와 범례(옛 목록)가 다른 목록을 볼 수 있었다(2026-12-08 코드 리뷰 30차). 픽스처: 수정 시각과 홈 타일을 바꿔 넣는다.

    변이(실제로 확인): 열쇠를 고정값으로 두면(처음 읽은 목록을 계속 쓰면) 빨개진다.
    """
    on = {'pz': [{'from': '2030-01-01', 'to': '2030-12-31', 'codes': ['x1']}]}
    monkeypatch.setattr(MW.HS, 'stamp', lambda root=None: ('v1',))
    monkeypatch.setattr(MW, 'nation_tile', lambda src=None: {'pz': []})
    assert MW.permit_in('2030-03') is None
    monkeypatch.setattr(MW, 'nation_tile', lambda src=None: on)
    assert MW.permit_in('2030-03') is None, '같은 홈 소스면 기억한 목록'
    monkeypatch.setattr(MW.HS, 'stamp', lambda root=None: ('v2',))
    assert MW.permit_in('2030-03')('x1'), '홈 소스가 바뀌면 다시 읽는다'
    monkeypatch.undo()
    MW._PZ.clear()


def test_malformed_zone_groups_are_skipped_by_the_map_and_reported_by_the_watchdog():
    """손으로 고치는 pz 목록에 객체가 아닌 항목이나 글자 목록이 아닌 codes·pre 가 끼면 지도는 그 묶음을 건너뛰고 감시는 알리되
    멈추지 않는다 — 감시가 g.get 에서 AttributeError 로 멈춰 그날 대조가 모두 돌지 않을 참이었고, pre 가 문자열이면 글자 단위로
    읽혀 모든 칸이 이어받은 것으로 판정됐다(2026-12-10 마지막 검토). 픽스처: 문자열 항목, 문자열 pre, 정상 묶음.

    변이(실제로 확인): permit_zone_warnings 의 모양 검사를 지우면(AttributeError), permit_in 의 strs 검사를 지우면 빨개진다.
    """
    import datetime
    import check_freshness as CF
    zones = ['2026-07-05',
             {'from': '2027-01-01', 'to': '2027-12-31', 'pre': 'a7'},
             {'from': '2027-01-01', 'to': '2027-12-31', 'codes': ['a1']}]
    f = MW.permit_in('2027-03', zones)
    assert f('a1') and not f('a7010101'), '문자열 pre 묶음은 지도가 건너뛴다'
    assert MW.permit_in('2027-03', {'from': '2027-01-01'}) is None, '목록이 아니면 긋지 않는다'
    src = 'const NATION_TILE={cols:1,t:[],pz:%s};' % __import__('json').dumps(zones)
    w = CF.permit_zone_warnings(src, datetime.date(2026, 12, 20))
    assert len(w) == 2 and all('모양' in x for x in w), w
    assert CF.permit_zone_warnings('const NATION_TILE={cols:1,t:[],pz:{}};', datetime.date(2026, 12, 20)) == \
        ['토지거래허가구역 목록(NATION_TILE.pz)이 배열이 아니다 — 지도가 금색 테두리를 긋지 않는다']
    home = HS.home_source()
    assert "const strs=v=>v==null||(Array.isArray(v)&&v.every(x=>typeof x==='string'));" in home
    assert "(Array.isArray(NATION_TILE.pz)?NATION_TILE.pz:[]).filter(z=>z&&typeof z==='object'&&strs(z.codes)&&strs(z.pre)&&" in home
