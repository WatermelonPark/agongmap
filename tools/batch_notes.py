# -*- coding: utf-8 -*-
"""갱신된 data.js 를 읽어, 막지는 않되 사람이 알아야 할 것을 배치 기록 줄로 찍는다.

왜 따로 두나. 계산이 '값을 못 만들었다'고 None 을 돌려주는 자리는 화면에서 그 줄이
그냥 빠지는 것으로 끝난다. 틀린 값이 아니라 **없는 값**이라 어떤 검사에도 안 걸린다.
여기서 그런 자리를 모아 ⚠️ 줄로 올린다 — ⚠️ 줄은 실행 화면 요약에 남고 세션이 본다
(2026-11-08 메일 규칙: 메일은 하루 넘게 멈춘 회차뿐 — tools/format_batch_report.py).

지금 보는 것(리뷰 2026-09-16 8번, 백로그 16):
  · 인허가 신호(pbr)가 없는 지역. 인허가 누계가 쌓인 뒤의 빈 달은 그 달과 다음 달을
    떨어뜨리고, 24개월 창에 그 달이 있는 동안 permit_signal 이 None 이다. 창의 끝은 계열 전체의
    마지막 달(sido_zones.permit_ref_month)이라 그 지역의 최신 달만 비어도 None 이다(전수리뷰 Z1-4 —
    예전엔 그 지역만 묵은 창을 '최근 2년'이라 말했다). 그러면 리포트 머리의 '3년 너머' 줄이 경고
    없이 사라진다. 2026-09-17 현재 19곳 모두 값이 있으므로 None 은 평상 상태가 아니다.
  · (main() 이 붙이는 ℹ️ 곁가지) 사이클 이론편 1~7편 전제가 지금 데이터와 어긋나거나 데이터 상태로 가드가 멈춘 편
    (theory_claim_lines — 게이트는 막지 않는다, 대표 결정 2026-10-18 D1), 주간에는 값이 있는데 월간 시군구 매핑에 코드가 없는 곳(sgg_map_gap_lines, 전수리뷰 A-6),
    손 페이지 '인허가는 착공보다 N%쯤 많다'가 시도 리포트 값과 다른 날(hand_permit_lines, 전수리뷰 X1-11), 모델 전환율 CONV 를 그
    구간의 데이터로 다시 잰 값이 화면 정수로 달라진 날(conv_model_lines — 원천 소급 정정, 2026-10-21).

사용:  python tools/batch_notes.py [--data data.js]     # 알릴 것이 없으면 아무것도 안 찍는다
"""
import argparse
import io
import os
import re
import sys

import month_lag as ML

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WARN = '⚠️'


def zones(adv):
    """판정 지역 목록. 읽는 자리를 한 곳에 둔다 — 시험이 이 함수로 실제 data.js 를 읽어,
    키가 바뀌어 지역을 하나도 못 읽는 상태(=늘 '빠짐 없음')를 잡는다."""
    return ((adv or {}).get('sido') or {}).get('zones') or []


def permit_gaps(adv):
    """인허가 신호가 비어 있는 지역 이름(표시 순서 그대로)."""
    return [z.get('z') for z in zones(adv) if z.get('pbr') is None]


_STOP_HEAD = re.compile(r'^[\d·]+편을 만들 수 없다 — ')
_STOP_TAIL = re.compile(r'\s*(?:\d편 )?문장을 먼저 고칠 것\.?$')


def theory_claim_lines():
    """사이클 이론편(1~7편)이 못 박은 전제가 지금 데이터와 어긋나면 편마다 ℹ️ 한 줄로 알린다(대표 결정 2026-10-18 D1).

    전제가 깨진 편은 가드(theory_guards.guard_values)가 SystemExit 로 멈춘다 — 게이트 시험은 그 데이터 상태로 실패하지 않는다.
    대신 사람이 알아야 하니(발행본을 다시 볼지 정한다) 여기서 알린다. 검사는 theory_guards.guard_values(1·2편 고리①, 3편 동조성,
    4편 theory_link3, 5편 theory_link4, 6편 link6_values, 7편 link7_values)를 지금 데이터로 돌린 것이다. 블로그 초안 도구는
    2026-11-13 에 지웠고 이 가드만 남겼다(docs/2026-11-13-블로그-도구-휴면-기록.md).
    같은 이유로 멈춘 이웃 편은 한 줄로 묶는다(1·2편은 고리① 전제 하나를 함께 쓴다). 가드가 SystemExit 말고 다른 예외로 죽으면 코드
    결함이라 그 편을 '검사 불가'로 적는다(도구·데이터를 못 올리면 '이론편 검사 불가' 한 줄). 옛 sync_claim_lines(3편만)를 접었다 —
    3편도 이 검사가 보므로 따로 두면 같은 줄이 두 번 나간다.
    문장 전제가 아니라 데이터 상태로 멈춘 편(멈춤 문구에 theory_guards.NOT_THE_TEXT — 4편 지수 기준 단절, 5편 착공·준공 끝 달
    어긋남, 6편 판정 칸을 못 읽음, 7편 금리 오버레이 빈 분기)은 '전제가 어긋남 … 발행본 재검토'가 아니라 '데이터 상태' 줄로 적는다 —
    발행본을 다시 볼 일이 아니라 다음 배치에서 풀리는 일이다.
    ⚠️ lines(adv) 에 넣지 않는다(전수리뷰 #32·#94). 인자 adv 가 아니라 저장소 data.js·cycle/index.html 을 읽는다. lines() 를 부르는
       합성 픽스처 시험이 '줄이 정확히 몇 개'를 단정하므로, 안에 두면 데이터 상태가 바뀌는 날 무관한 시험이 빨개져 알림으로 돌린
       데이터 상태가 다시 게이트 실패가 된다. main() 이 따로 붙인다.
    """
    try:
        import theory_guards as T
        D = T.cycle_d()
        data = T.M.load()
    except Exception as e:   # 도구·데이터를 못 올리면 그것도 알린다 — 조용히 통과하지 않는다
        return ['%s 사이클 이론편 검사 불가 — %s: %s' % (ML.MARK, type(e).__name__, str(e)[:100])]
    got = []                 # [(편 번호들, 'stop'|'data'|'crash', 글)] — 편 순서대로
    for n in T.POSTS:
        try:
            T.guard_values(n, D, data)
            continue
        except SystemExit as e:
            why = _STOP_TAIL.sub('', _STOP_HEAD.sub('', str(e).replace('\n', ' ')))
            kind = 'data' if T.NOT_THE_TEXT in why else 'stop'
        except Exception as e:
            kind, why = 'crash', '%s: %s' % (type(e).__name__, str(e).replace('\n', ' '))
        if got and got[-1][1:] == (kind, why):
            got[-1][0].append(n)
        else:
            got.append(([n], kind, why))
    out = []
    for ns, kind, why in got:
        tag = '·'.join(str(n) for n in ns)
        if kind == 'stop':
            out.append('%s 사이클 %s편 전제가 지금 데이터와 어긋남 — %s (초안 생성만 멈춤, 발행본 재검토)'
                       % (ML.MARK, tag, why[:160]))
        elif kind == 'data':
            out.append('%s 사이클 %s편 초안 생성 멈춤(데이터 상태, 발행본과 무관) — %s' % (ML.MARK, tag, why[:160]))
        else:
            out.append('%s 사이클 %s편 검사 불가 — %s' % (ML.MARK, tag, why[:120]))
    return out


def _sgg_names(codes):
    """시군구 코드 → 홈 SGG_QNAME 이름(못 읽으면 코드 그대로). 알림 글자라 읽기 실패로 줄을 잃지 않는다."""
    try:
        import gen_sgg_rone_map as G
        qn = G.qname_map()
    except (Exception, SystemExit):
        qn = {}
    return [qn.get(c) or c for c in codes]


def sgg_map_gap_lines(adv):
    """주간 시군구에는 값이 있는데 월간 매핑(update_adv_data.SGG_RONE_CLS)에 코드가 없는 곳을 ℹ️ 한 줄로 알린다(전수리뷰 A-6).

    월간 매핑은 손으로 옮기는 표다. fetch_monthly_rone 은 매핑이 없는 코드를 조용히 None 으로 두고, 값이 없는 칸은 지도·순위·
    리포트 타일에서 아예 빠지므로(2026-10-07) 비어 있다는 사실도 보이지 않는다. 인천 신설 4구(제물포·영종·검단·서해)가 주간
    2026-07-13 부터 값이 있는데 월간에는 한 번도 서지 않은 채 석 달이 갔다. 원천 월간표가 그 구를 내는지는 키가 있는 세션이
    gen_sgg_rone_map 으로 확인해 '신규'를 옮긴다. 데이터 상태라 lines(adv)(합성 픽스처 시험이 줄 수를 단정한다)가 아니라 main() 이 붙인다.
    """
    try:
        import update_adv_data as U
    except Exception as e:   # 못 올리면 그것도 알린다 — 조용히 통과하지 않는다
        return ['%s 월간 시군구 매핑 검사 불가 — %s: %s' % (ML.MARK, type(e).__name__, str(e)[:100])]
    blk = ((adv or {}).get('weekly') or {}).get('sgg') or {}
    codes, rows = blk.get('codes') or [], blk.get('rows') or []
    live = [c for j, c in enumerate(codes)
            if any(isinstance(r.get(f), list) and j < len(r[f]) and r[f][j] is not None for r in rows for f in ('ma', 'je'))]
    gap = [c for c in live if c not in U.SGG_RONE_CLS]
    if not gap:
        return []
    return ['%s 월간 시군구 매핑 없음 %d곳 — %s: 주간에는 값이 있는데 월간 지도·순위·리포트 타일에 서지 않는다'
            '(키가 있는 세션이 gen_sgg_rone_map 으로 월간 매핑 재생성)' % (ML.MARK, len(gap), ', '.join(_sgg_names(gap)))]


# 손 페이지(사람이 고친다)의 '인허가는 같은 해 착공보다 N%쯤 많다' — 시도 리포트는 같은 문장을 SZ.permit_over_start_pct 로 굽는다.
HAND_PERMIT_PAGES = ('index.html', 'about/index.html', 'faq/index.html')
HAND_PERMIT_RE = re.compile(r'착공보다 (\d+)%쯤 많')


def hand_permit_lines(stats, texts=None):
    """손 페이지의 '인허가는 착공보다 N%쯤 많다'가 시도 리포트의 같은 문장(SZ.permit_over_start_pct)과 다르면 ℹ️ 한 줄로 알린다
    (전수리뷰 X1-11). 게이트 시험(test_hand_page_numbers)은 데이터가 한 칸 넘어가도 그날 커밋을 막지 않게 한 칸(PERMIT_OVER_STEP)까지
    봐 주므로, 갈린 날 사람에게 닿는 통로가 여기다. stats 는 data.js 의 STATS(main 이 읽은 것), texts 는 {경로: 글}(없으면 저장소
    파일 — 홈은 home_src 입구로). 리포트가 그 구절을 빼는 상태(잴 수 없음)면 줄이 없다.
    ⚠️ lines(adv) 에 넣지 않는다 — 데이터가 앞으로 가는 날 '줄이 정확히 몇 개'를 단정하는 시험이 빨개진다."""
    try:
        import sido_zones as SZ
        want = SZ.permit_over_start_pct(stats or {})
        if want is None:
            return []
        if texts is None:
            import home_src as HS
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            texts = {rel: (HS.home_source() if HS.is_home(rel) else io.open(os.path.join(root, rel), encoding='utf-8').read())
                     for rel in HAND_PERMIT_PAGES}
    except Exception as e:   # 알림 곁가지라 배치를 멈추지 않는다 — 못 본 것도 알린다
        return ['%s 손 페이지 인허가 배율 검사 불가 — %s: %s' % (ML.MARK, type(e).__name__, str(e)[:100])]
    bad = sorted({rel for rel, s in texts.items() for n in HAND_PERMIT_RE.findall(s) if int(n) != want})
    if not bad:
        return []
    return ["%s 손 페이지의 '인허가는 착공보다 N%%쯤 많다'가 시도 리포트(%d%%쯤)와 다르다 — %s 문장을 고칠 것"
            % (ML.MARK, want, ', '.join(bad))]


def conv_model_lines(stats):
    """모델 전환율 CONV('착공한 것의 N%가 3년 뒤 준공 … CONV_START_FROM 년 이후 실측')를 그 구간의 데이터로 다시 재서, 화면 정수(%)가
    다르면 ℹ️ 한 줄로 알린다. 원천이 지난 해 착공·준공을 소급 정정하면 같은 구간을 재도 값이 움직인다 — 2026-10-21 배치에서 2025년
    준공 정정으로 96% → 95% 가 되어 게이트 시험이 그날 데이터 커밋을 막았다. 상수를 바꿀지는 사람이 정하므로(산식·문구·판정이 함께
    움직인다) 게이트가 아니라 이 줄로 알린다(2026-10-21 대표 결정). 잴 수 없으면(구간을 다 채우지 못함) 그것도 알린다.
    ⚠️ lines(adv) 에 넣지 않는다 — hand_permit_lines 와 같은 까닭."""
    stats = stats or {}
    if not all(((stats.get(k) or {}).get('series') or {}).get('전국') for k in ('착공', '준공')):
        return []   # 계열이 통째로 없다(축소 픽스처·다른 원천 결측) — 그 결측은 감시·수집 쪽이 알린다
    try:
        import sido_zones as SZ
        got = SZ.conv_measured(stats)
    except Exception as e:   # 알림 곁가지라 배치를 멈추지 않는다 — 못 본 것도 알린다
        return ['%s 전환율 재측정 불가 — %s: %s' % (ML.MARK, type(e).__name__, str(e)[:100])]
    if got is None:
        return ['%s 전환율 재측정 불가 — 착공 %d년부터 %d쌍(착공·준공 12개월 완비)을 채우지 못했다'
                % (ML.MARK, SZ.CONV_START_FROM, SZ.CONV_YEARS)]
    want, now = round(SZ.CONV * 100), round(got * 100)
    if now == want:
        return []
    return ["%s 전환율 재측정 %d%%(착공 %d년부터 %d쌍) — 모델 CONV 는 %d%%. 원천 소급 정정이면 상수·문구를 바꿀지 정할 것"
            % (ML.MARK, now, SZ.CONV_START_FROM, SZ.CONV_YEARS, want)]


def content_card_lines(root=None):
    """제 공유 카드가 없는 구워진 글 → ℹ️ 한 줄(목록 썸네일은 2026-11-13 부터 그리지 않는다). 카드는 발행·배치 모두 게이트 뒤에서 굽으므로 새 글이 올라온
    회차에는 잠시 없을 수 있다 — 게이트가 아니라 알림으로 둔다(2026-10-30, 단지 6·7편 발행이 게이트에 막힘).
    다음 카드 단계(발행 워크플로·매일 배치)가 굽고 나면 줄이 사라진다. 이틀 넘게 남으면 카드 생성이 실패하는 것이다."""
    import content_md as CM
    import make_content_pages as MC
    root = root or ROOT
    miss = [('%s/%s' % (s, g)) for s, g, _ in CM.built(root)
            if not os.path.exists(os.path.join(root, MC.card_rel(s, g)))]
    if not miss:
        return []
    return ['ℹ️ 글 카드 없음 %d편 — 섹션 공통 카드로 나간다(새 글이면 다음 회차에 사라진다, 이틀 넘게 남으면 카드 생성 기록의 건너뜀을 볼 것): %s' % (len(miss), ', '.join(miss))]


def content_claim_lines(root=None):
    """구워진 글의 전제(claims, content_claims)가 지금 데이터와 어긋나면 글마다 ℹ️ 한 줄(2026-11-19 대표 결정). 글의 숫자는 자리표라
    배치가 새 값으로 채우지만 그 숫자로 쓴 해석 문장은 손 글자다 — 문장이 틀려진 글을 세션이 고친다. 게이트가 아니라 알림이다."""
    import content_md as CM
    import content_tables as CT
    import content_claims as CC
    root = root or ROOT
    data = CT.load(root)
    out = []
    for s, g, path in CM.built(root):
        try:
            meta = CM.read(path, s, g, lenient=True)[0]
            bad = CC.broken(meta, data)
        except Exception as e:      # noqa: BLE001 — 꼴 오류도 알린다(원고 검사가 발행 때 막지만 옛 글일 수 있다)
            out.append('%s 글 전제 검사 불가 — %s/%s: %s' % (WARN, s, g, str(e)[:120]))
            continue
        if bad:
            out.append('%s 글 전제 어긋남 — %s/%s: %s (해석 문장을 고칠 것)'
                       % (ML.MARK, s, g, '; '.join('%s → 지금 %s' % (c, now) for c, now in bad)))
    return out


def cycle_claim_lines(root=None):
    """/cycle/ 손 문장의 전제(rebuild_cycle_analysis.claim_breaks)가 지금 페이지 데이터와 어긋나면 ℹ️ 한 줄(백로그 60).
    재산정 --write 는 전제가 깨지면 쓰지 않지만, 참고② 전세가율처럼 매일 배치(refresh_cycle_data)가 바꾸는 칸은 재산정을 거치지 않아
    문장만 남을 수 있다. 게이트가 아니라 알림이다 — 세션이 cycle/index.html 문장과 claim_breaks 를 함께 고친다."""
    import rebuild_cycle_analysis as RC
    bad = RC.claim_breaks(RC.current_payload(os.path.join(root or ROOT, 'cycle', 'index.html')))
    return ['%s /cycle/ 손 문장 전제 어긋남 — %s (cycle/index.html 문장을 고칠 것)' % (ML.MARK, b) for b in bad]


def lines(adv):
    """인자 adv 만 보고 찍을 줄. 저장소 파일을 읽는 곁가지(theory_claim_lines 등)는 main() 이 붙인다."""
    out = []
    gaps = permit_gaps(adv)
    if gaps:
        out.append("%s 인허가 신호 빠짐 — %s: 리포트의 '3년 너머' 줄이 빠진다(인허가 누계 결측 확인)"
                   % (WARN, ', '.join(gaps)))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', help='data.js 경로(기본: 저장소 루트)')
    a = ap.parse_args(argv)
    try:
        adv, sts = ML.load(a.data)
    except Exception as e:
        # 알림용 곁가지다. 읽지 못해도 배치를 멈추지 않는다 — 대신 이유를 남긴다.
        sys.stderr.write('batch_notes: 데이터를 읽지 못했다 (%s)\n' % e)
        return 0
    import kst
    # 곁가지마다 따로 감싼다 — 하나가 예외로 죽어도 나머지 줄(특히 ⚠️ 인허가 신호 빠짐)은 나간다. 예전엔 한 식으로 이어 붙여,
    # 맨 끝 content_card_lines 하나가 죽으면 그 회차 기록 줄이 **전부** 사라졌다(워크플로는 `|| true` 로 받아 빈 채 넘어간다 —
    # 2026-11-13 전수 리뷰). 죽은 곁가지는 '검사 불가' 한 줄로 남긴다.
    for name, fn in (('인허가 신호', lambda: lines(adv)), ('이론편 전제', theory_claim_lines),
                     ('시군구 매핑', lambda: sgg_map_gap_lines(adv)), ('손 페이지 인허가', lambda: hand_permit_lines(sts)),
                     ('전환율 재측정', lambda: conv_model_lines(sts)), ('글 카드', content_card_lines),
                     ('글 전제', content_claim_lines), ('사이클 문장 전제', cycle_claim_lines)):
        try:
            got = fn()
        except Exception as e:      # noqa: BLE001 — 알림용 곁가지다. 죽은 것을 알리는 것이 이 줄의 일이다
            got = ['%s 배치 기록 검사 불가 — %s: %s: %s' % (WARN, name, type(e).__name__, e)]
        for ln in got:
            sys.stdout.write(ln + '\n')
    return 0


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    raise SystemExit(main())
