# -*- coding: utf-8 -*-
"""콘텐츠 섹션 생성기(백로그 50) — 원고 검사·자리표·구조화 데이터·배치 연결을 고정한다.

왜 이 시험이 있나. 이 생성기는 사람이 쓴 원고를 받아 페이지를 굽는다. 조용히 틀리는 길이 셋이다.
  ① 프런트매터가 빠진 채 페이지가 구워져 AI 가 날짜·저자 없는 글을 읽는다.
  ② 자리표가 안 채워진 채(혹은 빈 표로) 나가 `{{table:...}}` 가 그대로 보인다.
  ③ 숫자가 사이트 데이터와 달라진다 — 원고에 손으로 적은 옛 숫자가 남는다.
그래서 시험은 생성기를 실제로 돌려(임시 저장소) 결과 HTML 을 읽고, 데이터와 따로 대조한다.

픽스처: tmp_path 에 content/city/*.md 를 쓰고 저장소의 실제 data-*.json 을 그대로 읽는다(값은 배치마다
바뀌므로 **기대값을 박지 않고** 같은 데이터에서 따로 계산해 비교한다).
"""
import io
import json
import os
import re
import shutil
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import content_md as CM            # noqa: E402
import content_tables as CT        # noqa: E402
import home_src as HS              # noqa: E402  (홈 파일 위치의 정본 — 백로그 10)
import make_content_pages as MC    # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

FRONT = """---
title: 시험용 글 제목
summary: 시험이 쓰는 요약입니다. 마흔 자를 넘기도록 한 문단으로 적고, 답변 블록에 그대로 실립니다.
date: 2026-10-20
updated: 2026-10-27
section: city
region: 인천
tldr:
  - 첫째 줄 결론입니다
  - 둘째 줄 근거입니다
  - 셋째 줄 전망입니다
audience: 2027년 인천 전세 시점을 재는 실수요자
key:
  - label: 2027년 입주
    value: "{{v:moveins:인천:2027}}"
city:
  - 인천 연수구
topic: moveins
sources:
  - 국토교통부 주택건설실적통계(인허가·착공·준공)
faq:
  - q: 질문입니다
    a: 답변입니다
---

## 머리글

문단입니다.

{{table:moveins:인천:2027}}

주간 변동률은 {{v:weekly:인천}} 입니다.
"""


def _write(tmp_path, body=FRONT, slug='test-post', section='city'):
    d = tmp_path / 'content' / section
    d.mkdir(parents=True, exist_ok=True)
    (d / (slug + '.md')).write_text(body, encoding='utf-8')
    return str(tmp_path / 'content' / section / (slug + '.md'))


# ── ① 프런트매터 ────────────────────────────────────────────────────────────
def test_missing_front_matter_fields_fail(tmp_path):
    """필수 항목이 빠지면 ContentError 로 멈춘다 — 날짜·저자 없는 페이지를 굽지 않는다.

    무엇을 바꾸면 빨개지나: content_md.REQUIRED 에서 항목을 빼거나 validate 의 검사를 지우면.
    픽스처: 올바른 원고에서 한 줄씩 지운 판(실제 작성 세션이 흔히 빠뜨리는 모양).
    """
    for key in CM.REQUIRED:
        body = '\n'.join(l for l in FRONT.split('\n') if not l.startswith(key + ':'))
        p = _write(tmp_path, body, slug='miss-' + key)
        with pytest.raises(CM.ContentError) as e:
            CM.read(p)
        assert key in str(e.value), '%s 가 빠졌는데 다른 오류가 났다: %s' % (key, e.value)


def test_bad_values_fail(tmp_path):
    """형식이 어긋난 값(날짜, 섹션 불일치, 짧은 요약, 잘못된 slug)도 멈춘다."""
    cases = [
        ('date: 2026-10-20', 'date: 20261020', 'date'),
        ('section: city', 'section: gtx', 'section'),
        ('summary: 시험이 쓰는 요약입니다. 마흔 자를 넘기도록 한 문단으로 적고, 답변 블록에 그대로 실립니다.', 'summary: 짧다', 'summary'),
        ('updated: 2026-10-27', 'updated: 2026-10-01', 'updated'),
    ]
    for old, new, word in cases:
        p = _write(tmp_path, FRONT.replace(old, new), slug='bad-' + word)
        with pytest.raises(CM.ContentError) as e:
            CM.read(p)
        assert word in str(e.value)
    p = _write(tmp_path, FRONT, slug='Bad_Slug')
    with pytest.raises(CM.ContentError):
        CM.read(p)


# ── ② 자리표 ────────────────────────────────────────────────────────────────
def test_unknown_placeholder_fails():
    """모르는 자리표·없는 지역은 실패한다 — 빈 표나 `{{...}}` 를 내보내지 않는다.

    무엇을 바꾸면 빨개지나: content_tables.table 의 마지막 raise 를 지우고 빈 값을 돌려주면.
    """
    data = CT.load()
    for kind, args in (('mystery', ['인천']), ('moveins', ['없는도시']), ('stats', ['없는계열', '인천'])):
        with pytest.raises(CT.TableError):
            CT.table(data, kind, args)


def test_tables_match_the_site_data():
    """자리표 표의 숫자가 data-*.json 과 같다.

    무엇을 바꾸면 빨개지나: content_tables 가 다른 열·다른 기간을 읽거나 단위를 바꾸면.
    픽스처: 저장소의 실제 데이터. 기대값은 여기서 따로 계산한다(배치마다 값이 바뀌므로 박지 않는다).
    """
    data = CT.load()
    occ = data['occupancy']
    i = occ['regions'].index('인천')
    want = {r['p']: (r.get('v') or [])[i] for r in occ['rows'] if str(r['p']).startswith('2027')}
    head, body, _ = CT.table(data, 'moveins', ['인천', '2027'])
    got = {r[0]: int(r[1].replace(',', '')) for r in body if r[0] != '합계'}
    assert got == {p: int(round(v)) for p, v in want.items() if v is not None}, '분기별 입주물량이 데이터와 다르다'
    total = [r for r in body if r[0] == '합계'][0]
    assert int(total[1].replace(',', '')) == int(round(sum(v for v in want.values() if v is not None)))

    W = data['weekly']
    j = W['regions'].index('인천')
    last = W['rows'][-1]
    assert CT.value(data, 'weekly', ['인천']) == CT.pct(last['ma'][j]) + '%', '주간 값이 최신 주와 다르다'


def test_region_display_name_is_accepted():
    """화면 이름(광주·전남)으로 써도 내부 키로 찾는다 — 작성 세션이 화면에 보이는 이름을 쓴다."""
    import sido_zones as SZ
    data = CT.load()
    merged = [k for k, v in SZ.DISPLAY_NAME.items() if v]
    if not merged:
        pytest.skip('화면 이름이 다른 지역이 없다')
    key = merged[0]
    assert CT.region_key(data, SZ.DISPLAY_NAME[key]) == key


# ── ③ 페이지와 구조화 데이터 ────────────────────────────────────────────────
def _build_page(tmp_path):
    p = _write(tmp_path)
    meta, body = CM.read(p)
    data = CT.load()
    meta = CT.fill_meta(meta, data)            # main() 과 같은 순서 — 머리(key·tldr)의 자리표를 먼저 채운다
    page, lm = MC.build_page(meta, body, data)
    return meta, page, lm


def test_page_has_summary_dates_author_sources_and_no_placeholder(tmp_path):
    """요약·날짜·저자·출처·면책이 모두 페이지에 있고, 자리표는 하나도 남지 않는다."""
    meta, page, _ = _build_page(tmp_path)
    assert meta['summary'] in page, '요약이 설명 메타·JSON-LD 에서 빠졌다'
    assert 'class="ctldr"' in page and all(x in page for x in meta['tldr']), '3줄 요약이 없다'
    assert meta['audience'] in page and 'class="caud"' in page, "'이 글이 맞는 분' 이 없다"
    # 도시 글은 '한눈에' 그림이 핵심 숫자를 대신한다(그림에 있는 수는 상자로 되풀이하지 않는다 — test_content_blocks).
    assert 'class="one"' in page and meta['key']['value'].rstrip('세대') in page, '한눈에 그림에 핵심 숫자가 없다'
    assert 'class="csum"' not in page, '옛 결론 상자가 3줄 요약과 함께 두 번 나온다'
    assert meta['date'] in page and meta['updated'] in page, '작성일·갱신일이 없다'
    assert MC.AUTHOR in page and '/about/' in page, '저자 표기가 없다'
    assert '국토교통부 주택건설실적통계' in page, '출처 목록이 없다'
    assert '투자자문이 아닙니다' in page, '면책 한 줄이 없다'
    assert '{{' not in page, '자리표가 남았다'
    assert '<table>' in page, '자리표 표가 그려지지 않았다'


def test_json_ld_is_valid_and_dates_match(tmp_path):
    """JSON-LD 가 유효한 JSON 이고 dateModified 가 updated 와 같다. faq 가 있으면 FAQPage 가 나간다.

    무엇을 바꾸면 빨개지나: _ld 가 datePublished 를 dateModified 에 넣거나 FAQPage 를 빼면.
    """
    meta, page, _ = _build_page(tmp_path)
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    assert blocks, 'JSON-LD 가 없다'
    types = {}
    for b in blocks:
        d = json.loads(b)                      # 깨진 JSON 이면 여기서 실패한다
        for item in (d if isinstance(d, list) else [d]):
            types[item['@type']] = item
    assert {'Article', 'FAQPage', 'BreadcrumbList'} <= set(types), '빠진 구조화 데이터: %s' % sorted(types)
    art = types['Article']
    assert art['dateModified'] == meta['updated'] and art['datePublished'] == meta['date']
    assert art['headline'] == meta['title'] and art['description'] == meta['summary']
    qs = [q['name'] for q in types['FAQPage']['mainEntity']]
    assert qs == [f['q'] for f in meta['faq']], 'FAQ 질문이 원고와 다르다'


def test_markdown_subset_renders(tmp_path):
    """제목·목록·인용·링크·굵게·표가 HTML 로 나오고, 원고의 꺾쇠는 이스케이프된다."""
    body = FRONT + '\n### 소제목\n\n- 하나\n- 둘\n\n1. 첫째\n\n> 인용\n\n**굵게** 와 [링크](/faq/) 와 <script>알림</script>\n'
    p = _write(tmp_path, body, slug='md-post')
    meta, md = CM.read(p)
    page, _ = MC.build_page(meta, md, CT.load())
    for frag in ('<h3>소제목</h3>', '<ul><li>하나</li>', '<ol><li>첫째</li>', '<blockquote>',
                 '<b>굵게</b>', '<a href="/faq/">링크</a>'):
        assert frag in page, '%s 가 렌더되지 않았다' % frag
    assert '<script>알림</script>' not in page and '&lt;script&gt;' in page, '원고의 태그가 그대로 나갔다'


def test_section_index_lists_posts_newest_first(tmp_path):
    """섹션 목록이 최신순이고, 맨 위에 질문 칩(섹션 사이 건너뛰기)과 지역 칩이 있으며, 글은 결론 카드다(11-05 개편).

    무엇을 바꾸면 빨개지나: build_index 가 받은 순서를 뒤집거나, 칩을 빼거나(섹션 사이를 못 건너뛴다), 지역 칩을 빼면.
    빵부스러기는 '아공맵 › 콘텐츠 › <섹션>' 이어야 한다. 정렬 열쇠(card_order, 작성일 먼저)는 허브 시험이 실제 원고로 본다.
    픽스처: 작성일 순서(c·b·a)와 갱신일 순서(b·c·a)가 다른 글 셋.
    """
    metas = [{'section': 'city', 'slug': 'a', 'title': 'A', 'summary': '가' * 50, 'city': ['구미'],
              'date': '2026-10-01', 'updated': '2026-10-03'},
             {'section': 'city', 'slug': 'b', 'title': 'B', 'summary': '나' * 50,
              'date': '2026-10-02', 'updated': '2026-10-05'},
             {'section': 'city', 'slug': 'c', 'title': 'C', 'summary': '다' * 50,
              'date': '2026-10-03', 'updated': '2026-10-04'}]
    order = sorted(metas, key=lambda m: (m['date'], m['updated'], m['slug']), reverse=True)
    page, lastmod = MC.build_index('city', order)
    slugs = re.findall(r'<a class="kcard" href="/city/([^/]+)/"', page)
    assert slugs == [m['slug'] for m in order], '최신순이 아니다: %s' % slugs
    assert 'class="cityf"' in page, '섹션 목록에 지역 칩이 없다'
    assert lastmod == '2026-10-05'
    assert 'class="rchips"' in page and 'href="/%s/"' % MC.REPORTS_DIR in page, '카테고리 칩이 없다'
    assert '› <a href="/%s/">콘텐츠</a> ›' % MC.REPORTS_DIR in page, '빵부스러기에 콘텐츠가 없다'


def test_both_batches_run_the_generator_and_commit_the_sections():
    """두 배치가 생성기를 부르고 섹션 폴더를 커밋한다 — 구워도 배포되지 않는 일을 막는다.

    무엇을 바꾸면 빨개지나: yml/bat 에서 make_content_pages 줄을 지우거나 TARGETS 에서 섹션을 빼면.
    """
    yml = io.open(os.path.join(ROOT, '.github', 'workflows', 'update-cloud.yml'), encoding='utf-8').read()
    bat = io.open(os.path.join(ROOT, 'tools', 'run_weekly_update.bat'), encoding='utf-8').read()
    assert 'make_content_pages.py' in yml and 'make_content_pages.py' in bat, '배치가 생성기를 부르지 않는다'
    targets = re.search(r'TARGETS="([^"]*)"', yml).group(1).split()
    for sec in CM.SECTIONS:
        assert sec in targets, '클라우드 TARGETS 에 %s 가 없다' % sec
        assert re.search(r'(?<![\w/\\])%s(?![\w\-/\\.])' % sec, bat), '로컬 배치 커밋 목록에 %s 가 없다' % sec


def test_generated_pages_are_in_sitemap_and_llms():
    """**구워진** 글은 sitemap 과 llms.txt 에 들어 있다.

    ⚠️ 기준은 원고가 아니라 페이지다. 원고만 먼저 올라오고 생성기가 아직 안 돈 상태(작성 세션이 .md 를
       커밋한 직후)는 정상이다 — 그걸 빨간불로 만들면 데이터 배치의 pytest 게이트가 막힌다
       (2026-10-27 실제로 그랬다. 저장소 규칙: 생성물 대 원고 정합은 생성기 뒤에서만 본다).
    무엇을 바꾸면 빨개지나: 생성기가 sitemap 에 글을 안 넣거나, llms.txt 가 섹션 목록을 빠뜨리면.
    """
    built = [(sec, slug) for sec, slug, _ in CM.posts(ROOT)
             if os.path.exists(os.path.join(ROOT, sec, slug, 'index.html'))]
    if not built:
        pytest.skip('아직 구워진 콘텐츠 페이지가 없다')
    sm = io.open(os.path.join(ROOT, 'sitemap.xml'), encoding='utf-8').read()
    llms = io.open(os.path.join(ROOT, 'llms.txt'), encoding='utf-8').read()
    for sec, slug in built:
        assert '/%s/%s/' % (sec, slug) in sm, '%s/%s 가 sitemap 에 없다' % (sec, slug)
    # ⚠️ llms.txt 는 섹션마다 **최신 몇 편**만 싣는다(make_llms_txt.CONTENT_PER_SECTION — AI 가 읽는
    #    요약이라 길이를 묶었다). 그래서 '맨 앞 열 편'을 재면, 어느 섹션이 그 수를 넘는 날 빨개진다.
    #    2026-11-05 city 가 열한 편이 되자 가장 오래된 글이 목록에서 밀려나, 발행 게이트(런
    #    42021784296)와 데이터 배치 게이트가 그 때문에 막혔다. 재야 할 것은 '싣는 수'가 아니라
    #    '섹션이 빠지지 않았는가 · 최신 글이 빠지지 않았는가'다.
    have = set(built)
    newest = {}
    for sec, slug, path in CM.posts(ROOT):
        if (sec, slug) not in have:
            continue
        meta, _ = CM.read(path, sec, slug)
        key = (meta['updated'], meta['date'], slug)
        if sec not in newest or key > newest[sec][0]:
            newest[sec] = (key, slug)
    assert newest, '구워진 글의 섹션을 찾지 못했다'
    for sec, (_, slug) in sorted(newest.items()):
        assert '/%s/%s/' % (sec, slug) in llms, \
            '%s 섹션 최신 글(%s)이 llms.txt 에 없다 — 그 섹션이 빠졌거나 최신순이 아니다' % (sec, slug)


# ── ⑤ 홈 묶음·robots·수정일 (요청 2) ────────────────────────────────────────
def test_home_recent_block_is_scoped_to_its_markers(tmp_path):
    """홈 '최근 리포트'는 표식 구간 안만 바꾼다 — 홈은 손으로 관리하고 여러 세션이 같이 고치는 파일이다.

    무엇을 바꾸면 빨개지나: write_home_recent 가 표식 밖을 건드리거나(구간 밖 비교), 표식이 index.html 에서
    사라지면. 픽스처: 저장소 홈을 복사해 표식만 비운 판.
    """
    src = io.open(os.path.join(ROOT, HS.HOME), encoding='utf-8', newline='').read()
    assert src.count(MC.HOME_START) == 1 and src.count(MC.HOME_END) == 1, 'index.html 에 표식 쌍이 하나가 아니다'
    home = tmp_path / 'index.html'
    empty = re.sub(re.escape(MC.HOME_START) + r'.*?' + re.escape(MC.HOME_END),
                   MC.HOME_START + MC.HOME_END, src, flags=re.S)
    home.write_text(empty, encoding='utf-8', newline='')
    meta = CM.read(_write(tmp_path))[0]
    assert MC.write_home_recent([meta], root=str(tmp_path)) is True
    got = io.open(str(home), encoding='utf-8', newline='').read()   # 줄바꿈 변환 없이 — 구간 밖 비교가 흔들리지 않게
    assert '/city/%s/' % meta['slug'] in got and meta['title'] in got, '최근 리포트에 글이 없다'
    outside_before = re.sub(re.escape(MC.HOME_START) + r'.*?' + re.escape(MC.HOME_END), '@', empty, flags=re.S)
    outside_after = re.sub(re.escape(MC.HOME_START) + r'.*?' + re.escape(MC.HOME_END), '@', got, flags=re.S)
    assert outside_before == outside_after, '표식 밖을 바꿨다'


def test_robots_names_the_ai_crawlers_and_stays_open():
    """robots.txt 가 AI 검색·검색엔진 크롤러를 이름으로 허용하고, 전체 허용과 사이트맵 줄을 지킨다.

    무엇을 바꾸면 빨개지나: 크롤러 줄을 지우거나 Disallow 로 바꾸면(대표 결정 없이 막는 것을 막는다).
    CCBot(학습 말뭉치)도 목록에 있다 — 2026-10-27 대표가 전부 허용으로 결정했다.
    """
    r = io.open(os.path.join(ROOT, 'robots.txt'), encoding='utf-8').read()
    assert re.search(r'User-agent:\s*\*\s*\nAllow:\s*/', r), '전체 허용 줄이 없다'
    for bot in ('GPTBot', 'ChatGPT-User', 'OAI-SearchBot', 'PerplexityBot', 'ClaudeBot',
                'Google-Extended', 'CCBot', 'Googlebot', 'Bingbot', 'Yeti', 'Daum'):
        m = re.search(r'User-agent:\s*%s\s*\n(Allow|Disallow):\s*(\S+)' % re.escape(bot), r)
        assert m, '%s 줄이 없다' % bot
        assert m.group(1) == 'Allow' and m.group(2) == '/', '%s 를 막고 있다(대표 결정 사항)' % bot
    assert 'Disallow: /' not in r, '전체 차단 줄이 들어왔다'
    assert re.search(r'^Sitemap:\s*https://\S+/sitemap\.xml$', r, re.M), '사이트맵 줄이 없다'


def test_home_and_zone_show_the_modified_date_on_screen_and_in_json_ld():
    """홈·시도 리포트가 수정일을 화면과 JSON-LD 에 **같은 값**으로 싣는다(요청 2.4).

    무엇을 바꾸면 빨개지나: 화면 줄만 지우거나, 두 곳이 다른 날짜를 쓰게 되면.
    픽스처: 저장소에 구워져 있는 실제 홈과 시도 리포트 한 장.
    """
    home = io.open(os.path.join(ROOT, HS.HOME), encoding='utf-8').read()
    import sido_zones as SZ
    # 화면은 읽는 꼴(SZ.day_long — 시도 리포트 머리와 같은 꼴, 2026-11-12 SEO 점검), JSON-LD 는 ISO.
    m = re.search(r'<p class="hsum-u">페이지 수정 (\d{4})년 (\d{1,2})월 (\d{1,2})일</p>', home)
    assert m, '홈 화면에 페이지 수정일이 없다(읽는 꼴)'
    shown_home = '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))
    ld = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)]
    mods = {x.get('dateModified') for d in ld for x in (d if isinstance(d, list) else [d]) if x.get('dateModified')}
    assert shown_home in mods, '홈 화면 수정일(%s)이 JSON-LD(%s)와 다르다' % (shown_home, sorted(mods))

    z = [x for x in SZ.ORDER if os.path.exists(os.path.join(ROOT, 'zone', x, 'index.html'))][0]
    page = io.open(os.path.join(ROOT, 'zone', z, 'index.html'), encoding='utf-8').read()
    mz = re.search(r'페이지 수정 (\d{4})년 (\d{1,2})월 (\d{1,2})일', page)   # 읽는 꼴(SZ.day_long, 11-07 디자인 검수 reports-8)
    assert mz, '%s 리포트 화면에 페이지 수정일이 없다' % z
    shown = '%s-%02d-%02d' % (mz.group(1), int(mz.group(2)), int(mz.group(3)))
    art = [x for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
           for x in (lambda d: d if isinstance(d, list) else [d])(json.loads(b)) if x.get('@type') == 'Article']
    assert art and art[0]['dateModified'] == shown, '%s 화면 수정일이 JSON-LD 와 다르다' % z


def _posts_with_front_placeholder():
    """요약·FAQ 에 자리표를 쓰는 실제 원고 [(섹션, slug, meta)]."""
    out = []
    for sec, slug, path in CM.posts(ROOT):
        try:
            meta, _ = CM.read(path, sec, slug)
        except CM.ContentError:
            continue
        glued = (meta.get('summary') or '') + ' '.join(
            (f.get('q') or '') + (f.get('a') or '') for f in (meta.get('faq') or []))
        if CT.PH.search(glued):
            out.append((sec, slug, meta))
    return out


def test_front_matter_placeholders_are_filled_in_feed_and_llms():
    """요약·FAQ 의 자리표는 페이지뿐 아니라 feed·llms 에서도 채워진다.

    무엇을 바꾸면 빨개지나: make_feed.content_items 나 make_llms_txt.content_posts 에서 CT.fill_meta 를
    빼면. 2026-10-27 실제로 빠져 있어서 '{{v:moveins:…}}' 가 feed 19건·llms 9건에 그대로 실려 나갔다
    (구운 페이지에도 OG·JSON-LD·FAQ 까지 7곳씩 남았다).
    픽스처: 저장소의 실제 원고. 요약·FAQ 에 자리표를 쓰는 글이 없으면 검사할 것이 없으니 건너뛴다.
    """
    if not _posts_with_front_placeholder():
        pytest.skip('요약·FAQ 에 자리표를 쓰는 원고가 없다')
    import make_feed as MF
    import make_llms_txt as ML
    for it in MF.content_items():
        assert not CT.PH.search(it['title'] + it['desc']), 'feed 에 자리표가 남았다: %s' % it['guid']
    for sec, meta, body in ML.content_posts(ROOT):
        glued = meta['title'] + meta['summary'] + body
        assert not CT.PH.search(glued), 'llms 에 자리표가 남았다: %s/%s' % (sec, meta['slug'])


def test_published_files_carry_no_placeholder():
    """발행된 파일에 자리표가 하나도 남지 않는다 — 구운 콘텐츠 페이지·feed·llms 전부.

    무엇을 바꾸면 빨개지나: 자리표가 남은 산출물을 커밋하면. 위 시험이 생성기를 보는 것과 달리 이쪽은
    **저장소에 실제로 들어 있는 파일**을 본다(생성기를 고치고 다시 굽는 일을 잊은 회차를 잡는다).
    픽스처: 저장소의 구워진 파일. 아직 구운 글이 없으면 검사할 것이 없으니 건너뛴다.
    """
    files = [os.path.join(ROOT, sec, slug, 'index.html') for sec, slug, _ in CM.built(ROOT)]
    files += [os.path.join(ROOT, f) for f in ('feed.xml', 'llms.txt', 'llms-full.txt')]
    files = [f for f in files if os.path.exists(f)]
    if not files:
        pytest.skip('구워진 콘텐츠가 없다')
    for f in files:
        got = CT.PH.findall(io.open(f, encoding='utf-8').read())
        assert not got, '%s 에 자리표가 남았다: %s' % (os.path.relpath(f, ROOT), got[:3])


def test_inline_placeholder_rejects_a_table():
    """한 줄 글에 표 자리표를 쓰면 거부한다 — 요약 한가운데 표가 끼어드는 꼴을 막는다.

    무엇을 바꾸면 빨개지나: CT.fill_inline 이 table 자리표를 그냥 채우게 되면.
    """
    data = CT.load()
    with pytest.raises(CT.TableError):
        CT.fill_inline('요약 {{table:moveins:경기}} 끝', data)


def _city_path(data):
    """도시 산식 경로를 타는 도시 묶음만 — 광역시(시도 키와 같은 이름)는 적정물량·해마다 입주를 시도 값으로 말하므로 뺀다
    (content_tables.city, 2026-11-13 대표 결정). 예전엔 파일의 모든 도시가 이 경로라 가정해, 광역시 자료가 처음 들어온
    발행 실행(#158 병합 뒤)에서 시험 넷이 빨개졌다."""
    have = (data.get('cities') or {}).get('cities') or {}
    return {n: f for n, f in have.items() if CT.city(data, n)}


def _post_window(data):
    """원고가 고정한 가장 이른 3년 창 — 자료의 기준월로 창을 뽑으면 새해 첫 배치에서 창이 한 해 밀려 이 파일의 시험이 배치를 막는다(2026-12-26)."""
    first = min(str(CM.read(p, s, g, lenient=True)[0]['date'])[:4] for s, g, p in CM.posts(ROOT))
    return CT.for_post(data, {'date': first})


def test_city_values_agree_with_the_city_tables():
    """도시 값 자리표(need·pop·peak·share)가 같은 도시의 표와 어긋나지 않는다.

    무엇을 바꾸면 빨개지나: need 가 moveins 표 각주의 적정 입주량과 다른 값을 내면, ratio 가 표의 두 행 비와 어긋나면, peak 가 단지 목록에서
    가장 많은 달이 아닌 달을 가리키면, share 가 moveins 표의 '적정 대비' 칸과 다르면. 값과 표가 한 글 안에
    나란히 실리므로, 둘이 갈리면 읽는 사람이 바로 본다.
    픽스처: tools/data/city_moveins.json 의 실제 도시 전부. 그 파일이 없으면 검사할 것이 없으니 건너뛴다.
    """
    data = _post_window(CT.load())
    cities = sorted(_city_path(data))
    if not cities:
        pytest.skip('도시 자료가 없다')
    for name in cities:
        f = CT.city(data, name)
        # need: 연도별 표의 각주에 적힌 적정 입주량과 같은 수인가
        _, rows, note = CT.table(data, 'moveins', [name])
        assert CT.value(data, 'need', [name]).replace('세대', '') in note, \
            '%s: need 가 moveins 표 각주와 다르다 (%s / %s)' % (name, CT.value(data, 'need', [name]), note)
        # share: 그 해 행의 '적정 대비' 칸과 같은가
        got = [r for r in rows if r[1] != CT.NO_MOVEIN]          # 입주 예정이 없는 해(자리만 둔 행)는 share 가 없다
        if not got:          # 새 아파트가 없는 도시(원고 규칙 7절, #223) — 표에 '입주 예정 없음' 줄뿐이라 견줄 share·peak 가 없다
            continue
        year = got[1][0] if len(got) > 1 else got[0][0]
        want = dict((r[0], r[2]) for r in got)[year]
        assert CT.value(data, 'share', [name, year]) == want, \
            '%s %s: share(%s) 가 표의 적정 대비(%s)와 다르다' % (
                name, year, CT.value(data, 'share', [name, year]), want)
        # peak: 단지 목록에서 달마다 더해 가장 많은 달과 같은가
        agg = {}
        for r in f['rows']:
            if r['ym'][5:7] != '00':          # 달이 정해지지 않은 단지는 '몰리는 달'에 끼지 않는다
                agg[r['ym']] = agg.get(r['ym'], 0) + r['n']
        ym, n = max(sorted(agg.items()), key=lambda x: x[1])
        # ratio: 두 해 행의 세대 수 비와 같은가(콘텐츠-도시 요청으로 연 자리표)
        ys = [r[0] for r in got]
        if len(ys) > 1:
            a, b = ys[-1], ys[-2]
            n_a = int(dict((r[0], r[1]) for r in got)[a].replace(',', ''))
            n_b = int(dict((r[0], r[1]) for r in got)[b].replace(',', ''))
            if n_b:
                assert CT.value(data, 'ratio', [name, a, b]) == '%d%%' % int(round(n_a / float(n_b) * 100)),                     '%s: ratio(%s÷%s) 가 표의 두 행과 다르다' % (name, a, b)
        got = CT.value(data, 'peak', [name])
        assert got == '%s년 %d월 %s세대' % (ym[:4], int(ym[5:7]), CT.num(n)), \
            '%s: peak(%s) 가 단지 목록의 최다 달(%s %d)과 다르다' % (name, got, ym, n)


def test_ratio_refuses_to_divide_by_a_zero_year():
    """견줄 해의 물량이 0이면 비를 내지 않고 거부한다.

    무엇을 바꾸면 빨개지나: city_ratio 의 0 검사를 지우면(ZeroDivisionError 가 나면서 생성기가 죽고,
    그 글만 건너뛰어지는 대신 메시지 없이 멈춘다).
    픽스처: 입주 예정이 0인 해를 가진 합성 도시 묶음 — 실데이터에는 아직 그런 해가 없어서 이 가드는
    저장소 데이터만으로는 영영 돌지 않는다.
    """
    f = {'by_year': {'2027': 0, '2028': 1200}, 'need': 1000, 'occ_max': '2028-06',
         'pop': 300000, 'pop_prd': '202609', 'rows': []}
    with pytest.raises(CT.TableError):
        CT.city_ratio({}, f, '2028', '2027')
    assert CT.city_ratio({}, f, '2028', '2028') == '100%', '같은 해끼리는 100% 여야 한다'


def test_year_table_splits_by_district_or_by_quarter():
    """그 해 표는 자치구가 있는 시는 구별로, 없는 시는 분기별로 나눈다 — '(구 없음)' 한 줄은 내지 않는다.

    구를 모르는 물량('구 미상')은 실제 구와 함께 실린다 — 합계가 맞아야 하므로 지우지 않는다(화성이 그렇다).
    무엇을 바꾸면 빨개지나: 자치구가 없는 시에 구별 표를 그대로 내면(2026-10-27 라이브에서 의정부 글이
    '(구 없음) 2,809 / 합계 2,809' 두 줄을 싣고 있었다), 구가 있는 시를 분기로 바꾸면, 한 줄짜리 표에 합계를 더하면.
    픽스처: tools/data/city_moveins.json 의 실제 도시들. 둘 중 한 쪽이 없으면 그 단정만 건너뛴다.
    """
    data = CT.load()
    cities = _city_path(data)
    if not cities:
        pytest.skip('도시 자료가 없다')
    saw_gu = saw_q = False
    for name, f in sorted(cities.items()):
        for year in sorted(f.get('by_year') or {}):
            head, rows, _ = CT.table(data, 'moveins', [name, year])
            labels = [r[0] for r in rows]
            gu_rows = [x for x in labels if x != '합계']
            assert gu_rows != ['구 미상'], '%s %s: 구를 모르는 한 줄만 싣는다 — 분기로 나눠야 한다' % (name, year)
            if head[0] == '분기':
                saw_q = True
                assert all(re.match(r'^\d{4}Q[1-4]$', x) for x in labels if x != '합계'), \
                    '%s %s: 분기 이름이 아니다 — %s' % (name, year, labels)
            else:
                saw_gu = True
                assert head[0] == '지역' and any(x.endswith('구') for x in labels), \
                    '%s %s: 구별 표인데 구 이름이 없다 — %s' % (name, year, labels)
            if len(rows) > 1:
                assert labels[-1] == '합계', '%s %s: 두 줄 이상이면 합계가 있어야 한다' % (name, year)
            else:
                assert labels[-1] != '합계', '%s %s: 한 줄짜리 표에 합계를 더하면 같은 수를 두 번 적는다' % (name, year)
    assert saw_gu and saw_q, '구별·분기별 두 길을 다 밟지 못했다(자료에 한쪽만 있다): 구별 %s · 분기별 %s' % (saw_gu, saw_q)


def test_city_tables_drop_empty_columns_and_say_what_the_list_covers():
    """도시 표가 빈 열을 싣지 않고, 각주가 '어디까지 공개된 목록인지'와 받은 날을 말한다.

    무엇을 바꾸면 빨개지나: 구가 갈리지 않는 도시의 단지 목록에 '구' 열을 그대로 두면(구미 글이 '·' 로만
    찬 열을 싣고 있었다 — 총괄 제보 2026-10-27), 또는 각주를 '2028-06 목록 기준' 으로 되돌리면(읽는 사람이
    '2028년 6월에 만든 목록' 으로 오해한다). 구가 갈리는 도시는 구를 단지 이름 옆 괄호로 접는다 — 네 열이면 휴대폰에서
    세대 열이 첫 화면 밖이었다(2026-10-31 디자인 리뷰 2차). 입주 예정 칸은 '27.2'(month_short), 조사일은 '10/27'(day_text)
    이다 — 화면 날짜 두 단계(CLAUDE.md). 변이: 구 열을 되살리거나 칸을 ISO 로 되돌리면 빨개진다(확인).
    픽스처: 실제 도시 자료. 구가 갈리는 도시와 갈리지 않는 도시를 둘 다 밟는지 단정한다.
    """
    data = CT.load()
    cities = (data.get('cities') or {}).get('cities') or {}
    if not cities:
        pytest.skip('도시 자료가 없다')
    saw_gu = saw_flat = False
    for name, f in sorted(cities.items()):
        if not f['rows']:    # 새 아파트가 없는 도시(7절) — 단지 표를 쓸 수 없고 검사가 막는다(test_city_no_movein)
            continue
        head, rows, note = CT.table(data, 'complexes', [name])
        gus = {(r.get('gu') or '') for r in f['rows']}
        if len(gus) < 2:
            saw_flat = True
            assert '구' not in head, '%s: 구가 갈리지 않는데 구 열을 싣는다 — %s' % (name, head)
            assert len(head) == len(rows[0]), '%s: 머리와 행의 칸 수가 다르다' % name
        else:
            saw_gu = True
            assert head == ['입주 예정', '단지(구)', '세대'], '%s: 구를 단지 옆 괄호로 접지 않았다 — %s' % (name, head)
            gu1 = f['rows'][0].get('gu') or '구 미상'
            assert rows[0][1].endswith('(%s)' % gu1), '%s: 단지 칸에 구가 없다 — %s' % (name, rows[0])
        assert all(re.match(r'^\d{2}(\.([1-9]|1[0-2])|년 중)$', r[0]) for r in rows), '%s: 입주 예정 칸이 표 칸 날짜 꼴(27.2)이 아니다 — %s' % (name, rows[0][0])
        assert '입주분까지 공개된 목록' in note, '%s: 각주가 목록 범위를 말하지 않는다 — %s' % (name, note)
        assert re.search(r'\(\d{1,2}/\d{1,2} 조사\)', note), '%s: 각주에 조사일(10/27 꼴)이 없다 — %s' % (name, note)
    assert saw_gu and saw_flat, '구가 갈리는 도시와 갈리지 않는 도시를 둘 다 밟지 못했다'


def test_chart_numbers_come_from_the_data_files():
    """그림의 숫자가 city_moveins.json·data-sgg.json 의 값과 **같은 수**다 — 그림만 옛 숫자를 들고 있지 않게.

    무엇을 바꾸면 빨개지나: chart 가 값을 깎거나 반올림하거나 다른 해를 집으면, 주간 꺾은선이 최신 주가
    아닌 곳에서 끝나면, 대체 텍스트가 그림과 다른 수를 말하면.
    픽스처: 저장소의 실제 자료. 도시 자료가 없으면 검사할 것이 없으니 건너뛴다.
    """
    data = CT.load()
    cities = _city_path(data)
    if not cities:
        pytest.skip('도시 자료가 없다')
    for name, f in sorted(cities.items()):
        if not f['by_year']:  # 막대가 하나도 없는 도시(7절) — 그림은 검사가 막고 표를 쓴다(test_city_no_movein)
            continue
        spec = CT.chart(data, 'moveins', [name])
        pts = dict(spec['series'][0]['points'])
        assert {y: v for y, v in pts.items() if v is not None} == {y: v for y, v in f['by_year'].items()}, \
            '%s: 막대가 by_year 와 다르다' % name
        # 빈 해(None)는 첫 해와 끝 해 사이에서 목록에 없는 해뿐이다(2026-11-12 대표 결정 '빈 해를 입주 예정 없음으로' —
        # 변이(실제로 확인): CT.year_span 대신 옛 sorted(by) 로 되돌리면 아래 단정이, 빈 해를 0 으로 채우면 위 단정이 빨개진다).
        # 범위에는 공개 목록이 끝까지 덮는 해(CT.covered_years)도 든다 — 단지가 없어도 '입주 예정 없음'으로 확정된 해다(11-29).
        ys = sorted({int(y) for y in f['by_year']} | {int(y) for y in CT.covered_years(data, f)})
        assert sorted(y for y, v in pts.items() if v is None) == \
            [str(y) for y in range(ys[0], ys[-1] + 1) if str(y) not in f['by_year']], name
        assert list(pts) == [str(y) for y in range(ys[0], ys[-1] + 1)], name
        assert spec['rule'][0] == f['need'], '%s: 기준선이 적정 입주량과 다르다' % name
        for y, v in pts.items():
            want = CT.num(v) if v is not None else '%s년 %s' % (y, CT.NO_MOVEIN)
            assert want in spec['alt'], '%s: 대체 텍스트에 %s년 값이 없다' % (name, y)
    # 주간 꺾은선은 그 지역 계열의 마지막 주에서 끝난다(표의 최신 주와 같은 날).
    for name in ('서울', '분당구'):
        spec = CT.chart(data, 'weekly', [name])
        last = [s['points'][-1] for s in spec['series']]
        ser = [(p, v) for p, v in CT._weekly_series(data, name, 'ma') if v is not None]
        assert last[0] == ser[-1], '%s: 꺾은선이 최신 주에서 끝나지 않는다' % name
        assert len(spec['series'][0]['points']) <= CT.CHART_WEEKS, '%s: 26주보다 많다' % name


def test_chart_svg_is_accessible_and_scales():
    """구운 그림이 대체 텍스트를 달고, 색을 박지 않고, 폭에 맞춰 늘어난다.

    무엇을 바꾸면 빨개지나: aria-label 을 빼면(읽는 장치와 AI 가 그림을 못 읽는다), 색을 #rrggbb 로 박으면
    (나중에 다크 모드가 들어와도 그림만 밝은 색으로 남는다), viewBox 를 지우면(좁은 화면에서 잘린다).
    픽스처: 실제 자료로 구운 막대·꺾은선 한 장씩.
    """
    data = CT.load()
    if not ((data.get('cities') or {}).get('cities') or {}):
        pytest.skip('도시 자료가 없다')
    name = sorted((data['cities'])['cities'])[0]
    for kind, args in (('moveins', [name]), ('weekly', ['서울'])):
        spec = CT.chart(data, kind, args)
        svg = MC._chart_html(spec)
        assert 'role="img"' in svg and 'aria-label="' in svg, '%s: 대체 텍스트가 없다' % kind
        assert 'viewBox="0 0 ' in svg, '%s: viewBox 가 없다' % kind
        assert not re.search(r'(fill|stroke)="#', svg), '%s: 색을 박았다 — CSS 변수로 둘 것' % kind
        assert 'preserveAspectRatio' not in svg, '%s: 비율을 깨면 좁은 화면에서 글자가 뭉갠다' % kind
    # CSS 는 SVG 속성을 이긴다 — 맞춤을 속성으로 주면 가운데로 그려져 양 끝 글자가 잘린다(실제로 그랬다).
    assert 'text-anchor="' not in MC._chart_html(CT.chart(data, 'weekly', ['서울'])), \
        '맞춤을 속성으로 주었다 — .cx-s/.cx-e 클래스를 쓸 것'
    # 색은 스타일시트 쪽에도 박으면 안 된다. 마크업만 보면 CSS 에 박은 색을 놓친다.
    hard = re.findall(r'(?:fill|stroke|color|background)\s*:\s*(#[0-9a-fA-F]{3,8})', MC.EXTRA_CSS)
    assert not hard, '콘텐츠 CSS 가 색을 박았다 — var(--…) 로 둘 것: %s' % hard


def test_zone_posts_generator_sorts_posts_by_region(tmp_path):
    """글 묶음을 **만드는 쪽**을 돌려 본다 — 시군구 글이 그 시도로 가고, 남의 시도에는 안 간다(요청 ②).

    무엇을 바꾸면 빨개지나: zone_of 의 매핑을 끊거나(모두 한 시도로 묶는 등), 표식 구간을 못 찾게 하거나,
    글이 없는 시도의 구간을 비우지 않으면. 아래 '발행물' 시험과 달리 이쪽은 생성기를 실제로 돌리므로,
    페이지를 다시 굽지 않은 회차에도 회귀를 잡는다.
    픽스처: 표식만 담은 빈 zone 페이지 셋(서울·경기·경북)과 손으로 만든 글 메타 셋.
    """
    for z in ('서울', '경기', '경북'):
        d = tmp_path / 'zone' / z
        d.mkdir(parents=True)
        (d / 'index.html').write_text('<main>본문</main>%s%s<footer>' % (MC.ZONE_START, MC.ZONE_END),
                                      encoding='utf-8')
    metas = [{'section': 'city', 'slug': 'gumi-x', 'title': '구미 글', 'region': '구미',
              'date': '2026-10-01', 'updated': '2026-10-02'},
             {'section': 'danji', 'slug': 'bucheon-x', 'title': '부천 글', 'region': '부천',
              'date': '2026-10-01', 'updated': '2026-10-03'},
             {'section': 'gtx', 'slug': 'gg-x', 'title': '경기 글', 'region': '경기',
              'date': '2026-10-01', 'updated': '2026-10-04'}]
    assert MC.write_zone_posts(metas, root=str(tmp_path)) == 2, '글이 실린 시도는 경기·경북 둘이어야 한다'
    got = {}
    for z in ('서울', '경기', '경북'):
        s = (tmp_path / 'zone' / z / 'index.html').read_text(encoding='utf-8')
        got[z] = set(re.findall(r'href="(/[^"]+/)"', s))
    assert got['경북'] == {'/city/gumi-x/'}, '구미 글이 경북으로 가지 않았다: %s' % got['경북']
    assert got['경기'] == {'/danji/bucheon-x/', '/gtx/gg-x/'}, '경기 묶음이 다르다: %s' % got['경기']
    assert got['서울'] == set(), '글이 없는 시도에 묶음이 생겼다: %s' % got['서울']
    # 글이 빠지면 그 구간도 비워야 한다 — 지난 회차의 링크가 남으면 없는 글을 가리킨다.
    assert MC.write_zone_posts([], root=str(tmp_path)) == 0
    assert '/city/gumi-x/' not in (tmp_path / 'zone' / '경북' / 'index.html').read_text(encoding='utf-8'), \
        '글을 내렸는데 묶음이 그대로다'


def test_sido_generator_bakes_the_marker():
    """시도 생성기가 글 묶음 표식을 굽는다 — 표식이 없으면 채울 자리가 없다.

    무엇을 바꾸면 빨개지나: make_sido_pages 의 POSTS_SLOT 에서 표식을 지우거나, build_page 가 그 자리를 굽지 않으면(11-07 부터
    자리는 바닥글이 아니라 '숫자로 보면' 바로 뒤 — 디자인 검수 reports-3).
    """
    import make_sido_pages as SP
    assert MC.ZONE_START in SP.POSTS_SLOT and MC.ZONE_END in SP.POSTS_SLOT, \
        '시도 페이지에 글 묶음 표식이 없다'
    import inspect
    assert 'POSTS_SLOT' in inspect.getsource(SP.build_page), 'build_page 가 글 묶음 자리를 굽지 않는다'


def test_zone_reports_link_the_posts_about_that_region():
    """발행된 시도 리포트에 그 지역 글 묶음이 실제로 들어 있다(요청 ②).

    무엇을 바꾸면 빨개지나: 생성기를 고치고 페이지를 다시 굽지 않은 채 커밋하면. 위 생성기 시험과 짝이다.
    픽스처: 저장소에 구워져 있는 zone 페이지와 실제 원고.
    """
    import sido_zones as SZ
    posts, _ = MC.collect()
    if not posts:
        pytest.skip('원고가 없다')
    want = {}
    for sec, meta, _ in posts:
        if not os.path.exists(os.path.join(ROOT, sec, meta['slug'], 'index.html')):
            continue
        for z in MC.zones_of(meta):          # region 의 시도와 city 마다의 시도(11-05 개편)
            want.setdefault(z, set()).add('/%s/%s/' % (sec, meta['slug']))
    assert want, '어느 글도 시도에 묶이지 않았다 — region 매핑이 끊겼다'
    seen = 0
    for z in SZ.ORDER:
        p = os.path.join(ROOT, 'zone', z, 'index.html')
        if not os.path.exists(p):
            continue
        s = io.open(p, encoding='utf-8').read()
        m = re.search(re.escape(MC.ZONE_START) + r'(.*?)' + re.escape(MC.ZONE_END), s, re.S)
        assert m, '%s 리포트에 글 묶음 표식이 없다' % z
        hrefs = set(re.findall(r'href="(/(?:city|gtx|danji|column)/[^"]+/)"', m.group(1)))
        assert hrefs == want.get(z, set()), '%s 리포트의 글 묶음이 그 지역 글과 다르다 — 빠짐 %s, 더함 %s' % (
            z, sorted(want.get(z, set()) - hrefs), sorted(hrefs - want.get(z, set())))
        seen += 1
    assert seen >= 10, '시도 리포트를 %d곳밖에 못 읽었다' % seen


def test_og_image_falls_back_in_three_steps(tmp_path):
    """글의 og:image 는 글별 카드 → 섹션 공통 카드 → 브랜드 카드 순으로 떨어진다.

    무엇을 바꾸면 빨개지나: 폴백 한 단계를 지우거나, 카드가 없는데도 그 주소를 가리키게 하면(미리보기가
    깨진 그림으로 뜬다), 판(?v=)을 updated 가 아닌 것으로 바꾸면.
    픽스처: 카드가 둘 다 없는 빈 뿌리, 섹션 카드만 있는 뿌리, 글별 카드까지 있는 뿌리 — 세 상태를 만든다.
    """
    meta = {'section': 'city', 'slug': 'x-2027', 'updated': '2026-10-27'}
    assert MC.og_image(meta, root=str(tmp_path)).endswith('/og-brand.png'), '카드가 없으면 브랜드 카드다'
    (tmp_path / 'share').mkdir()
    (tmp_path / MC.section_card_rel('city')).write_bytes(b'x')
    got = MC.og_image(meta, root=str(tmp_path))
    assert got.endswith('/share/section-city.png?v=2026-10-27'), '섹션 카드로 떨어지지 않는다: %s' % got
    (tmp_path / MC.card_rel('city', 'x-2027')).write_bytes(b'x')
    got = MC.og_image(meta, root=str(tmp_path))
    assert got.endswith('/share/post-city-x-2027.png?v=2026-10-27'), '글별 카드를 쓰지 않는다: %s' % got


def test_baked_pages_point_at_a_card_that_exists():
    """구운 글의 og:image 가 **저장소에 있는** 파일을 가리킨다.

    무엇을 바꾸면 빨개지나: 카드를 지우고 페이지를 다시 굽지 않거나, 카드 경로 규칙을 한쪽만 고치면.
    픽스처: 저장소에 구워져 있는 글 페이지 전부.
    """
    import urllib.parse
    built = CM.built(ROOT)
    if not built:
        pytest.skip('구워진 글이 없다')
    for sec, slug, _ in built:
        page = io.open(os.path.join(ROOT, sec, slug, 'index.html'), encoding='utf-8').read()
        m = re.search(r'<meta property="og:image" content="([^"]+)"', page)
        assert m, '%s/%s: og:image 가 없다' % (sec, slug)
        rel = urllib.parse.unquote(m.group(1).split('?')[0].split('/', 3)[-1])
        assert os.path.exists(os.path.join(ROOT, rel)), '%s/%s: 없는 카드를 가리킨다 — %s' % (sec, slug, rel)


def test_card_text_matches_the_manuscript_title():
    """커밋된 카드에 그려진 글자가 지금 원고의 제목과 같다(그림은 못 읽으므로 PNG 글 칸을 읽는다).

    무엇을 바꾸면 빨개지나: 제목을 고치고 카드를 다시 굽지 않으면. 지역 카드(test_zone_cards)와 같은 방법이다.
    픽스처: 저장소의 카드 파일과 원고. 카드가 아직 없는 글은 섹션 공통 카드로 떨어지므로 건너뛴다.
    도시 자료가 아직 없는 글(PR CI 처럼 키가 없어 새 도시를 못 받은 사본)은 카드 생성기가 채우지 못한
    제목을 그대로 그린다(make_content_cards 의 except 갈래). 그때 기대값도 같은 원고 제목이다 —
    예전에는 여기서 PendingCity 가 터져 새 도시 원고 PR 마다 게이트가 빨개졌다(2026-11-07 PR #132 원주).
    변이: 이 갈래를 지우면 도시 자료에 없는 region 을 쓴 원고가 있는 사본에서 PendingCity 로 빨개진다.
    """

    data = CT.load()
    seen = 0
    for sec, slug, path in CM.posts(ROOT):
        p = os.path.join(ROOT, MC.card_rel(sec, slug))
        if not os.path.exists(p):
            continue
        meta, _ = CM.read(path, sec, slug)
        try:
            want = CT.fill_inline(meta['title'], CT.for_post(data, meta))
        except CT.Pending:
            want = meta['title']
        from PIL import Image
        # 글 칸은 iTXt 로 저장된다(한글이라 UTF-8). 직접 청크를 훑으면 tEXt 만 보다 놓친다.
        got = dict(Image.open(p).text)
        assert got.get('title') == want, '%s/%s: 카드 글자(%r)가 원고 제목(%r)과 다르다' % (
            sec, slug, got.get('title'), want)
        seen += 1
    assert seen >= 1, '카드가 하나도 없다 — make_content_cards 를 돌릴 것'


def test_sido_share_uses_the_zone_reference_not_the_city_formula():
    """시도의 need·share 는 기준표(sido_zones)에서 나오고, 그 해 입주물량 표와 맞는다(총괄 요청 10-29).

    무엇을 바꾸면 빨개지나: 분기 적정물량에 4를 곱하는 자리를 고치거나(한 해가 아닌 수가 된다), share 의
    분자를 그 해 입주물량 표가 아닌 값으로 바꾸거나, 도시 산식(인구 ÷ 2.5 × 2%)을 시도에 쓰면.
    픽스처: 저장소의 실제 시도 자료. 도시와 산식이 다르다는 것도 함께 단정한다 — 두 수가 같아지면
    어느 한쪽이 상대의 산식을 쓰고 있다는 뜻이다.
    """
    import sido_zones as SZ
    data = CT.load()
    zones = CT._zones(data)
    seen = 0
    for key in SZ.ORDER:
        z = zones.get(key)
        if not z or not z.get('ref'):
            continue
        want = CT.num(int(round(z['ref'] * 4))) + '세대'   # 화면 단위는 '세대' 하나(10-06 대표 결정, 11-12 디자인 마감 점검)
        assert CT.value(data, 'need', [key]) == want, '%s: need 가 기준표(ref×4)와 다르다' % key
        head, rows, _ = CT.moveins(data, key)
        by = {r[0]: r[1] for r in rows if r[0] != '합계'}
        year = sorted(by)[-2] if len(by) > 1 else sorted(by)[-1]
        v = int(by[year].replace(',', ''))
        got = CT.value(data, 'share', [key, year])
        assert got == '%d%%' % int(round(v / float(z['ref'] * 4) * 100)), \
            '%s %s: share 가 입주물량 표와 어긋난다 — %s' % (key, year, got)
        seen += 1
    assert seen >= 10, '시도를 %d곳밖에 못 봤다' % seen
    # 도시 전용 자리표는 도시 자료가 없는 시도에서 거부한다(인구·단지 목록은 도시 자료에만 있다). 광역시는 그 묶음이 있으면
    # 단지 목록·몰리는 달·인구를 읽는다(test_metro_cities) — 그래서 거부를 보는 시도는 데이터에서 고른다.
    import make_city_moveins as MCM
    metro = MCM.metro_cities()
    plain = next(k for k in SZ.ORDER if k in zones and k not in metro)
    for kind in ('pop', 'peak'):
        with pytest.raises(CT.TableError):
            CT.value(data, kind, [plain])
    # 단위는 둘 다 '세대'다(산식이 다른 것은 위 ref×4 단정이 본다). 변이(실제로 확인): sido_need 를 옛 + '호' 로 되돌리면 빨강.
    cities = _city_path(data)
    if cities:
        one = sorted(cities)[0]
        assert CT.value(data, 'need', [one]).endswith('세대'), '도시 need 의 단위가 바뀌었다'
        assert CT.value(data, 'need', ['서울']).endswith('세대'), '시도 need 가 원천 단위 \'호\'로 나간다'


def _built_metas():
    out = []
    for sec, slug, path in CM.built(ROOT):
        try:
            out.append(CM.read(path, sec, slug)[0])
        except CM.ContentError:
            continue
    return out


def test_hub_offers_questions_regions_and_recent_cards():
    """허브(2026-11-05 개편) — '질문으로 찾기' 넷(TOPICS 순, 글 수는 실제), '지역으로 찾기' 칩(구워진 글의 모든 지역),
    '기본 개념' 칩(지역 칩 아래, 최근 글 위 — 2026-11-07 디자인 검수), '최근 글' 결론 카드 전부 최신순(마크업에는 전부, 화면에는
    첫 HUB_FIRST 장과 '글 N편 더 보기'). 옛 카테고리 카드 여섯 장(10-29)은 없다.

    무엇을 바꾸면 빨개지나(각각 실제로 확인): 질문 카드 순서를 바꾸거나 글 수를 손으로 적으면, 지역 칩에서 한 도시를 빼면,
    최근 글을 자르거나(RECENT 상한) 정렬을 뒤집거나 card_order 를 갱신일 먼저로 되돌리면(2026-11-07 작성일 먼저), 기본 개념 줄을 최근 글 아래로 내리면, cards_grid 의 fold 를 빼면(더 보기
    단추가 사라진다) 또는 단추의 편수를 전체 수로 적으면.
    픽스처: 저장소에 구워져 있는 /reports/ 와 실제 원고.
    """
    p = os.path.join(ROOT, MC.REPORTS_DIR, 'index.html')
    if not os.path.exists(p):
        pytest.skip('/reports/ 가 아직 없다')
    page = io.open(p, encoding='utf-8').read()
    metas = _built_metas()
    assert 'hgrid-cat' not in page and 'class="hcard"' not in page, '옛 카테고리 카드가 남았다'
    q = re.search(r'<div class="qgrid">(.*?)</div>\s*</div></section>', page, re.S)
    assert q, '질문 카드 격자를 못 찾았다'
    cards = re.findall(r'<a class="qcard" href="/([^/]+)/"><b>([^<]+)</b><span class="qc-n">([^<]*)</span>', q.group(1))
    # 기대 순서·질문을 **여기 적는다** — TOPICS 에서 만들면 상수를 바꿀 때 기대값도 같이 바뀐다.
    assert [(c[0], c[1]) for c in cards] == [
        ('city', '내 동네, 앞으로 입주 얼마나?'), ('gtx', '역세권 첫 집, 얼마면 되나?'),
        ('danji', '재건축·리모델링, 어디까지 왔나?'), ('column', '그 발언, 숫자로 맞나?')], cards
    for sec, _q, n in cards:
        want = len([m for m in metas if MC.topic_of(m) == MC.SECTION_TOPIC[sec]])
        assert n == ('글 %d편' % want if want else '준비 중'), '%s 질문의 글 수(%s)가 실제(%d)와 다르다' % (sec, n, want)
    chips = re.findall(r'<button type="button" class="rchip[^"]*" data-city="([^"]*)"', page)
    cities = {c for m in metas for c in MC.post_cities(m)}
    assert cities and cities <= set(chips), '지역 칩에 없는 도시: %s' % sorted(cities - set(chips))
    recent = page.split('최근 글', 1)[1]
    links = re.findall(r'<a class="kcard" href="/([^/]+)/([^/]+)/"', recent)
    assert len(links) == len(metas), '최근 글이 %d편이다(구워진 글 %d편)' % (len(links), len(metas))
    # 기대 순서를 여기 적는다(작성일 → 갱신일 → slug, 2026-11-07) — MC.card_order 를 부르면 열쇠를 바꿀 때 기대값도 같이 바뀐다.
    upd = {(m['section'], m['slug']): (m['date'], m['updated'], m['slug']) for m in metas}
    keys = [upd[(s, g)] for s, g in links if (s, g) in upd]
    assert len(keys) == len(links) and keys == sorted(keys, reverse=True), '최근 글이 최신순이 아니다'
    assert page.index('class="cityf"') < page.index('class="hub-basic"') < page.index('<a class="kcard"'), \
        '기본 개념 칩이 지역 칩과 최근 글 사이에 있지 않다'
    if len(metas) > MC.HUB_FIRST:
        assert '<div class="kgrid klist kfold">' in recent and ('글 %d편 더 보기' % (len(metas) - MC.HUB_FIRST)) in recent, \
            "최근 글이 접히지 않았거나 '더 보기' 편수가 다르다"
        assert '.kfold .kcard:nth-child(n+%d){display:none}' % (MC.HUB_FIRST + 1) in MC.LIST_CSS
    assert 'class="cityf"' in page and '<script>' in recent, '지역 칩이나 거르는 스크립트가 없다'


def test_cards_have_no_thumbnails_and_carry_chips_hook_and_key():
    """목록·홈·시도 리포트의 글 카드(11-05 개편)는 그림 썸네일이 없고, 지역 칩·질문 칩·결론 제목·날짜를 가지며,
    key 를 적은 글은 핵심 숫자를 보인다.

    무엇을 바꾸면 빨개지나: card 가 썸네일 img 를 다시 넣거나, 칩·제목·날짜 중 하나를 빼거나, key 를 그리지 않으면.
    픽스처: 저장소의 허브·섹션 목록·홈과 실제 원고.
    """
    pages = [os.path.join(ROOT, MC.REPORTS_DIR, 'index.html'), os.path.join(ROOT, HS.HOME)]
    pages += [os.path.join(ROOT, s, 'index.html') for s in CM.SECTIONS]
    keyed = {(m['section'], m['slug']) for m in _built_metas() if MC._key_of(m)}
    seen = 0
    for p in pages:
        if not os.path.exists(p):
            continue
        page = io.open(p, encoding='utf-8').read()
        assert '/share/thumb-' not in page, '%s: 목록 썸네일이 남았다' % os.path.basename(p)
        for m in re.finditer(r'<a class="kcard" href="/([^/]+)/([^/]+)/"[^>]*>(.*?)</a>', page, re.S):
            body = m.group(3)
            assert 'kc-chip kc-t' in body and 'class="kc-hook"' in body and 'class="kc-date"' in body, body[:200]
            if (m.group(1), m.group(2)) in keyed:
                assert 'class="kc-key"' in body, '%s/%s 카드에 핵심 숫자가 없다' % (m.group(1), m.group(2))
            seen += 1
    assert seen >= 5, '카드를 %d장밖에 못 봤다' % seen


def test_missing_post_cards_are_a_batch_note_not_a_gate(tmp_path):
    """제 카드가 없는 구워진 글은 배치 기록 ℹ️ 줄이다 — 게이트가 아니다(목록 썸네일은 2026-11-13 부터 그리지 않는다).

    무엇을 바꾸면 빨개지나: content_card_lines 가 카드를 보지 않거나(둘째 단정), 구워지지 않은 원고까지 세거나(셋째 단정),
    다 갖춘 글에도 줄을 쓰면(넷째 단정). 실제로 각각 깨뜨려 확인했다.
    픽스처: 원고 둘이 구워진 임시 저장소 — 하나는 카드가 있고, 하나는 카드가 없다(단지 7편처럼 카드 단계가 아직 돌지
    않은 상태), 그리고 페이지가 아직 없는 원고 하나.
    """
    import batch_notes as BN
    root = tmp_path
    for sec, slug, page in (('danji', 'a', True), ('danji', 'b', True), ('danji', 'c', False)):
        d = root / 'content' / sec
        d.mkdir(parents=True, exist_ok=True)
        (d / (slug + '.md')).write_text('x', encoding='utf-8')
        if page:
            (root / sec / slug).mkdir(parents=True)
            (root / sec / slug / 'index.html').write_text('<html></html>', encoding='utf-8')
    (root / 'share').mkdir()
    (root / MC.card_rel('danji', 'a')).write_bytes(b'x')
    got = BN.content_card_lines(str(root))
    assert len(got) == 1 and got[0].startswith('ℹ️'), got
    assert 'danji/b' in got[0] and 'danji/a' not in got[0]
    assert 'danji/c' not in got[0]
    (root / MC.card_rel('danji', 'b')).write_bytes(b'x')
    assert BN.content_card_lines(str(root)) == []


def test_content_has_an_entrance_in_tab_footer_and_home():
    """콘텐츠 글로 가는 입구가 탭·푸터·홈 세 곳에 있다(대표 요청 10-29 '네비에 메뉴 하나 추가되는거야?').

    무엇을 바꾸면 빨개지나: 탭에서 콘텐츠를 빼거나, 푸터의 섹션 링크를 지우거나, 홈 묶음의 '전체 보기'를
    없애면. 글이 늘어도 입구가 그대로인지는 위 시험이 본다.
    픽스처: 저장소의 탭바 정본과 구워진 홈.
    """
    import site_nav as N
    assert ('reports', '/%s/' % MC.REPORTS_DIR, '콘텐츠') in [(i, h, l) for i, h, l, _ in N.TABS], \
        '탭 정본에 콘텐츠가 없다: %s' % [(i, l) for i, _, l, _ in N.TABS]
    home = io.open(os.path.join(ROOT, HS.HOME), encoding='utf-8').read()
    assert 'href="/%s/"' % MC.REPORTS_DIR in home, '홈에 /reports/ 링크가 없다'
    assert '콘텐츠 전체 보기' in home, "홈 묶음에 '전체 보기' 가 없다"
    # 푸터는 두 벌(홈·통계)이다 — 한 벌에만 넣으면 어떤 화면에서는 입구가 없다(퀴즈 화면 푸터는 2026-11-14 퀴즈 제거로 빠졌다).
    foots = re.findall(r'<nav class="ft-nav ft-grp".*?</nav>', home, re.S)
    assert len(foots) == 2, '홈 푸터가 %d벌이다' % len(foots)
    for i, f in enumerate(foots):
        for href in ('/reports/', '/city/', '/gtx/', '/danji/', '/column/'):
            assert 'href="%s"' % href in f, '%d번째 푸터에 %s 링크가 없다' % (i + 1, href)


def test_content_pages_light_their_own_tab():
    """콘텐츠 페이지는 '콘텐츠' 탭을 켠다 — 뼈대가 켜 두는 '시세' 를 그대로 두지 않는다.

    무엇을 바꾸면 빨개지나: _own_tab 을 빼면(모든 글에서 '시세' 탭이 켜진 채로 나간다).
    픽스처: 구워진 /reports/·섹션 목록·글 한 편.
    """
    import site_nav as N
    # 먼저 생성기를 직접 밟는다 — 구워진 페이지만 보면 생성기를 고치고 다시 굽기 전까지 초록이다.
    assert MC._own_tab(N.bottomnav('stats')) == N.bottomnav('reports'), '_own_tab 이 탭을 바꾸지 않는다'
    rel = [os.path.join(MC.REPORTS_DIR, 'index.html')]
    rel += [os.path.join(sec, 'index.html') for sec in CM.SECTIONS
            if os.path.exists(os.path.join(ROOT, sec, 'index.html'))]
    rel += [os.path.join(sec, slug, 'index.html') for sec, slug, _ in CM.built(ROOT)[:3]]
    seen = 0
    for r in rel:
        p = os.path.join(ROOT, r)
        if not os.path.exists(p):
            continue
        page = io.open(p, encoding='utf-8').read()
        on = re.search(r'class="nav-btn on"[^>]*href="([^"]+)"', page)
        assert on and on.group(1) == N.HREF['reports'], '%s: 켜진 탭이 %s 다' % (r, on and on.group(1))
        seen += 1
    assert seen >= 2, '검사한 페이지가 %d개뿐이다' % seen


def test_quotes_in_a_title_do_not_break_the_meta_attributes():
    """제목·요약의 큰따옴표가 <title>·og 속성을 끊지 않는다(반박 글은 발언을 그대로 옮긴다).

    무엇을 바꾸면 빨개지나: build_page 가 meta 값을 이스케이프하지 않으면. 2026-10-29 그 상태로 구운
    column 글이 게이트(test_no_glued_attributes)에 걸려 네 편이 발행되지 못했다.
    픽스처: 제목과 요약에 큰따옴표가 든 글 하나를 손으로 만들어 굽는다.
    """
    data = CT.load()
    meta = {'section': 'column', 'slug': 'quote-x', 'title': '그가 "급락" 이라 말했다',
            'summary': '"급락" 이라는 말이 무엇을 뜻하는지 입주 물량으로 따져 봅니다. 숫자는 국가 통계에서 옵니다.',
            'date': '2026-10-29', 'updated': '2026-10-29'}
    page, _ = MC.build_page(meta, '본문입니다.', data)
    for prop in ('og:title', 'og:description'):
        m = re.search(r'<meta property="%s" content="([^"]*)"\s*/?>' % prop, page)
        assert m, '%s 를 못 찾았다(속성이 끊겼을 수 있다)' % prop
        assert '"' not in m.group(1), '%s 안에 날것의 큰따옴표가 있다' % prop
    m = re.search(r'<title>([^<]*)</title>', page)
    assert m and '"' not in m.group(1), '<title> 에 날것의 큰따옴표가 있다'


def test_publish_commits_everything_the_generator_touches():
    """발행 워크플로의 커밋 대상이 콘텐츠 생성기가 고치는 곳을 모두 덮는다.

    무엇을 바꾸면 빨개지나: zone(지역 묶음)·share(글 카드) 같은 경로를 TARGETS 에서 빼면. 생성기가 고친
    파일이 대상 밖에 남으면 pull --rebase 가 "You have unstaged changes" 로 거부해 **그 회차 발행이 통째로
    사라진다**(2026-10-29 반박 4편). 되돌리는 안전장치도 함께 있어야 한다.
    픽스처: 저장소의 발행 워크플로.
    """
    t = io.open(os.path.join(ROOT, '.github', 'workflows', 'publish-content.yml'), encoding='utf-8').read()
    m = re.search(r'^\s*TARGETS="([^"]+)"', t, re.M)
    assert m, '커밋 대상을 읽지 못했다'
    targets = set(m.group(1).split())
    must = set(CM.SECTIONS) | {MC.REPORTS_DIR, 'zone', 'share', HS.HOME,   # 홈(최근 리포트 표식)
                               'feed.xml', 'llms.txt', 'llms-full.txt', 'sitemap.xml'}
    assert must <= targets, '발행이 생성기 산출물을 빠뜨린다: %s' % sorted(must - targets)
    assert 'git checkout -- .' in t, '커밋 대상 밖 변경을 되돌리는 안전장치가 없다'
    assert 'fonttools' in t, '카드 글꼴 검사에 쓰는 fonttools 를 깔지 않는다'


def test_a_city_not_collected_yet_is_a_wait_not_an_error(tmp_path):
    """자료에 아직 없는 **실재 시군구**는 오류가 아니라 '기다림'이다 — 그래야 원고를 올릴 수 있다.

    순환이 있었다: 수집기는 content/ 원고의 region 에서 도시를 읽는데, 원고는 그 도시 자리표가 검사에서
    실패해 올릴 수 없었다(2026-10-29 군포, 단지 4편). 이름표로 시도를 찾을 수 있으면 오타가 아니므로
    검사는 경고로 넘기고(종료 코드 0) 생성기는 그 글만 건너뛴다.
    무엇을 바꾸면 빨개지나: PendingCity 를 다시 TableError 로 되돌리거나, 모르는 이름까지 기다림으로
    넘기면(오타가 통과한다), 검사기가 기다림을 고칠 곳으로 세면.
    픽스처: 도시 자료에 없는 실재 시군구(이름표에서 아직 수집되지 않은 시 이름 하나)와 아예 없는 이름을 각각 자리표로 쓴다.
    """
    import make_city_moveins as MCM
    # 기다림은 TableError 의 하위여야 한다 — 생성기는 그것으로 '그 글만 건너뛰기' 를 한다.
    # 밖으로 빼면 배치가 그 글에서 죽는다(한 편 때문에 그날 발행 전체가 멈춘다).
    assert issubclass(CT.PendingCity, CT.TableError), 'PendingCity 가 TableError 의 하위가 아니다'
    data = CT.load()
    have = set((data.get('cities') or {}).get('cities') or {})
    # 후보를 손으로 적지 않는다 — 예전엔 네 곳(군포·시흥·광명·구리)을 적어 두었는데 도시 글이 늘어 넷이 모두 수집되자
    # 이 시험이 건너뜀(=CI 실패)이 되어 원고 발행 게이트를 막았다(2026-11-29, 발행 런 46209874152). 이름표의 시 이름 가운데
    # 아직 자료에 없는 곳을 데이터에서 고른다.
    names = MCM.sgg_names()
    pend = next((n for n in sorted(set(names.values())) if n not in have and MCM.collectable(n, names)), None)
    if not pend:
        pytest.skip('자료에 없는 실재 시군구를 찾지 못했다')
    for kind, args in (('moveins', [pend, '2027']), ('share', [pend, '2027']), ('need', [pend])):
        with pytest.raises(CT.PendingCity):
            CT.value(data, kind, args)
    # 모르는 이름은 그대로 오류다 — 오타를 통과시키지 않는다.
    with pytest.raises(CT.TableError) as e:
        CT.value(data, 'moveins', ['없는동네', '2027'])
    assert not isinstance(e.value, CT.PendingCity), '모르는 이름을 기다림으로 넘겼다'
    # 검사기는 그 글을 '고칠 곳'으로 세지 않는다(종료 코드 0).
    import content_check as CC
    d = tmp_path / 'content' / 'danji'
    d.mkdir(parents=True)
    (d / 'wait-x.md').write_text(
        '---\ntitle: "%s 모의 글"\n'
        'summary: "%s 의 사업 단계와 대지지분을 공급 데이터와 함께 봅니다. 숫자는 국가 통계에서 옵니다."\n'
        'date: "2026-10-29"\nupdated: "2026-10-29"\nsection: "danji"\nregion: "%s"\n'
        'tldr:\n  - 결론\n  - 근거\n  - 전망\naudience: 독자\nkey:\n  - label: 2027년 입주\n    value: "{{v:moveins:%s:2027}}"\n'
        'city:\n  - %s\ntopic: redevelop\n---\n\n'
        '입주 물량은 {{v:moveins:%s:2027}} 입니다.\n' % (pend, pend, pend, pend, pend, pend), encoding='utf-8')
    problems, waits, _ = CC.check_post(str(d / 'wait-x.md'), data, root=str(tmp_path))
    assert not problems and len(waits) == 1, '기다림이 고칠 곳으로 잡혔다: %s' % (problems,)


def test_list_css_is_one_canon_in_both_places():
    """목록 부품 스타일이 app.css 와 생성기에서 같은 글자다 — 한쪽만 고치면 홈과 콘텐츠가 달라진다.

    콘텐츠 페이지는 app.css 를 링크하지 않고 뼈대의 인라인 style 을 쓰고, 홈은 app.css 를 읽는다.
    그래서 같은 글자가 두 곳에 있어야 한다(site_nav.NAV_FOCUS_CSS 와 같은 방식).
    무엇을 바꾸면 빨개지나: 둘 중 하나만 고치거나 app.css 의 표식 구간을 지우면.
    """
    css = io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read()
    m = re.search(r'/\*LIST_CSS_START\*/(.*?)/\*LIST_CSS_END\*/', css, re.S)
    assert m, 'app.css 에 LIST_CSS 표식 구간이 없다'
    norm = lambda s: re.sub(r'^\s+', '', s.strip(), flags=re.M).replace('\r\n', '\n')
    assert norm(m.group(1)) == norm(MC.LIST_CSS), 'app.css 의 목록 부품이 생성기 정본과 다르다'
    assert '.kcard' in MC.EXTRA_CSS, '콘텐츠 페이지가 카드 부품을 싣지 않는다'


def test_collector_reads_every_city_placeholder_kind():
    """수집기가 **도시 자료가 필요한 모든 자리표 종류**에서 도시를 읽는다(table·v·chart 세 접두 다).

    무엇을 바꾸면 빨개지나: CITY_KINDS 에서 종류를 빼거나, 수집기가 그 목록을 쓰지 않고 제 목록을 들면.
    2026-10-29 chart·need 가 빠져 있었다 — 그 둘만 쓰는 글의 도시는 영영 수집되지 않는다(율곡 원고가
    moveins 도 써서 가려져 있었고, 단지 세션이 묻지 않았으면 몰랐다).
    주간 계열(streak·weekly)은 일부러 뺀다: 도시 자료가 필요 없고 인자가 '부천 소사구' 같은 구 이름이라
    수집 대상에 넣으면 시도를 못 찾는 경고만 쏟아진다.
    픽스처: 종류마다 자리표 한 줄씩을 지어 넣는다.
    """
    import make_city_moveins as MCM
    # 기대 종류를 **여기 적는다**. CT.CITY_KINDS 로 돌면 목록을 줄일 때 시험도 같이 줄어 아무것도
    # 지키지 못한다(2026-10-30 변이로 확인 — 허브 카드 순서에서 똑같은 실수를 했다).
    want = ('moveins', 'share', 'complexes', 'need', 'pop', 'peak', 'ratio',
             'share3', 'moveins3')
    assert tuple(CT.CITY_KINDS) == want, '도시 자리표 종류가 바뀌었다: %s' % (CT.CITY_KINDS,)
    for kind in want:
        for pre in ('v', 'table', 'chart'):
            got = MCM.placeholder_cities('{{%s:%s:테스트시:2027}}' % (pre, kind))
            assert got == ['테스트시'], '%s:%s 에서 도시를 못 읽는다: %s' % (pre, kind, got)
    for kind in ('streak', 'weekly'):
        assert MCM.placeholder_cities('{{v:%s:분당구}}' % kind) == [], \
            '%s 는 도시 자료가 필요 없어 수집 대상이 아니다' % kind
    # 실제 원고에서도 읽힌다 — 자리표에만 도시가 있는 글(region 은 시도)이 섞여 있다.
    cities = MCM.cities_from_content(ROOT)
    assert len(cities) >= 10, '원고에서 도시를 %d곳밖에 못 읽었다' % len(cities)


def _weekly_week():
    """주간 생성기에 넘길 최소한의 주 하나. 값은 쓰지 않는다 — 이 시험이 보는 것은 칸의 처리다."""
    import sido_zones as SZ
    regs = list(SZ.DISPLAY_ORDER)
    codes = ['C%02d' % i for i in range(12)]
    W = {'regions': regs, 'rows': [{'p': '2026-09-21', 'ma': [0.02] * len(regs)}], 'holidays': [],
         'sgg': {'codes': codes, 'rows': [{'p': '2026-09-21', 'ma': [0.01 * i - 0.05 for i in range(12)]}]},
         'seoul': {'regions': ['강남구', '서초구', '마포구'], 'rows': [{'p': '2026-09-21', 'ma': [0.1, -0.1, 0.0]}]}}
    return W, {c: '시군구%d' % i for i, c in enumerate(codes)}


def test_weekly_commentary_slot_points_to_the_latest_column_post(tmp_path):
    """/weekly/ 하단 해설 칸 = /column/ 최신 글 + 콘텐츠 허브. 네이버 블로그 링크는 더 굽지 않는다.

    왜: 2026-10-26·10-29 대표 결정으로 네이버 발행을 멈췄는데, 이 칸은 블로그 최신 주간 글을 가리켰다.
    발행이 끊긴 뒤로는 묵은 글만 걸렸다. 같은 일을 하는 글(/column/ 반박 편)이 사이트에 생겨 그쪽으로 돌렸다.

    무엇을 바꾸면 빨개지나: 칸에 블로그 링크를 되살리면, 최신 글 대신 옛 글을 고르면, 콘텐츠 허브 줄을
      빼면, 글이 없는데 칸을 채우면.
    픽스처: 저장소의 실제 weekly/index.html(표식이 붙은 지금 모양)과 손으로 지은 반박 글 메타 셋.
    """
    src = os.path.join(ROOT, 'weekly', 'index.html')
    d = tmp_path / 'weekly'
    d.mkdir(parents=True)
    shutil.copyfile(src, str(d / 'index.html'))

    def meta(slug, updated, title):
        return {'section': 'column', 'slug': slug, 'updated': updated, 'date': updated, 'title': title}

    metas = [meta('old-one', '2026-10-20', '옛 반박 글'),
             meta('new-one', '2026-10-29', '새 반박 글 "집값 급락" 을 따진다'),
             {'section': 'city', 'slug': 'x', 'updated': '2026-10-30', 'date': '2026-10-30', 'title': '도시 글'}]
    assert MC.write_weekly_column(metas, root=str(tmp_path)) is True
    s = io.open(str(d / 'index.html'), encoding='utf-8').read()
    blk = re.search(re.escape(MC.WEEKLY_START) + r'(.*?)' + re.escape(MC.WEEKLY_END), s, re.S).group(1)
    assert 'blog.naver' not in s, '/weekly/ 에 네이버 블로그 링크가 되살아났다'
    assert 'href="/column/new-one/"' in blk and 'old-one' not in blk, blk
    assert '도시 글' not in blk, '해설 칸은 반박 편만 싣는다'
    assert 'href="/%s/"' % MC.REPORTS_DIR in blk, '콘텐츠 허브 줄이 빠졌다'
    assert '&quot;' in blk or '&#x27;' in blk or '"' not in blk.split('<span>')[0], '제목을 그대로 넣었다'
    # 글이 없으면 허브 줄만 남는다(칸이 빈 글을 가리키지 않는다).
    assert MC.write_weekly_column([{'section': 'city', 'slug': 'x', 'updated': '2026-10-30',
                                    'date': '2026-10-30', 'title': '도시 글'}], root=str(tmp_path)) is True
    blk2 = re.search(re.escape(MC.WEEKLY_START) + r'(.*?)' + re.escape(MC.WEEKLY_END),
                     io.open(str(d / 'index.html'), encoding='utf-8').read(), re.S).group(1)
    assert '/column/' not in blk2 and 'href="/%s/"' % MC.REPORTS_DIR in blk2, blk2
    # 표식이 없는 페이지는 건너뛴다(주간 생성기가 아직 자리를 안 낸 회차).
    (d / 'index.html').write_text('<html></html>', encoding='utf-8')
    assert MC.write_weekly_column(metas, root=str(tmp_path)) is False


def test_weekly_generator_leaves_the_commentary_slot_alone():
    """주간 생성기는 해설 칸의 **자리만** 낸다 — 안은 콘텐츠 생성기의 것이라 다시 구워도 그대로다.

    왜 이게 중요한가: 주간 생성기는 뼈대의 'N개 시도'를 모델 수로 맞추는 치환을 한다. 옛 블로그 칸은 그
    치환에 제목이 걸려 '5개 시도만 올랐습니다'를 '16개 시도만'으로 고쳐 인용한 적이 있다(전수리뷰 #26).
    이제는 콘텐츠 생성기가 **뒤에** 쓰므로 구조적으로 안 생기는데, 그 순서를 이 시험이 지킨다.

    무엇을 바꾸면 빨개지나: put_column_slot 이 구간을 비우게 하면, 자리를 '더 둘러보기' 뒤로 옮기면,
      옛 블로그 표식을 걷지 않으면, render 에서 put_column_slot 호출을 지우면.
    픽스처: 저장소 weekly/index.html 에 ① 콘텐츠가 채운 것처럼 꾸민 칸(제목에 모델과 다른 시도 수가 든 글)
      ② 표식을 떼어 낸 판 ③ 옛 블로그 칸을 되살린 판.
    """
    import make_weekly_page as MW
    W, Q = _weekly_week()
    base = io.open(os.path.join(ROOT, 'weekly', 'index.html'), encoding='utf-8', newline='').read()
    n = len(MW.SIDO) - 11
    mine = '<a href="/column/x/">%d개 시도만 올랐습니다</a>' % n
    filled = re.sub(re.escape(MC.WEEKLY_START) + r'.*?' + re.escape(MC.WEEKLY_END),
                    MC.WEEKLY_START + mine + MC.WEEKLY_END, base, flags=re.S)
    out = MW.render(filled, W, Q)
    assert mine in out, '주간 생성기가 해설 칸의 내용을 고쳤다'
    assert out.count(MC.WEEKLY_START) == 1
    rest = out.replace(mine, '')
    assert not [x for x in re.findall(r'(?<!\d)(\d+)개 시도', rest) if int(x) != len(MW.SIDO)], \
        '뼈대 시도 수 치환이 빠졌다'
    # 표식이 없으면 '더 둘러보기' 앞에 빈 자리를 낸다. 다시 구워도 자리가 늘지 않는다.
    stripped = re.sub(re.escape(MC.WEEKLY_START) + r'.*?' + re.escape(MC.WEEKLY_END) + r'\s*', '',
                      base, flags=re.S)
    o2 = MW.render(stripped, W, Q)
    assert o2.count(MC.WEEKLY_START) == 1 and MW.render(o2, W, Q) == o2
    assert o2.index(MC.WEEKLY_START) < o2.index('<h2>더 둘러보기</h2>'), '자리가 더 둘러보기 뒤로 갔다'
    assert re.search(re.escape(MC.WEEKLY_START) + r'\s*' + re.escape(MC.WEEKLY_END), o2), '자리가 비어 있지 않다'
    # 옛 블로그 칸(표식·내용)은 걷는다 — 묵은 글 링크가 남지 않게.
    old = stripped.replace('<h2>더 둘러보기</h2>',
                           '<!--WK:BLOG--><a href="https://blog.naver.com/x/1">옛 글</a><!--/WK:BLOG-->'
                           '<h2>더 둘러보기</h2>', 1)
    o3 = MW.render(old, W, Q)
    assert 'WK:BLOG' not in o3 and 'blog.naver' not in o3, '옛 블로그 칸이 남았다'


def _chart_region(meta, body):
    """그 글이 `chart:moveins` 로 고른 지역과 인자. 없으면 None — 썸네일 지역의 기대값이다."""
    for pre, inner in CT.PH.findall((body or '') + ' ' + (meta.get('summary') or '')):
        parts = [p.strip() for p in inner.split(':') if p.strip()]
        if pre == 'chart' and len(parts) >= 2 and parts[0] == 'moveins':
            return parts[1], parts[1:3]
    return None, None


def test_basic_concepts_chips_sit_above_recent_posts():
    """허브의 '기본 개념' 칩 줄이 사이클·FAQ 를 싣는다(10-30 승인한 다섯 가운데 테스트 3종은 2026-11-14 퀴즈 제거로 뺐다).
    절 제목(.rh2)과 칩(.rchip) 꼴로 최근 글 **위**
    (2026-11-07 디자인 검수 — 맨 아래 13px 중점 한 줄은 40장 카드 뒤 푸터와 같은 꼴이라 입구 구실을 못 했다).

    왜: 상단 탭에서 '사이클'을 빼면서 그 입구를 여기로 옮겼다. 발행 주기가 없는 상시 글이라 입구만 있으면 된다.
    무엇을 바꾸면 빨개지나: 줄에서 한 장을 빼거나, 사이클을 첫째가 아닌 자리로 옮기거나, 최근 글 **아래**로 내리거나, 칩을 중점
    나열로 되돌리면.
    픽스처: 저장소에 구워져 있는 /reports/ 와 손 페이지들의 실제 <title>.
    """
    p = os.path.join(ROOT, MC.REPORTS_DIR, 'index.html')
    if not os.path.exists(p):
        pytest.skip('/reports/ 가 아직 없다')
    page = io.open(p, encoding='utf-8').read()
    row = re.search(r'<section class="hub-basic">.*?<h2 class="rh2">%s</h2><nav class="rchips"[^>]*>(.*?)</nav>'
                    % re.escape(MC.BASIC_H2), page, re.S)
    assert row, "'기본 개념' 칩 줄을 찾지 못했다"
    assert ' · ' not in row.group(1), '기본 개념이 중점 나열이다'
    hrefs = re.findall(r'<a class="rchip" href="([^"]+)"', row.group(1))
    # 기대 목록을 **여기 적는다**. MC.BASIC_PAGES 에서 만들면 상수를 바꿀 때 기대값도 같이 바뀐다(2026-10-30 변이로 확인).
    want = ['/cycle/', '/faq/']
    assert hrefs == want, '기본 개념 줄의 순서·링크가 다르다: %s' % hrefs
    assert row.start() < page.index('<a class="kcard"'), '기본 개념 줄이 최근 글 아래에 있다'
    import html as _h
    for slug in MC.BASIC_PAGES:
        name, _sub = MC._page_title(slug, ROOT)
        assert name and ('>%s</a>' % _h.escape(name)) in row.group(1), '%s 이름이 페이지 제목과 다르다(%r)' % (slug, name)


def test_cycle_page_lights_the_content_tab():
    """사이클 페이지는 탭바에서 '콘텐츠'를 켠다 — 제 탭이 없어졌다고 아무 탭도 안 켜면 길을 잃는다.

    무엇을 바꾸면 빨개지나: /cycle/ 탭바에서 켠 탭을 지우거나 다른 탭을 켜면, 탭바에 '사이클' 칸을
      되살리면(TABS 에 없으므로 test_site_nav 도 함께 빨개진다).
    픽스처: 저장소의 실제 /cycle/index.html.
    """
    import site_nav as N
    p = os.path.join(ROOT, 'cycle', 'index.html')
    if not os.path.exists(p):
        pytest.skip('/cycle/ 이 없다')
    s = io.open(p, encoding='utf-8').read()
    assert 'cycle' not in N.IDS, '탭 정본에 사이클이 되살아났다'
    nav = re.search(r'<nav class="bottomnav">.*?</nav>', s, re.S)
    assert nav, '사이클 페이지에 탭바가 없다'
    on = re.findall(r'<a class="nav-btn on"[^>]*href="([^"]+)"', nav.group(0))
    assert on == [N.HREF['reports']], '사이클 페이지가 켠 탭이 콘텐츠가 아니다: %s' % on


def test_local_card_run_warns_not_to_commit(capsys, monkeypatch):
    """로컬에서 카드를 그리면 '커밋하지 말라'고 알린다. CI 에서는 알리지 않는다(거기서는 커밋이 맞다).

    왜: 같은 데이터·같은 코드인데도 환경에 따라 카드 그림이 달라진다. 2026-10-30 로컬 Windows 와 발행
    워크플로 Linux 가 쉰아홉 장을 서로 다르게 그려, 두 커밋이 서로를 되돌리는 핑퐁이 생겼다. 규칙은
    CLAUDE.md 데이터 원칙에 있고(share/ 는 CI 만 그린다), 생성기를 돌린 사람이 그 자리에서 보게 한다.

    무엇을 바꾸면 빨개지나(둘 다 확인): 경고를 지우면, GITHUB_ACTIONS 가름을 뒤집어 CI 에서도 찍게 하면.
    픽스처: 환경 변수만 바꾼다 — 그림을 그리지 않고 경고 함수와 가름만 밟는다.
    """
    import make_content_cards as CC
    monkeypatch.delenv('GITHUB_ACTIONS', raising=False)
    CC.warn_local_cards(3)
    err = capsys.readouterr().err
    assert 'share/' in err and '커밋' in err, '로컬 경고가 나오지 않는다: %r' % err
    assert 'git checkout -- share/' in err, '되돌리는 방법을 알려 주지 않는다'
    # CI 에서는 부르지 않는다 — main 의 가름을 글자로 확인한다(그림을 그려 보지 않고).
    src = io.open(os.path.join(ROOT, 'tools', 'make_content_cards.py'), encoding='utf-8').read()
    assert re.search(r"if wrote and not os\.environ\.get\('GITHUB_ACTIONS'\):\s*\n\s*warn_local_cards", src), \
        'CI 가름이 사라졌다 — 발행 워크플로가 제 카드를 커밋하지 말라는 경고를 받는다'


def test_claude_md_says_cards_are_ci_only():
    """CLAUDE.md 가 'share/ 는 CI 만 그린다'를 데이터 원칙에 적어 둔다 — 세션마다 읽는 자리다.

    무엇을 바꾸면 빨개지나: 그 줄을 지우면. 규칙이 사람 기억에만 남으면 다음 세션이 또 커밋한다.
    픽스처: 저장소의 실제 CLAUDE.md.
    """
    p = os.path.join(ROOT, 'CLAUDE.md')
    if not os.path.exists(p):
        pytest.skip('CLAUDE.md 가 없다')
    s = io.open(p, encoding='utf-8').read()
    i = s.find('## 데이터 원칙')
    assert i >= 0, 'CLAUDE.md 에 데이터 원칙 절이 없다'
    # 그 절만 잘라 본다 — 문서 끝까지 보면 다른 절에 있는 'share/' 가 걸려 줄을 지워도 통과한다
    # (2026-10-30 변이로 확인).
    j = s.find('\n## ', i + 1)
    sec = s[i:j if j > 0 else len(s)]
    assert 'share/' in sec and 'CI' in sec, "데이터 원칙에 share/ 카드 규칙이 없다"
    assert 'make_content_cards' in sec, '어느 생성기를 말하는지 적혀 있지 않다'


def test_every_built_post_image_points_at_a_real_file():
    """구워진 글 본문의 그림 주소가 저장소의 실제 파일을 가리킨다 — 상대 주소 그림이 깨지지 않는다.

    재현하는 실제 상태(2026-10-30 디자인 리뷰): 단지 글 원고가 `![…](img/x.png)` 를 쓰고 그림은 content/danji/img/
    에만 있는데, 페이지는 /danji/<글>/ 에 구워져 상대 주소가 없는 /danji/<글>/img/x.png 를 가리켰다(15곳 깨짐).
    무엇을 바꾸면 빨개지나: build_page 에서 content_img_src 를 빼면(실제로 확인), 또는 원고가 없는 그림을 가리키면.
    픽스처: 저장소의 구워진 콘텐츠 페이지 전부와, 상대·절대·외부 주소가 섞인 합성 본문.
    """
    import urllib.parse
    got = MC.content_img_src('<img src="img/a.png"><img src="/share/b.png"><img src="https://x/c.png">', 'danji')
    assert re.findall(r'<img src="([^"]+)"', got) == ['/content/danji/img/a.png', '/share/b.png', 'https://x/c.png']
    # 본문 그림은 원본으로 여는 링크로 감싼다(2026-10-31 디자인 리뷰 2차 — 휴대폰에서 표 그림 글자가 4px).
    # 변이: content_img_src 의 링크 감싸기를 지우면 빨개진다(확인).
    assert got.count('<a class="cimg" href="') == 3 and '<a class="cimg" href="/content/danji/img/a.png"' in got
    bad, seen = [], 0
    for sec, slug, _ in CM.built(ROOT):
        page = io.open(os.path.join(ROOT, sec, slug, 'index.html'), encoding='utf-8').read()
        for src in re.findall(r'<img src="([^"]+)"', page):
            if re.match(r'[a-z]+:', src):
                continue
            seen += 1
            rel = urllib.parse.unquote(src.split('?')[0])
            f = os.path.join(ROOT, rel.lstrip('/')) if rel.startswith('/') else os.path.join(ROOT, sec, slug, rel)
            if not os.path.exists(f):
                bad.append('%s/%s: %s' % (sec, slug, src))
    assert not bad, '없는 파일을 가리키는 그림: %s' % bad[:10]


def test_post_dates_on_screen_use_the_two_step_format():
    """글 머리의 작성·갱신일은 '2026년 10월 30일'(day_long), 목록·카드·홈 '최근 리포트'·시도 '이 지역 글'의 갱신일은
    '26.10.30'(day_short)이다 — ISO 꼴 '2026-10-30' 이 화면에 나오지 않는다(CLAUDE.md 날짜 두 단계, 2026-10-30 디자인 리뷰).

    무엇을 바꾸면 빨개지나(실제로 확인): card 의 _day_short 를 meta['updated'] 로 되돌리면.
    픽스처: 생성기를 돌린 저장소의 콘텐츠 허브·글·홈·시도 리포트(게이트와 같은 순서). JSON-LD·RSS 는 ISO 그대로라 보지 않는다.
    """
    pages = [HS.HOME, os.path.join(MC.REPORTS_DIR, 'index.html')]
    pages += [os.path.join(s, g, 'index.html') for s, g, _ in CM.built(ROOT)]
    pages += [os.path.join('zone', z, 'index.html') for z in os.listdir(os.path.join(ROOT, 'zone'))
              if os.path.exists(os.path.join(ROOT, 'zone', z, 'index.html'))]
    iso = re.compile(r'\d{4}-\d{2}-\d{2}')
    bad = []
    for rel in pages:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            continue
        s = io.open(p, encoding='utf-8').read()
        spots = re.findall(r'class="cmeta">(.*?)</p>', s) + re.findall(r'<(?:i|span)>([^<]*갱신)</(?:i|span)>', s) \
            + re.findall(r'class="kc-date">([^<]*)<', s)
        bad += ['%s: %s' % (rel, x) for x in spots if iso.search(x)]
    assert not bad, '화면 날짜가 ISO 꼴이다: %s' % bad[:8]


def test_content_check_notes_off_canon_words_without_failing():
    """원고 검사(content_check)가 '적정 입주량'·'적정 대비'·'N가구'를 알림(※)으로 짚되 고칠 곳(종료 코드)에 세지 않는다.
    생성기가 굽는 표 머리·카드·설명은 정본 낱말(적정물량)을 쓴다(2026-10-30 디자인 리뷰).

    무엇을 바꾸면 빨개지나(실제로 확인): TERM_NOTES 에서 '가구' 규칙을 지우면, content_tables 표 머리를 '적정 대비'로 되돌리면.
    픽스처: 세 낱말이 든 합성 원고 글과 content_tables 의 입주 표 머리.
    """
    import content_check as CC
    notes = CC.term_notes('첫 줄\n적정 입주량 600세대, 적정 대비 34%\n계획 2,056가구\n적정물량 대비 50%')
    assert [ln for ln, _ in notes] == [2, 2, 3], notes
    import content_tables as CT
    src = io.open(os.path.join(ROOT, 'tools', 'content_tables.py'), encoding='utf-8').read()
    assert "'적정 대비'" not in src and '적정 입주량 %s' not in src, '생성기가 옛 낱말을 굽는다'
    assert CT is not None
    # 2026-11-07 원고 규칙 세 가지도 알림이다(옛 양식 원고 — 다른 작성 세션이 같은 꼴로 올렸다: 전주·원주 도시 편).
    # 변이(실제로 확인): 세 규칙 가운데 하나를 TERM_NOTES 에서 지우면 줄 목록이 달라진다.
    more = CC.term_notes('제목은 적정의 {{v:share3:전주}}입니다\n본문\n## 더 보기\n![단지 시세 화면](img/x.png)\n적정물량의 30%')
    assert [ln for ln, _ in more] == [1, 3, 4], more
    # 자리표 뒤 조사 두 가지(2026-11-20 — 화성·고양·성남 '43%이라', 서울·군포·안양·제주 '연속 상승(…)로'). 맞게 쓴 줄은 알리지 않는다.
    # 변이(실제로 확인): 두 규칙 가운데 하나를 지우면 줄 목록이 달라진다.
    pp = CC.term_notes('적정물량의 {{v:share3:화성}}이라 모자랍니다\n전세가 {{v:streak:군포:전세}}로 드러납니다\n'
                       '적정물량의 {{v:share3:화성}}라 모자랍니다\n전세가 {{v:streak:군포:전세}}으로 드러납니다')
    assert [ln for ln, _ in pp] == [1, 2], pp


def test_post_layout_reads_as_an_article():
    """글 페이지 배치(2026-10-30 디자인 리뷰 3차) — 읽는 단·표 정렬·칩·도시 이름 붙은 입주 카드.

    재현한 실제 상태: 글이 넓은 단(wide)이라 1280px 에서 한 줄이 70자를 넘었고, 표의 글자 열('경로')이 오른쪽 정렬, 칩 첫 칸
    '콘텐츠'가 섹션처럼 읽혔으며 허브 입구와 칩 목록이 달랐다(지금은 둘 다 TOPICS 의 질문 넷이다). 단지·GTX 글의 입주 카드
    '2027년 입주 640세대'는 단지 세대수로 읽혔다.
    2026-12-01 부터 글은 두 단(post — 1200px 이상에서 본문 + 오른쪽 요약·목차)이고, 열이 많은 표가 있는 글만 한 단(read)이다.
    변이(각각 실제로 확인): build_page 의 desk= 를 빼면(기본 wide), _text_cols 가 빈 집합을 내면, 첫 칩을 '콘텐츠'로 되돌리면,
    content_tables 카드 이름에서 도시 이름을 빼면 빨개진다.
    픽스처: 숫자·글자 열이 섞인 합성 표와 저장소의 구워진 글·실제 자료.
    """
    rows = [['판교', '22분', '신분당선 환승'], ['삼성', '49분', 'GTX-A 직결'], ['서울역', '1시간 2분', '경부선']]
    assert MC._text_cols(rows) == {2}
    html_t = MC._table_html(['업무지구', '시간', '경로'], rows)
    assert '<th scope="col" class="tx">업무지구</th><th scope="col">시간</th><th scope="col" class="tx">경로</th>' in html_t
    # 본문 그림은 단 폭을 넘지 않는다 — 그림 주소를 고친 뒤 원본 폭(1,900~2,500px) 그대로 그려져 페이지가 옆으로 넘쳤다.
    assert re.search(r'\.cbody img\{[^}]*max-width:100%', MC.EXTRA_CSS), '본문 그림에 최대 폭이 없다'
    chips = MC.section_chips('city')
    assert re.findall(r'class="rchip[^"]*" href="[^"]*">([^<]+)<', chips)[0] == '전체'
    assert re.findall(r'>([^<]+)</a>', chips)[1:] == [short for _k, _q, short, _s in MC.TOPICS]
    for sec, slug, _ in CM.built(ROOT):
        page = io.open(os.path.join(ROOT, sec, slug, 'index.html'), encoding='utf-8').read()
        wide = any(t.count('scope="col"') >= 8 for t in re.findall(r'<thead.*?</thead>', page, re.S))
        assert 'data-desk="%s"' % ('read' if wide else 'post') in page, '%s/%s 의 데스크톱 배치가 다르다' % (sec, slug)
    data = CT.load()
    city = sorted((data.get('cities') or {}).get('by_city') or {}) if isinstance(data.get('cities'), dict) else []
    for name in city[:1] or ['수원']:
        try:
            spec = CT.chart(data, 'moveins', [name])
        except CT.TableError:
            continue
        labs = [k for k, _ in spec['cards'] if '입주' in k]
        assert labs and all(k.startswith(name) for k in labs), labs


def test_content_check_notes_post_layout_without_failing():
    """원고 배치 알림(content_check.layout_notes) — 결론 상자와 같은 첫 문단, 첫 소제목 앞 도시 입주 그림(단지·GTX),
    본문 앞쪽 방법론 절. 원고 구조는 작성 세션의 몫이라 알림만 하고 종료 코드에 세지 않는다.
    변이(실제로 확인): OFF_TOPIC_CITY_CHART 에 'city' 를 넣으면 도시 편 원고에도 알림이 떠 셋째 단정이 빨개진다.
    픽스처: 합성 원고 셋.
    """
    import content_check as CC
    front = '---\ntitle: t\n---\n'
    body = ('동탄역 도보 15분 이내 아파트 14곳 가운데 24평형은 세 곳입니다.\n\n{{chart:moveins:화성}}\n\n'
            '## 고른 기준\n\n- 범위\n\n## 출퇴근\n\n' + '본문 문단입니다. ' * 20 + '\n\n## 학군\n\n' + '본문 문단입니다. ' * 20 + '\n')
    got = [w for _, w in CC.layout_notes(front + body, '동탄역 도보 15분 이내 아파트 14곳 가운데 24평형은 세 곳입니다', 'gtx')]
    assert any('결론 상자' in w for w in got) and any('도시 입주' in w for w in got) and any('방법론' in w for w in got), got
    assert not CC.layout_notes(front + body, '전혀 다른 요약 문장', 'city') or \
        not any('도시 입주' in w for _, w in CC.layout_notes(front + body, '전혀 다른 요약', 'city'))
    assert CC.layout_notes(front + '## 출퇴근\n\n본문\n', '', 'danji') == []


# ── ⑧ 2026-11-05 콘텐츠 구조 개편 — 양식·카드·입구·연결 ──────────────────────────────────────────────
def test_front_matter_v2_fields_are_validated(tmp_path):
    """새 다섯 항목(tldr·audience·key·city·topic)은 필수이고 길이·모양을 잰다. lenient 는 옛 양식을 그대로 읽는다.

    무엇을 바꾸면 빨개지나(각각 실제로 확인): REQUIRED_V2 에서 항목을 빼면(첫 단정), validate_v2 의 길이 검사 하나를
    지우면(그 변이), validate 가 lenient 를 무시하면(마지막 단정).
    픽스처: 올바른 원고에서 항목을 하나씩 지우거나 어긋나게 바꾼 판.
    """
    for key in CM.REQUIRED_V2:
        lines, skip = [], False
        for l in FRONT.split('\n'):
            if l.startswith(key + ':'):
                skip = True
                continue
            if skip and (l.startswith('  ') or l.startswith('- ')):
                continue
            skip = False
            lines.append(l)
        p = _write(tmp_path, '\n'.join(lines), slug='miss-' + key)
        with pytest.raises(CM.ContentError) as e:
            CM.read(p)
        assert key in str(e.value), '%s 가 빠졌는데 다른 오류가 났다: %s' % (key, e.value)
        assert CM.read(p, lenient=True)[0]['title'], 'lenient 가 옛 양식을 못 읽는다'
    cases = [
        ('title: 시험용 글 제목', 'title: ' + '가' * (CM.TITLE_MAX + 1), 'title'),
        ('  - 셋째 줄 전망입니다\n', '', 'tldr'),
        ('  - 첫째 줄 결론입니다', '  - ' + '가' * (CM.TLDR_MAX + 1), 'tldr'),
        ('audience: 2027년 인천 전세 시점을 재는 실수요자', 'audience: ' + '가' * (CM.AUDIENCE_MAX + 1), 'audience'),
        ('  - label: 2027년 입주', '  - label: ' + '가' * (CM.KEY_MAX + 1), 'key'),
        ('  - 인천 연수구', '  - 인천 연수구\n  - 인천 남동구\n  - 인천 서구\n  - 인천 부평구', 'city'),
        ('topic: moveins', 'topic: whatever', 'topic'),
    ]
    for old, new, word in cases:
        assert old in FRONT
        p = _write(tmp_path, FRONT.replace(old, new), slug='bad-' + word)
        with pytest.raises(CM.ContentError) as e:
            CM.read(p)
        assert word in str(e.value), (word, str(e.value))
    meta = CM.read(_write(tmp_path))[0]
    assert meta['key'] == {'label': '2027년 입주', 'value': '{{v:moveins:인천:2027}}'} and meta['city'] == ['인천 연수구']
    # 시도 전체 글은 city 를 비우고 region 을 둔다 — 그때 카드 지역 칩은 '서울 전체'.
    whole = FRONT.replace('  - 인천 연수구\n', '').replace('region: 인천', 'region: 서울')
    meta = CM.read(_write(tmp_path, whole, slug='whole-x'))[0]
    assert meta['city'] == [] and MC.post_cities(meta) == ['서울 전체']


def test_filled_lengths_are_checked_after_placeholders():
    """자리표를 채운 뒤 길이를 다시 잰다 — 원고 검사는 자리표를 빼고 재므로 채운 값이 넘치는 일은 여기서만 잡힌다.

    무엇을 바꾸면 빨개지나: check_lengths 가 key.value 를 보지 않으면. 픽스처: 채우면 12자를 넘는 key.value.
    """
    meta = {'title': 't', 'audience': 'a', 'tldr': ['x'], 'key': {'label': '입주', 'value': '가' * (CM.KEY_MAX + 1)}}
    with pytest.raises(CT.TableError) as e:
        CT.check_lengths(meta)
    assert 'key.value' in str(e.value)
    assert CT.check_lengths({'title': 't', 'tldr': ['x'], 'key': {'label': 'l', 'value': 'v'}})


def test_card_markup_chips_hook_key_and_date():
    """카드 한 장 — 지역 칩(첫 도시, 둘 이상이면 '외 N'), 질문 칩(TOPICS 의 짧은 이름), 결론 제목, 핵심 숫자, 작성일 '26.11.1',
    data-city 에 모든 도시. 시도 글(city 없음)은 '서울 전체'.

    무엇을 바꾸면 빨개지나: card 에서 '외 N' 을 빼거나, 날짜를 ISO 로 되돌리거나, data-city 에 첫 도시만 넣으면.
    """
    m = {'section': 'gtx', 'slug': 'x', 'title': '결론 제목', 'date': '2026-11-01', 'updated': '2026-11-05',
         'city': ['화성 동탄구', '수원 영통구'], 'topic': 'first-home', 'key': {'label': '필요 현금', 'value': '8억~'}}
    c = MC.card(m)
    assert '<span class="kc-chip">화성 동탄구 외 1</span>' in c and '<span class="kc-chip kc-t">역세권 첫 집</span>' in c
    assert '<b class="kc-hook">결론 제목</b>' in c and '<strong>8억~</strong><small>필요 현금</small>' in c
    # 카드 날짜는 작성일(date)이다 — 갱신일(26.11.5)이 아니라 26.11.1(2026-11-07 대표 승인: 일괄 갱신 뒤 모든 카드가 같은 날이었다).
    # 변이: card 의 _day_short(meta['date']) 를 meta['updated'] 로 되돌리면 빨개진다.
    assert '<i class="kc-date">26.11.1</i>' in c and '26.11.5' not in c, c
    assert 'data-city="화성 동탄구|수원 영통구"' in c and 'data-topic="first-home"' in c
    w = MC.card({'section': 'column', 'slug': 'y', 'title': 't', 'date': '2026-11-01', 'updated': '2026-11-02', 'region': '서울'})
    assert '<span class="kc-chip">서울 전체</span>' in w and 'kc-key' not in w and '발언 검증' in w


def test_region_box_links_the_zone_the_map_and_the_city_post():
    """글 끝 '이 지역 더 보기'(양방향 연결의 글 쪽) — 시도 리포트, 홈 시세 지도(시군구 하나면 그 칸, 구 여럿인 시는 지도),
    같은 도시의 입주물량 글.

    무엇을 바꾸면 빨개지나: _sgg_anchor 가 구 여럿인 시에서 첫 구 코드를 쓰면(둘째 단정), region_box 가 다른 도시의 글을
    묶으면(셋째 단정).
    """
    data = CT.load()
    gtx = {'section': 'gtx', 'slug': 'g', 'title': 'G', 'region': '경기', 'city': ['화성 동탄구'], 'topic': 'first-home',
           'date': '2026-11-01', 'updated': '2026-11-01'}
    city = {'section': 'city', 'slug': 'hwaseong-x', 'title': '화성 입주', 'region': '화성', 'city': ['화성'], 'topic': 'moveins',
            'date': '2026-11-01', 'updated': '2026-11-01'}
    other = dict(city, slug='suwon-x', title='수원 입주', region='수원', city=['수원'])
    box = MC.region_box(gtx, data, [other, city])
    assert '/zone/' in box and '/city/hwaseong-x/' in box and '/city/suwon-x/' not in box
    code = CT.sgg_codes(data, '화성 동탄구')[0][0]
    assert '/#stats-market-week~%s' % code in box
    assert MC._sgg_anchor(data, '수원')[0] == '/#stats-market-week', '구가 여럿인 시가 첫 구로 간다'
    assert MC._sgg_anchor(data, '없는동네')[0] == '/#stats-market-week'


def test_zones_of_groups_a_post_by_region_and_cities():
    """시도 묶음은 region 의 시도와 city 마다의 시도다 — 분당 단지 글은 경기에, 구미 도시 글은 경북에, 서울 반박 글은 서울에.

    무엇을 바꾸면 빨개지나: zones_of 가 city 를 보지 않으면(region 없는 글이 어디에도 안 묶인다).
    """
    assert MC.zones_of({'section': 'danji', 'region': '경기', 'city': ['성남 분당구']}) == {'경기'}
    assert MC.zones_of({'section': 'city', 'region': '구미', 'city': ['구미']}) == {'경북'}
    assert MC.zones_of({'section': 'column', 'region': '서울', 'city': []}) == {'서울'}
    assert MC.zones_of({'section': 'gtx', 'city': ['화성 동탄구']}) == {'경기'}


def test_questions_and_city_chips_count_from_the_posts():
    """'질문으로 찾기' 넷은 TOPICS 순이고 글 수·최신 결론 둘을 글에서 세며, '지역으로 찾기' 칩은 시도별로 묶인다.

    무엇을 바꾸면 빨개지나: questions_block 이 글 없는 질문을 빼면(입구가 사라진다), city_chips 가 시도 묶음을 잃으면.
    """
    metas = [{'section': 'city', 'slug': 'a', 'title': 'A 결론', 'city': ['구미'], 'topic': 'moveins', 'date': '2026-11-01', 'updated': '2026-11-03'},
             {'section': 'city', 'slug': 'b', 'title': 'B 결론', 'city': ['수원'], 'topic': 'moveins', 'date': '2026-11-01', 'updated': '2026-11-02'},
             {'section': 'gtx', 'slug': 'c', 'title': 'C 결론', 'city': ['화성 동탄구'], 'topic': 'first-home', 'date': '2026-11-01', 'updated': '2026-11-01'}]
    q = MC.questions_block(metas)
    assert re.findall(r'class="qc-n">([^<]*)<', q) == ['글 2편', '글 1편', '준비 중', '준비 중']
    assert q.index('A 결론') < q.index('B 결론')
    chips = MC.city_chips(metas)
    assert '<em>경기</em>' in chips and '<em>경북</em>' in chips
    assert chips.index('<em>경기</em>') < chips.index('<em>경북</em>'), '시도 표시 순서(DISPLAY_ORDER)가 아니다'
    assert chips.count('data-city=') == 4 and 'data-city="수원"' in chips
    assert chips.count('data-sido="경기"') == 2 and chips.count('class="rchip cf-sd"') == 2, '시도 단추(첫 줄)와 그 도시 줄이 짝이어야 한다'


def test_lead_thumb_is_stripped_from_the_body():
    """본문 첫 줄의 제목 카드 그림(img/<slug>-thumb.png)은 빼고 굽는다 — 제목이 글 머리와 그림에서 두 번 보였다.

    무엇을 바꾸면 빨개지나: strip_lead_thumb 가 첫 줄만 보지 않고 본문 중간 그림까지 빼면(셋째 단정).
    """
    assert MC.strip_lead_thumb('![요약](img/x-thumb.png)\n\n## 핵심\n') == '## 핵심\n'
    assert MC.strip_lead_thumb('\n![요약](img/x-thumb.png)\n문단\n') == '문단\n'
    assert MC.strip_lead_thumb('문단\n\n![요약](img/x-thumb.png)\n') == '문단\n\n![요약](img/x-thumb.png)\n'


def test_content_check_is_strict_by_default_and_lenient_on_request(tmp_path):
    """원고 검사는 새 양식을 기본으로 묻고(옛 양식은 기다림 줄로 알린다), --lenient 일 때만 묻지 않는다. 생성기는 옛 양식 글을
    건너뛰지 않고 경고와 함께 굽는다.

    무엇을 바꾸면 빨개지나: check_post 가 lenient 를 기본으로 두면(첫 단정), collect 가 옛 양식 글을 건너뛰면(셋째 단정).
    픽스처: 옛 양식(다섯 항목 없음) 원고 하나.
    """
    import content_check as CC
    old = '\n'.join(l for l in FRONT.split('\n') if not re.match(r'^(tldr|audience|key|city|topic):|^  ', l))
    p = _write(tmp_path, old, slug='old-x')
    data = CT.load()
    problems, waits, _r = CC.check_post(p, data, root=str(tmp_path))
    assert not problems and len(waits) == 1 and 'tldr' in waits[0][1] and '카드' in waits[0][1], (problems, waits)
    assert CC.check_post(p, data, root=str(tmp_path), lenient=True)[1] == []
    # 생성기는 그 글을 건너뛰지 않고 옛 양식으로 굽는다(경고) — 다른 세션의 옛 양식 글 한 편이 발행을 막지 않는다(11-06).
    old_format = []
    posts, skipped = MC.collect(root=str(tmp_path), old_format=old_format)
    assert [m['slug'] for _s, m, _b in posts] == ['old-x'] and skipped == [] and old_format == ['city/old-x']
    c = MC.card(posts[0][1])
    assert 'kc-key' not in c and '입주물량' in c, c


def test_readme_documents_the_v2_fields():
    """content/README.md 가 새 다섯 항목과 상한을 적는다 — 작성 세션이 읽는 유일한 안내다."""
    s = io.open(os.path.join(ROOT, 'content', 'README.md'), encoding='utf-8').read()
    for k in CM.REQUIRED_V2:
        assert ('%s:' % k) in s, '%s 안내가 없다' % k
    for k in ('moveins', 'first-home', 'redevelop', 'claim'):
        assert k in s
    assert str(CM.TITLE_MAX) in s and str(CM.TLDR_MAX) in s


def _city_json(root=None):
    return json.load(io.open(os.path.join(root or ROOT, 'tools', 'data', 'city_moveins.json'),
                             encoding='utf-8'))


def test_three_year_window_starts_the_year_after_the_list_begins():
    """3년 창은 자료의 기준월 **다음 해**부터 세 해다 — 연도를 코드에 박지 않는다.

    왜 창을 자료에서 뽑나. 글이 `{{v:share3:청주}}` 라고만 적으면 해가 바뀌어도 그 글은 늘 '앞으로 3년'을
    말한다. 창을 코드에 박으면 2028년이 와도 옛 3년을 말한다(2026-09-11 교훈: 시험·코드에 현재 모델을
    박지 말 것).
    무엇을 바꾸면 빨개지나: 창 길이를 바꾸거나 시작 해를 한 해 밀면.
    픽스처: tools/data/city_moveins.json 의 start 를 직접 읽어 따로 계산한다.
    """
    y0 = int(_city_json()['start'][:4])
    assert CT.FUT_YEARS == 3, '3년 합계인데 창이 %d년이다' % CT.FUT_YEARS
    assert CT._future_years(CT.load()) == tuple(str(y0 + 1 + i) for i in range(3)), \
        '3년 창이 자료의 기준월 다음 해부터가 아니다'


def test_three_year_sum_for_a_city_matches_the_data():
    """도시의 `v:moveins3`·`v:share3` 가 자료의 세 해 합과 적정물량 3년치에서 나온다.

    왜: 글쓴이가 손으로 셈하면 글마다 숫자가 갈린다(대표 지시 11-05 로 모든 연재가 이 수를 적게 됐다).
    무엇을 바꾸면 빨개지나: 합에서 한 해를 빼면, 적정물량에 3을 곱하지 않으면(한 해치로 나누면 세 배가
      된다), 단위를 빼면.
    픽스처: 저장소의 실제 city_moveins.json 에서 **따로 계산**한다 — 기대값을 박지 않는다.
    """
    data = CT.load()
    want = CT._future_years(data)
    cities = _city_json().get('cities') or {}
    full = [n for n, f in sorted(cities.items())
            if all(y in (f.get('by_year') or {}) for y in want)]
    if not full:
        pytest.skip('세 해가 모두 있는 도시가 자료에 없다')
    n = full[0]
    f = cities[n]
    tot = sum(int(f['by_year'][y]) for y in want)
    assert CT.value(data, 'moveins3', [n]) == CT.num(tot) + '세대'
    assert CT.value(data, 'share3', [n]) == '%d%%' % int(round(tot / float(f['need'] * 3) * 100))
    # 한 해치 적정물량으로 나누는 실수를 걸러 둔다 — 그러면 세 배가 되고 글이 '300%' 를 말한다.
    one = '%d%%' % int(round(tot / float(f['need']) * 100))
    assert CT.value(data, 'share3', [n]) != one or f['need'] == 0, \
        '3년 합을 한 해 적정물량으로 나눴다'
    # 연도를 적으면 거부한다 — 창은 자료가 고른다.
    for kind in ('share3', 'moveins3'):
        with pytest.raises(CT.TableError):
            CT.value(data, kind, [n, want[0]])
        with pytest.raises(CT.TableError):       # 표가 아니라 값이다
            CT.table(data, kind, [n])


def test_three_year_sum_for_a_sido_is_the_sites_own_future_window():
    """시도의 3년 합계는 사이트 모델의 '앞으로 H분기'를 그대로 쓴다 — 홈 판정과 같은 수다.

    왜: 따로 세면 글과 홈이 다른 말을 한다. supply 표의 '앞으로 N분기 지어질 물량' 줄이 분자이고,
    분기 적정물량 × H 가 분모다.
    무엇을 바꾸면 빨개지나: 분모를 ref×4(한 해치)로 바꾸면, 분자를 입주물량 표의 세 해 합으로 바꾸면,
      H 가 12분기가 아닐 때도 '3년'이라 말하게 하면.
    픽스처: 저장소의 실제 data-core.js(ADV.sido.zones)에서 따로 계산한다.
    """
    data = CT.load()
    z = {x['z']: x for x in (data['sido'].get('zones') or [])}
    key = next((k for k in ('서울', '인천', '전국') if k in z), None) or sorted(z)[0]
    H = data['sido'].get('H')
    assert H == 12, '사이트 모델의 앞으로 %s분기가 3년이 아니다 — share3 의 이름부터 다시 볼 것' % H
    fut, ref = int(z[key]['fut']), z[key]['ref']
    assert CT.value(data, 'moveins3', [key]) == CT.num(fut) + '세대'
    assert CT.value(data, 'share3', [key]) == '%d%%' % int(round(fut / float(ref * H) * 100))
    # supply 표의 그 줄과 같은 수여야 한다(글이 표와 다른 말을 하지 않게).
    _, body, _ = CT.table(data, 'supply', [key])
    row = dict((r[0], r[1]) for r in body)
    assert row['앞으로 %d분기 지어질 물량' % H] == CT.num(fut) + '세대'
    # H 가 3년이 아니게 되면 조용히 다른 길이를 재지 않고 막는다.
    bad = {'sido': dict(data['sido'], H=8), 'cities': data.get('cities') or {}}
    with pytest.raises(CT.TableError):
        CT.value(bad, 'share3', [key])


def test_a_year_not_published_yet_is_a_wait_not_an_error(tmp_path):
    """창 안의 해가 아직 공개 목록에 없으면 **기다림**이다 — 원고를 올릴 수 있어야 한다.

    왜: 입주 예정 목록은 앞으로 갈수록 얇다. 2029년분이 없는 도시의 글을 오류로 막으면 그 글은 분양이
    끝날 때까지 올릴 수조차 없다(2026-10-29 군포 때와 같은 순환). 그래서 검사는 `…` 로 넘기고 생성기는
    그 글만 건너뛰며, 자료가 들어온 회차에 저절로 구워진다(총괄 요청 11-05).

    무엇을 바꾸면 빨개지나: PendingYear 를 그냥 TableError 로 되돌리면, 검사기가 기다림을 고칠 곳으로
      세면, 없는 해를 0 으로 때워 합을 내면(글이 틀린 3년 합을 말한다).
    픽스처: 실제 도시 하나에서 창의 마지막 해를 **지운** 자료를 지어 쓴다 — 오늘 자료에 그런 도시가
      있는지에 기대지 않는다.
    """
    data = CT.for_post(CT.load(), {'date': '2026-11-05'})      # 아래 모의 글의 작성일 — 창은 자료가 아니라 글이 정한다
    want = CT._future_years(data)
    cities = dict(_city_json().get('cities') or {})
    full = [n for n, f in sorted(cities.items())
            if all(y in (f.get('by_year') or {}) for y in want)]
    if not full:
        pytest.skip('세 해가 모두 있는 도시가 자료에 없다')
    name = full[0]
    thin = json.loads(json.dumps(cities[name]))
    thin['by_year'].pop(want[-1])
    d2 = dict(data, cities={'start': (data.get('cities') or {}).get('start'),
                            'cities': dict(cities, **{name: thin})})
    assert issubclass(CT.PendingYear, CT.Pending) and issubclass(CT.Pending, CT.TableError), \
        '기다림이 TableError 의 하위가 아니다 — 배치가 그 글에서 죽는다'
    for kind in ('share3', 'moveins3'):
        with pytest.raises(CT.PendingYear):
            CT.value(d2, kind, [name])
    # 없는 해를 0 으로 때우지 않는다: 합이 세 해가 다 있을 때보다 작아지는 일이 없어야 한다.
    with pytest.raises(CT.PendingYear):
        CT.city_moveins3_n(d2, thin, name)
    # 그 해가 다시 들어오면 그대로 나온다.
    assert CT.value(data, 'share3', [name]).endswith('%')

    # 검사기는 그 글을 '고칠 곳'으로 세지 않는다.
    import content_check as CC
    d = tmp_path / 'content' / 'city'
    d.mkdir(parents=True)
    (d / 'wait3.md').write_text(
        '---\ntitle: "%s 모의 글"\n'
        'summary: "%s 의 3년 입주 합계를 공급 데이터와 함께 봅니다. 숫자는 국가 통계에서 옵니다."\n'
        'date: "2026-11-05"\nupdated: "2026-11-05"\nsection: "city"\nregion: "%s"\n'
        'tldr:\n  - 결론\n  - 근거\n  - 전망\naudience: 독자\nkey:\n  - label: 3년 합계\n    value: "{{v:share3:%s}}"\n'
        'city:\n  - %s\ntopic: moveins\n---\n\n'
        '3년 합계는 적정물량의 {{v:share3:%s}} 입니다.\n' % (name, name, name, name, name, name),
        encoding='utf-8')
    problems, waits, _ = CC.check_post(str(d / 'wait3.md'), d2, root=str(tmp_path))
    assert not problems and len(waits) == 1, '기다림이 고칠 곳으로 잡혔다: %s' % (problems,)


def test_the_moveins_chart_carries_the_three_year_line(tmp_path):
    """`{{chart:moveins:…}}` 아래에 3년 합계 한 줄이 따라붙고, 글자로만 나가는 곳에도 같은 문장이 간다.

    왜: 카드는 세 칸까지라(좁은 화면에서 줄이 늘어난다) 넷째를 넣으면 '흐름' 카드가 밀려난다. 그래서
    각주 아래 한 줄로 둔다. 대체 텍스트(alt)에도 넣어야 llms-full.txt 가 같은 문장을 받는다.
    무엇을 바꾸면 빨개지나: 그 줄을 빼면, alt 에서 빼면, 자료가 얇은 도시에서 그림까지 막으면.
    픽스처: 세 해가 다 있는 도시와, 마지막 해를 지운 자료를 함께 쓴다.
    """
    data = CT.load()
    want = CT._future_years(data)
    cities = dict(_city_json().get('cities') or {})
    full = [n for n, f in sorted(cities.items())
            if all(y in (f.get('by_year') or {}) for y in want)]
    if not full:
        pytest.skip('세 해가 모두 있는 도시가 자료에 없다')
    name = full[0]
    spec = CT.chart(data, 'moveins', [name])
    assert len(spec.get('cards') or []) <= 3, '카드가 세 칸을 넘었다'
    foot = spec.get('foot')
    assert foot and '3년 합계' in foot and '적정물량 대비' in foot, '3년 합계 줄이 없다: %r' % foot
    assert want[0] in foot and want[-1] in foot, '어느 세 해인지 적지 않았다: %r' % foot
    assert CT.value(data, 'share3', [name]) in foot, '그 줄의 비율이 자리표와 다르다'
    assert foot in spec['alt'], '대체 텍스트에 그 줄이 없다 — llms-full.txt 가 못 받는다'
    # 페이지에 실제로 실린다.
    html_out = MC._chart_html(spec)
    assert foot in html_out and 'cfoot3' in html_out, '그림 아래에 그 줄이 보이지 않는다'
    # 자료가 얇으면 그 줄만 빠지고 그림은 그대로 나온다.
    thin = json.loads(json.dumps(cities[name]))
    thin['by_year'].pop(want[-1])
    d2 = dict(data, cities={'start': (data.get('cities') or {}).get('start'),
                            'cities': dict(cities, **{name: thin})})
    s2 = CT.chart(d2, 'moveins', [name])
    assert not s2.get('foot'), '세 해가 안 찼는데 3년 합계를 적었다'
    assert s2['series'][0]['points'], '그림까지 막혔다 — 그 줄만 빠져야 한다'


def test_neighbors_and_region_box_skip_posts_that_did_not_build(tmp_path, monkeypatch):
    """본문 자리표를 못 채워 건너뛴 글로는 '이전·다음 글'도 '이 지역 더 보기'도 걸지 않는다.

    실제 상태: 단지 글 광명 철산13 은 광명 2028년 입주가 목록에 아직 없어 11-06 부터 건너뛰는데, 이웃 두 편
    (백송·상계6)의 '이전·다음 글'이 그 글을 가리켜 404 였다(2026-11-12 SEO 점검). 이웃을 거르기 **전** 목록에서 골랐다.
    변이(실제로 확인): main() 의 첫 바퀴(ok 거르기)를 지우고 옛 try/except 로 되돌리면 빨개진다.
    픽스처: 같은 섹션의 글 셋(a·b·c, 날짜순)에서 가운데 b 만 build_page 가 TableError 를 낸다. 쓰기 자리는 tmp_path.
    """
    posts = [('danji', {'slug': s, 'date': '2026-11-0%d' % i, 'updated': '2026-11-0%d' % i,
                         'section': 'danji', 'title': s}, 'body')
             for i, s in enumerate('abc', 1)]
    calls = []

    def fake_build(meta, body, data, prev=None, nxt=None, others=None, board=None):
        if meta['slug'] == 'b':
            raise CT.TableError('자리표를 못 채움')
        calls.append((meta['slug'], prev and prev['slug'], nxt and nxt['slug'],
                      None if others is None else sorted(m['slug'] for m in others)))
        return '<html></html>', '2026-11-01'

    monkeypatch.setattr(MC, 'ROOT', str(tmp_path))
    monkeypatch.setattr(MC, 'collect', lambda strict=False, old_format=None: (list(posts), []))
    monkeypatch.setattr(MC.CT, 'load', lambda: {})
    monkeypatch.setattr(MC.CT, 'fill_meta', lambda meta, data: meta)
    monkeypatch.setattr(MC.CT, 'check_lengths', lambda meta: meta)
    monkeypatch.setattr(MC, 'build_page', fake_build)
    monkeypatch.setattr(MC, 'build_index', lambda sec, metas, data=None: ('<html></html>', None))
    monkeypatch.setattr(MC, 'build_reports', lambda metas, data: ('<html></html>', None))
    monkeypatch.setattr(MC.SP, 'read_old', lambda fp: None)
    monkeypatch.setattr(MC.SP, 'keep_dates', lambda page, old, lm: (page, lm, False))
    monkeypatch.setattr(MC.I, 'update_sitemap', lambda entries, gone=(): None)
    for name in ('write_home_recent', 'write_zone_posts', 'write_weekly_column', 'write_moveins_cities'):
        monkeypatch.setattr(MC, name, lambda metas: 0)
    assert MC.main() == 0
    final = {slug: (p, n, o) for slug, p, n, o in calls if o is not None}
    assert set(final) == {'a', 'c'}, calls
    assert final['a'][1] == 'c' and final['c'][0] == 'a', final
    assert all('b' not in o for _p, _n, o in final.values()), final
    assert not (tmp_path / 'danji' / 'b').exists()


def test_list_pages_are_collection_pages_and_posts_stay_articles():
    """콘텐츠 허브(/reports/)와 섹션 목록(/city/ 등)의 JSON-LD 는 CollectionPage, 글은 Article 그대로다(2026-11-12 SEO 점검 —
    목록 여섯 장이 Article 이었다).
    변이(실제로 확인): build_index·build_reports 의 kind='CollectionPage' 를 빼면 빨개진다.
    픽스처: 저장소의 실제 원고(구워진 글의 메타)로 메모리에서 구운 목록 둘."""
    metas = _built_metas()
    if not metas:
        pytest.skip('구워진 글이 아직 없다')

    def first_ld(page):
        return json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))[0]
    sec = metas[0]['section']
    for page in (MC.build_index(sec, [m for m in metas if m['section'] == sec])[0], MC.build_reports(metas, CT.load())[0]):
        ld = first_ld(page)
        assert ld['@type'] == 'CollectionPage' and 'mainEntityOfPage' not in ld and ld['url'].startswith('https://'), ld
    assert json.loads(I_ld := MC.I.ld_pack('h', 'd', 'https://x/', 'c', '2026-11-01'))[0]['@type'] == 'Article', I_ld


def test_area_sum_adds_moveins_and_need_before_dividing():
    """생활권 합산 `{{v:share3:갑+을}}` 은 입주 세대와 적정물량을 **각각 더한 뒤** 나눈다(2026-12-06 대표 지적:
    과천처럼 인구가 적은 도시는 혼자 재면 304% 로 넘쳐 보이지만, 이웃과 한 생활권으로 보면 그렇지 않다).

    무엇을 바꾸면 빨개지나: 도시별 비율을 평균하면(작은 도시의 큰 비율이 그대로 끌어올린다), 한 곳이 아직
      공개 전인 해를 0 으로 때우면(기다림이 아니라 낮은 값을 말한다), 광역시(시도 키)를 받으면(산식이 다르다).
    픽스처: 적정물량 100 의 작은 도시(입주 900)와 1,000 의 큰 도시(입주 300)를 지어 쓴다 — 평균하면 165%,
      더해서 나누면 36% 로 갈린다. 창의 해는 실제 자료의 기준월에서 뽑는다.
    """
    data = CT.load()
    want = CT._future_years(data)
    last = want[-1]
    small = {'need': 100, 'pop': 12500, 'pop_prd': '202609', 'occ_max': '%s-12' % last,
             'by_year': {y: 300 for y in want}, 'rows': []}
    big = {'need': 1000, 'pop': 125000, 'pop_prd': '202609', 'occ_max': '%s-12' % last,
           'by_year': {y: 100 for y in want}, 'rows': []}
    d2 = dict(data, cities={'start': (data.get('cities') or {}).get('start'),
                            'cities': {'작은시': small, '큰시': big}})
    assert CT.value(d2, 'share3', ['작은시']) == '300%'
    assert CT.value(d2, 'share3', ['작은시+큰시']) == '%d%%' % int(round(1200 / 3300.0 * 100))
    assert CT.value(d2, 'moveins3', ['작은시+큰시']) == '1,200세대'
    assert CT.value(d2, 'need', ['작은시+큰시']) == '1,100세대'
    assert CT.value(d2, 'share', ['작은시+큰시', want[0]]) == '%d%%' % int(round(400 / 1100.0 * 100))
    # 큰 도시의 목록이 마지막 해를 아직 덮지 않으면 합산도 그 해를 기다린다(0 으로 때우지 않는다).
    thin = dict(big, by_year={y: 100 for y in want[:-1]}, occ_max='%s-06' % want[-2])
    d3 = dict(data, cities={'start': (data.get('cities') or {}).get('start'),
                            'cities': {'작은시': small, '큰시': thin}})
    with pytest.raises(CT.PendingYear):
        CT.value(d3, 'share3', ['작은시+큰시'])
    for bad in ('작은시+작은시', '작은시+', '작은시+서울'):
        with pytest.raises(CT.TableError):
            CT.value(d2, 'share3', [bad])


def test_popular_posts_follow_the_file_and_disappear_when_stale(tmp_path):
    """허브 '많이 본 글'은 popular.json 순서대로 다섯 편까지, 내려간 글은 건너뛰고, 집계 끝날이 35일 넘게 지나거나 남은 글이
    셋 미만이거나 파일이 없으면 절이 빠진다. 방문 수는 화면에 없다.

    변이: 묵음 검사를 빼면, 없는 글을 거르지 않으면(KeyError), POPULAR_N 자르기를 빼면 빨개진다.
    픽스처: 가짜 글 일곱 편과 임시 폴더의 순위 파일. 저장소 파일은 적힌 글이 실제 원고에 있는지만 본다.
    """
    metas = [{'section': 'danji', 'slug': 's%d' % i, 'title': '글 <%d>' % i} for i in range(7)]
    f = tmp_path / 'content' / 'popular.json'
    f.parent.mkdir()
    assert MC.popular_block(metas, str(tmp_path), '2030-02-01') == ''
    put = lambda posts: f.write_text(json.dumps({'from': '2030-01-01', 'to': '2030-01-28', 'posts': posts}), encoding='utf-8')
    put(['danji/s3', 'danji/gone', 'danji/s0', 'danji/s6', 'danji/s1', 'danji/s2', 'danji/s4'])
    got = MC.popular_block(metas, str(tmp_path), '2030-03-04')
    assert re.findall(r'href="/danji/(s\d)/"', got) == ['s3', 's0', 's6', 's1', 's2']
    assert '글 &lt;3&gt;' in got and '1/1~1/28' in got
    assert MC.popular_block(metas, str(tmp_path), '2030-03-05') == '', '묵은 순위가 남았다'
    put(['danji/s3', 'danji/s0', 'danji/gone'])
    assert MC.popular_block(metas, str(tmp_path), '2030-02-01') == ''
    real = json.load(io.open(os.path.join(ROOT, MC.POPULAR_JSON), encoding='utf-8'))
    have = {'%s/%s' % (m['section'], m['slug']) for m in _built_metas()}
    assert real['from'] < real['to'] and len(set(real['posts'])) == len(real['posts'])
    assert len([p for p in real['posts'] if p in have]) >= 3


def test_links_to_posts_that_are_not_baked_become_plain_text():
    """자료를 기다려 굽지 못한 글로 가는 본문 링크는 글자만 남고, 구운 글·목록·다른 페이지 링크는 그대로다(광명 입주물량 글의 404, 2026-12-25).
    변이(확인): build_page 에서 drop_dead_links 를 빼면 마지막이, 걸러 내는 조건을 뒤집으면 앞이 빨개진다."""
    have = [{'section': 'danji', 'slug': 'ok-1'}]
    s = '<a href="/danji/ok-1/">가</a> <a class="x" href="/danji/wait-1/#faq">나 <b>다</b></a> <a href="/danji/">라</a> <a href="/zone/x/">마</a>'
    assert MC.drop_dead_links(s, have) == s.replace('<a class="x" href="/danji/wait-1/#faq">나 <b>다</b></a>', '나 <b>다</b>')
    meta = {'section': 'danji', 'slug': 'x-link', 'title': '제목', 'summary': '요약입니다.', 'topic': 'redevelop', 'date': '2030-01-09',
            'updated': '2030-01-10', 'sources': ['국토교통부']}
    page, _ = MC.build_page(meta, '## 첫 절\n\n[기다리는 글](/danji/wait-1/)에 적었습니다.\n', CT.load(), others=[meta])
    assert '/danji/wait-1/' not in page and '기다리는 글' in page


def test_share_edition_moves_with_a_title_that_carries_data(tmp_path):
    """제목에 데이터 숫자가 든 글은 숫자가 바뀌면 카드 주소와 공유 링크 회차가 달라진다. 그 밖의 글은 갱신일만 쓴다.
    변이(확인): share_edition 이 갱신일만 돌려주면 빨개진다."""
    a = {'section': 'city', 'slug': 'x', 'updated': '2030-01-10', 'title': '진주 24%', 'summary': '요약', 'title_data': True}
    b = dict(a, title='진주 31%')
    pa, pb = MC.share_payload(a, str(tmp_path)), MC.share_payload(b, str(tmp_path))
    assert pa['url'] != pb['url'] and re.search(r'utm_campaign=post_20300110_[0-9a-f]{6}$', pa['url'])
    assert MC.share_edition(a) != MC.share_edition(b)
    assert MC.share_edition(dict(a, title_data=False)) == '2030-01-10'
    # 카드 주소나 회차만 달라진 글은 '바뀐 글'이 아니다 — 카드가 새로 생긴 날 글 수백 편의 수정일이 함께 오르지 않게.
    old = '<i>"dateModified": "2030-01-10"</i> /share/section-city.png?v=2030-01-10 utm_campaign=post_20300110"'
    new = old.replace('section-city.png?v=2030-01-10', 'post-city-x.png?v=2030-01-10-abc123').replace('post_20300110', 'post_20300110_abc123').replace('"dateModified": "2030-01-10"', '"dateModified": "2030-02-01"')
    got, lm, changed = MC.SP.keep_dates(new, old, '2030-02-01')
    assert (lm, changed) == ('2030-01-10', False) and 'post-city-x.png?v=2030-01-10-abc123' in got and 'post_20300110_abc123' in got


def test_a_broken_popular_file_only_drops_the_block(tmp_path, capsys):
    """손으로 고치는 popular.json 의 오타는 '많이 본 글' 절만 빼고 경고를 남긴다 — 예전엔 생성기가 죽어 그날 데이터 커밋이 막힐 수 있었다.
    변이(확인): ValueError·KeyError·TypeError 갈래를 지우면 빨개진다."""
    metas = [{'section': 'danji', 'slug': 's%d' % i, 'title': '글'} for i in range(4)]
    (tmp_path / 'content').mkdir()
    ok = {'from': '2030-01-01', 'to': '2030-01-28', 'posts': ['danji/s0', 'danji/s1', 'danji/s2']}
    for bad in (dict(ok, to='2030-1-4'), dict(ok, posts=None), {'posts': []}, [], '{'):
        (tmp_path / 'content' / 'popular.json').write_text(bad if isinstance(bad, str) else json.dumps(bad), encoding='utf-8')
        assert MC.popular_block(metas, str(tmp_path), '2030-02-01') == '' and 'popular.json' in capsys.readouterr().out, bad


def test_map_credit_link_is_not_opened_as_a_picture():
    """위치 지도 밑 '© OpenStreetMap' 링크는 크게 보기 창이 가로채지 않는다 — 지도와 그림이 다 있는 글에서 깨진 그림이 떴다(2026-12-26 리뷰).
    변이(확인): VIEW_JS 의 :not(.mpf) 를 지우면 빨개진다. 지도 틀이 정말 mpf 를 다는지도 구운 글로 본다."""
    assert ".cfig:not(.mpf) figcaption a" in MC.VIEW_JS
    src = io.open(os.path.join(ROOT, 'tools', 'content_blocks.py'), encoding='utf-8').read()
    assert 'class="cfig mpf"' in src
