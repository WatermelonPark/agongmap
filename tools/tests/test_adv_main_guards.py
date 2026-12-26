# -*- coding: utf-8 -*-
"""update_adv_data.main()의 방어선(역행·축소·전량 실패)과 기본통계 병합 규칙의 시나리오 시험.

2026-09-23 전체 점검 변이 시험에서 아래 방어선이 `if False` 로 꺼져도 전체 시험이 초록이었다 —
주간·월간 역행 가드, 인허가 행 수 축소 가드, 시도 지역 수 축소 가드, 전량 실패 rc=3 문턱,
월세 보존(_keep_wolse), merge_prov의 전월 기준·확정값 보호, merge_basic의 잠정(p) 꼬리표 제거.

원천 호출 없이 돈다. main()은 test_adv_update_fixes.test_main_records_soft_failures_without_changing_rc
와 같은 방식으로 돌린다 — 저장소 data.js를 tmp_path에 복사해 DATA·ROOT를 그쪽으로 돌리고, 각 fetch
함수를 **그 사본의 실제 ADV를 잘라 만든 응답**으로 바꿔 끼운다. 기대값도 같은 사본에서 뽑으므로 데이터가
매주 바뀌어도 시험은 낡지 않는다. 각 시험 독스트링에 ① 변이(실제로 적용해 빨개짐 확인)와 ② 픽스처가
재현하는 실제 상태를 적었다.
"""
import copy
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import update_adv_data as U  # noqa: E402
import sido_zones            # noqa: E402

REPO_DATA = U.DATA


def _boom(*a, **k):
    raise RuntimeError('R-ONE err 99: 픽스처')


class _Run:
    """tmp 사본 위에서 main()을 돌리는 하네스. before = 실행 전 ADV(사본에서 읽은 실제 값)."""

    def __init__(self, monkeypatch, tmp_path):
        self.mp, self.tmp = monkeypatch, tmp_path
        data = tmp_path / 'data.js'
        data.write_text(io.open(REPO_DATA, encoding='utf-8').read(), encoding='utf-8')
        monkeypatch.setattr(U, 'DATA', str(data))
        monkeypatch.setattr(U, 'ROOT', str(tmp_path))
        monkeypatch.setattr(U, 'KEY', 'x')
        monkeypatch.setattr(U, 'ECOS_KEY', '')
        monkeypatch.setattr(U, 'SUPPLY_STALLED', [])
        monkeypatch.setattr(U.time, 'sleep', lambda s: None)
        for fn in ('fetch_weekly', 'fetch_monthly', 'fetch_permits', 'fetch_holidays', 'fetch_bubble'):
            monkeypatch.setattr(U, fn, _boom)
        monkeypatch.setattr(U, 'update_basic', lambda failed=None, permits=None: [])
        monkeypatch.setattr(sys, 'argv', ['update_adv_data.py', '--update'])
        self.before = self.adv()
        # 시도 점수·입주물량은 STATS에서 다시 계산한다 — 기본은 '저장분과 같음'(변화 없음)
        sd, occ = self.before['sido'], self.before['occupancy']
        monkeypatch.setattr(sido_zones, 'calc', lambda st: copy.deepcopy(sd))
        monkeypatch.setattr(sido_zones, 'supply_rows', lambda st: {'rows': copy.deepcopy(occ.get('rows'))})

    def adv(self):
        return U.read_current_adv()

    def set(self, fn, value):
        """fetch 함수가 매 호출 새 사본을 돌려주게 한다(main이 응답을 제자리에서 고친다)."""
        self.mp.setattr(U, fn, lambda *a, **k: copy.deepcopy(value))

    def quiet(self):
        """주간·월간·인허가·공휴일이 저장분과 같은 값을 돌려주는 조용한 회차(새 데이터 없음, 실패 없음)."""
        b = self.before
        self.set('fetch_weekly', b['weekly'])
        self.set('fetch_monthly', b['monthly'])
        self.set('fetch_permits', b['permits']['rows'])
        self.set('fetch_holidays', b['holidays'])

    def save(self, adv):
        U.write_adv(adv)
        self.before = self.adv()

    def main(self):
        U.main()
        return self.adv()

    def file(self, name):
        return (self.tmp / name).read_text(encoding='utf-8').split(',')


def _truncated(blk, lo, hi):
    """시도·서울구·시군구 블록의 rows를 같은 구간으로 자른 응답(열 목록·note는 저장분 그대로)."""
    out = copy.deepcopy(blk)
    out['rows'] = out['rows'][lo:hi]
    for part in ('seoul', 'sgg'):
        if out.get(part):
            out[part]['rows'] = out[part]['rows'][lo:hi]
    return out


def _bump(row, field='ma'):
    """소급 수정 한 칸 — 첫 지역 값을 0.01 올린다."""
    row[field] = list(row[field])
    row[field][0] = round((row[field][0] or 0) + 0.01, 4)
    return row


# ── 1. 주간·월간 역행 가드 ──────────────────────────────────────────────────
@pytest.mark.parametrize('kind,fn', [('weekly', 'fetch_weekly'), ('monthly', 'fetch_monthly')])
def test_partial_response_never_rolls_back_the_latest_period(monkeypatch, tmp_path, kind, fn):
    """R-ONE이 최근 몇 주(달)를 빠뜨린 부분 응답을 줘도 저장된 최신 주(달)와 서울구·시군구 상세를 지킨다.
    응답 안의 소급 수정은 받아들인다.

    변이: main()의 주간 역행 가드 `if weekly['rows'] and weekly['rows'][-1]['p'] < cur_last:` 를
          `if False:` 로 바꾸면 weekly 경우가, 월간 가드 `if monthly['rows'] and mo_last and ...` 를
          `if False:` 로 바꾸면 monthly 경우가 빨개진다(둘 다 확인 — 최신 3주·2달이 사라지고 상세가 옛 구간이 된다).
    픽스처: 실제 저장분에서 최근 20주(14달)를 받되 끝 3주(2달)가 빠진 R-ONE 부분 응답, 첫 행에 소급 수정 한 칸.
    """
    run = _Run(monkeypatch, tmp_path)
    cur = run.before[kind]
    tail = 3 if kind == 'weekly' else 2
    resp = _truncated(cur, -(20 if kind == 'weekly' else 14), -tail)
    _bump(resp['rows'][0])
    run.set(fn, resp)
    got = run.main()[kind]
    assert [r['p'] for r in got['rows']] == [r['p'] for r in cur['rows']], '최신 구간이 사라지거나 깊이가 줄었다'
    assert got['rows'][-tail:] == cur['rows'][-tail:]
    assert got['seoul'] == cur['seoul'] and got['sgg'] == cur['sgg'], '서울구·시군구 상세가 옛 구간으로 바뀌었다'
    revised = {r['p']: r for r in got['rows']}[resp['rows'][0]['p']]
    assert revised['ma'] == resp['rows'][0]['ma'], '응답의 소급 수정이 반영되지 않았다'
    assert any(t.startswith(('주간소급수정', '월간소급수정')) for t in run.file('.stats_changed'))


def test_rows_without_wolse_keep_the_saved_wolse(monkeypatch, tmp_path):
    """월간 응답 행에 월세(wo)가 없으면 저장분의 월세를 살린다 — 시도·서울구·시군구 모두.

    변이: `_keep_wolse` 본문을 `return` 한 줄로 바꾸면(no-op) 최근 14달 월세가 통째로 지워져, main()의
          `for _p in ('sgg', 'seoul'):` 를 `for _p in ():` 로 바꾸면 서울구·시군구 월세만 지워져 빨개진다(둘 다 확인).
    픽스처: 2026-07 KOSIS 폴백 사고와 같은 모양 — 최근 14달을 다 주되 매매·전세만 있고 월세가 없는 응답.
            매매 한 칸 소급 수정이 있어 저장 경로가 실제로 돈다.
    """
    run = _Run(monkeypatch, tmp_path)
    cur = run.before['monthly']
    resp = _truncated(cur, -14, None)
    for blk in (resp, resp['seoul'], resp['sgg']):
        for r in blk['rows']:
            r.pop('wo', None)
    _bump(resp['rows'][-1])
    run.set('fetch_monthly', resp)
    got = run.main()['monthly']
    assert got['rows'][-1]['ma'] == resp['rows'][-1]['ma'], '저장 경로가 돌지 않았다 — 시험이 비어 돈다'
    for part, g, c in (('시도', got, cur), ('서울구', got['seoul'], cur['seoul']), ('시군구', got['sgg'], cur['sgg'])):
        saved = {r['p']: r.get('wo') for r in c['rows']}
        assert all(isinstance(saved[r['p']], list) for r in g['rows'][-14:]), '픽스처 저장분에 월세가 없다'
        for r in g['rows']:
            assert r.get('wo') == saved[r['p']], '%s %s 월세가 사라졌다' % (part, r['p'])


def _rone_monthly_rows(months, gus=('강남구', '중구')):
    """R-ONE 월간 지수표(A_2024_00045·00050·00054) 응답 모양 — 시도(평평한 이름, 지방은 '지방권')·서울구·시군구 한 곳."""
    rows = []
    for k, ym in enumerate(months):
        for j, r in enumerate(U.WEEKLY_REGIONS):
            rows.append({'CLS_FULLNM': {'지방': '지방권'}.get(r, r), 'CLS_ID': 9000 + j,
                         'WRTTIME_IDTFR_ID': ym, 'DTA_VAL': str(100 + k + j / 10)})
        for j, g in enumerate(gus):
            rows.append({'CLS_FULLNM': '서울>' + g, 'CLS_ID': 9500 + j, 'WRTTIME_IDTFR_ID': ym,
                         'DTA_VAL': str(100 + 2 * k + j)})
        rows.append({'CLS_FULLNM': '서울', 'CLS_ID': U.SGG_RONE_CLS['a7'], 'WRTTIME_IDTFR_ID': ym,
                     'DTA_VAL': str(100 + k)})
    return rows


def test_fetch_monthly_without_wolse_table_carries_no_wolse(monkeypatch):
    """월세 표만 빈 응답이면 fetch_monthly_rone 은 어느 블록에도 wo 를 싣지 않고 '_wolse_missing' 표지를 단다.

    변이: 시도 행의 `if not wo_ok: rows[-1].pop('wo')` 를 지우면(예전처럼 [None,…] 목록을 실으면) 빨개진다(확인 —
          그 목록이 저장된 월세 14달을 덮던 경로).
    픽스처: 매매(A_2024_00045)·전세(A_2024_00050) 표는 석 달치 정상, 월세 표(A_2024_00054)는 빈 결과(INFO-200)인 회차.
    """
    months = ['202606', '202607', '202608']
    ok = _rone_monthly_rows(months)
    wtbl = U.RONE_MONTHLY_TBL['wolse']
    monkeypatch.setattr(U, '_rone_recent_rows',
                        lambda tbl, need, cycle='WK', since=None: [] if tbl == wtbl else [dict(r) for r in ok])
    monkeypatch.setattr(U.time, 'sleep', lambda s: None)
    got = U.fetch_monthly_rone(2)
    assert got.get('_wolse_missing') is True
    for blk in (got, got['seoul'], got['sgg']):
        assert blk['rows'] and all('wo' not in r for r in blk['rows'])
    # 월세 표가 정상이면 표지도 없고 wo 가 실린다(대조군)
    monkeypatch.setattr(U, '_rone_recent_rows', lambda tbl, need, cycle='WK', since=None: [dict(r) for r in ok])
    got = U.fetch_monthly_rone(2)
    assert '_wolse_missing' not in got and all(isinstance(r.get('wo'), list) for r in got['rows'])


@pytest.mark.parametrize('shape', ['none-lists', 'no-key'])
def test_empty_wolse_table_keeps_the_saved_wolse_and_is_recorded(monkeypatch, tmp_path, shape):
    """월세 표만 빈 응답인 회차에 저장된 월세(시도·서울구·시군구 14달)가 그대로 남는다. fetch 가 표지를 달았으면
    .fetch_failed 에 'monthly:월세 빈 응답'이 남는다.

    변이: _keep_wolse 의 판정을 예전 `not isinstance(r.get('wo'), list)` 로 되돌리면 none-lists 가(14달 월세가 None 으로
          덮임 — 리뷰 재현 wo 값 2267→2013), main() 의 `soft_failed.append('monthly:월세 빈 응답')` 을 지우면 no-key 의 기록
          단정이 빨개진다(둘 다 확인).
    픽스처: 실제 저장분 월간 블록의 최근 14달을 다시 받은 응답에 매매 한 칸 소급 수정. none-lists 는 예전 fetch_monthly_rone
            이 월세 빈 응답에서 만들던 모양(wo = 열 수만큼 None), no-key 는 지금 모양(wo 키 없음 + '_wolse_missing').
    """
    run = _Run(monkeypatch, tmp_path)
    cur = run.before['monthly']
    resp = _truncated(cur, -U.RECENT_MONTHS, None)
    for blk in (resp, resp['seoul'], resp['sgg']):
        n = len(blk.get('regions') or blk.get('codes'))
        for r in blk['rows']:
            if shape == 'none-lists':
                r['wo'] = [None] * n
            else:
                r.pop('wo', None)
    if shape == 'no-key':
        resp['_wolse_missing'] = True
    _bump(resp['rows'][-1])
    run.set('fetch_monthly', resp)
    got = run.main()['monthly']
    assert got['rows'][-1]['ma'] == resp['rows'][-1]['ma'], '저장 경로가 돌지 않았다'
    assert '_wolse_missing' not in got
    for part, g, c in (('시도', got, cur), ('서울구', got['seoul'], cur['seoul']), ('시군구', got['sgg'], cur['sgg'])):
        saved = {r['p']: r.get('wo') for r in c['rows']}
        for r in g['rows']:
            assert r.get('wo') == saved[r['p']], '%s %s 월세가 바뀌었다' % (part, r['p'])
    if shape == 'no-key':
        assert 'monthly:월세 빈 응답' in run.file('.fetch_failed')


@pytest.mark.parametrize('shape', ['new-month', 'whole-window'])
def test_month_with_every_sido_empty_is_held(monkeypatch, tmp_path, shape):
    """월간 응답에서 시도 값(매매·전세)이 전부 빈 달은 싣지 않는다 — 새 달은 시도·서울구·시군구 모두에서 보류하고, 저장분에
    있던 달은 저장된 시도 값을 지킨다. .fetch_failed 에 'monthly:시도 결측 보류'가 남는다(전수리뷰 T2-2, 2026-10-18 결정).

    변이(실제로 확인): main() 의 `_hold_sido_empty(monthly, mo_cur, soft_failed)` 를 지우면 new-month 는 빈 새 달이 붙어,
          whole-window 는 저장된 시도 값이 None 으로 덮여 빨개진다. _hold_sido_empty 의 `failed.append(...)` 를 지우면 기록
          단정이, 새 달을 서울구·시군구에서 빼는 줄을 지우면 new-month 의 상세 단정이 빨개진다.
    픽스처: 실제 저장분 월간 블록의 최근 RECENT_MONTHS 달을 다시 받은 응답. new-month 는 끝에 다음 달 한 행을 붙인다 — 집계 3열만
            값이 있고 시도는 None(원천이 시도 이름·계층을 바꾼 회차에 fetch_monthly_rone 의 sido() 가 만드는 모양), 서울구·시군구는
            그 달 값이 있다(시군구는 CLS_ID 로 찾아 이름 개편을 타지 않는다). whole-window 는 창의 모든 달 시도 값을 None 으로 둔다
            (개편이 창 전체에 걸려 저장된 14달을 덮으려는 회차).
    """
    run = _Run(monkeypatch, tmp_path)
    cur = run.before['monthly']
    resp = _truncated(cur, -U.RECENT_MONTHS, None)
    sido = {i for i, r in enumerate(resp['regions']) if r in sido_zones.ORDER and r not in sido_zones.AGG}
    assert sido, '픽스처 전제: 월간 열에 시도가 있어야 한다'

    def blank(row):
        for k in ('ma', 'je', 'wo'):
            if isinstance(row.get(k), list):
                row[k] = [None if i in sido else x for i, x in enumerate(row[k])]
        return row
    if shape == 'new-month':
        y, m = (int(x) for x in resp['rows'][-1]['p'].split('-'))
        nxt = '%04d-%02d' % (y + (m == 12), m % 12 + 1)
        resp['rows'].append(blank(dict(copy.deepcopy(resp['rows'][-1]), p=nxt)))
        for part in ('seoul', 'sgg'):
            resp[part]['rows'].append(dict(copy.deepcopy(resp[part]['rows'][-1]), p=nxt))
    else:
        for r in resp['rows']:
            blank(r)
    run.set('fetch_monthly', resp)
    got = run.main()['monthly']
    assert [r['p'] for r in got['rows']] == [r['p'] for r in cur['rows']], '시도 값이 빈 달이 붙었거나 깊이가 바뀌었다'
    assert got['rows'] == cur['rows'], '저장된 시도 값이 빈 응답으로 덮였다'
    assert got['seoul'] == cur['seoul'] and got['sgg'] == cur['sgg'], '보류한 달이 서울구·시군구에만 실렸다'
    assert 'monthly:시도 결측 보류' in run.file('.fetch_failed')


@pytest.mark.parametrize('shape', ['new-week', 'whole-window'])
def test_week_with_every_sido_empty_is_held(monkeypatch, tmp_path, shape):
    """주간 응답에서도 시도 값(매매·전세)이 전부 빈 주는 싣지 않는다 — 월간과 같은 규칙이다. 새 주는 시도·서울구·시군구 모두에서
    보류하고, 저장분에 있던 주는 저장된 시도 값을 지킨다. .fetch_failed 에 'weekly:시도 결측 보류'가 남는다.

    왜: 주간 수집도 월간과 같은 눈(rone_sido_key)으로 시도 행을 찾아, 원천이 시도 이름·계층을 바꾸는 회차에 시도 칸이 전부
        None 이 된다. 월간에만 보류가 있어, 주간은 저장된 최근 주들의 시도 값이 '주간소급수정'이라는 이름으로 None 에 덮였다
        (2026-11-13 전수 리뷰 — 스텁 재현: 시도 값 756칸 → 0칸, 실패 기록 없음, rc 0).
    변이(실제로 확인): main() 의 `_hold_sido_empty(weekly, cur, soft_failed, tag='weekly', unit='주')` 줄을 지우면 new-week 는 빈
          새 주가 붙어, whole-window 는 저장된 시도 값이 None 으로 덮여 빨개진다. tag 를 넘기지 않으면 기록 단정이 빨개진다.
    픽스처: 실제 저장분 주간 블록의 최근 20주를 다시 받은 응답. new-week 는 끝에 다음 주 한 행을 붙인다 — 집계 열만 값이 있고
            시도는 None, 서울구·시군구는 그 주 값이 있다. whole-window 는 창의 모든 주 시도 값을 None 으로 둔다.
    """
    import datetime
    run = _Run(monkeypatch, tmp_path)
    cur = run.before['weekly']
    resp = _truncated(cur, -20, None)
    sido = {i for i, r in enumerate(resp['regions']) if r in sido_zones.ORDER and r not in sido_zones.AGG}
    assert sido and len(sido) < len(resp['regions']), '픽스처 전제: 주간 열에 시도와 집계가 함께 있어야 한다'

    def blank(row):
        for k in ('ma', 'je'):
            if isinstance(row.get(k), list):
                row[k] = [None if i in sido else x for i, x in enumerate(row[k])]
        return row
    if shape == 'new-week':
        d = datetime.date(*(int(x) for x in resp['rows'][-1]['p'].split('-'))) + datetime.timedelta(days=7)
        nxt = d.isoformat()
        resp['rows'].append(blank(dict(copy.deepcopy(resp['rows'][-1]), p=nxt)))
        for part in ('seoul', 'sgg'):
            resp[part]['rows'].append(dict(copy.deepcopy(resp[part]['rows'][-1]), p=nxt))
    else:
        for r in resp['rows']:
            blank(r)
    run.set('fetch_weekly', resp)
    got = run.main()['weekly']
    assert [r['p'] for r in got['rows']] == [r['p'] for r in cur['rows']], '시도 값이 빈 주가 붙었거나 깊이가 바뀌었다'
    assert got['rows'] == cur['rows'], '저장된 주간 시도 값이 빈 응답으로 덮였다'
    assert got['seoul'] == cur['seoul'] and got['sgg'] == cur['sgg'], '보류한 주가 서울구·시군구에만 실렸다'
    assert 'weekly:시도 결측 보류' in run.file('.fetch_failed')


def test_seoul_gu_dropped_from_one_response_is_kept_and_recorded(monkeypatch, tmp_path):
    """주간 응답의 서울구 블록에서 구 하나가 빠져도 저장 블록은 그 구의 열과 창 밖 이력을 지키고, .fetch_failed 에
    '주간 서울구 열 빠짐(구)' 이 남는다(배치 알림 ℹ️ 줄).

    변이: main() 의 `_merge_hist(weekly.get('seoul'), cur.get('seoul'), kw, '주간 서울구', soft_failed)` 에서
          soft_failed 를 빼면 기록 단정이 빨개지고(확인), _merge_hist 의 `if gone:` 합집합 블록을 지우면 열·이력
          단정이 빨개진다(확인).
    픽스처: 실제 저장분 주간 블록의 끝 RECENT_WEEKS 주를 다시 받은 응답에 소급 수정 한 칸(저장 경로가 실제로 돈다),
            서울구 블록은 열 목록 첫 구가 빠진 부분 응답(데이터 감사 #8 — 최신 주 그 구 행이 페이지 경계에서 밀림).
    """
    run = _Run(monkeypatch, tmp_path)
    cur = run.before['weekly']
    resp = _truncated(cur, -U.RECENT_WEEKS, None)
    _bump(resp['rows'][-1])
    se = resp['seoul']
    gu = se['regions'][0]
    se['regions'] = se['regions'][1:]
    for r in se['rows']:
        for k in ('ma', 'je'):
            r[k] = r[k][1:]
    run.set('fetch_weekly', resp)
    got = run.main()['weekly']['seoul']
    assert got['regions'] == cur['seoul']['regions'], '빠진 구의 열이 사라졌다'
    first = resp['rows'][0]['p']
    j = got['regions'].index(gu)
    old = {r['p']: r['ma'][j] for r in cur['seoul']['rows']}
    assert [r['ma'][j] for r in got['rows'] if r['p'] < first] == [old[r['p']] for r in got['rows'] if r['p'] < first]
    assert '주간 서울구 열 빠짐(%s)' % gu in run.file('.fetch_failed')


# ── 2. 인허가 행 수 축소 가드 ────────────────────────────────────────────────
def test_permits_shorter_response_is_not_adopted(monkeypatch, tmp_path):
    """인허가 응답의 반기 행이 저장분보다 적으면 채택하지 않는다(소급 수정이 섞여 있어도).
    같은 길이면 채택한다(대조군).

    변이: main()의 `if rows and len(rows) >= len(adv['permits']['rows']) and differs(...)` 에서 길이 조건을
          지우면 옛 4개 반기가 잘린 표가 실려 빨개진다(확인).
    픽스처: KOSIS가 옛 연도 누계 조회에서 '데이터 없음'을 내 fetch_permits가 최근 반기만 돌려준 회차 —
            실제 저장분 rows에서 앞 4행이 빠지고 마지막 반기 값이 소급 수정된 응답.
    """
    run = _Run(monkeypatch, tmp_path)
    cur = run.before['permits']
    short = copy.deepcopy(cur['rows'][4:])
    short[-1]['v'][0] += 1
    run.set('fetch_permits', short)
    got = run.main()['permits']
    assert got['rows'] == cur['rows'] and got['ref'] == cur['ref']
    assert not any(t.startswith('permits') for t in run.file('.stats_changed') if t)

    same = copy.deepcopy(cur['rows'])
    same[-1]['v'][0] += 1
    run.set('fetch_permits', same)
    got = run.main()['permits']
    assert got['rows'] == same, '같은 길이의 소급 수정은 채택해야 한다'


# ── 3. 시도 지역 수 축소 가드 ────────────────────────────────────────────────
@pytest.mark.parametrize('first_seed', [False, True], ids=['saved', 'first-seed'])
def test_sido_result_missing_a_region_is_not_adopted(monkeypatch, tmp_path, first_seed):
    """시도 점수 결과에서 지역이 하나라도 빠지면 ADV.sido도 occupancy도 쓰지 않고 'sido-shrink'를 남긴다.
    저장분이 비어 있는 첫 시딩(직전 0곳)에서도 모델 지역 수(len(sido_zones.ORDER))로 막는다.

    변이: 가드 `if n_new < want or (n_old and n_new < n_old):` 를 `if False:` 로 바꾸면 두 경우가,
          `if n_old and n_new < n_old:` 로 바꾸면(절대 기준 제거) first-seed 경우가, 가드 뒤의
          `raise RuntimeError('sido 가드에 걸려 …')` 를 지우면 occupancy 단정이 빨개진다(셋 다 확인).
    픽스처: 새 주차·달이 없는 조용한 회차(주간·월간·인허가·공휴일이 저장분 그대로)에, 통계 부분 응답으로
            sido_zones.calc가 한 지역(모델의 마지막 시도)을 빼고 missing에 적은 결과. 입주물량 표는 이번
            회차에 달라진 값(마지막 행 제거)을 낸다.
    """
    run = _Run(monkeypatch, tmp_path)
    real = copy.deepcopy(run.before['sido'])
    if first_seed:
        adv = run.adv()
        adv['sido'] = dict(adv['sido'], zones=[])
        run.save(adv)
    base = run.before
    run.quiet()
    drop = [z for z in sido_zones.ORDER if z not in sido_zones.AGG][-1]
    shrunk = dict(copy.deepcopy(real), zones=[z for z in real['zones'] if z['z'] != drop], missing=[drop])
    assert len(shrunk['zones']) == len(sido_zones.ORDER) - 1
    monkeypatch.setattr(sido_zones, 'calc', lambda st: copy.deepcopy(shrunk))
    occ_rows = base['occupancy']['rows'][:-1]
    monkeypatch.setattr(sido_zones, 'supply_rows', lambda st: {'rows': copy.deepcopy(occ_rows)})
    got = run.main()
    assert got['sido'] == base['sido'], '빠진 결과가 채택됐다 — /zone/ 페이지가 지워진다'
    assert got['occupancy'] == base['occupancy'], '가드에 걸린 회차인데 입주물량을 썼다'
    assert 'sido-shrink' in run.file('.fetch_failed')


def test_sido_result_with_split_horizon_is_not_adopted(monkeypatch, tmp_path):
    """시도 점수의 미래 시야가 어긋나면(H ≠ lead — 준공·착공 끝 분기가 갈라짐) ADV.sido 도 occupancy 도 쓰지 않고
    'sido-h' 를 부분 실패로만 남긴다. rc=3 판정(failed)에는 아무것도 더하지 않는다('sido' 도 'sido-shrink' 도 없다).

    변이: main() 의 `elif sd.get('H') != sd.get('lead'):` 가드 분기를 지우면 어긋난 점수가 채택돼 빨개지고,
          `if sd.get('H') != sd.get('lead'): raise _SidoHeld()` 를 지우면 입주물량 단정이, `except _SidoHeld:` 를 지우면
          'sido' 가 failed 에 들어가 마지막 단정이 빨개진다(셋 다 확인).
    픽스처: 조용한 회차에, 분기를 닫는 달의 준공만 받고 착공 호출이 죽은 STATS 로 sido_zones.calc 가 낸 결과 —
            저장분 점수에서 실적 끝 분기(L)만 한 분기 앞으로, 시야 H 는 lead − 1(데이터 감사 #5 재현값 H=11).
            입주물량 표도 그 STATS 로 달라진 값(마지막 행 제거)을 낸다.
    """
    run = _Run(monkeypatch, tmp_path)
    base = run.before
    run.quiet()
    sd = copy.deepcopy(base['sido'])
    y, q = int(sd['L'][:4]), int(sd['L'][5])
    sd['L'] = '%dQ%d' % ((y + 1, 1) if q == 4 else (y, q + 1))
    sd['H'] = sd['lead'] - 1
    monkeypatch.setattr(sido_zones, 'calc', lambda st: copy.deepcopy(sd))
    occ_rows = base['occupancy']['rows'][:-1]
    monkeypatch.setattr(sido_zones, 'supply_rows', lambda st: {'rows': copy.deepcopy(occ_rows)})
    got = run.main()
    assert got['sido'] == base['sido'], '시야가 어긋난 점수가 채택됐다 — make_sido_pages 가 ABORT 한다'
    assert got['occupancy'] == base['occupancy'], '가드에 걸린 회차인데 입주물량을 썼다'
    rec = run.file('.fetch_failed')
    assert 'sido-h' in rec and 'sido' not in rec and 'sido-shrink' not in rec


# ── 4. 전량 실패 rc=3 ────────────────────────────────────────────────────────
REAL_FETCH = {fn: getattr(U, fn) for fn in ('fetch_weekly', 'fetch_monthly', 'fetch_permits', 'fetch_holidays',
                                            'fetch_bubble')}


def _all_keys(monkeypatch):
    for k in ('KEY', 'ECOS_KEY', 'RONE_KEY', 'DATAGO_KEY'):
        monkeypatch.setattr(U, k, 'x')


@pytest.mark.parametrize('stored', ['repo', 'last_year'])
def test_all_main_sources_down_exits_3(monkeypatch, tmp_path, stored):
    """프리플라이트를 통과한 뒤 원천이 모두 끊긴 회차(주간·월간·인허가·공휴일·버블의 실제 fetch 함수가 http_json 에서
    예외를 받는다)는 rc=3 으로 멈춘다. 같은 실패라도 기본통계에서 바뀐 것이 있으면 멈추지 않는다.

    변이: main() 의 공휴일 승격 `failed.append('holidays')` 줄을 지우면 첫 단정이 빨개진다(확인 — 기준 커밋에서도 이
          시험은 exit 0 으로 빨갛다: 'holidays' 가 failed 에 들어갈 길이 없었다). rc 판정의 `and not changed` 를 지우면
          둘째 단정이 빨개진다(확인). 예전 시험은 fetch_holidays 를 예외를 던지는 가짜로 바꿔, 실제 함수가 만들 수 없는
          모양으로 초록이었다(전수리뷰 #2).
    픽스처: 키 넷이 다 있고 fetch_* 는 실제 코드, http_json 만 OSError(연결 거부)를 던진다. 시도 점수는 저장분과 같다.
    'last_year' 는 해가 바뀐 뒤 첫 회차 — 저장 공휴일이 작년·올해 두 해다(오늘 날짜에서 만든다, 날짜를 박지 않는다).
    그때 fetch_holidays 는 저장분 중 올해만 돌려줘 저장 목록과 달라진다. 변이(확인): main 의 공휴일 적용 조건에서
    `'holidays' not in failed` 를 빼면 'last_year' 가 exit 0 으로 빨개진다(통합 검토 — 예전엔 2027-01-01 부터 이
    시험이 날짜만으로 빨개졌다).
    """
    run = _Run(monkeypatch, tmp_path)
    if stored == 'last_year':
        import datetime
        yr = datetime.date.today().year
        adv = run.adv()
        adv['holidays'] = ['%d-01-01' % (yr - 1), '%d-03-01' % (yr - 1), '%d-01-01' % yr, '%d-03-01' % yr]
        run.save(adv)
    _all_keys(monkeypatch)
    for fn, f in REAL_FETCH.items():
        monkeypatch.setattr(U, fn, f)

    def down(url, tries=3):
        raise OSError('픽스처: 원천 전면 장애(연결 거부)')
    monkeypatch.setattr(U, 'http_json', down)
    with pytest.raises(SystemExit) as e:
        run.main()
    assert e.value.code == 3
    assert set(run.file('.fetch_failed')) >= set(U.MAIN_SOURCES)

    monkeypatch.setattr(U, 'update_basic', lambda failed=None, permits=None: ['준공(3)'])
    run.main()   # SystemExit 없이 끝나야 한다


@pytest.mark.parametrize('bad', ['shrink', 'h'])
def test_seed_sido_goes_through_the_same_guard(monkeypatch, tmp_path, bad):
    """--seed-sido 도 --update 와 같은 시도 가드(sido_guard)를 거친다 — 지역이 빠졌거나 준공·착공 끝 분기가 갈라진 점수는 쓰지 않고
    멈춘다(data.js 그대로). 정상 점수는 예전처럼 쓴다(전수리뷰 A overflow).

    변이(실제로 확인): --seed-sido 의 `if why: raise SystemExit(...)` 를 지우면 두 경우 모두 빨개진다(예전처럼 가드 없이 덮는다).
    sido_guard 의 `if sd.get('H') != sd.get('lead'): return 'h'` 를 지우면 'h' 경우와 --update 의 시야 가드 시험이 함께 빨개진다.
    픽스처: 저장 STATS 로 구운 실제 점수에서 한 지역을 뺀 결과(통계 부분 응답의 모양) · H 를 lead−1 로 바꾼 결과(착공만 늦게 도착한
            날의 모양).
    """
    run = _Run(monkeypatch, tmp_path)
    sd = copy.deepcopy(run.before['sido'])
    assert U.sido_guard(sd) is None, '픽스처 전제: 저장 점수는 가드를 통과한다'
    if bad == 'shrink':
        sd['zones'] = sd['zones'][:-1]
    else:
        sd['H'] = sd['lead'] - 1
    monkeypatch.setattr(sido_zones, 'calc', lambda st: copy.deepcopy(sd))
    monkeypatch.setattr(sys, 'argv', ['update_adv_data.py', '--seed-sido'])
    before = io.open(U.DATA, encoding='utf-8').read()
    with pytest.raises(SystemExit) as e:
        U.main()
    assert 'sido GUARD' in str(e.value)
    assert io.open(U.DATA, encoding='utf-8').read() == before, '가드에 걸린 점수가 data.js 에 쓰였다'
    monkeypatch.setattr(sido_zones, 'calc', lambda st: copy.deepcopy(run.before['sido']))
    U.main()                                   # 정상 점수는 쓴다(SystemExit 없음)
    assert run.adv()['sido'] == run.before['sido']


def test_one_holiday_year_down_is_not_a_main_failure(monkeypatch, tmp_path):
    """공휴일 두 해 중 한 해만 실패한 회차는 'holidays:연도' 부분 실패일 뿐 주요 실패 'holidays' 가 아니다.

    변이: 승격 조건 `{'holidays:%d' % y for y in (yr, yr + 1)} <= set(soft_failed[n0:])` 를 `soft_failed[n0:]`(하나라도)
          로 바꾸면 빨개진다(확인).
    픽스처: 조용한 회차(주간·월간·인허가가 저장분 그대로)에 공공데이터포털이 내년 조회만 순단으로 끊은 상태.
    """
    import datetime
    run = _Run(monkeypatch, tmp_path)
    run.quiet()
    _all_keys(monkeypatch)
    monkeypatch.setattr(U, 'fetch_holidays', REAL_FETCH['fetch_holidays'])
    yr = datetime.date.today().year

    def fake(url, tries=3):
        if 'solYear=%d' % (yr + 1) in url:
            raise OSError('픽스처: 순단')
        return {'response': {'header': {'resultCode': '00'}, 'body': {'totalCount': 1, 'items': {'item': [
            {'locdate': int('%d0101' % yr)}]}}}}
    monkeypatch.setattr(U, 'http_json', fake)
    run.main()
    rec = run.file('.fetch_failed')
    assert 'holidays:%d' % (yr + 1) in rec and 'holidays' not in rec


# ── 5. 기본통계 잠정치(merge_prov)·확정치(merge_basic) ───────────────────────
NAME = '매매지수'          # KOSIS가 확정 지수와 잠정 증감률을 따로 주는 계열
DEC = U.BASIC_CONF[NAME]['dec']
RATE = 0.37


def _slice(end_pred):
    """실제 저장분(STATS[NAME])에서 확정 라벨 3달을 잘라 온다. end_pred(ym)가 참인 마지막 확정 달로 끝난다."""
    D = U.read_current_stats()[NAME]
    idx = [i for i, d in enumerate(D['dates'])
           if 'p' not in d and i >= 2 and end_pred(U._label_ym(d))]
    e = idx[-1]
    return {'dates': D['dates'][e - 2:e + 1],
            'series': {r: v[e - 2:e + 1] for r, v in D['series'].items()}}


def _next(ym):
    return (ym[0] + 1, 1) if ym[1] == 12 else (ym[0], ym[1] + 1)


def _regions(D):
    return [r for r, v in D['series'].items() if v[-1] is not None and v[-2] is not None]


@pytest.mark.parametrize('case', ['mid-year', 'year-wrap'])
def test_prov_rate_applies_to_the_previous_month_index(case):
    """잠정 증감률은 **바로 전월** 지수에 곱한다. 12월 → 다음 해 1월도 같다.

    변이: merge_prov 의 `pi = key2idx[prev_ym]` 를 `pi = key2idx[prev_ym] - 1` 로 바꾸면 두 경우가,
          `prev = ym[0] - 1 if ym[1] == 1 else ym[0]` 를 `prev = ym[0]` 으로 바꾸면 year-wrap 경우가
          (전월을 못 찾아 잠정 달이 안 생김) 빨개진다(둘 다 확인).
    픽스처: 실제 저장분 매매지수의 마지막 확정 3달(mid-year) · 가장 최근 12월로 끝나는 확정 3달(year-wrap),
            그 다음 달의 KOSIS 잠정 증감률(모든 지역 +0.37%).
    """
    D = _slice((lambda ym: True) if case == 'mid-year' else (lambda ym: ym[1] == 12))
    nxt = _next(U._label_ym(D['dates'][-1]))
    regions = _regions(D)
    f = 1 + RATE / 100
    assert any(round(D['series'][r][-1] * f, DEC) != round(D['series'][r][-2] * f, DEC) for r in regions), \
        '픽스처의 전월·전전월이 같으면 기준 달 오류를 못 가린다'
    n = U.merge_prov(D, {nxt: {r: RATE for r in regions}}, DEC)
    assert D['dates'][-1] == '%d.%02d p)' % nxt
    assert n == len(regions)
    for r in regions:
        assert D['series'][r][-1] == round(D['series'][r][-2] * f, DEC), r


def test_prov_rate_never_overwrites_a_confirmed_month():
    """확정 지수가 이미 있는 달에 잠정 증감률이 오면 건드리지 않는다. 잠정 달은 새 증감률로 고친다.

    변이: merge_prov 의 확정 라벨 분기에서 `continue` 를 `pass` 로 바꾸면 확정 값이 잠정 계산값으로 덮이고
          라벨에 ' p)' 가 붙어 빨개진다(확인).
    픽스처: KOSIS 잠정 표가 확정 표보다 늦게 내려가 이미 확정된 달(저장분 마지막 확정 달)의 잠정 증감률을
            다시 준 회차 — 실제 저장분 매매지수 마지막 확정 3달.
    """
    D = _slice(lambda ym: True)
    snap = copy.deepcopy(D)
    last = U._label_ym(D['dates'][-1])
    regions = _regions(D)
    assert U.merge_prov(D, {last: {r: RATE for r in regions}}, DEC) == 0
    assert D == snap, '확정 달이 잠정값으로 덮였다'
    # 잠정 달은 다음 회차 증감률로 고친다(같은 달이 두 번 붙지 않는다)
    nxt = _next(last)
    U.merge_prov(D, {nxt: {r: RATE for r in regions}}, DEC)
    U.merge_prov(D, {nxt: {r: 2 * RATE for r in regions}}, DEC)
    assert D['dates'].count('%d.%02d p)' % nxt) == 1 and len(D['dates']) == 4
    r0 = regions[0]
    assert D['series'][r0][-1] == round(D['series'][r0][-2] * (1 + 2 * RATE / 100), DEC)


def test_confirmed_value_replaces_the_provisional_label():
    """잠정 달('YYYY.MM p)')에 확정 지수가 도착하면 같은 칸에서 값을 바꾸고 꼬리표를 뗀다(칸이 늘지 않는다).

    변이: merge_basic 의 `D['dates'][i] = plain   # 잠정(p) 꼬리표 제거` 줄을 `pass` 로 바꾸면 라벨이 'p)' 로
          남아 빨개진다(확인) — 그러면 다음 회차 merge_prov 가 확정 달을 잠정값으로 다시 덮는다.
    픽스처: 실제 저장분 매매지수 마지막 확정 3달 + merge_prov 가 만든 다음 달 잠정 칸(저장분 끝의 '… p)' 칸과
            같은 상태), 그리고 다음 회차 KOSIS 확정 표가 그 달 값을 준 응답.
    """
    D = _slice(lambda ym: True)
    nxt = _next(U._label_ym(D['dates'][-1]))
    regions = _regions(D)
    U.merge_prov(D, {nxt: {r: RATE for r in regions}}, DEC)
    assert D['dates'][-1].endswith('p)')
    confirmed = {r: round(D['series'][r][-2] + 1.23, DEC) for r in regions}
    assert U.merge_basic(D, {nxt: confirmed}) == len(regions)
    assert D['dates'][-1] == '%d.%02d' % nxt and len(D['dates']) == 4
    for r in regions:
        assert D['series'][r][-1] == confirmed[r]
    # 꼬리표가 떨어졌으므로 늦게 온 잠정 증감률이 확정값을 덮지 않는다
    U.merge_prov(D, {nxt: {r: RATE for r in regions}}, DEC)
    assert D['dates'][-1] == '%d.%02d' % nxt and D['series'][regions[0]][-1] == confirmed[regions[0]]


@pytest.mark.parametrize('which,window', [('weekly', 20), ('monthly', None)])
def test_one_sido_missing_from_the_whole_window_keeps_its_saved_values(monkeypatch, tmp_path, which, window):
    """원천이 시도 하나의 이름만 바꾸면 그 시도만 창 전체가 빈다 — 저장된 값을 지키고 .fetch_failed 에 남긴다. 예전 보류는 시도가 **전부** 빌 때만
    서서, 강원 20주·14달이 '소급수정'이라는 이름으로 None 에 덮였다(2026-12-25 전체 리뷰). 다른 시도의 정정은 그대로 실린다.
    변이(확인): _hold_one_sido 의 부름을 지우면 빨개진다. 픽스처: 저장분의 최근 창을 다시 받은 응답에서 강원 열만 None, 다른 한 칸은 정정."""
    run = _Run(monkeypatch, tmp_path)
    cur = run.before[which]
    resp = _truncated(cur, -(window or U.RECENT_MONTHS), None)
    i = resp['regions'].index('강원')
    for r in resp['rows']:
        for k in ('ma', 'je', 'wo'):
            if isinstance(r.get(k), list):
                r[k] = [None if j == i else x for j, x in enumerate(r[k])]
    j = resp['regions'].index('서울')
    resp['rows'][-1]['ma'][j] = 9.87
    run.set('fetch_' + which, resp)
    got = run.main()[which]
    c = cur['regions'].index('강원')
    for a, b in zip(got['rows'], cur['rows']):
        assert a['p'] == b['p'] and all(a[k][c] == b[k][c] for k in ('ma', 'je')), a['p']
    assert got['rows'][-1]['ma'][j] == 9.87, '다른 시도의 정정까지 막혔다'
    assert which + ':강원 결측 보류' in run.file('.fetch_failed')


def test_one_missing_sido_is_held_even_when_another_period_is_all_empty():
    """같은 응답에 시도가 전부 빈 시점이 섞여도 한 시도의 보류가 선다 — 그 시점을 저장분으로 되돌린 뒤에 세면 '값이 있다'로 보였다(2026-12-26
    재검토). 변이(확인): _one_sido_gone 을 되돌린 rows 로 부르면 빨개진다. 픽스처: 강원이 내내 빈 세 시점, 가운데는 모든 시도가 빔."""
    regs = ['서울', '강원']
    row = lambda p, a, b: {'p': p, 'ma': [a, b], 'je': [a, b]}
    cur = {'regions': regs, 'rows': [row('2030.01', 1, 2), row('2030.02', 3, 4), row('2030.03', 5, 6)]}
    new = {'regions': regs, 'rows': [row('2030.01', 1, None), row('2030.02', None, None), row('2030.03', 9, None)]}
    failed = []
    U._hold_sido_empty(new, cur, failed)
    assert [r['ma'] for r in new['rows']] == [[1, 2], [3, 4], [9, 6]] and 'monthly:강원 결측 보류' in failed
