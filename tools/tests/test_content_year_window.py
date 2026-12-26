# -*- coding: utf-8 -*-
"""도시 글의 3년 창은 글의 작성 연도가 정한다 — 해가 바뀌어도 글이 말하는 해·숫자가 그대로다(2026-11-13 대표 결정 '글이 연도를 고정').

예전 창은 수집 목록의 기준월을 따라 굴렀다. 2027-01-01 첫 배치에서 창이 2028~2030 으로 넘어가 2030 년분이 아직 없는 글(전주·
원주·gtx-b-bucheon)이 기다림으로 빠지고, 그 글을 전제하는 시험 넷이 빨개져 그날 데이터 커밋이 멈출 참이었다(전수 리뷰 T1).
"""
import copy
import os
import sys

import pytest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import content_md as CM             # noqa: E402
import content_tables as CT         # noqa: E402
import make_city_moveins as MCM     # noqa: E402
import make_content_pages as MC     # noqa: E402


@pytest.fixture(scope='module')
def data():
    return CT.load()


def _rolled(data):
    """새해 첫 배치의 저장 모양 — 수집 기준월이 다음 해 1월로 넘어가고, 그보다 앞 해의 단지는 목록에서 빠진다."""
    d = copy.deepcopy(data)
    c = d.get('cities') or {}
    y = int(MCM.list_start('9999-12')[:4])      # 원고가 고정한 가장 이른 창의 첫 해. 자료가 이미 새해 모양이면 더 밀지 않는다
    c['start'] = '%d-01' % y
    for f in (c.get('cities') or {}).values():
        f['by_year'] = {k: v for k, v in (f.get('by_year') or {}).items() if int(k) >= y}
        f['by_year_gu'] = {k: v for k, v in (f.get('by_year_gu') or {}).items() if int(k) >= y}
        f['rows'] = [r for r in (f.get('rows') or []) if int(r['ym'][:4]) >= y]
    return d


def _outcome(meta, body, data):
    """한 편이 창에 기대어 말하는 것 — 구워지는가(기다림·탈이면 그 이름), 제목·요약, 본문 값 자리표, 그림 카드·3년 줄.

    표 전체는 견주지 않는다 — 새해 목록에서 지난해 단지가 빠지면 '연도별' 표의 첫 줄이 빠지는 것은 창과 무관한 원천의 사정이다.
    """
    try:
        m = CT.fill_meta(meta, data)
        MC.build_page(m, body, data)
    except CT.Pending:
        return '기다림'
    except Exception as e:      # noqa: BLE001
        return type(e).__name__
    d = CT.for_post(data, meta)
    got = [m['title'], m['summary']]
    for kind, inner in CT.PH.findall(body):
        parts = [x.strip() for x in inner.split(':')]
        if kind == 'v':
            got.append(CT.value(d, parts[0], parts[1:]))
        elif kind == 'chart' and parts[0] == 'moveins':
            spec = CT.chart(d, parts[0], parts[1:])
            got.append((spec.get('cards'), spec.get('foot')))
    return tuple(got)


def test_new_year_batch_keeps_every_post_and_its_numbers(data):
    """새해 첫 배치(기준월이 다음 해 1월)에도 모든 글이 지금과 **같은 제목·요약·본문 숫자**로 구워진다.

    변이(실제로 확인): content_tables.for_post 가 data 를 그대로 돌려주면(예전처럼 창이 기준월을 따라 구르면) 3년 합계를 쓰는 글의
          숫자가 바뀌거나 기다림으로 빠져 빨개진다. make_content_pages.build_page 의 for_post 줄만 지워도 본문 쪽이 빨개진다.
    픽스처: 실제 원고 전부와 실제 데이터, 그리고 그 데이터를 새해 첫 배치 모양으로 민 판(_rolled — 기준월 다음 해 1월, 앞 해 단지 빠짐).
    """
    rolled = _rolled(data)
    changed = []
    for sec, slug, path in CM.posts(ROOT):
        try:
            meta, body = CM.read(path, sec, slug)
        except CM.ContentError:
            continue
        now, then = _outcome(meta, body, data), _outcome(meta, body, rolled)
        if now != then and not isinstance(now, str):
            changed.append('%s/%s: %s' % (sec, slug, then if isinstance(then, str) else '숫자가 바뀜'))
    assert not changed, '해가 바뀌자 달라지는 글:\n' + '\n'.join(changed)


def test_a_listed_year_without_complexes_is_zero_not_waiting():
    """목록이 그 해를 끝까지 덮는데(occ_max 가 그 뒤 해) 단지가 없으면 그 해는 0 이다 — 기다림으로 글을 세우지 않는다.

    변이(실제로 확인): city_moveins3_n 의 `_listed` 갈래를 지우면 기다림(PendingYear)으로 떨어져 빨개진다. _city_years 의 같은
          갈래를 지우면 v:share 가 TableError 로 빨개진다.
    픽스처: 2027·2029 에만 단지가 있고 목록 끝이 2030-06 인 도시(가운데 해가 빈 실제 모양 — 안산 2028).
    """
    f = {'by_year': {'2027': 500, '2029': 700}, 'need': 1000, 'occ_max': '2030-06'}
    d = {'from_year': 2027}
    assert CT.city_moveins3_n(d, f, '가') == 1200
    assert CT.city_share(d, f, '2028') == '0%'
    f['occ_max'] = '2028-06'      # 목록이 2029 를 다 덮지 못하면 그 해는 기다린다
    with pytest.raises(CT.PendingYear):
        CT.city_moveins3_n(d, dict(f, by_year={'2027': 500}), '가')


def test_the_list_starts_no_later_than_the_earliest_post_window(tmp_path, monkeypatch):
    """수집 목록의 시작 달은 이번 달이되, 원고가 고정한 가장 이른 창의 1월보다 늦지 않다.

    변이(실제로 확인): make_city_moveins.main 이 예전처럼 이번 달(today)을 시작으로 쓰면, 또는 list_start 의 min 을 today 로 바꾸면
          2027년 중의 회차에 '2027-06' 이 나와 빨개진다(2026년에 쓴 글의 2027년 합계가 달마다 줄어든다).
    픽스처: 2026년에 쓴 실제 원고 전부(가장 이른 창 2027).
    """
    first = min(int(str(CM.read(p, s, g)[0]['date'])[:4]) + 1 for s, g, p in CM.posts(ROOT))
    assert MCM.list_start('%d-06' % first) == '%d-01' % first
    assert MCM.list_start('%d-11' % (first - 1)) == '%d-11' % (first - 1)     # 창이 아직 오지 않았으면 이번 달 그대로


@pytest.mark.parametrize('name', ['test_city_values_agree_with_the_city_tables', 'test_a_year_not_published_yet_is_a_wait_not_an_error',
                                  'test_the_moveins_chart_carries_the_three_year_line', 'test_three_year_window_starts_the_year_after_the_list_begins'])
def test_the_gate_itself_passes_on_the_new_year_list(data, monkeypatch, tmp_path, name):
    """새해 첫 배치가 받는 목록(기준월 1월)에서도 도시 시험이 초록이다. 시험이 창을 자료의 기준월로 뽑고 있어, 2027-01-01 부터 날마다 게이트가 빨개져
    데이터 커밋이 멈출 참이었다(2026-12-26 전체 리뷰). 저장소의 목록은 12월 모양이라 PR 검사에서는 드러나지 않는다.
    변이(확인): test_content_pages 의 _post_window 가 data 를 그대로 돌려주면 첫째가, 모의 글의 for_post 를 빼면 둘째가 빨개진다."""
    import inspect
    import test_content_pages as T
    rolled = _rolled(data)
    monkeypatch.setattr(CT, 'load', lambda *a, **k: copy.deepcopy(rolled))
    monkeypatch.setattr(T, '_city_json', lambda root=None: copy.deepcopy(rolled['cities']))
    fn = getattr(T, name)
    fn(**({'tmp_path': tmp_path} if 'tmp_path' in inspect.signature(fn).parameters else {}))


def test_rolling_the_list_start_does_not_add_or_drop_homes():
    """목록의 시작 달만 새해로 밀면 새해 뒤 단지는 그대로다 — 짝짓기 뒤에 자른다. 달이 없는 '2027-00' 은 그 해에 남는다.
    변이(확인): merge 가 occ 를 시작 달로 먼저 거르면 797 이 더해지고, in_list 가 글자 그대로 견주면 302 가 빠져 빨개진다."""
    import city_movein as C
    occ = lambda ym, nm, ad, n: {'입주예정월': ym, '아파트명': nm, '주소': ad, '세대수': str(n), '사업유형': '재개발'}
    raw = {'sido': '서울', 'pop': [], 'occ': [occ('2026-12', '성동자이리버뷰', '서울특별시 성동구 용답동 108-1', 1670),
                                           occ('2027-00', '두산위브더프레스티지', '서울특별시 구로구 고척동 1-1', 302),
                                           occ('2027-03', '다른단지', '서울특별시 성동구 성수동 9-9', 100)],
           'ch': [{'HOUSE_NM': '청계리버뷰자이', 'HSSPLY_ADRES': '서울특별시 성동구 용답동 108-1번지 일원', 'TOT_SUPLY_HSHLDCO': '797',
                   'MVN_PREARNGE_YM': '202702', 'RCRIT_PBLANC_DE': '2026-06-01'}]}
    dec, jan = (C.merge(raw, '서울', s)['rows'] for s in ('2026-12', '2027-01'))
    assert [r['n'] for r in dec if r['ym'][:4] == '2027'] == [r['n'] for r in jan] == [302, 100]
    assert sum(r['n'] for r in dec) == 2072


def test_a_complex_without_a_month_is_not_month_zero():
    """달이 정해지지 않은 단지는 표에서 '27년 중'이고 '몰리는 달'·분기에 끼지 않는다. 변이(확인): _ms·city_peak·city_moveins 의 '00' 갈래를 지우면 빨개진다."""
    f = {'rows': [{'ym': '2027-00', 'name': '가', 'gu': '', 'n': 900}, {'ym': '2027-05', 'name': '나', 'gu': '', 'n': 100}],
         'by_year_gu': {'2027': {'': 1000}}, 'occ_max': '2028-06', 'as_of': '2026-12-26'}
    assert CT._ms('2027-00') == '27년 중' and CT._ms('2027-05') == '27.5'
    assert CT.city_peak({}, f) == '2027년 5월 100세대'
    assert [r[:2] for r in CT.city_moveins({}, f, '김포', '2027')[1]] == [['2027Q2', '100'], ['시기 미정', '900'], ['합계', '1,000']]
    assert CT._month_span(['2027-00', '2027-05']) == '2027년 5월' and CT._month_span(['2027-00']) == '2027년'
