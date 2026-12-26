# -*- coding: utf-8 -*-
"""감시 원천 대조의 병렬 조회(백로그 25) — 빨라지되 판정은 직렬과 한 글자도 달라지면 안 된다.

원천 대조는 조회 19건(HTTP 25회)을 직렬로 돌아 광역 장애 밤의 최악이 30분 예산을 위협했다.
지금은 main()이 source_jobs()를 prefetch()로 한꺼번에 병렬로 받고, 판정·출력은 예전 순서대로
한 줄씩 한다. 여기서는 main()을 **통째로** 두 번 돌린다 — SOURCE_WORKERS=1(직렬)과 기본값(병렬).

픽스처가 재현하는 실제 상태:
  - 라이브 사이트 응답은 저장소의 실제 data.js·data-rest.json·data-size.json·data-core.js다
    (urlopen을 가짜로 바꿔 파일을 돌려준다. 네트워크에 나가면 시험이 실패한다).
  - 원천 함수(rone_latest·kosis_latest·rone_latest_complete·ecos_latest·rone_region_names)는
    잠깐 잠든 뒤 라이브와 같은 시점을 돌려준다 — 정상 날의 원천이다. 잠드는 시간을 호출마다
    다르게 해서 병렬일 때 끝나는 순서가 넣은 순서와 달라지게 한다.
  - 시나리오 A: 연간 '보급률'만 원천이 1년 앞서 있고(진짜 뒤처짐, grace 없음), 기본통계 '착공'은
    1차 조회에서 타임아웃이 났다가 재시도에 살아난다(2026-08-12 광역 타임아웃의 축소판).
    → 조회는 결국 다 성공했으니 결정론적 실패(rc=2, 재확인 없이 바로 경보)여야 한다.
  - 시나리오 B: 핵심 계열 '주간'의 원천이 재시도까지 계속 죽는다(R-ONE 장애의 날).
    → SKIPPED=['주간'], 새 IP로 다시 볼 값어치가 있는 실패(rc=1)여야 한다.
  - 시나리오 C: 분양의 원천 시점은 라이브와 같은데 그 달 시도 합이 다르다(2026-09-08~12 처럼 시점은 같고 수집이
    멈춘 상태). → '분양 값(' 실패, 결정론(rc=2). 가짜 rone_latest_complete 는 진짜처럼 _COMPLETE_CACHE 를 채운다
    (전수리뷰 #92 — 예전 가짜는 시점만 돌려줘 main() 의 값 대조가 어떤 시험에서도 돌지 않았다).
  - 시나리오 D: 공유 카드 파일이 배포에 없다(HTTP 404). → 결정론 실패(rc=2)(전수리뷰 #38).
"""
import io
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import check_freshness as C  # noqa: E402
import adv_io as AIO  # noqa: E402  (data.js 읽기 정본 — 백로그 61-A)

U = C.U
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SITE_FILES = ('data.js', 'data-rest.json', 'data-size.json', 'data-core.js')

# 호출 순서대로 돌려 가며 쓰는 잠 길이(초). 넣은 순서와 끝나는 순서를 어긋나게 한다.
DELAYS = (0.2, 0.1, 0.05)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _site(unexpected):
    def urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, 'full_url') else str(req)
        for f in SITE_FILES:
            if url == C.SITE + '/' + f:
                with open(os.path.join(ROOT, f), 'rb') as fh:
                    return _Resp(fh.read())
        unexpected.append(url)
        raise AssertionError('시험 중 네트워크 호출: %s' % url)
    return urlopen


def _live_stats():
    import json
    stats = {}
    for f in ('data-rest.json', 'data-size.json'):
        stats.update(json.load(open(os.path.join(ROOT, f), encoding='utf-8'))['STATS'])
    return stats


def _live():
    """라이브 판본(저장소 파일)의 우리 시점 — 가짜 원천이 '같은 시점'을 돌려주는 기준."""
    import json
    import re
    t = open(os.path.join(ROOT, 'data.js'), encoding='utf-8').read()
    adv = AIO.adv_of(t)
    stats = {}
    for f in ('data-rest.json', 'data-size.json'):
        stats.update(json.load(open(os.path.join(ROOT, f), encoding='utf-8'))['STATS'])
    last = {k: C.digits((v.get('dates') or [''])[-1]) for k, v in stats.items()}
    # 규모별은 표마다 그 지표에 값이 있는 마지막 달이 우리 최신이다(감시 size_checks — 전수리뷰 A-2)
    for name, lab in U.size_last(stats.get('규모별') or {}).items():
        last[C.SIZE_LABEL % name] = C.digits(lab)
    return adv, last


def _kosis_tables():
    """KOSIS 표 → 그 표를 보는 계열들. 주택멸실·아파트멸실처럼 **한 표를 두 계열이 본다**
    (실제 설정) — 그래서 원천 호출은 계열 수가 아니라 표 단위로 센다."""
    out = {}
    for n, c in list(U.BASIC_CONF.items()) + list(U.ANNUAL_CONF.items()):
        out.setdefault(c['tbl'], []).append(n)
    for name, tbl, _ in U.SIZE_TBLS:          # 규모별은 표 넷을 따로 본다(전수리뷰 A-2)
        out.setdefault(tbl, []).append(C.SIZE_LABEL % name)
    return out


def _expected_calls():
    """정상이면 조회마다 한 번 — 한 표를 두 계열이 보면 그 표는 두 번."""
    exp = {'주간': 1, '월간': 1, '금리': 1, '전환율': 1, '주담대': 1,
           ('지역', 'WK'): 1, ('지역', 'MM'): 1}
    for tbl, names in _kosis_tables().items():
        exp[tbl] = len(names)
    for n in U.SUPPLY_CONF:
        exp[n] = 1
    return exp


class _Sources:
    """정상 날의 원천. fault[계열]가 'flaky'면 첫 호출만, 'dead'면 매번 타임아웃이 난다.
    KOSIS 계열의 fault·bump·호출 수는 그 계열의 표 이름으로 센다."""

    def __init__(self, fault=None, bump=None, vbump=None):
        self.adv, self.last = _live()
        self.tables = _kosis_tables()
        byname = {n: t for t, ns in self.tables.items() for n in ns}
        self.fault = {byname.get(k, k): v for k, v in (fault or {}).items()}
        self.bump = {byname.get(k, k): v for k, v in (bump or {}).items()}
        self.calls = {}
        self.slept = 0.0
        self._lock = threading.Lock()
        self._n = 0
        self.supply = {c['tbl']: n for n, c in U.SUPPLY_CONF.items()}
        self.vbump = dict(vbump or {})
        self.supply_since = {}
        # 라이브 공급 계열의 마지막 달 시도 합 — 정상 날의 원천이 같은 달에 내는 값.
        stats = _live_stats()
        self.total = {}
        for n in U.SUPPLY_CONF:
            ser = stats[n]['series']
            self.total[n] = sum((ser.get(r) or [None])[-1] or 0 for r in U.SUPPLY_SIDO)
        self.live_last = {n: stats[n]['dates'][-1] for n in U.SUPPLY_CONF}

    def _hit(self, key):
        with self._lock:
            self.calls[key] = self.calls.get(key, 0) + 1
            nth = self.calls[key]
            d = DELAYS[self._n % len(DELAYS)]
            self._n += 1
            self.slept += d
        time.sleep(d)
        f = self.fault.get(key)
        if f == 'dead' or (f == 'flaky' and nth == 1):
            raise OSError('timed out')

    def _val(self, key, v):
        if key in self.bump:
            return str(int(v) + self.bump[key])
        return v

    def rone_latest(self, tbl, cycle, since=None):
        if tbl in self.tables:          # 규모별 가격지수 셋은 R-ONE 월간 표다
            self._hit(tbl)
            return self._val(tbl, max(self.last[n] for n in self.tables[tbl]))
        key = '주간' if cycle == 'WK' else '월간'
        self._hit(key)
        if cycle == 'WK':
            return self.adv['weekly']['rows'][-1]['p']
        return C.digits(self.adv['monthly']['rows'][-1]['p'])

    def kosis_latest(self, org, tbl, objn, prd, extra=None):
        self._hit(tbl)
        return self._val(tbl, max(self.last[n] for n in self.tables[tbl]))

    def rone_latest_complete(self, tbl, since=None, want_total=False):
        """진짜처럼 (시점, 그 달 시도 합)을 캐시에 채운다 — main() 의 값 대조(supply_value_fail)가 이 캐시를
        (tbl, since) 키로 읽는다. 받은 since 를 적어 두어 prefetch 와 main 이 같은 창을 쓰는지 본다."""
        if (tbl, since) in C._COMPLETE_CACHE:          # 진짜 함수처럼 같은 조회를 두 번 하지 않는다
            t, tot = C._COMPLETE_CACHE[(tbl, since)]
            return (t, tot) if want_total else t
        key = self.supply[tbl]
        self._hit(key)
        t = self._val(key, self.last[key])
        with self._lock:
            self.supply_since[key] = since
        tot = self.total[key] + self.vbump.get(key, 0)
        C._COMPLETE_CACHE[(tbl, since)] = (t, tot)
        return (t, tot) if want_total else t

    def kosis_supply_latest(self, cfg, since=None, want_total=False):
        """KOSIS 로 옮긴 공급 계열(미분양, 2026-10-07)의 짝 — R-ONE 짝과 같은 캐시·같은 계열 이름으로 센다."""
        return self.rone_latest_complete(cfg['tbl'], since, want_total)

    def ecos_latest(self, code=None):
        if code == C.BUBBLE_ECOS:
            self._hit('주담대')
            return C.digits(self.adv['bubble']['loan']['p'])
        self._hit('금리')
        return self.last['금리']

    def bubble_conv_latest(self):
        self._hit('전환율')
        return C.digits(self.adv['bubble']['prd'])

    def rone_region_names(self, tbl, cycle):
        self._hit(('지역', cycle))
        return {{'지방': '지방권'}.get(z, z) for z in U.WEEKLY_REGIONS}


def _run(monkeypatch, capsys, workers, card=None, today=None, **src_kw):
    """main() 을 통째로 한 번 돈다. today(datetime.date)를 주면 감시의 오늘(C.TODAY)을 그날로 고정하고 나이 상한
    (C.MAX_AGE_*)을 켠다. 주지 않으면 상한을 끈다 — 상한은 날짜에 기대는 판정이라, 켜 둔 채 실제 오늘로 돌리면 원천이
    정당하게 늦는 계열 하나(예: 미분양 완비 보류)가 날이 가며 상한을 넘는 날 이 하니스를 쓰는 시험 전부가 배치 게이트에서
    빨개진다. 상한은 오늘을 고정한 시험(test_freshness_ceiling)이 따로 본다."""
    src = _Sources(**src_kw)
    if today is None:
        for n in dir(C):
            if n.startswith('MAX_AGE_'):
                monkeypatch.setattr(C, n, None)
    else:
        monkeypatch.setattr(C, 'TODAY', today)
    unexpected = []
    for k in ('KOSIS_API_KEY', 'RONE_API_KEY', 'ECOS_API_KEY'):
        monkeypatch.setenv(k, 'test')
    monkeypatch.setattr(C.urllib.request, 'urlopen', _site(unexpected))
    for fn in ('rone_latest', 'kosis_latest', 'rone_latest_complete', 'kosis_supply_latest', 'ecos_latest',
               'bubble_conv_latest', 'rone_region_names'):
        monkeypatch.setattr(C, fn, getattr(src, fn))
    wk = src.adv['weekly']['rows'][-1]['p']
    monkeypatch.setattr(C, 'live_card_basis', card or (lambda: wk))  # 카드는 라이브 주간과 같다
    monkeypatch.setattr(C, 'check_derived_pages', lambda adv, stats: [])  # 따로 시험한다
    monkeypatch.setattr(C, 'RETRY_WAIT', 0)
    monkeypatch.setattr(C, 'FETCH_TIMEOUT', 25)                   # retry_failed가 20으로 바꾼다
    monkeypatch.setattr(C, 'SOURCE_WORKERS', workers)
    for lst in (C.SKIPPED, C.RETRYQ, C.FETCH_FAIL):
        lst.clear()
    C._COMPLETE_CACHE.clear()
    capsys.readouterr()
    t0 = time.perf_counter()
    rc = 0
    try:
        C.main()
    except SystemExit as e:
        rc = e.code
    wall = time.perf_counter() - t0
    out = capsys.readouterr().out
    skipped = list(C.SKIPPED)
    for lst in (C.SKIPPED, C.RETRYQ, C.FETCH_FAIL):
        lst.clear()
    assert not unexpected, unexpected
    return dict(rc=rc, out=out, wall=wall, skipped=skipped, src=src)


def test_parallel_source_phase_is_faster_and_judges_like_serial(monkeypatch, capsys):
    """시나리오 A. 병렬이 직렬보다 실제로 빠르고(잠든 시간 합의 40% 이상을 덜어냄), 출력 전문·
    종료 코드·SKIPPED가 직렬과 똑같아야 한다.

    무엇을 깨뜨리면 빨개지나(실제로 확인):
      - prefetch()의 ThreadPoolExecutor를 직렬 `[run(g) for g in getters]`로 바꾸면 → 시간 단정.
      - prefetch()가 결과를 끝난 순서(as_completed)로 모으면 → 계열과 값이 엇갈려 출력이 달라진다.
      - check()가 RETRYQ에 `getter`(받아 둔 _Fetched)를 그대로 넣으면 → '착공'이 재시도에서도
        같은 예외를 되풀이해 SKIPPED에 남고 rc가 1이 된다(재시도 층이 꺼짐).
      - main()이 받아 둔 pre[...] 대신 원천 함수를 다시 부르면 → 호출 횟수 단정(계열당 1회).
    """
    kw = dict(fault={'착공': 'flaky'}, bump={'보급률': 1})
    ser = _run(monkeypatch, capsys, 1, **kw)
    par = _run(monkeypatch, capsys, 4, **kw)

    # 판정은 직렬과 한 글자도 다르지 않다.
    assert par['out'] == ser['out']
    assert (par['rc'], par['skipped']) == (ser['rc'], ser['skipped'])
    # 조회는 결국 다 성공했고 진짜 뒤처짐이 있다 → 결정론적 실패.
    assert par['rc'] == C.EXIT_DETERMINISTIC, par['out'][-800:]
    want = int(par['src'].last['보급률']) + 1
    assert '보급률(라이브' in par['out'] and '< 원천 %d' % want in par['out']
    assert '착공' not in par['skipped'], '재시도에 살아난 계열이 건너뜀으로 남았다'
    # 공급 값 대조가 main() 경로에서 실제로 돌았다(전수리뷰 #92). prefetch 의 창과 main 의 창이 같아야 캐시가
    # 맞는다 — 둘 다 _supply_since(라이브 마지막 달)다. 변이(확인): main() 의 `since = _supply_since(last)` 를
    # `since = None` 으로, 또는 source_jobs 의 `sc=_supply_since(last)` 를 `sc=None` 으로 바꾸면 '값 일치' 줄이
    # 사라져 빨개진다.
    for s in (ser, par):
        for n in U.SUPPLY_CONF:
            assert s['src'].supply_since[n] == C._supply_since(s['src'].live_last[n]), n
            assert '%s 값' % n in s['out'] and '값 일치' in s['out'], s['out'][-1500:]
    # 조회마다 한 번씩만 부른다(재시도한 '착공'만 한 번 더).
    exp = _expected_calls()
    exp[U.BASIC_CONF['착공']['tbl']] += 1
    for s in (ser, par):
        assert s['src'].calls == exp
    # 실제로 겹쳐 돌았다 — 직렬은 잠든 시간을 다 쓰고, 병렬은 그중 40% 이상을 덜어낸다.
    assert ser['wall'] >= ser['src'].slept
    # 실측(2026-09-23): 잠 2.4초, 직렬 2.52초, 병렬 0.88초. 병렬 4면 이상적으로 75%를 덜어낸다.
    assert par['wall'] + 0.4 * par['src'].slept < ser['wall'], (par['wall'], ser['wall'])


def test_parallel_keeps_the_retryable_classification(monkeypatch, capsys):
    """시나리오 B. 핵심 계열이 재시도까지 죽으면 병렬이어도 SKIPPED=['주간']이고 rc=1(새 IP로 재확인)
    이어야 한다 — 직렬과 출력·종료 코드가 같아야 한다.

    무엇을 깨뜨리면 빨개지나(실제로 확인): prefetch()의 run()이 예외를 None 값으로 바꿔 삼키면
    ('조회 실패'가 '값 없음'으로 둔갑) → '주간'이 SKIPPED에 들어가지 않아 rc가 달라진다.
    """
    kw = dict(fault={'주간': 'dead'})
    ser = _run(monkeypatch, capsys, 1, **kw)
    par = _run(monkeypatch, capsys, 4, **kw)
    assert par['out'] == ser['out']
    assert par['rc'] == ser['rc'] == C.EXIT_RETRYABLE, par['out'][-800:]
    assert par['skipped'] == ser['skipped'] == ['주간']
    assert par['src'].calls['주간'] == 2, '1차와 재시도에서 한 번씩 불러야 한다'


def test_prefetch_preserves_order_and_exceptions():
    """prefetch()만 따로 — 끝나는 순서를 뒤집어도 결과는 넣은 순서이고, 예외는 부를 때 그대로
    다시 난다. `fresh`는 원래 getter여야 재시도가 새로 부를 수 있다.

    무엇을 깨뜨리면 빨개지나(실제로 확인): run()을 `except Exception: return _Fetched(g, True, None)`
    으로 바꾸면 pytest.raises가 빨개진다.
    """
    def slow(v, d):
        return lambda: (time.sleep(d), v)[1]

    def boom():
        raise OSError('timed out')
    gs = [slow('a', 0.15), slow('b', 0.0), boom, slow('d', 0.05)]
    got = C.prefetch(gs, workers=4)
    assert [g.fresh for g in got] == gs
    assert got[0]() == 'a' and got[1]() == 'b' and got[3]() == 'd'
    with pytest.raises(OSError):
        got[2]()
    assert C.prefetch([]) == []


def test_supply_value_mismatch_fails_through_main(monkeypatch, capsys):
    """시나리오 C. 분양의 원천 시점은 라이브와 같은데 그 달 시도 합이 500 다르다 — 시점만 보는 검사는 초록이고,
    main() 의 값 대조만 잡는다(2026-09-08~12 실사고: 완비 기준 착오로 받은 달을 전부 버려 저장분이 멈췄다).
    직렬·병렬 모두 '분양 값(' 실패와 결정론 종료(rc=2)여야 한다.

    변이(확인): main() 의 `since = _supply_since(last)` 를 `since = None` 으로 바꾸면 캐시 키가 어긋나 값 대조가
    조용히 꺼지고 rc 0(초록)이 되어 빨개진다. source_jobs 의 `sc=_supply_since(last)` 를 `sc=None` 으로 바꿔도 같다.
    """
    kw = dict(vbump={'분양': 500})
    ser = _run(monkeypatch, capsys, 1, **kw)
    par = _run(monkeypatch, capsys, 4, **kw)
    assert par['out'] == ser['out']
    assert par['rc'] == ser['rc'] == C.EXIT_DETERMINISTIC, par['out'][-800:]
    assert '분양 값(' in par['out']
    assert '미분양 값(' not in par['out'], '값이 같은 계열까지 실패로 올렸다'


def test_supply_value_is_checked_after_a_retry_rescue(monkeypatch, capsys):
    """1차 조회가 실패하고 재시도(75초 뒤)에서 살아난 공급 계열도 그날 값 대조를 받는다(전수리뷰 F-8). 예전엔 값 대조가
    재시도 앞에서 한 번만 돌아, 원천이 순간 끊긴 날(1차 실패·재시도 성공) '시점은 같은데 값이 멈춘' 상태(2026-09-08~12
    유형)를 놓치고 VERDICT=ok 였다.

    변이(실제로 확인): main() 끝의 value_later 루프를 지우면 첫 단정(rc 2·'분양 값(')이 빨강.
    픽스처: 실제 data.js·data-rest.json 과 가짜 원천 — 분양(R-ONE)·미분양(KOSIS)이 1차만 타임아웃('flaky')이고 그 달 시도 합이
    라이브와 다르다(vbump). 대조군: 같은 끊김에 값이 같으면 초록(값 대조가 헛실패를 만들지 않는다).
    """
    r = _run(monkeypatch, capsys, 4, fault={'분양': 'flaky', '미분양': 'flaky'}, vbump={'분양': 500, '미분양': 300})
    assert '[재시도' in r['out'], r['out'][-800:]          # 1차가 실제로 실패해 재시도 경로를 탔다
    assert r['rc'] == C.EXIT_DETERMINISTIC, r['out'][-800:]
    fails = [ln.strip() for ln in r['out'].splitlines() if ln.strip().startswith('- ')]
    assert any(ln.startswith('- 분양 값(') for ln in fails), r['out'][-800:]
    assert any(ln.startswith('- 미분양 값(') for ln in fails), r['out'][-800:]
    ok = _run(monkeypatch, capsys, 4, fault={'분양': 'flaky', '미분양': 'flaky'})
    assert '[재시도' in ok['out'] and ok['rc'] == 0 and '값(' not in ok['out'], ok['out'][-800:]


def test_missing_share_card_is_a_deterministic_failure(monkeypatch, capsys):
    """시나리오 D. share/weekly-map.png 가 HTTP 404 — 파일이 배포에서 빠진 결정론적 사고다. 예전엔 SKIPPED
    '참고' 한 줄로 VERDICT=ok 초록이었다(전수리뷰 #38) — 공유 카드 감시가 막으려던 '신호 없이 옛(또는 없는)
    카드' 상태가 그대로 통과했다.

    변이(확인): C._hard_http 를 `return False` 로 바꾸면 rc 0 이 되어 빨개진다.
    """
    import urllib.error

    def gone():
        raise urllib.error.HTTPError(C.SITE + '/share/weekly-map.png', 404, 'Not Found', {}, None)
    r = _run(monkeypatch, capsys, 4, card=gone)
    assert r['rc'] == C.EXIT_DETERMINISTIC, r['out'][-800:]
    assert '공유카드 HTTP 404' in r['out']
    assert '공유카드' not in r['skipped']


def test_transient_share_card_failure_is_retryable(monkeypatch, capsys):
    """공유 카드 기준일 조회가 타임아웃이면 '이번 회차 판정 못 함'으로 넘기지 않고 새 IP 재확인으로 보낸다. 예전엔
    SKIPPED 에만 넣어 VERDICT=ok 초록이었다 — 카드가 옛 주차에 고정된 사고를 그날 놓친다(2026-11-13 전수 리뷰
    잠복 결함, 백로그 59).

    변이(실제로 확인): 공유카드 비-hard 예외 갈래를 옛 `SKIPPED.append('공유카드')` 로 되돌리면 rc 0(초록)으로 빨개진다.
    픽스처: 라이브 카드 기준일 조회가 TimeoutError, 원천·지역 계층은 정상인 날.
    """
    def slow_card():
        raise TimeoutError('timed out')
    r = _run(monkeypatch, capsys, 4, card=slow_card)
    assert r['rc'] == C.EXIT_RETRYABLE, r['out'][-800:]
    assert '공유카드' in r['out'] and '새 IP로 재확인' in r['out'], r['out'][-800:]


def test_majority_outage_fails_through_main(monkeypatch, capsys):
    """개수 게이트('SKIPPED×2 > len(fails)')를 main() 경로로 돈다 — 핵심 계열(주간)은 살아 있고 나머지 원천 대부분이
    재시도까지 죽은 날(2026-08-12 KOSIS·R-ONE 광역 타임아웃 14/18 의 모양)은 OK 가 아니라 재확인(rc=1)이어야 한다.
    test_freshness_invariant 의 산수 시험은 산식을 복제해 볼 뿐이라 main() 의 게이트가 꺼져도 초록이었다(리뷰 E1).

    변이(실제로 확인): check_freshness._gate 의 `if len(SKIPPED) * 2 > len(fails):` 를 `if False:` 로 바꾸면
    'VERDICT=ok' 가 찍히고 rc 0 이 되어 빨개진다.
    픽스처: 하니스의 정상 날 원천에서 기본통계·공급·월간·CD 금리·전월세전환율·주담대 금리 원천이 매번 타임아웃(dead).
    주간·연간·지역 계층은 살아 있다 — 핵심 계열 게이트(CRITICAL_SERIES)가 먼저 잡지 않게 주간을 살려 둔다.
    """
    names = list(U.BASIC_CONF) + list(U.SUPPLY_CONF) + ['월간', '금리', '전환율', '주담대']
    r = _run(monkeypatch, capsys, 4, fault={n: 'dead' for n in names})
    assert 'VERDICT=ok' not in r['out'] and r['rc'] == C.EXIT_RETRYABLE, r['out'][-600:]
    assert '주간' not in r['skipped'], '핵심 계열 게이트가 아니라 개수 게이트를 보려는 시험이다'
    assert '계열을 원천과 대조하지 못했습니다' in r['out'], r['out'][-600:]
