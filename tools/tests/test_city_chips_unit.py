# -*- coding: utf-8 -*-
"""허브 '지역으로 찾기' 칩은 글이 실제로 다루는 지역 단위에서 만든다(2026-11-19 대표 지시).

재현한 실제 상태(2026-11-14 발행 광역시 편 다섯, 2026-11-19 main): 대구 편 앞머리가 `city: [대구 수성구, 대구 달서구,
대구 북구]` 였다. 글은 대구 전체 편인데 허브에는 '대구 수성구·달서구·북구' 칩 셋이 섰고, 어느 것을 눌러도
/city/daegu-2027-moveins/ 한 편만 남았다(구별 글이 따로 있는 것처럼 읽혔다). 부산·대전·인천·울산 편도 같은 꼴이었다.
고친 방식: 광역시 전체 편의 앞머리를 `city: [대구]` 로 — 칩 하나('대구시')가 그 글을 가리키고, 구만 다룬 글
(`city: [대구 수성구]`)이 생기면 그 구 칩('수성구')이 저절로 시 칩 바로 뒤에 선다(city_groups 는 글의 city 에서 칩을 모은다).
도시 전체 편의 칩 글자는 '대구시'·'세종시'·'수원시'다(whole_city_names).

시험은 content/city/ 의 모든 원고를 돈다(특정 도시 하나를 박지 않는다 — 새 도시 편이 올라오면 그 글도 잰다).

변이(실제로 확인):
- content/city/daegu-2027-moveins.md 의 city 를 옛 구 셋으로 되돌리면 test_hub_city_chips_point_to_distinct_posts 와
  test_every_city_post_has_one_whole_city_chip_first 가 빨개진다(구 칩 셋이 같은 한 편을 가리키고, 구 칩이 시 전체 편을
  가리키고, 대구 편을 가리키는 칩이 '대구시' 하나가 아니다).
- make_content_pages._chip_label 의 도시 전체 분기(`return c + '시'`)를 지우면 test_every_city_post_has_one_whole_city_chip_first
  와 test_whole_city_chip_comes_first_and_reads_si 가 빨개진다.
- 시도 전체 편(content/city/jeju-2027-moveins.md — city 비움, region 이 판정 단위 키)의 city 를 [제주] 로 바꾸면
  test_every_city_post_has_one_whole_city_chip_first 가 빨개진다(시도 전체 글을 '제주시' 칩이 가리킨다). 그 갈래가
  post_cities 를 '… 전체' 로 보지 않으면(예: _region_disp 를 빼면) 같은 시험이 빨개진다.
- city_groups 정렬 열쇠의 구 표시(is_gu_chip)를 뒤집으면 test_whole_city_chip_comes_first_and_reads_si
  와 test_every_city_post_has_one_whole_city_chip_first 가 빨개진다(구 칩이 시 칩 앞에 선다 — 실제 허브의 수원·용인·부천 줄).
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import make_content_pages as MC    # noqa: E402

# 2026-11-14 발행 당시 대구 편 앞머리(region·city 그대로)
OLD_DAEGU = {'section': 'city', 'slug': 'daegu-2027-moveins', 'title': 't', 'region': '대구', 'topic': 'moveins',
             'city': ['대구 수성구', '대구 달서구', '대구 북구'], 'date': '2026-11-14', 'updated': '2026-11-14'}


def _post(slug, region, cities, section='city'):
    return {'section': section, 'slug': slug, 'title': 't', 'region': region, 'topic': 'moveins', 'city': cities,
            'date': '2026-11-19', 'updated': '2026-11-19'}


def _real():
    posts, _skipped = MC.collect()
    metas = [m for _sec, m, _body in posts]
    assert metas, '원고가 없다'
    return metas


def _selected(metas):
    """{칩 data-city: 그 칩이 남기는 글 slug 집합} — 허브 FILTER_JS 와 같은 규칙(이름 그대로이거나 앞말 + 빈칸)."""
    chips = re.findall(r'class="rchip" data-city="([^"]+)"', MC.city_chips(metas))
    return {c: frozenset(m['slug'] for m in metas if any(x == c or x.startswith(c + ' ') for x in MC.post_cities(m)))
            for c in chips}


def _rows(metas):
    """[(줄 이름, [(data-city, 칩 글자)…])] — 허브 칩 줄 그대로."""
    h = MC.city_chips(metas)
    return [(em, re.findall(r'data-city="([^"]+)">([^<]+)<', body))
            for em, body in re.findall(r'<div class="cf-g"(?: data-sido="[^"]*")?><em>([^<]*)</em><span class="cf-c">(.*?)</span></div>', h) if em]


def _whole_city(m):
    """시 전체 편 — 도시 입주물량 편(section city)으로, city 가 region 시 하나이거나 region 시의 구를 둘 이상 나열한 글
    (옛 광역시 편 꼴). 역세권·단지 글이 구 둘에 걸치는 것('고양 일산동구·일산서구' 킨텍스역)은 그 구들을 실제로 다루므로
    시 전체 편이 아니다."""
    if m.get('section') != 'city':
        return False
    cities = MC.post_cities(m)
    region = m.get('region')
    return cities == [region] or (len(cities) >= 2 and all(c.startswith('%s ' % region) for c in cities))


def _problems(metas):
    sel = _selected(metas)
    bad = []
    by_set = {}
    for c, s in sel.items():
        by_set.setdefault(s, []).append(c)
    for s, cs in by_set.items():
        if len(cs) > 1:
            bad.append('같은 글 %s 만 가리키는 칩이 %d개: %s' % (sorted(s), len(cs), cs))
    by_slug = {m['slug']: m for m in metas}
    for c, s in sel.items():
        if MC.is_gu_chip(c):
            for slug in s:
                if _whole_city(by_slug[slug]):
                    bad.append('구 칩 %r 가 시 전체 글 %s 를 가리킨다' % (c, slug))
    return bad


def _order_problems(metas):
    """같은 시의 칩이 한 줄 안에서 붙어 있고, 도시 전체 칩이 그 시의 맨 앞인가."""
    whole = MC.whole_city_names(metas)
    bad = []
    for row, chips in _rows(metas):
        heads = [MC.city_head(c) for c, _label in chips]
        for h in set(heads):
            at = [i for i, x in enumerate(heads) if x == h]
            if at != list(range(at[0], at[-1] + 1)):
                bad.append('%s 줄에서 %s 칩이 떨어져 있다: %s' % (row, h, [c for c, _ in chips]))
            if h in whole and chips[at[0]] != (h, MC.whole_label(h)):
                bad.append('%s 줄에서 %s 의 첫 칩이 %r 다 — 도시 전체 칩(%s시)이 맨 앞이어야 한다' % (row, h, chips[at[0]], h))
    return bad


# ── 실제 원고 전체 ─────────────────────────────────────────────────────────
def test_hub_city_chips_point_to_distinct_posts():
    """실제 원고 전체로 만든 허브 칩: 같은 글 집합만 가리키는 칩이 둘 이상 없고, 구 칩이 시 전체 편을 가리키지 않는다."""
    assert _problems(_real()) == []


def test_every_city_post_has_one_whole_city_chip_first():
    """content/city/ 의 모든 글: 그 글을 가리키는 칩은 도시 전체 칩 하나('대구시'·'수원시')이고, 그 칩이 그 시의 맨 앞이며
    같은 시의 칩끼리 붙어 있다. 구 칩은 그 글을 가리키지 않는다."""
    metas = _real()
    city_posts = [m for m in metas if m['section'] == 'city']
    assert city_posts, 'content/city/ 원고가 없다'
    sel = _selected(metas)
    labels = {c: label for _row, chips in _rows(metas) for c, label in chips}
    import sido_zones as SZ
    import make_city_moveins as MCM
    metro = MCM.metro_cities()          # 시도 키이면서 곧 한 시(대구·서울…) — 그 편은 '대구시' 칩 하나
    for m in city_posts:
        if m['region'] in SZ.ORDER and m['region'] not in metro:
            assert not m.get('city'), ('%s: %s 는 한 시가 아니라 시도다 — 시도 전체 편은 city 를 비운다(%s 칩이 시도 전체 글을 '
                                       '한 시 글로 읽게 한다)' % (m['slug'], m['region'], m.get('city')))
            # 시도 전체 편(제주·광주·전남 — 단지 목록 없이 판정 단위 값만 쓰는 글): 칩은 '제주 전체' 하나다. 광역시와 달리
            # 시도 이름이 곧 한 시가 아니라 '…시' 칩을 세우면 '제주시' 처럼 시도 전체 글을 한 시 글로 읽게 한다.
            whole = SZ.disp(m['region']) + ' 전체'
            assert MC.post_cities(m) == [whole], '%s: 시도 전체 편의 칩은 %s 하나다: %s' % (
                m['slug'], whole, MC.post_cities(m))
            hits = [c for c, got in sel.items() if m['slug'] in got]
            assert hits == [whole], '%s 를 가리키는 칩이 %s' % (m['slug'], hits)
            continue
        assert MC.post_cities(m) == [m['region']], '%s: city 가 글이 다루는 시 하나(%s)가 아니다: %s' % (
            m['slug'], m['region'], MC.post_cities(m))
        hits = [c for c, got in sel.items() if m['slug'] in got and not MC.is_gu_chip(c)]
        assert hits == [m['region']], '%s 를 가리키는 시 칩이 %s' % (m['slug'], hits)
        # 앞말 붙은 시('경기 광주')의 칩 글자는 앞말을 뗀 '광주시'다 — 경기 줄 안에 서므로 광주광역시와 섞이지 않는다.
        assert labels[m['region']] == MC.whole_label(m['region']), '%s 칩 글자가 %r' % (m['region'], labels[m['region']])
        gu = [c for c, got in sel.items() if m['slug'] in got and MC.is_gu_chip(c)]
        assert gu == [], '%s 를 구 칩 %s 가 가리킨다' % (m['slug'], gu)
    assert _order_problems(metas) == []


# ── 픽스처 ─────────────────────────────────────────────────────────────────
def test_old_daegu_frontmatter_is_caught():
    """검사기가 결함을 잡는다 — 옛 대구 앞머리(구 셋)는 같은 한 편을 가리키는 구 칩 셋과 '구 칩 → 시 전체 편'으로 걸린다."""
    bad = _problems([OLD_DAEGU, _post('suwon-2027-moveins', '수원', ['수원'])])
    assert any('칩이 3개' in b for b in bad), bad
    assert any('구 칩' in b and 'daegu-2027-moveins' in b for b in bad), bad


def test_district_post_gets_its_own_chip_and_city_chip_shows_the_whole_post():
    """대구 전체 편(city: 대구)과 구만 다룬 글(city: 대구 수성구)이 함께 있으면: '대구' 칩이 서고 전체 편을 보여 주며,
    '대구 수성구' 칩은 그 구 글만 가리킨다. 구 글이 없으면 구 칩은 서지 않는다.
    옛 앞머리(구 셋) + 구 글이면 '대구 수성구' 칩이 시 전체 편까지 가리켜 실패로 잡힌다."""
    whole = _post('daegu-2027-moveins', '대구', ['대구'])
    gu = _post('daegu-suseong-2027-moveins', '대구', ['대구 수성구'])
    sel = _selected([whole, gu])
    assert set(sel) == {'대구', '대구 수성구'}, sel
    assert 'daegu-2027-moveins' in sel['대구']
    assert sel['대구 수성구'] == frozenset({'daegu-suseong-2027-moveins'})
    assert _problems([whole, gu]) == []
    assert set(_selected([whole])) == {'대구'}, '구 글이 없는데 구 칩이 섰다'
    bad = _problems([OLD_DAEGU, gu])
    assert any("구 칩 '대구 수성구'" in b and 'daegu-2027-moveins' in b for b in bad), bad


def test_whole_city_chip_comes_first_and_reads_si():
    """도시 전체 편 칩은 그 시의 맨 앞에 '대구시'·'세종시'·'수원시'로 서고, 같은 시의 구 칩('수성구')이 바로 뒤에 붙는다.
    도시 전체 편이 없는 시 칩(역세권 글의 '화성 동탄구', 구 칩이 둘 이상이라 세운 '고양')은 이름 그대로다.

    픽스처: 대구 전체 편에 구만 다룬 글 둘(수성구·달서구)이 생긴 앞날의 모습, 세종 편, 수원 편과 수원 영통구 단지 글,
    화성 동탄구 역세권 글, 고양 구 글 둘.
    """
    metas = [_post('daegu-2027-moveins', '대구', ['대구']),
             _post('daegu-suseong-2027-moveins', '대구', ['대구 수성구']),
             _post('daegu-dalseo-2027-moveins', '대구', ['대구 달서구']),
             _post('sejong-2027-moveins', '세종', ['세종']),
             _post('suwon-2027-moveins', '수원', ['수원']),
             _post('yeongtong-danji', '수원', ['수원 영통구'], 'danji'),
             _post('dongtan-gtx', '화성', ['화성 동탄구'], 'gtx'),
             _post('ilsan-a', '고양', ['고양 일산동구'], 'gtx'),
             _post('ilsan-b', '고양', ['고양 일산서구'], 'gtx')]
    rows = dict(_rows(metas))
    assert rows['대구'] == [('대구', '대구시'), ('대구 달서구', '달서구'), ('대구 수성구', '수성구')], rows['대구']
    assert rows['세종'] == [('세종', '세종시')]
    assert rows['경기'] == [('고양', '고양'), ('고양 일산동구', '일산동구'), ('고양 일산서구', '일산서구'),
                            ('수원', '수원시'), ('수원 영통구', '영통구'), ('화성 동탄구', '화성 동탄구')], rows['경기']
    assert _problems(metas) == [] and _order_problems(metas) == []


def test_county_chip_says_gun_and_name_table_errors_stop_the_build(monkeypatch):
    """군 도시 전체 편 칩은 '무안군'이다 — 예전엔 늘 '시'를 붙여 허브에 '무안시'처럼 없는 행정 단위가 섰다(2026-12-06 코드 리뷰 3차).
    시·군은 수집기가 고른 KOSIS 인구 행 이름(city_moveins.json 의 unit)으로 가르고, 자료가 없으면 '시'다.
    이름표를 못 읽으면 앞말 붙은 시 판정이 False 로 삼키지 않고 멈춘다(삼키면 '경기 광주'가 조용히 구 칩이 됐다).

    변이(실제로 확인): whole_label 의 '(units.get(c) or \'시\')' 를 '\'시\'' 로 되돌리면, prefixed_city 에 옛 try/except 를 두르면
    빨개진다.
    """
    import pytest
    import make_city_moveins as MCM
    assert MC.whole_label('무안', {'무안': '군'}) == '무안군'
    assert MC.whole_label('경기 광주', {'경기 광주': '시'}) == '광주시'
    assert MC.whole_label('수원', {}) == '수원시'

    def boom(c, names=None):
        raise RuntimeError('이름표 없음')
    monkeypatch.setattr(MCM, 'collectable', boom)
    MC.prefixed_city.cache_clear()   # 이름마다 답을 기억하므로(코드 리뷰 7차) 바꾼 판정을 보게 비운다
    with pytest.raises(RuntimeError):
        MC.prefixed_city('경기 광주')
    monkeypatch.undo()
    MC.prefixed_city.cache_clear()


def test_prefixed_city_chip_sorts_by_its_shown_name():
    """앞말 붙은 시('경기 광주', 화면 글자 '광주시')는 보이는 이름으로 줄 선다 — 광명 다음, 구리 앞. 숨은 앞말 '경기'로 세우면
    경기 줄 맨 앞(고양 앞)에 섰다(2026-12-06 코드 리뷰 8차). 픽스처: 경기 도시 편 네 편(고양·경기 광주·광명·구리), 실제 이름표.

    변이(실제로 확인): city_groups 의 정렬 열쇠를 옛 city_head 로 되돌리면 빨개진다.
    """
    MC.prefixed_city.cache_clear()
    metas = [_post('a', '고양', ['고양']), _post('b', '경기 광주', ['경기 광주']), _post('c', '광명', ['광명']),
             _post('d', '구리', ['구리'])]
    rows = dict(MC.city_groups(metas))
    assert rows['경기'] == ['고양', '광명', '경기 광주', '구리'], rows['경기']


def test_prefixed_city_shows_its_short_name_beside_the_sido_tag():
    """비교표·가까운 도시처럼 시도 꼬리표가 바로 옆에 붙는 자리는 앞말 붙은 시를 '광주'로 적는다 — '경기 광주 경기'로 겹치고 허브 칩
    ('광주시')과도 갈렸다(2026-12-06 코드 리뷰 12차). 거르는 값·글 제목에서 이름 떼기는 원래 이름 그대로다. 픽스처는 실제 이름표다.

    변이(실제로 확인): 비교표 행의 'name': shown_name(r['name']) 을 r['name'] 으로 되돌리면 빨개진다.
    """
    MC.prefixed_city.cache_clear()
    assert MC.shown_name('경기 광주') == '광주' and MC.shown_name('수원') == '수원' and MC.shown_name('부천 원미구') == '부천 원미구'
    src = open(MC.__file__, encoding='utf-8').read()
    assert "'name': shown_name(r['name']), 'href': r['href'], 'sub': _first_year_text(r), 'tail': CB.tail_of(r['title'], r['name'])," in src
    assert "near = [{'name': r['name'], 'href'" in src, '가까운 도시 줄은 시도 꼬리표가 없어 이름 그대로다(20차)'


def test_prefixed_city_chip_without_whole_post_drops_the_prefix():
    """시 전체 편이 없는 앞말 붙은 시의 칩도 앞말을 뗀다 — 경기 줄 안에 '경기 광주'로 시도 이름이 겹쳤다(2026-12-07 코드 리뷰
    16차). 시 전체 편이 없는 다른 시('고양')처럼 맨이름이다. 픽스처는 실제 이름표다.

    변이(실제로 확인): _chip_label 의 앞말 갈래를 'return c' 로 되돌리면 빨개진다.
    """
    MC.prefixed_city.cache_clear()
    assert MC._chip_label('경기 광주', {'경기 광주', '고양'}) == '광주'
    assert MC._chip_label('고양', {'경기 광주', '고양'}) == '고양'


def test_zone_report_cards_drop_the_prefix_but_hub_cards_keep_it():
    """시도 리포트의 '이 지역 글' 카드는 앞말을 뗀 이름이고(경기 리포트에 '경기 광주'가 겹쳤다), 허브 카드는 여러 시도가 섞여 앞말을
    둔다. 거르는 값(data-city)은 둘 다 이름 그대로다(2026-12-07 코드 리뷰 17차). 픽스처는 실제 이름표다.

    변이(실제로 확인): zone_posts_html 의 in_zone=True 를 지우면 빨개진다.
    """
    MC.prefixed_city.cache_clear()
    meta = {'section': 'city', 'slug': 'x', 'city': ['경기 광주'], 'title': 't', 'date': '2026-12-01', 'updated': '2026-12-01',
            'hook': 'h', 'topic': 'movein'}
    old_card = MC.card
    seen = {}
    try:
        def spy(m, in_zone=False):
            seen['in_zone'] = in_zone
            return old_card(m, in_zone)
        MC.card = spy
        MC.zone_posts_html([meta])
    finally:
        MC.card = old_card
    assert seen.get('in_zone') is True
    z, h = MC.card(meta, True), MC.card(meta)
    assert '<span class="kc-chip">광주</span>' in z and '<span class="kc-chip">경기 광주</span>' in h
    assert 'data-city="경기 광주"' in z and 'data-city="경기 광주"' in h


def test_city_units_follow_the_root_and_the_file():
    """도시 단위 표는 부른 root 의 파일을 읽고, 파일이 바뀌면 다시 읽는다 — 처음 한 번만 저장소 것을 읽어 두면 다른 root·다시 쓴
    파일에서 군이 '…시'로 섰다(2026-12-07 코드 리뷰 20차). 픽스처: 임시 root 에 무안 '군' 하나, 고친 뒤 '시'.

    변이(실제로 확인): _city_units 의 열쇠를 경로만으로(수정 시각 없이) 되돌리면 빨개진다.
    """
    import json, os, tempfile, time
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, 'tools', 'data'))
    p = os.path.join(d, 'tools', 'data', 'city_moveins.json')
    json.dump({'cities': {'무안': {'unit': '군'}}}, open(p, 'w', encoding='utf-8'))
    assert MC._city_units(d) == {'무안': '군'}
    json.dump({'cities': {'무안': {'unit': '시'}}}, open(p, 'w', encoding='utf-8'))
    t = time.time() + 5
    os.utime(p, (t, t))
    assert MC._city_units(d) == {'무안': '시'}


def test_chip_labels_can_take_the_units_of_the_data_being_built():
    """칩 글자의 시·군은 넘겨받은 자료(units)로 정할 수 있다 — 늘 저장소 파일만 읽어 다른 root·자료로 구우면 그 자료와 어긋났다
    (2026-12-07 코드 리뷰 24차). 픽스처: 칠곡을 '군'으로 적은 자료.

    변이(실제로 확인): _chip_label 이 units 를 whole_label 에 넘기지 않으면 빨개진다.
    """
    assert MC._chip_label('칠곡', {'칠곡'}, frozenset({'칠곡'}), {'칠곡': '군'}) == '칠곡군'
    assert MC._chip_label('칠곡', {'칠곡'}, frozenset({'칠곡'}), {'칠곡': '시'}) == '칠곡시'


def test_prefixed_city_answer_follows_the_home_name_table(monkeypatch):
    """앞말 붙은 시 판정의 기억은 홈 소스(이름표 SGG_QNAME)가 바뀌면 새로 시작한다 — 프로세스 내내 첫 답을 써 이름표를 고친
    뒤에도 옛 칩이 섰다(2026-12-08 코드 리뷰 29차). 픽스처: 수집기 판정과 홈 소스 수정 시각을 바꿔 넣는다.

    변이(실제로 확인): prefixed_city 가 _home_stamp() 대신 고정값을 넘기면 빨개진다.
    """
    import make_city_moveins as MCM
    MC.prefixed_city.cache_clear()
    monkeypatch.setattr(MC, '_home_stamp', lambda: ('v1',))
    monkeypatch.setattr(MCM, 'collectable', lambda c, names=None: True)
    assert MC.prefixed_city('경기 광주')
    monkeypatch.setattr(MCM, 'collectable', lambda c, names=None: False)
    assert MC.prefixed_city('경기 광주'), '같은 이름표면 기억한 답'
    monkeypatch.setattr(MC, '_home_stamp', lambda: ('v2',))
    assert not MC.prefixed_city('경기 광주'), '이름표가 바뀌면 다시 묻는다'
    monkeypatch.undo()
    MC.prefixed_city.cache_clear()
