# -*- coding: utf-8 -*-
"""지역·글 찾기(find.js·/reports/find.json, 2026-12-01 대표 요청 — 참고 사이트 두 곳 검토).

재현하는 실제 상태(2026-11-30 라이브): 시도 16곳·시군구 180여 곳·글 110편이 있는데 이름으로 찾는 길이 없었다. 글로 들어온 방문자가 자기
동네를 보려면 탭 → 시도 → 표까지 내려가야 했다.

시험은 배치·CI 처럼 생성기를 먼저 돌린 저장소에서 돈다(색인과 생성 페이지를 새 생성기가 구운 것으로 본다).
"""
import io
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import _js as J  # noqa: E402
import adv_io as AIO  # noqa: E402
import make_content_pages as CP  # noqa: E402
import make_sido_pages as SP  # noqa: E402
import make_weekly_page as MW  # noqa: E402
import sido_zones as SZ  # noqa: E402
import site_nav as N  # noqa: E402
import weekly_moves as WM  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
SKIP = ('drafts', 'logs', 'node_modules', 'templates')      # templates = 주간 페이지 뼈대(배포하지 않는 원본 — 탭바는 put_nav 가 갈아 끼운다)


def _read(*p):
    return io.open(os.path.join(ROOT, *p), encoding='utf-8').read()


def _pages():
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if not x.startswith('.') and x not in SKIP]
        for f in files:
            if f.endswith('.html'):
                yield os.path.relpath(os.path.join(d, f), ROOT).replace(os.sep, '/')


def test_every_tabbar_page_loads_the_finder_once():
    """탭바가 있는 모든 페이지가 지금 find.js 의 태그(해시 주소)를 탭바 바로 뒤에 한 번 싣는다 — 생성 페이지는 bottomnav() 로, 손 페이지는 손으로.
    find.js 를 고치면 해시가 바뀌어 손 페이지에서 빨개진다(고칠 곳을 알려 준다).
    변이(각각 확인): about/index.html 의 태그를 지우면, 태그의 v 를 옛 값으로 두면, bottomnav() 에서 find_tag 를 빼면 빨개진다."""
    bad, seen = [], 0
    for rel in _pages():
        s = _read(rel)
        navs = re.findall(r'<nav class="bottomnav">.*?</nav>(\s*<script src="/find\.js[^>]*></script>)?', s, re.S)
        if not navs:
            continue
        seen += 1
        if len(re.findall(r'/find\.js', s)) != 1 or navs[0].strip() != N.find_tag():
            bad.append(rel)
    assert seen > 20 and not bad, '찾기 태그(%s)가 없거나 낡은 페이지: %s' % (N.find_tag(), bad[:12])


def test_weekly_rebake_does_not_stack_the_tag():
    """/weekly/ 는 탭바를 갈아 끼우는 페이지라, 이미 태그가 붙은 판을 다시 구워도 태그가 하나다. 변이(확인): _NAV_BLOCK 의 태그 꼬리를 빼면 빨개진다."""
    page = _read('weekly', 'index.html')
    assert page.count('/find.js') == 1
    W, Q = MW.load()
    assert MW.render(page, W, Q).count('/find.js') == 1


def test_index_says_what_the_other_pages_say():
    """색인의 시도 판정·시군구 값·글 목록은 다른 화면과 같은 정본의 글자다: 시도는 DISPLAY_ORDER 와 판정 이름, 시군구는 이름표 전부와 이번 주
    매매(pv2), 글은 실제로 구워진 글만(건너뛴 글로 가는 줄이 없다).
    변이(각각 확인): find_index 의 p 를 원고 전체로 바꾸면(건너뛴 글) 글 단정, pv2 대신 '%.1f' 로 적으면 값 단정, z 를 ORDER 로 바꾸면 순서 단정이
          빨개진다."""
    fp = os.path.join(ROOT, 'reports', 'find.json')
    if not os.path.isfile(fp):
        pytest.skip('색인이 없다 — 생성기를 먼저 돌린다(CI 에서는 건너뜀도 실패)')
    j = json.loads(io.open(fp, encoding='utf-8').read())
    adv, names = AIO.load_adv(os.path.join(ROOT, 'data.js')), MW.sgg_names()
    zs = {z['z']: z for z in adv['sido']['zones']}
    assert [x[0] for x in j['z']] == [SZ.disp(n) for n in SZ.DISPLAY_ORDER if n in zs]
    assert all(x[2] == SZ.GRADE_LABS[zs[SZ.key_of(x[0])]['grade']] for x in j['z'])
    S = adv['weekly']['sgg']
    val = dict(zip(S['codes'], S['rows'][-1]['ma']))
    assert len(j['s']) == len(names)
    for nm, c, z, v in j['s']:
        assert names[c] == nm and z == SZ.disp(WM.sgg_zone(c))
        assert v == ('' if val.get(c) is None else MW.pv2(val[c]).replace('-', '−') + '%'), (nm, v)
    assert j['w'] == SZ.day_text(S['rows'][-1]['p'])
    urls = [x[1] for x in j['p']]
    assert len(urls) == len(set(urls)) > 20
    for x in j['p']:
        page = os.path.join(ROOT, *x[1].strip('/').split('/'), 'index.html')
        assert os.path.isfile(page), '없는 글로 가는 줄: %s' % x[1]
    hub = _read('reports', 'index.html')
    assert set(re.findall(r'<a class="kcard" href="([^"]+)"', hub)) == set(urls), '허브의 글 목록과 다르다'


def test_index_failure_keeps_the_last_one_and_does_not_stop_publishing(tmp_path, monkeypatch):
    """색인을 못 만들면(자료 파일이 깨졌다) 지난 판을 두고 False — 글 발행은 이어진다. 변이(확인): write_find 의 except 를 지우면 빨개진다."""
    (tmp_path / 'reports').mkdir()
    (tmp_path / 'reports' / 'find.json').write_text('지난 판', encoding='utf-8')
    (tmp_path / 'data.js').write_text('깨진 파일', encoding='utf-8')
    warned = []
    monkeypatch.setattr(CP, '_warn', warned.append)
    assert CP.write_find([], root=str(tmp_path)) is False
    assert (tmp_path / 'reports' / 'find.json').read_text(encoding='utf-8') == '지난 판' and warned


def test_index_is_written_under_the_root_of_the_call(tmp_path, monkeypatch):
    """쓰는 자리는 부른 때의 ROOT 다 — ROOT 를 임시 폴더로 바꾼 시험(test_content_robust 등)이 저장소의 색인을 덮지 않는다.
    변이(확인): 인자 기본값을 root=ROOT 로 되돌리면 저장소 색인이 덮여 빨개진다(2026-12-01 에 실제로 글 2편짜리 색인이 남았다).
    픽스처: 저장소 data.js 사본이 있는 임시 ROOT, 글 0편."""
    fp = os.path.join(ROOT, 'reports', 'find.json')
    before = io.open(fp, encoding='utf-8').read() if os.path.isfile(fp) else None
    (tmp_path / 'data.js').write_text(_read('data.js'), encoding='utf-8')
    monkeypatch.setattr(CP, 'ROOT', str(tmp_path))
    try:
        assert CP.write_find([]) is True
        got = json.loads((tmp_path / 'reports' / 'find.json').read_text(encoding='utf-8'))
        assert got['p'] == [] and len(got['z']) > 10 and len(got['s']) > 100
        assert (io.open(fp, encoding='utf-8').read() if os.path.isfile(fp) else None) == before, '저장소의 색인을 덮었다'
    finally:
        if before is not None and io.open(fp, encoding='utf-8').read() != before:
            io.open(fp, 'w', encoding='utf-8', newline='\n').write(before)


def test_hub_boxes_are_one_text_and_one_style():
    """지역 허브·콘텐츠 허브 머리의 찾기 상자는 같은 글자·같은 모양이다. 변이(확인): app.css 의 .findbox 규칙을 고치면 빨개진다."""
    for p in (('zone', 'index.html'), ('reports', 'index.html')):
        assert _read(*p).count(CP.FIND_BOX) == 1, p
    assert CP.FIND_BOX_CSS in _read('app.css') and CP.FIND_BOX_CSS in _read('reports', 'index.html')
    assert SP.find_box() == CP.FIND_BOX and 'data-find' in CP.FIND_BOX


def _match_js():
    s = _read('find.js')
    a, b = s.index('  function norm(s)'), s.index('  /* 맞은 글자만')
    return s[a:b]


def test_matching_finds_by_word_by_initials_and_by_every_word():
    """찾기 규칙: 띄어쓰기·가운뎃점을 무시하고, 앞에서 맞은 것을 먼저, 초성만 쓰면 초성끼리, 낱말이 여럿이면 모두 든 것만.
    변이(각각 확인): score 가 하나만 맞아도 더하면 셋째, cho 를 norm 으로 바꾸면 둘째, pick 의 정렬을 빼면 첫째 단정이 빨개진다."""
    js = _match_js() + '''
var L=['서울 강서구','부산 강서구','강릉','용인 기흥구','시흥','광주·전남'];
var f=function(q){ return pick(L,q.split(/\\s+/),function(x){return x},9); };
process.stdout.write(JSON.stringify([f('강'),f('ㅅㅎ'),f('부산 강서'),f('광주전남'),f('없는곳'),f('기흥구')]));'''
    got = J.node(js)
    assert got[0][0] == '강릉' and set(got[0]) == {'강릉', '서울 강서구', '부산 강서구'}
    assert got[1] == ['시흥'] and got[2] == ['부산 강서구'] and got[3] == ['광주·전남'] and got[4] == [] and got[5] == ['용인 기흥구']


def test_finder_sends_and_stores_nothing():
    """찾은 말을 보내지도 저장하지도 않는다(개인정보처리방침의 전송 목록·저장 목록에 새 줄이 없다). 색인의 글자는 HTML 로 읽지 않는다.
    개인정보처리방침 #ga-auto 의 '찾는 말은 … 보내거나 저장하지 않습니다 · 주소에 남기지 않습니다'가 이 시험에 기댄다(form 을 쓰면 향상된 측정의 양식
    이벤트가 모인다). 변이(확인): find.js 에 gtag(…) 를 쓰거나, 색인 주소에 '?q=' 를 붙이거나, 결과 줄을 innerHTML 로 넣으면 빨개진다."""
    s = re.sub(r'/\*.*?\*/', '', _read('find.js'), flags=re.S)
    for w in ('gtag', 'track(', 'localStorage', 'sessionStorage', 'document.cookie', 'sendBeacon', 'pushState', 'replaceState', 'location.', '<form'):
        assert w not in s, w
    assert re.findall(r'fetch\(([^)]*)\)', s) == ["'/reports/find.json'"], '찾은 말을 주소에 실어 보낸다'
    assert re.findall(r'(\w+)\.innerHTML=', s) == ['h', 'b'], '아이콘(고정 글자) 말고 innerHTML 을 쓴다'
    assert 'innerHTML=MAG' in s


def test_service_worker_asks_the_network_for_the_index_first():
    """색인은 네트워크 먼저(오프라인이면 캐시) — cache-first 면 방금 나간 글이 다음 방문에야 찾아진다. 변이(확인): sw.js 의 조건에서 빼면 빨개진다."""
    sw = _read('sw.js')
    block = sw[sw.index("if (url.pathname === '/data.js'"):]
    assert "/reports/find.json" in block[:block.index('networkFirst(req)')]
