# -*- coding: utf-8 -*-
"""청약홈이 빈 목록을 줄 때(city_movein.fetch · make_city_moveins.build) — 2026-11-29 경기 0건 사고.

그날 00:21·00:29 원고 발행 런에서 경기 청약홈이 HTTP 200 에 0건을 줬고, 수집기가 그것을 '공고 없음'으로 써서
시흥 2028·2029년과 하남 전체가 자료에서 사라졌다(같은 날 다시 받으니 945건). 여기서 지키는 것:
  ① 빈 목록이면 한 번 더 받는다 — 두 번째가 차면 그대로 쓴다.
  ② 두 번 다 비거나 알린 수보다 덜 차면 SourceEmpty 로 멈추고, 캐시를 쓰지 않는다.
  ③ build 는 그 시도의 도시에 지난 값을 두고, 다른 시도는 그대로 갱신한다.

무엇을 깨뜨리면 빨개지나(실제로 확인): fetch 의 재시도 루프를 한 번으로 줄이면 ①이, 빈 목록 검사를 지우면 ②가,
build 의 SourceEmpty 처리를 지우면 ③이 빨개진다.
"""
import http.client
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import city_movein as C          # noqa: E402
import make_city_moveins as M    # noqa: E402


def _row(i):
    return {'HOUSE_NM': '단지%d' % i, 'HSSPLY_ADRES': '경기도 시흥시 정왕동 %d' % i,
            'MVN_PREARNGE_YM': '202812', 'TOT_SUPLY_HSHLDCO': '100', 'RCRIT_PBLANC_DE': '2026-01-01'}


@pytest.fixture
def src(monkeypatch, tmp_path):
    """청약홈 응답을 차례로 꺼내 주는 가짜 원천. 전국 표 둘(_NATION)은 미리 채워 부르지 않는다."""
    replies = []
    calls = []

    def fake_get(url, params):
        assert url == C.CH_API
        calls.append(params['page'])
        return replies.pop(0)

    monkeypatch.setattr(C, '_get', fake_get)
    monkeypatch.setattr(C, 'CACHE', str(tmp_path / 'cache'))
    monkeypatch.setattr(C, 'CH_RETRY_SEC', 0)
    monkeypatch.setattr(C, '_NATION', {'occ': [], 'pop': []})
    return replies, calls, tmp_path


def _page(rows, match):
    return {'data': rows, 'matchCount': match, 'totalCount': 9999}


def test_empty_first_reply_is_fetched_again(src):
    replies, calls, tmp = src
    replies += [_page([], 0), _page([_row(1), _row(2)], 2)]
    raw = C.fetch('경기')
    assert len(raw['ch']) == 2 and calls == [1, 1]
    assert os.path.exists(os.path.join(C.CACHE, '경기.json'))


def test_empty_twice_raises_and_writes_no_cache(src):
    replies, calls, tmp = src
    replies += [_page([], 0), _page([], 0)]
    with pytest.raises(C.SourceEmpty):
        C.fetch('경기')
    assert not os.path.exists(os.path.join(C.CACHE, '경기.json'))


def test_short_list_counts_as_failure(src):
    """원천이 3건이라 알렸는데 2건에서 끊기면(다음 쪽이 비면) 그것도 받기 실패다."""
    replies, calls, tmp = src
    replies += [_page([_row(1), _row(2)], 3), _page([], 3),
                _page([_row(1), _row(2)], 3), _page([], 3)]
    with pytest.raises(C.SourceEmpty):
        C.fetch('경기')


def test_build_keeps_last_values_for_the_empty_sido_only(monkeypatch, tmp_path):
    monkeypatch.setattr(C, 'CACHE', str(tmp_path / 'nocache'))   # 캐시가 없으면 지난 값은 한 글자도 바뀌지 않는다
    out = tmp_path / 'city_moveins.json'
    last = {'시흥': {'sido': '경기', 'by_year': {'2028': 500}}, '김해': {'sido': '경남', 'by_year': {'2028': 1}}}
    out.write_text(json.dumps({'cities': last}, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(M, 'OUT', str(out))

    def fake_fetch(sido):
        if sido == '경기':
            raise C.SourceEmpty('청약홈 경기 공고 0건')

    monkeypatch.setattr(M.CMV, 'fetch', fake_fetch)
    monkeypatch.setattr(M, 'city_facts', lambda city, sido, start: {'sido': sido, 'fresh': True})
    body = M.build({'시흥': '경기', '하남': '경기', '김해': '경남'}, '2026-11', fetch=True)
    got = body['cities']
    assert got['시흥'] == last['시흥']          # 지난 값을 둔다
    assert '하남' not in got                      # 지난 값이 없는 새 도시는 이번 회차에 빠진다
    assert got['김해'] == {'sido': '경남', 'fresh': True}   # 다른 시도는 그대로 갱신


def test_carried_over_city_gets_its_unit_from_the_cache(monkeypatch, tmp_path):
    """그 시도의 수집이 비어 지난 값을 둘 때, unit(시·군)이 없는 옛 값이면 캐시의 인구 행 이름으로 채운다 — unit 은 다시 모을 때만
    붙어, 수집이 비는 회차가 이어지면 허브 칩에 '무안시'가 남았다(2026-12-10 코드 리뷰 32차). 숫자는 그대로다.
    캐시를 못 읽는 도시는 그대로 둔다. 픽스처: 전남광주 캐시(인구 행 '무안군'), 캐시 없는 경남.

    변이(실제로 확인): SourceEmpty 갈래가 _carry 없이 old[city] 를 그대로 두면 빨개진다.
    """
    cache = tmp_path / 'cache'
    cache.mkdir()
    (cache / '전남광주.json').write_text(json.dumps({'sido': '전남광주', 'occ': [], 'ch': [],
                                                   'pop': [{'C1_NM': '무안군', 'DT': '90000', 'PRD_DE': '202609'}]},
                                                  ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(C, 'CACHE', str(cache))
    out = tmp_path / 'city_moveins.json'
    last = {'무안': {'sido': '전남광주', 'by_year': {'2028': 300}}, '김해': {'sido': '경남', 'by_year': {'2028': 1}}}
    out.write_text(json.dumps({'cities': last}, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(M, 'OUT', str(out))

    def fake_fetch(sido):
        raise C.SourceEmpty('청약홈 %s 공고 0건' % sido)

    monkeypatch.setattr(M.CMV, 'fetch', fake_fetch)
    got = M.build({'무안': '전남광주', '김해': '경남'}, '2026-11', fetch=True)['cities']
    assert got['무안'] == dict(last['무안'], unit='군')
    assert got['김해'] == last['김해'], '캐시가 없으면 그대로'


def test_unit_filling_failure_never_stops_the_build(monkeypatch, tmp_path):
    """시·군 채우기(_carry)는 어떤 오류도 밖으로 내지 않는다 — 인구 행 탓에 city_facts 가 TypeError 로 실패한 도시는 같은 캐시를
    다시 읽는 _carry 도 같은 TypeError 를 내, 도시별 가둠 밖에서 build 전체가 멈출 참이었다(2026-12-10 마지막 검토).
    픽스처: 인구 행을 읽으면 TypeError 를 내는 수집기, 지난 값이 있는 도시 하나와 멀쩡한 도시 하나.

    변이(실제로 확인): _carry 의 except 를 (IOError, OSError, ValueError, KeyError) 로 좁히면 빨개진다.
    """
    out = tmp_path / 'city_moveins.json'
    last = {'무안': {'sido': '전남광주', 'by_year': {'2028': 300}}}
    out.write_text(json.dumps({'cities': last}, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(M, 'OUT', str(out))

    def bad_pop(raw, name):
        raise TypeError("int() argument must be a string, a bytes-like object or a real number, not 'NoneType'")

    def facts(city, sido, start):
        if city == '무안':
            bad_pop(None, city)
        return {'sido': sido, 'fresh': True}

    monkeypatch.setattr(M.CMV, 'population_row', bad_pop)
    monkeypatch.setattr(M.CMV, 'load', lambda sido: {'pop': []})
    monkeypatch.setattr(M, 'city_facts', facts)
    got = M.build({'무안': '전남광주', '김해': '경남'}, '2026-11')['cities']
    assert got['무안'] == last['무안'] and got['김해'] == {'sido': '경남', 'fresh': True}


def test_network_error_on_one_sido_keeps_the_others_fresh(monkeypatch, tmp_path):
    """한 시도의 연결 오류는 그 시도의 도시만 지난 값으로 두고 나머지는 갱신한다. 한 곳도 못 받으면 파일을 두고 1 로 끝난다(워크플로가 경고를 남긴다).
    예전엔 main 의 '캐시가 없다' 갈래로 새어 모든 도시가 옛 값으로 남고 정상 종료했다(2026-12-25 전체 리뷰).
    변이(확인): build 의 (IOError, OSError) 갈래를 지우면 앞이, FetchFailed 를 지우면 뒤가 빨개진다. 픽스처: 경남만 / 모두 시간 초과."""
    monkeypatch.setattr(C, 'CACHE', str(tmp_path / 'nocache'))
    out = tmp_path / 'city_moveins.json'
    last = {'시흥': {'sido': '경기', 'by_year': {'2028': 500}}, '김해': {'sido': '경남', 'by_year': {'2028': 1}}}
    out.write_text(json.dumps({'cities': last}, ensure_ascii=False), encoding='utf-8')
    before = out.read_bytes()
    monkeypatch.setattr(M, 'OUT', str(out))
    monkeypatch.setenv('DATA_GO_KR_KEY', 'x')
    monkeypatch.setattr(M, 'cities_wanted', lambda: {'시흥': '경기', '김해': '경남'})
    monkeypatch.setattr(M, 'city_facts', lambda city, sido, start: {'sido': sido, 'fresh': True})
    dead = {'경남', '경기'}

    err = [TimeoutError('timed out')]

    def fetch(sido):
        if sido in dead:
            raise err[0]
    monkeypatch.setattr(M.CMV, 'fetch', fetch)
    assert M.main(['--fetch']) == 1 and out.read_bytes() == before
    dead.discard('경기')
    assert M.main(['--fetch']) == 0
    got = json.loads(out.read_text(encoding='utf-8'))['cities']
    assert got['시흥'] == {'sido': '경기', 'fresh': True} and got['김해'] == last['김해']
    for err[0] in (json.JSONDecodeError('x', '<html>', 0), http.client.IncompleteRead(b'')):      # 200 인데 JSON 이 아니거나 잘린 응답
        out.write_bytes(before)
        assert M.main(['--fetch']) == 0
        assert json.loads(out.read_text(encoding='utf-8'))['cities'] == got
