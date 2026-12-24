# -*- coding: utf-8 -*-
"""단지 글의 위치 그림(tools/make_place_maps.py · content_blocks.map_html) — 2026-12-02.

재현하는 실제 상태: 다른 서비스의 지도 화면을 걷은 뒤(2026-12-01) 단지 글에 위치를 보여 줄 그림이 없었다. 우리가 OpenStreetMap 자료로 그린 그림에
SVG 글자를 넣으면 휴대폰 폭에서 7~10px 로 줄어 읽히지 않았고, 구일역 옆 차량기지가 그림 한쪽을 까맣게 덮었다.

픽스처: 합성 자료(작은 동네 하나)와 저장소의 실제 그림·원고·스펙.
"""
import glob
import html
import io
import json
import os
import re
import sys

import pytest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'tests'))

import _css as C                   # noqa: E402
import content_blocks as CB        # noqa: E402
import content_check as CK         # noqa: E402
import content_md as CM            # noqa: E402
import make_content_pages as MC    # noqa: E402
import make_place_maps as M        # noqa: E402

FILES = sorted(glob.glob(os.path.join(ROOT, 'content', '*', 'img', '*-place.svg')))


def _svg(labels, bar=(0.25, 200, 'r')):
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 430"><metadata>%s</metadata></svg>' % html.escape(
        json.dumps({'labels': labels, 'bar': list(bar)}, ensure_ascii=False), quote=False)


OWN = {'k': 'own', 'x': 0.5, 'y': 0.5, 't': '가&나아파트'}
ST = {'k': 'st', 't': '대치역', 'no': '3', 'x': 0.3, 'y': 0.8, 'side': 'l'}


def test_labels_are_page_text_over_a_wordless_picture():
    """이름표는 그림 위의 HTML 글자이고 읽는 장치에는 그림의 대체 글로 한 번만 말한다. OpenStreetMap 표기와 링크를 밑에 달고 확대 링크는 달지 않는다.

    변이(실제로 확인): map_html 의 OSM_URL 링크를 빼면, aria-hidden 을 빼면, html.escape 를 빼면(이름의 '&'), 대체 글에 이름을 넣지 않으면 빨개진다.
    """
    h = CB.map_html(_svg([OWN, ST, {'k': 'sc', 't': '대곡초', 'x': 0.4, 'y': 0.9, 'side': 'r'}]), '/content/danji/img/a-place.svg', '가&나아파트 위치', '')
    assert '<img src="/content/danji/img/a-place.svg" alt="가&amp;나아파트 위치: 대치역, 대곡초" width="640" height="430" loading="lazy">' in h
    assert '<div class="mp-lab" aria-hidden="true">' in h and '<b class="mp-own" style="left:50.00%;top:50.00%">가&amp;나아파트</b>' in h
    assert '<i class="mp-st" style="left:30.00%;top:80.00%">3</i><span class="mp-tx ml" style="left:30.00%;top:80.00%">대치역</span>' in h
    assert '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap 기여자</a>' in h and 'cimg' not in h
    assert '<span class="mp-k" style="width:25.00%">200m</span>' in h
    h = CB.map_html(_svg([OWN, dict(ST, no='4·7')], bar=(0.25, 200, 'l')), 's', 'a', '')
    assert '<span class="mp-k mp-kl" style="width:25.00%">200m</span>' in h and '<i class="mp-st mp-w"' in h and '<span class="mp-tx ml mp-far"' in h


def test_walking_minutes_come_from_the_post_itself():
    """걸어서 몇 분인지는 그 글의 표에서 읽는다(원고가 정본) — 출입구 이름이 끼어도 읽고, 다른 역의 시간이나 없는 시간을 붙이지 않는다.

    변이(실제로 확인): walk_min 의 '(?:\\s[가-힣]+)?' 를 빼면 동문이, 이름 앞을 안 묶으면 다른 역이, 학교 갈래를 빼면(학교에도 붙임) 빨개진다.
    """
    text = '가까운 역 3호선 대치역 도보 4~10분 학여울역 동문 도보 7분 배정초 대곡초 도보 3분'
    assert CB.walk_min(text, '대치역') == '도보 4~10분' and CB.walk_min(text, '학여울역') == '도보 7분' and CB.walk_min(text, '도곡역') == ''
    assert CB.walk_min('한티역에서 도보 3분', '한티역') == ''                       # '…역 도보 N분' 꼴만 읽는다
    h = CB.map_html(_svg([OWN, ST, {'k': 'sc', 't': '대곡초', 'x': 0.4, 'y': 0.9, 'side': 'r'},
                          {'k': 'out', 't': '방학역', 'x': 0.98, 'y': 0.1, 'side': 'l', 'deg': -29}]), 's', 'a', text + ' 1호선 방학역 도보 24~32분')
    assert '대치역<small>도보 4~10분</small>' in h and '방학역<small>도보 24~32분</small>' in h and '대곡초</span>' in h
    assert '<i class="mp-go" style="left:98.00%;top:10.00%;--deg:-29deg">→</i>' in h


@pytest.mark.parametrize('svg', ['', '<svg></svg>', '<svg><metadata>{깨짐</metadata></svg>', '<svg><metadata>{"labels":[],"bar":[1,2]}</metadata></svg>',
                                 '<svg><metadata>[1]</metadata></svg>'])
def test_a_broken_picture_falls_back_to_a_plain_figure(svg, tmp_path, monkeypatch):
    """이름표 자료가 없거나 깨진 그림이면 예전 그림 꼴로 굽고 글을 멈추지 않는다.

    변이(실제로 확인): map_meta 의 except 를 빼면, content_img_src 의 'if got' 을 빼면 빨개진다.
    """
    assert CB.map_html(svg, 's', 'a', '') is None
    d = tmp_path / 'content' / 'danji' / 'img'
    d.mkdir(parents=True)
    (d / 'a-place.svg').write_text(svg, encoding='utf-8')
    monkeypatch.setattr(MC, 'ROOT', str(tmp_path))
    got = MC.content_img_src('<p><img src="img/a-place.svg" alt="위치" loading="lazy"></p>', 'danji')
    assert 'class="cfig"' in got and 'class="cimg"' in got and 'class="mp"' not in got
    assert 'class="cfig"' in MC.content_img_src('<p><img src="img/none-place.svg" alt="위치" loading="lazy"></p>', 'danji')


def test_generator_puts_labels_on_the_picture(tmp_path, monkeypatch):
    """글을 구울 때 위치 그림 줄은 이름표를 얹은 그림이 되고, 시간은 같은 글의 표에서 온다. 다른 그림은 그대로 확대 링크를 단다.

    변이(실제로 확인): content_img_src 의 -place.svg 갈래를 빼면 빨개진다.
    """
    d = tmp_path / 'content' / 'danji' / 'img'
    d.mkdir(parents=True)
    (d / 'a-place.svg').write_text(_svg([OWN, ST]), encoding='utf-8')
    monkeypatch.setattr(MC, 'ROOT', str(tmp_path))
    got = MC.content_img_src('<dl><dd>3호선 대치역 도보 4~10분</dd></dl><p><img src="img/a-place.svg" alt="가 위치" loading="lazy"></p>'
                             '<p><img src="img/a-trades.png" alt="거래" loading="lazy"></p>', 'danji')
    assert got.count('class="mp"') == 1 and '대치역<small>도보 4~10분</small>' in got and got.count('class="cimg"') == 1


# ── 그림 파일 ───────────────────────────────────────────────────────────────
def _meta(f):
    return CB.map_meta(io.open(f, encoding='utf-8').read())


def test_every_picture_is_wordless_light_and_used_once():
    """저장소의 위치 그림은 글자·스크립트·바깥 주소가 없고 가벼우며(40KB), 같은 이름의 원고가 정확히 한 번 싣고 스펙이 있다. 그림 없는 원고 줄도 없다.

    변이(실제로 확인): 그림에 <text> 를 넣으면, 원고에서 그림 줄을 지우면, 스펙에서 그 글을 빼면, 그림의 저작자 표기를 지우면 빨개진다.
    """
    specs = json.load(io.open(M.SPECS, encoding='utf-8'))['places']
    assert FILES
    used = {}
    for sec, slug, path in CM.posts(ROOT):
        for src in re.findall(r'\]\((img/[^)]*-place\.svg)\)', io.open(path, encoding='utf-8').read()):
            used.setdefault('content/%s/%s' % (sec, src), []).append(slug)
    for f in FILES:
        s = io.open(f, encoding='utf-8').read()
        rel = os.path.relpath(f, ROOT).replace(os.sep, '/')
        slug = os.path.basename(f)[:-len('-place.svg')]
        assert len(s.encode('utf-8')) < 40 * 1024, (rel, len(s))
        assert not re.search(r'<text|<script|<image|<foreignObject|href=|url\(', s), rel
        assert s.count('http') == 1 and 'viewBox="0 0 640 430"' in s and _meta(f) and '© OpenStreetMap' in s, rel      # 그림 파일만 열어도 저작자 표기가 있다
        assert used.pop(rel, None) == [slug], rel
        assert slug in specs and any(x['k'] == 'own' and x['t'] == specs[slug]['name'] for x in _meta(f)['labels']), rel
        for x in _meta(f)['labels']:
            assert 0 <= x['x'] <= 1 and 0 <= x['y'] <= 1 and (x['k'] == 'own' or x['side'] in 'rltb'), (rel, x)
    assert not used, used


def _boxes(meta, text):
    """휴대폰 폭에서 이름표가 차지하는 칸들 — [(이름, 종류, 칸)]. 표지(역 동그라미·학교 점)와 축척 막대도 칸이다."""
    z, hpx, out = M.PHONE, M.PHONE * M.H / M.W, []
    for x in meta['labels']:
        px, py = x['x'] * z, x['y'] * hpx
        if x['k'] in ('st', 'sc', 'out'):
            r = {'st': 10, 'sc': 6, 'out': 8}[x['k']]
            out.append((x['t'], 'mark', (px - r, py - r, px + r, py + r)))
        g = M.gap(x)
        if x['k'] == 'own':
            w = M.text_w(x['t'], 15)
            out.append((x['t'], 'own', (px - w / 2, py - 10, px + w / 2, py + 10)))
            continue
        small = CB.walk_min(text, x['t']) if x['k'] != 'sc' else ''
        w, h = max(M.text_w(x['t']), M.text_w(small)), 34 if small else 17
        out.append((x['t'], x['k'], {'r': (px + g, py - h / 2, px + g + w, py + h / 2), 'l': (px - g - w, py - h / 2, px - g, py + h / 2),
                                     't': (px - w / 2, py - 12 - h, px + w / 2, py - 12), 'b': (px - w / 2, py + 12, px + w / 2, py + 12 + h)}[x['side']]))
    bw, side = meta['bar'][0] * z, meta['bar'][2]
    out.append(('축척', 'bar', (z - 10 - bw, hpx - 28, z - 10, hpx - 8) if side == 'r' else (10, hpx - 28, 10 + bw, hpx - 8)))
    return out, hpx


@pytest.mark.parametrize('f', FILES, ids=[os.path.basename(f)[:-len('-place.svg')] for f in FILES])
def test_labels_do_not_collide_or_leave_the_frame_on_a_phone(f):
    """휴대폰 폭(331px)에서 이름표·표지·축척 막대가 서로 거의 겹치지 않고 이름표가 칸 밖으로 나가지 않는다(첫 그림에서 수지구청역 이름이 풍덕초
    점에 가리고, 산본역 동그라미가 축척 막대 위에 섰다).

    변이(실제로 확인): place_labels 의 side 고르기를 늘 'r' 로 바꿔 다시 그리면, 축척 막대 자리 고르기를 늘 'r' 로 바꿔 다시 그리면 빨개진다.
    """
    sec, slug = os.path.basename(os.path.dirname(os.path.dirname(f))), os.path.basename(f)[:-len('-place.svg')]
    text = io.open(os.path.join(ROOT, 'content', sec, slug + '.md'), encoding='utf-8').read()
    boxes, hpx = _boxes(_meta(f), text)
    for i, (n, k, b) in enumerate(boxes):
        if k not in ('own', 'mark', 'bar'):
            assert b[0] >= -6 and b[2] <= M.PHONE + 6 and b[1] >= -6 and b[3] <= hpx + 6, (slug, n, b)
        for m, _k, c in boxes[i + 1:]:
            if 'mark' in (k, _k) and n == m:
                continue                                                  # 자기 표지
            hit = max(0, min(b[2], c[2]) - max(b[0], c[0])) * max(0, min(b[3], c[3]) - max(b[1], c[1]))
            small = min((b[2] - b[0]) * (b[3] - b[1]), (c[2] - c[0]) * (c[3] - c[1]))
            assert hit <= 0.2 * small, (slug, n, m, round(hit / small, 2))


# ── 그리기 ──────────────────────────────────────────────────────────────────
def _way(pts, **tags):
    return {'type': 'way', 'id': 1, 'tags': tags, 'geometry': [{'lon': x, 'lat': y} for x, y in pts]}


def _box(x, y, d, **tags):
    return _way([(x, y), (x + d, y), (x + d, y + d), (x, y + d), (x, y)], **tags)


SPEC = {'sec': 'danji', 'name': '가나아파트', 'at': [37.5, 127.0], 'own': ['가나아파트'],
        'stations': [{'osm': '가까운', 't': '가까운역', 'no': '3'}, {'osm': '먼', 't': '먼역', 'no': '4'}], 'schools': [{'osm': '서울가나초등학교', 't': '가나초'}]}


def _els():
    return [_box(127.0, 37.5, 0.003, landuse='residential', name='가나아파트'), _box(127.006, 37.5, 0.002, landuse='residential', name='옆아파트'),
            _box(127.0005, 37.5005, 0.0006, building='apartments'), _box(127.0065, 37.5005, 0.0006, building='apartments'),
            _way([(126.98, 37.499), (127.02, 37.499)], highway='primary'), _way([(126.98, 37.5035), (127.02, 37.5035)], railway='subway'),
            _way([(127.001, 37.4995), (127.002, 37.4996), (127.003, 37.4995)], railway='rail', service='yard'),
            {'type': 'node', 'id': 2, 'lon': 127.005, 'lat': 37.5035, 'tags': {'railway': 'station', 'name': '가까운'}},
            {'type': 'node', 'id': 3, 'lon': 127.045, 'lat': 37.52, 'tags': {'railway': 'station', 'name': '먼'}},
            _box(127.0035, 37.498, 0.001, amenity='school', name='서울가나초등학교')]


def test_draw_keeps_near_things_and_points_at_far_ones():
    """단지·학교·가까운 역은 그림 안에 서고, 담으면 너무 넓어지는 역은 칸 끝의 화살표가 된다. 차량기지(service)와 남의 건물은 그리지 않는다.

    변이(실제로 확인): MAX_M 을 9000 으로 늘리면 먼 역이 안으로 들어와, service 거르기를 빼면 철길이 늘어, 건물의 단지 안 확인을 빼면 건물이 늘어 빨개진다.
    """
    s = M.draw('x', SPEC, _els())
    lab = {x['t']: x for x in CB.map_meta(s)['labels']}
    assert lab['가까운역']['k'] == 'st' and lab['가나초']['k'] == 'sc' and lab['먼역']['k'] == 'out'
    assert -90 < lab['먼역']['deg'] < 0 and lab['먼역']['x'] > 0.9          # 북동쪽 — 화면에서는 오른쪽 위
    assert 0.1 < lab['가나아파트']['x'] < 0.9
    assert 'stroke-width="2.5"' not in s and s.count('fill-opacity=".5"') == 1
    own_b = re.search(r'<path d="([^"]+)" fill="#16325c" fill-opacity="\.5"/>', s).group(1)
    assert own_b.count('M') == 1


def test_missing_names_stop_the_tool():
    """스펙의 이름이 자료에 없으면 조용히 빠뜨리지 않고 멈춘다(사람이 돌리는 도구라 그 자리에서 고친다).

    변이(실제로 확인): draw 의 SystemExit 셋 가운데 하나라도 빼면 빨개진다.
    """
    for k, v in (('own', ['없는아파트']), ('stations', [{'osm': '없는', 't': '없는역'}]), ('schools', [{'osm': '없는초등학교', 't': '없는초'}])):
        with pytest.raises(SystemExit):
            M.draw('x', dict(SPEC, **{k: v}), _els())


def test_geometry_helpers():
    """관계의 바깥 고리를 이어 붙이고, 칸 밖을 자르고, 보이지 않는 굴곡을 빼고, 짧은 글자로 적는다.

    변이(실제로 확인): rings 의 뒤집어 잇기([::-1])를 빼면, clip_poly 의 마지막 변을 빼면, thin 의 tol 을 0 으로 두면, crosses 를 늘 False 로 두면 빨개진다.
    """
    rel = {'type': 'relation', 'members': [{'type': 'way', 'role': 'outer', 'geometry': [{'lon': x, 'lat': y} for x, y in p]}
                                           for p in (((0, 0), (1, 0)), ((1, 1), (1, 0)), ((1, 1), (0, 0)))]}
    r = M.rings(rel)
    assert len(r) == 1 and r[0][0] == r[0][-1] and len(r[0]) == 4
    q = M.clip_poly([(-500, 100), (1200, 100), (1200, 900), (-500, 900)], m=0)
    assert min(p[0] for p in q) == 0 and max(p[0] for p in q) == M.W and max(p[1] for p in q) == M.H and min(p[1] for p in q) == 100
    assert M.thin([(0, 0), (5, 0.1), (10, 0)]) == [(0, 0), (10, 0)] and len(M.thin([(0, 0), (5, 9), (10, 0)])) == 3
    assert M.clip_line([(-900, 200), (1900, 200)]) and not M.clip_line([(-900, -900), (1900, -900)])
    assert M.d_of([(0, 0), (0.5, -0.5), (10, 10)]) == 'M0 0l.5-.5l9.5 10.5' and M.d_of([(1, 1), (1.1, 1.1)]) == ''
    assert abs(M.centroid([(0, 0), (2, 0), (2, 2), (0, 2)])[0] - 1) < 1e-9 and M.inside((1, 1), [(0, 0), (2, 0), (2, 2), (0, 2)])


def test_map_text_meets_the_floor():
    """그림 위 글자는 라벨 하한(13px) 이상이고 단지 이름은 그보다 크다.

    변이(실제로 확인): .mp-tx 를 12px 로 줄이면 빨개진다.
    """
    import site_nav as N
    css = MC.EXTRA_CSS
    for sel in ('.mp-own', '.mp-lab>.mp-st', '.mp-tx', '.mp-tx small', '.mp-k', '.mp-go'):
        px = [float(x) for _m, _s, b in C.find(css, sel) for x in re.findall(r'font-size:([\d.]+)px', b)]
        assert px and min(px) >= N.LABEL_PX, (sel, px)


def test_manuscript_check_accepts_the_picture():
    """원고 검사는 위치 그림(img/<slug>-place.svg)을 막지 않는다.

    변이(실제로 확인): content_md.LOCAL_IMG 의 확장자 목록에서 svg 를 빼면 빨개진다.
    """
    assert not CM.foreign_images('![가 위치](img/eunma-daechi-place.svg)') and CK


def test_full_text_has_no_picture_lines():
    """글 전문 모음(llms-full.txt)에는 그림 줄이 없다 — 원고 안 상대 주소(img/…)라 열리지 않는 줄이 스무 개 실려 있었다.

    변이(실제로 확인): build_full 의 그림 줄 빼기를 지우면 빨개진다.
    """
    import make_llms_txt as L
    full = L.build_full()
    if full is None:
        pytest.skip('원고가 없다')
    assert not re.findall(r'(?m)^!\[.*', full) and '## ' in full
