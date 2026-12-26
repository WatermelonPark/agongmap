# -*- coding: utf-8 -*-
"""/weekly/ 주간 시세 랜딩에 그 주의 답을 굽는다.

2026-09-15 고객 점검: 블로그에서 들어온 사람이 가장 먼저 닿는 페이지인데, 변동률이 스크립트로만
그려져 검색엔진과 카카오·네이버 링크 미리보기에 결론이 보이지 않았다. 답(시군구 TOP·서울 구)을
보려면 한 번 더 눌러야 했고, 광주·전남 타일은 판정 단위가 합쳐진 뒤에도 따로 나왔다.

페이지 뼈대(스타일·네비)는 배치 산출물이고, 아래 자리는 이 도구가 채운다('더 둘러보기' 링크 묶음도 put_more 가 굽는다).
  <!--WK:HEAD-->   … <!--/WK:HEAD-->    조사일·발표일·다음 발표·결론 제목·시도 타일
  <!--WK:ANSWER--> … <!--/WK:ANSWER-->  시군구 상승·하락 TOP 3, 서울 구별 요약
  <!--WK:SHARE-->  … <!--/WK:SHARE-->   공유 버튼(B8·VIRAL-1). 표식이 없으면 ANSWER 뒤에 자리를 낸다
  <!--WK:TABLE-->  … <!--/WK:TABLE-->   시군구 전체 표(C10②·SEO-2③). 표식이 없으면 SHARE 뒤에 자리를 낸다
  <meta name="description">, og:description, 'N개 시도' 문구
  구조화 데이터(Dataset)의 url, '숫자의 출처' 문단 — 홈 마케팅 검수 A4·A6(2026-09-27). 뼈대에 손으로 적혀 있던
  것을 생성기가 맡는다(Dataset url 이 '/#stats-market' 라 검색엔진에는 홈 주소였고, 출처 문단은 근거 없는
  '뉴스 기사보다 하루 빠르다'를 말했다). 손으로 되돌려도 다음 배치가 다시 고친다.

⚠️ 값은 전부 data.js 에서 온다. 시도 목록은 sido_zones.DISPLAY_ORDER, 시군구 이름은 index.html 의
   SGG_QNAME(홈 TOP 10 과 같은 표)을 쓴다. 반올림은 사이트 pv2r 와 같은 규칙이다 — 여기서 다르게
   반올림하면 같은 주 같은 지역이 홈과 이 페이지에서 끝자리가 갈린다.
⚠️ 전남광주 가격은 R-ONE 이 발표하는 통합 노드 값이다(update_adv_data 의 sido() 가 집는다).
   광주·전남을 우리가 합친 값이 아니다.

사용: python tools/make_weekly_page.py
"""
import datetime
import html
import io
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import sido_zones as SZ  # noqa: E402
import home_src as HS  # noqa: E402  (홈 스크립트 읽기 입구 — 백로그 10)
import ga_tag as GT  # noqa: E402  (GA 내부 트래픽 표식 정본 — 백로그 48)
import weekly_release as WR  # noqa: E402  (조사일·발표일·다음 발표 — 홈 주간 격자와 같은 규칙)
import site_nav as N  # noqa: E402  (하단 탭바 정본 — 홈 마케팅 검수 C2)
import page_share as PS  # noqa: E402  (공유 버튼 — 홈 마케팅 검수 B8)
import weekly_moves as WM  # noqa: E402  (시군구 순위 이동 정본 rank_moves·move_text — 홈 마케팅 검수 B7)
import robots_meta as RM  # noqa: E402  (검색 로봇 메타 정본 — 홈 마케팅 검수 D2)
import adv_io as AIO  # noqa: E402  (data.js ADV 읽기 정본 — 백로그 61-A)

PAGE = os.path.join(ROOT, 'weekly', 'index.html')
# 뼈대(백로그 61-D, 2026-11-19): 이 페이지의 손 구간(머리·CSS·스크립트·설명 문단·구조화 데이터 틀)의 정본. 예전엔 지난 회차
# 산출물(weekly/index.html)을 다시 읽어 그 위에 고쳐 썼다 — 산출물이 다음 회차의 입력이라 손으로 고칠 길이 없었고(봇이 덮는다),
# 한 번 잘못 구운 글자가 계속 실려 갔다. 이제 매 회차 이 뼈대에서 새로 굽는다. 데이터 자리(WK 표식 구간·제목·설명 메타·og:image·
# JSON-LD 날짜·기간)는 비워 두고 render 가 채운다. 뼈대를 고치는 일은 PR 로 이 파일을 고친다.
TEMPLATE = os.path.join(ROOT, 'tools', 'templates', 'weekly.html')
SIDO = [z for z in SZ.DISPLAY_ORDER if z not in SZ.AGG]


def sgg_names():
    """시군구 이름표(홈 SGG_QNAME) {코드: 이름}. split_data 의 홈 주간 묶음(ADV.brief)과 이 페이지가 같은 표를 읽는다."""
    m = re.search(r'const SGG_QNAME=(\{.*?\});', HS.home_source())
    if not m:
        raise SystemExit('홈 스크립트(home-stats.js, home_src 경유)에서 SGG_QNAME 을 찾지 못했다 — 시군구 이름표 위치가 바뀌었는지 볼 것')
    return json.loads(m.group(1))


def load():
    adv = AIO.load_adv(os.path.join(ROOT, 'data.js'))
    # 다음 발표가 연휴에 걸리는지는 배치가 특일정보 API 로 채운 ADV.holidays 로 본다(홈 JS 와 같은 입력).
    # 반환 모양(W, Q)을 바꾸지 않으려고 W 사본에 얹는다 — 합성 픽스처처럼 없으면 공휴일 없음으로 본다.
    W = dict(adv['weekly'], holidays=adv.get('holidays') or [])
    # 구조화 데이터 Dataset 은 주간·월간을 함께 말한다 — 기간(temporalCoverage) 시작은 두 계열의 첫 달에서(put_coverage)
    mrows = (adv.get('monthly') or {}).get('rows') or []
    if mrows:
        W['mfirst'] = str(mrows[0]['p'])
    return W, sgg_names()


def pv2r(v):
    """사이트 pv2r 와 같다: 절대값을 소수 둘째에서 반올림(half-up)하고 부호를 붙인다."""
    if v is None:
        return None
    r = (-1 if v < 0 else 1) * math.floor(abs(v) * 100 + 0.5) / 100
    return r + 0.0


def pv2(v):
    r = pv2r(v)
    if r is None:
        return '·'
    return ('+' if r > 0 else '') + '%.2f' % r


def sign(v):
    r = pv2r(v)
    return 'up' if r and r > 0 else ('dn' if r and r < 0 else '')


md = SZ.day_text   # '2026-09-28' → '9/28' — 읽는 자리의 날짜(날짜 두 단계, 정본은 sido_zones)


def pub(p):
    """조사기준일(월) → 발표일(목). make_weekly_share._pubdate 와 같은 규칙(정본은 weekly_release)."""
    return WR.status(p)['pub']


# '숫자의 출처' 문단. 예전 문장('호가·광고가 아닌 국가 통계라, 뉴스 기사보다 하루 빠르다')은 확인한 적 없는
# 비교였다 — 부동산원 주간 동향은 발표 당일 기사화되는 일이 많고, 배치가 멈춘 주에는 정면으로 틀린 말이
# 된다(TRUST-8). 우리가 확인할 수 있고 지킬 수 있는 사실만 적는다. 반영이 늦는 주는 위 날짜 줄이 스스로 알린다.
# 말투는 같은 페이지·리포트·월간의 합쇼체(2026-11-07 디자인 검수 reports-11 — 이 문단만 해라체였다).
SOURCE_TEXT = ('한국부동산원 「전국주택가격동향조사」 아파트 매매·전세가격지수 변동률을 그대로 씁니다. '
               '호가·광고가가 아닌 국가 통계입니다. 매주 목요일 발표분을 발표 당일 반영하고, 반영이 늦어지면 '
               '맨 위 날짜 줄에 \'%s\'라고 적습니다.' % WR.WAIT)


H1_WEEK = '이번 주'   # 결론 제목 머리. 발표가 늦은 주에는 스크립트가 이 말을 발표일로 바꾼다


def when_line(W, p):
    """머리줄 날짜 — '9/21 조사 · 9/24 발표 · 다음 발표 10/1(목)'과, 배치가 멈췄을 때 스스로 바꿔 적는 스크립트.

    페이지는 배치가 구울 때만 바뀐다. 배치가 멈추면 '다음 발표' 날짜가 지난 채로 남으므로, 그 날짜(휴일이면
    영업일로 민 날, weekly_release.status 의 due)가 다 지났는데도 이 페이지면 문구를 '반영 대기'로 바꾸고 제목의
    '이번 주'도 발표일로 바꾼다(TRUST-1③ — 홈 주간 구역 h2 와 같은 처리). 그래서 스크립트는 h1 뒤에 둔다.
    날짜 셈은 여기(파이썬)에서 끝내고 스크립트는 오늘(KST)과 문자열 비교만 한다 — 셈을 세 번 구현하지 않는다.
    """
    st = WR.status(p, holidays=W.get('holidays') or ())
    late = WR.when_text(dict(st, stale=True))
    script = ('<script>(function(){try{if(new Date(Date.now()+324e5).toISOString().slice(0,10)>%s){'
              'var e=document.getElementById(\'wk-when\');if(e)e.textContent=%s;'
              'var h=document.querySelector(\'header h1\'),t=h&&h.firstChild;'
              'if(t&&t.nodeType===3)t.nodeValue=t.nodeValue.replace(%s,%s);}}catch(x){}})();</script>'
              % (json.dumps(st['due']), json.dumps(late, ensure_ascii=False),
                 json.dumps(H1_WEEK, ensure_ascii=False), json.dumps(WR.pub_lead(dict(st, stale=True)), ensure_ascii=False)))
    return '<span id="wk-when">%s</span>' % html.escape(WR.when_text(st)), script


# ── 이번 주 결론 한 줄(홈 마케팅 검수 B1·IA-4, 2026-09-27) ─────────────────────────────────────────
# /weekly/ 제목(h1)·홈 첫 화면 '이번 주' 띠·홈 주간 구역 h2 가 **이 함수 하나**의 문장을 쓴다. split_data 가 결과를
# ADV.weekly.head 로 구워 싣고 홈은 읽기만 한다 — 홈 JS 가 같은 규칙을 다시 만들면(이중 구현) 한쪽만 고쳐질 때
# 두 화면이 다른 결론을 말한다(home-app.js 카드 문구와 같은 원칙). 일치는 test_home_first_screen 이 고정한다.
HEAD_UP, HEAD_DN, HEAD_FLAT = '가장 크게 올랐습니다', '가장 크게 내렸습니다', '시도 모두 보합입니다'


def conclusion(W):
    """최신 주의 결론: 표시값(pv2r) 기준 절대 변동이 가장 큰 시도. 표시값이 같은 시도는 모두 적는다
    (지역을 꼽는 문장의 정본 규칙, 이름 줄은 WM.who_text). 크기가 같고 방향이 반대인 곳은 표시 순서가 앞선 쪽의 방향만 적는다.

    돌려주는 것 {'p': 조사일, 'text': '경기 +0.23%, 가장 크게 올랐습니다', 'dir': 'up'|'dn'|'',
    'who': '경기', 'val': '+0.23%', 'verb': '가장 크게 올랐습니다'}. 모두 보합이면 who·val 이 None 이고
    text 는 '시도 모두 보합입니다'. 시도 값이 절반도 없거나 날짜 모양이 다르면 None — 반쯤 빈 결론을 싣지 않는다.
    """
    rows = W.get('rows') or []
    if not rows:
        return None
    row = rows[-1]
    p = row.get('p') or ''
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', p):
        return None
    regs = W.get('regions') or []
    ma = row.get('ma') or []
    val = {r: ma[i] for i, r in enumerate(regs) if i < len(ma)}
    sido = [(z, val[z]) for z in SIDO if val.get(z) is not None]
    if len(sido) < len(SIDO) // 2:
        return None
    best = max(sido, key=lambda x: abs(pv2r(x[1])))
    r = pv2r(best[1])
    if r == 0:
        return {'p': p, 'text': HEAD_FLAT, 'dir': '', 'who': None, 'val': None, 'verb': HEAD_FLAT, 'best': best}
    verb = HEAD_UP if r > 0 else HEAD_DN
    who = WM.who_text(SZ.disp(z) for z, v in sido if pv2r(v) == r)   # 화면 이름(백로그 46) — best 는 키 그대로 둔다
    return {'p': p, 'text': '%s %s%%, %s' % (who, pv2(best[1]), verb), 'dir': sign(best[1]),
            'who': who, 'val': pv2(best[1]) + '%', 'verb': verb, 'best': best}


def head_payload(W):
    """split_data 가 ADV.weekly.head 로 싣는 모양(홈이 읽는 필드만). 결론을 못 만들면 None."""
    c = conclusion(W)
    return None if c is None else {k: c[k] for k in ('p', 'text', 'dir')}


def h1_html(c):
    """/weekly/ 제목. 결론 문장 앞에 '이번 주 아파트,'(발표가 늦은 주에는 스크립트가 '이번 주'를 발표일로 바꾼다)."""
    if c['who'] is None:
        return '%s 아파트,<br>%s' % (H1_WEEK, c['text'])
    return ('%s 아파트,<br><em class="%s">%s %s</em>, %s'
            % (H1_WEEK, c['dir'], html.escape(c['who']), c['val'], c['verb']))




# ── 전국 시군구 지도(2026-10-02 대표 요청 — 머리의 시도 타일을 걷고 그 자리에 둔다). 홈 sggMapSvg(home-app.js)의 거울이다:
# 같은 배치(NATION_TILE — 홈 소스에서 읽는다)·같은 색(mapColor, 만색 기준 WK_MAP_REF)·같은 글자(pv2)로 같은 마크업을 굽고,
# 둘이 한 글자도 다르지 않은지는 test_sgg_map 이 node 로 대조한다. 칸(이름·값)을 누르면 홈 통계 시장동향의 그 지역
# 주간 그래프(/#stats-market-week~코드 → applyHash → openTrendRegion). 이 페이지는 매매만 싣는다(홈 주간 구역과 같다).
MAP_HREF = '/#stats-market-week~%s'
# 지도 상자(.mm-scroll) 규칙 — 시도 리포트의 잘라 낸 지도도 이것만 싣는다(밀기 안내는 zone.js 가 폭을 재서 켠다).
MAP_BOX_CSS = ('.mm-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}'
               '.mm-scroll svg a{cursor:pointer}.mm-scroll svg a:hover>g>rect:first-child{stroke:#1b2426}'
               '.mm-scroll svg a:focus:not(:focus-visible){outline:none}.mm-scroll svg a:focus-visible>g>rect{stroke:#1b2426;stroke-width:1.6}')
# 따로 선 링크(지도 아래 'TOP 10 →'·표 아래 '시도별 공급 판정 보기 →')의 누름 면 40px — 22px·16px 였다(2026-11-12 디자인 마감 점검)
MAP_CSS = MAP_BOX_CSS + ('.mm-cap .go,a.go40{display:inline-flex;align-items:center;min-height:40px}'
                         '.mm-swipe,.mm-swipe-top{display:none}@media(max-width:520px){.mm-swipe{display:inline}'
                         '.mm-swipe-top{display:block;font-size:13px;color:var(--muted);text-align:right;margin:0 0 6px}}')
# 시도 리포트 분기표의 가장자리 흐림. 지도에서는 뺐다(2026-12-25 대표 지적 '지도 테두리가 뿌옇게 보인다') — '옆으로 밀어' 문장이 대신한다.
# 처음 이력: 밀어 보는 지도의 가장자리 흐림(2026-10-31 디자인 리뷰 2차 — 홈·시세 탭에는 .cue 가 있는데 그 거울인 /weekly/ 머리 지도와 시도 리포트
# 조각에는 없었다). 홈 app.css .cue 와 같은 규칙·같은 동작이다: 상자(.cue) 위에 덮개를 그리고, 밀 것이 남은 쪽만 켠다.
# 바탕색 덮개(background local) 방식은 불투명한 칸 아래에 그려져 정작 넘친 자리에서 보이지 않았다.
CUE_CSS = ('.cue{position:relative}.cue::before,.cue::after{content:"";position:absolute;top:0;bottom:0;width:28px;'
           'pointer-events:none;opacity:0;transition:opacity .15s;z-index:3}'
           '.cue::before{left:0;background:linear-gradient(to left,rgba(244,246,245,0),#f4f6f5)}'
           '.cue::after{right:0;background:linear-gradient(to right,rgba(244,246,245,0),#f4f6f5)}'
           '.cue.cue-l::before,.cue.cue-r::after{opacity:1}')
# 덮개를 켜고 끄는 함수 — sel 에 맞는 상자를 .cue 로 감싸고(이미 감싸여 있으면 그대로) 스크롤·크기 변화마다 다시 잰다.
# 숨은 상자는 폭이 0 이라 건너뛰고, 보일 때 다시 부르면 된다(돌려준 함수). /weekly/ 와 zone.js 가 같은 글자를 싣는다.
CUE_JS = ('function cueBox(s){var w=s.parentNode;if(!w||!w.classList)return function(){};'
          'if(!w.classList.contains("cue")){w=document.createElement("div");'
          'w.className="cue";s.parentNode.insertBefore(w,s);w.appendChild(s);}'
          'function f(){if(!s.clientWidth)return;var r=s.scrollWidth-s.clientWidth-s.scrollLeft;'
          'w.classList.toggle("cue-r",r>2);w.classList.toggle("cue-l",s.scrollLeft>2);}'
          's.addEventListener("scroll",f,{passive:true});window.addEventListener("resize",f);f();return f;}')


def _home_const(src, name):
    m = re.search(r'^(?:const|var|let) %s=(.*?);\s*(?://.*)?$' % name, src, re.M)
    if not m:
        raise SystemExit('홈 소스에서 %s 를 찾지 못했다 — 시군구 지도 거울을 굽지 않는다' % name)
    return m.group(1)


def nation_tile(src=None):
    """홈 NATION_TILE({cols,rows,t:[[코드,이름,x,y,머리칸]]}) — JS 객체 글자라 키에 따옴표를 달아 읽는다."""
    raw = _home_const(src or HS.home_source(), 'NATION_TILE')
    return json.loads(re.sub(r'([{,\]])(cols|rows|t|pz):', lambda m: m.group(1) + '"' + m.group(2) + '":', raw))


def _js_num(x):
    """JS 가 숫자를 글자로 만드는 모양 — 정수는 소수점 없이(30, -1.5, 30.5)."""
    if float(x) == int(x):
        return str(int(x))
    return repr(float(x))


def _to_fixed3(x):
    """JS toFixed(3) — 두 배수 사이 한가운데면 큰 쪽(양수만 쓴다). 파이썬 '%.3f' 는 짝수 쪽이라 갈릴 수 있다."""
    from decimal import Decimal, ROUND_HALF_UP
    return str(Decimal(x).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP))


PERMIT_KEY = ('<span class="pz-key"><span aria-hidden="true" style="display:inline-block;width:14px;height:9px;border:2px solid #b8860b;border-radius:2px;background:transparent;vertical-align:-1px;margin:0 5px 0 0"></span>금색 테두리 = 토지거래허가구역(규제지역)</span>')
_PZ = {}     # {홈 소스 수정 시각: pz} — 홈의 pz 를 고치면 다시 읽는다(코드 리뷰 30차)


def permit_in(at, zones=None):
    """홈 permitIn 의 거울 — 그 시점(at: '2026-11-23' 주간 · '2026-10' 월간)에 토지거래허가구역(규제지역)으로 묶인 칸인지 답하는 함수.
    시점이 없거나 그때 묶인 곳이 없으면 None. 목록은 홈 NATION_TILE.pz 하나다(지정 묶음마다 from·to·codes·pre)."""
    if zones is None:
        key = HS.stamp()
        if key not in _PZ:
            _PZ.clear()
            _PZ[key] = nation_tile().get('pz') or []
        zones = _PZ[key]
    d = re.sub(r'\D', '', str(at or ''))
    n = 8 if len(d) >= 8 else 6 if len(d) >= 6 else 0
    if not n:
        return None
    k = d[:n]
    def ymd(s):     # 홈 permitIn 과 감시와 같은 날짜 규칙 — YYYY-MM-DD 꼴이고 달력에 있는 날(26·28차)
        if not (isinstance(s, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', s)):
            return False
        try:
            datetime.date.fromisoformat(s)
        except ValueError:
            return False
        return True
    def strs(v):    # codes·pre 는 글자 목록 — 홈 permitIn·감시(_pz_shape_ok)와 같은 모양 규칙(마지막 검토)
        return v is None or (isinstance(v, list) and all(isinstance(x, str) for x in v))
    zones = zones if isinstance(zones, list) else []
    on = [z for z in zones if isinstance(z, dict) and strs(z.get('codes')) and strs(z.get('pre'))
          and ymd(z.get('from')) and ymd(z.get('to'))       # 모양·날짜를 못 읽는 묶음은 건너뛴다(19차)
          and re.sub(r'\D', '', z['from'])[:n] <= k <= re.sub(r'\D', '', z['to'])[:n]]
    if not on:
        return None
    # codes 없이 pre 만 적은 묶음(서울 전역)도 받는다 — 홈 (z.codes||[]) 와 같이(코드 리뷰 16차)
    return lambda c: any(c in (z.get('codes') or ()) or any(c.startswith(q) for q in (z.get('pre') or ())) for z in on)


def permit_key(at, codes=None, tile=None):
    """금색 테두리의 뜻 한 줄(홈 permitKey 의 거울). codes(잘라 낸 지도의 칸 코드)를 주면 그 안에 묶인 칸이 있을 때만.
    tile 은 지도를 그린 타일이다 — sgg_map_svg 처럼 그 타일의 지정 목록(pz)을 읽어, 테두리와 설명 줄이 다른 목록을 보지 않게 한다(코드 리뷰 25차)."""
    f = permit_in(at, tile['pz'] if tile is not None and 'pz' in tile else None)
    if not f or (codes is not None and not any(f(c) for c in codes)):
        return ''
    return PERMIT_KEY


MAP_INK_A = 0.45   # 홈 sggMapSvg INK_A 의 거울 — 이 알파 이상인 칸의 값 글자는 먹색(2026-11-12 접근성 점검·대표 결정)


def map_color(v, ref):
    """홈 mapColor 의 거울 — 글자가 0.00 인 칸은 무색, 아니면 원값 크기로 빨강·파랑 알파."""
    if v is None or pv2r(v) == 0:
        return '#e8ecea'
    a = min(abs(v) / (ref or 0.4), 1)
    al = _to_fixed3(0.14 + 0.72 * a)
    return ('rgba(224,86,74,%s)' if v > 0 else 'rgba(58,123,213,%s)') % al


MAP_TW, MAP_G = 30, 2      # 칸 폭·칸 사이(홈 sggMapSvg 의 T·G) — 잘라 낸 지도의 폭(map_view_w)도 이 값으로 잰다
MAP_MAX_W = 640            # 전국 지도의 최대 폭(px, 홈과 같다)


def map_view_w(tile):
    """sgg_map_svg 의 viewBox 폭(px 단위 전의 좌표 폭). 잘라 낸 지도의 최대 폭을 전국 지도와 같은 칸 크기로 맞출 때 쓴다
    (시도 리포트 시세 지도 — 2026-10-10)."""
    return tile['cols'] * (MAP_TW + MAP_G) - MAP_G + 4


def drawn_tiles(tile, vals, dim=()):
    """지도에 그리는 칸 — dim(이웃 지역) 밖에서 머리 칸이거나 값이 하나라도 있는 칸. 금색 테두리도 이 칸에만 긋는다.
    범례(permit_key)도 같은 칸으로 판정해야, 묶인 칸이 모두 값이 없을 때 테두리 없이 범례만 서지 않는다(2026-12-06 코드 리뷰 7차)."""
    return [t for t in tile['t'] if t[0] not in dim and (t[4] or any(m.get(t[0]) is not None for m in vals))]


def sgg_map_svg(vals, names, ref, href=None, tile=None, label='전국 시군구 변동률 지도', max_w=MAP_MAX_W, dim=(), at=None):
    """홈 sggMapSvg(vals, {ref, names, href}) 와 같은 SVG. vals: 값 줄마다 {코드: 값}. href: 코드 → 주소(없으면 링크 없음).
    label·max_w·dim 은 시도 리포트의 잘라 낸 지도(tile = 그 지역 둘레 상자)가 쓴다 — dim 칸(상자 안의 이웃 지역)은 값·링크
    없이 이름만 흐리게 그리고 테두리 셈에서도 뺀다. 기본값이면 홈과 한 글자까지 같다(test_sgg_map)."""
    N = tile or nation_tile()
    n = len(vals)
    TW, NH, G = MAP_TW, 15, MAP_G
    VH = 12 if n > 2 else 13
    rowH = NH + n * (VH + 1)
    W = N['cols'] * (TW + G) - G
    H = N['rows'] * (rowH + G) - G
    MAP_FS, MAP_MIN_PX = 9, 11
    minW = math.ceil((W + 4) * MAP_MIN_PX / MAP_FS)
    sv = ['<svg viewBox="-2 -2 %s %s" xmlns="http://www.w3.org/2000/svg" style="width:100%%;max-width:%spx;min-width:%spx;'
          'margin:0 auto;display:block"%s aria-label="%s">'
          % (W + 4, H + 4, max_w, minW, ' role="group"' if href else ' role="img"', html.escape(label))]

    def grp(c):
        if c[0] == 'a':
            if c == 'a0':
                return 'a0'
            if c.startswith('a7'):
                return 'a7'
            if c.startswith('a8'):
                return 'a8'
            return 'a9'
        return c[:2]
    SI_PARENT = ['a80203', 'a80103', 'a80202', 'a80102', 'a80602', 'a80301', 'a80302', 'a80305']

    def cl(c):
        if c in SI_PARENT:
            return c
        for p in SI_PARENT:
            if c.startswith(p):
                return p
        return None

    def tcol(v):
        # 홈 tcol 의 거울 — 진한 칸(알파 MAP_INK_A 이상)은 먹색, '0.00' 칸은 #4e5d61(2026-11-12 접근성 점검)
        r = pv2r(v) or 0
        if r == 0:
            return '#4e5d61'
        m = re.search(r',([0-9.]+)\)$', map_color(v, ref))
        return '#131e24' if m and float(m.group(1)) >= MAP_INK_A else ('#8f2318' if r > 0 else '#123c5c')
    # 칸 설명의 앞말(홈 pre 의 거울) — 구는 소속 시(수원 장안), 그 밖은 소속 시도(서울 강남), 시도 머리 칸은 없음
    hn = {c: nm for c, nm, _x, _y, h in N['t'] if h and len(c) == 2}
    hn.update({c: nm for c, nm, _x, _y, _h in N['t'] if c in SI_PARENT})

    def pre(c):
        if len(c) <= 2:
            return ''
        k = cl(c)
        p = hn.get(k) if (k and k != c) else hn.get(grp(c))
        return p + ' ' if p else ''
    tb = int(math.floor(VH / 2 + 0.5)) + 3   # JS Math.round(반올림 위로) — 파이썬 round 는 짝수 쪽이다
    # 값이 한 줄도 없는 칸은 세우지 않는다(시도 머리 칸은 늘) — 홈 sggMapSvg 의 T 와 같은 규칙(2026-10-07, 인천 신설 4구 월간 빈 칸)
    T = drawn_tiles(N, vals, dim)
    for c, nm, x, y, h in N['t']:
        # 흐린 이웃 칸 — 그 지역이 전국 지도의 어디쯤인지 보이게 자리만 채운다(가운데가 빈 경기 등). 칸 세우는 규칙은 T 와 같다.
        if c in dim and (h or any(m.get(c) is not None for m in vals)):
            fit = (' textLength="%s" lengthAdjust="spacingAndGlyphs"' % (TW - 3)) if len(nm) >= 4 else ''
            sv.append('<g transform="translate(%s,%s)" opacity=".35" aria-hidden="true">' % (x * (TW + G), y * (rowH + G)) +
                      '<rect width="%s" height="%s" rx="4" fill="%s" stroke="#d6dced"/>' % (TW, rowH, '#1e2846' if h else '#eef1f8') +
                      '<text x="%s" y="%s" text-anchor="middle" font-size="%s"%s font-weight="600" fill="%s">%s</text></g>'
                      % (_js_num(TW / 2), NH - 4, MAP_FS, fit, '#fff' if h else '#1b2426', nm))
    for c, nm, x, y, h in T:
        px, py = x * (TW + G), y * (rowH + G)
        fit = (' textLength="%s" lengthAdjust="spacingAndGlyphs"' % (TW - 3)) if len(nm) >= 4 else ''
        g = ('<g transform="translate(%s,%s)">' % (px, py) +
             '<rect width="%s" height="%s" rx="4" fill="%s" stroke="%s"/>'
             % (TW, NH, '#1e2846' if h else ('#34456b' if c in SI_PARENT else '#eef1f8'), '#1e2846' if h else '#d6dced') +
             '<text x="%s" y="%s" text-anchor="middle" font-size="%s"%s font-weight="600" fill="%s">%s</text>'
             % (_js_num(TW / 2), NH - 4, MAP_FS, fit, '#fff' if (h or c in SI_PARENT) else '#1b2426', nm))
        for j, m in enumerate(vals):
            v = m.get(c)
            ry = NH + 1 + j * (VH + 1)
            g += ('<rect y="%s" width="%s" height="%s" rx="3" fill="%s" stroke="#d8dfdc"/>' % (ry, TW, VH, map_color(v, ref)) +
                  '<text x="%s" y="%s" text-anchor="middle" font-size="%s" font-weight="600" fill="%s">%s</text>'
                  % (_js_num(TW / 2), ry + tb, MAP_FS, tcol(v), pv2(v)))
        lab = '%s%s %s' % (pre(c), nm, ' · '.join('%s %s%%' % (names[j], pv2(m.get(c))) for j, m in enumerate(vals)))
        g += ('' if href else '<title>%s</title>' % lab) + '</g>'
        sv.append(('<a href="%s" data-code="%s" aria-label="%s">%s</a>' % (href(c), c, lab, g)) if href else g)
    pos_g = {(x, y): grp(c) for c, _, x, y, _h in T}
    bl = []
    for c, _, x, y, _h in T:
        g, px, py = grp(c), x * (TW + G), y * (rowH + G)
        J = _js_num
        if pos_g.get((x, y - 1)) != g:
            bl.append('M%s %sH%s' % (J(px - 1.5), J(py - 1.5), J(px + TW + 1.5)))
        if pos_g.get((x, y + 1)) != g:
            bl.append('M%s %sH%s' % (J(px - 1.5), J(py + rowH + 1.5), J(px + TW + 1.5)))
        if pos_g.get((x - 1, y)) != g:
            bl.append('M%s %sV%s' % (J(px - 1.5), J(py - 1.5), J(py + rowH + 1.5)))
        if pos_g.get((x + 1, y)) != g:
            bl.append('M%s %sV%s' % (J(px + TW + 1.5), J(py - 1.5), J(py + rowH + 1.5)))
    sv.append('<path d="%s" stroke="#5e6f74" stroke-width="1.4" fill="none" opacity=".9" pointer-events="none"/>' % ''.join(bl))
    pos_c = {(x, y): cl(c) for c, _, x, y, _h in T}
    dl = []
    for c, _, x, y, _h in T:
        k = cl(c)
        if not k:
            continue
        px, py = x * (TW + G), y * (rowH + G)
        J = _js_num
        if pos_c.get((x, y - 1)) != k:
            dl.append('M%s %sH%s' % (J(px + 0.5), J(py + 0.5), J(px + TW - 0.5)))
        if pos_c.get((x, y + 1)) != k:
            dl.append('M%s %sH%s' % (J(px + 0.5), J(py + rowH - 0.5), J(px + TW - 0.5)))
        if pos_c.get((x - 1, y)) != k:
            dl.append('M%s %sV%s' % (J(px + 0.5), J(py + 0.5), J(py + rowH - 0.5)))
        if pos_c.get((x + 1, y)) != k:
            dl.append('M%s %sV%s' % (J(px + TW - 0.5), J(py + 0.5), J(py + rowH - 0.5)))
    sv.append('<path d="%s" stroke="#34456b" stroke-width="0.8" stroke-dasharray="0.6 1" stroke-linecap="round" fill="none" '
              'opacity=".85" pointer-events="none"/>' % ''.join(dl))
    # 토지거래허가구역(규제지역) 금색 테두리 — 홈 sggMapSvg 의 거울(그 시점 at 에 묶인 칸의 바깥 변만).
    # 받은 타일에 지정 목록이 있으면 그것을 쓴다 — 칸과 목록이 서로 다른 원천에서 오지 않게(2026-12-06 코드 리뷰 7차)
    pz = permit_in(at, N['pz'] if 'pz' in N else None)
    if pz:
        pos_p = {(x, y) for c, _, x, y, _h in T if pz(c)}
        pl = []
        for c, _, x, y, _h in T:
            if not pz(c):
                continue
            px, py = x * (TW + G), y * (rowH + G)
            if (x, y - 1) not in pos_p:
                pl.append('M%s %sH%s' % (px - 1, py - 1, px + TW + 1))
            if (x, y + 1) not in pos_p:
                pl.append('M%s %sH%s' % (px - 1, py + rowH + 1, px + TW + 1))
            if (x - 1, y) not in pos_p:
                pl.append('M%s %sV%s' % (px - 1, py - 1, py + rowH + 1))
            if (x + 1, y) not in pos_p:
                pl.append('M%s %sV%s' % (px + TW + 1, py - 1, py + rowH + 1))
        if pl:
            sv.append('<path data-pz="1" d="%s" stroke="#b8860b" stroke-width="2.2" stroke-linecap="square" fill="none" '
                      'pointer-events="none"/>' % ''.join(pl))
    sv.append('</svg>')
    return ''.join(sv)


def map_refs(src=None):
    """홈 지도의 만색 기준 {'week': WK_MAP_REF, 'month': MO_MAP_REF} — 시도 리포트의 잘라 낸 지도도 이 값을 쓴다(한 상수)."""
    src = src or HS.home_source()
    return {'week': float(_home_const(src, 'WK_MAP_REF')), 'month': float(_home_const(src, 'MO_MAP_REF'))}


def week_map(W, src=None):
    """머리 지도: 시군구 최신 회차 매매·전세 값 → (SVG, 조사일). 칸마다 위 매매·아래 전세 두 줄이다 — 홈 지도 구역의
    주간 시세 지도(priceTilesHtml — 2026-10-29 부터 주간 구역이 아니라 지도 구역 카드가 그린다)와 같은 값·같은 규칙이고 전세(je)가 없는 회차는 매매 한 줄이다(2026-10-20 대표 요청). 만색 기준은 홈
    WK_MAP_REF 를 읽는다(한 상수)."""
    src = src or HS.home_source()
    S = W['sgg']
    srow = S['rows'][-1]
    v = {c: srow['ma'][i] for i, c in enumerate(S['codes']) if i < len(srow['ma'])}
    je = srow.get('je')
    vals = [v, {c: (je[i] if i < len(je) else None) for i, c in enumerate(S['codes'])}] if je else [v]
    ref = float(_home_const(src, 'WK_MAP_REF'))
    return sgg_map_svg(vals, ['매매', '전세'][:len(vals)], ref, href=lambda c: MAP_HREF % c, tile=nation_tile(src), at=srow['p']), srow['p']


def counts(vals):
    up = sum(1 for v in vals if pv2r(v) > 0)
    dn = sum(1 for v in vals if pv2r(v) < 0)
    return up, dn, len(vals) - up - dn


def count_text(total_label, vals):
    up, dn, flat = counts(vals)
    parts = ['%d곳 상승' % up, '%d곳 하락' % dn] + (['%d곳 보합' % flat] if flat else [])
    return '%s 중 %s' % (total_label, ', '.join(parts))


def top3(items):
    """items [(이름, 값)] → (오른 곳 상위 3, 내린 곳 상위 3). 홈 TOP 10 과 같은 규칙(weekly_moves.top_split 정본)이다 —
    '상승'에는 오른 곳만, '하락'에는 실제로 내린 곳만 싣는다(모두 오른 주에 가장 덜 오른 곳을 '하락'이라 적지 않는다).
    """
    return WM.top_split(items, 3)


def rank_list(title, cls, items, empty):
    lis = ''.join('<li><span class="nm">%s</span><b class="%s">%s%%</b></li>'
                  % (html.escape(n), sign(v), pv2(v)) for n, v in items)
    if not lis:
        lis = '<li class="none">%s</li>' % empty
    return '<div class="rk"><h3 class="%s">%s</h3><ol>%s</ol></div>' % (cls, title, lis)


# ── 공유 카드 주소와 하단 탭(홈 마케팅 검수 A7·A5, 2026-09-27). 뼈대에 손으로 적혀 있던 것을 생성기가 맡는다.
# 공유 카드는 make_weekly_share 가 매주 **같은 이름**으로 덮어쓴다(감시 check_freshness 가 이 주소에서 조사일을 읽는다).
SITE = 'https://www.agongmap.co.kr'
# 카드 파일의 사이트 상대 경로 — 정본은 여기 하나다. make_weekly_share 는 이 경로(ROOT 아래)에 굽고, 이 페이지의
# og:image·twitter:image 는 SITE 뒤에 이 경로를 붙여 가리킨다. 두 생성기가 경로를 따로 적으면 한쪽만 바뀌어도
# 미리보기가 없는 파일을 가리키는데 아무것도 빨개지지 않았다(A7 검토 지적, test_weekly_share_version).
SHARE_REL = 'share/weekly-map.png'
SHARE_IMG = SITE + '/' + SHARE_REL
# 카드 크기(가로·세로 px). make_weekly_share 가 이 크기로 굽고, 공유 버튼의 카카오 피드가 이 비율로 싣는다.
# 뼈대의 og:image:width·height 와 같은지는 test_weekly_share_buttons 가 본다.
SHARE_SIZE = (900, 1130)
SHARE_SOURCE = 'weekly_share'   # 공유 링크의 utm_source(유입 장치) — 홈 주간 격자·/weekly/ 버튼이 같은 값
# 이 페이지가 켜는 하단 탭. 홈 '시세'(식별자 stats) 탭의 기본 화면이 주간 시세 지도라 이 페이지는 그 탭 아래에
# 있다(IA-6 1단계). 탭바 마크업·라벨은 site_nav 가 정본이다 — 뼈대의 손 탭바를 통째로 정본으로 갈아 끼우므로
# 탭 이름을 바꿔도(C2 '통계' → '시세') 이 페이지를 손으로 고칠 일이 없다.
NAV_TAB = 'stats'
NAV_ON = N.HREF[NAV_TAB]
# 데스크톱 머리 위 빈칸(백로그 36-9, 2026-10-06 대표 결정) — 머리 위 여백 52px 이 넓은 화면에서는 첫 줄 앞 빈 띠로 보였다.
# 720px 이상에서만 24px 로 줄인다(모바일은 그대로). 뼈대는 배치 산출물이라 생성기가 없으면 넣는다(put_nav).
HEAD_DESKTOP_CSS = '@media(min-width:720px){header{padding-top:24px}}'
NAV_ON_CSS = N.NAV_ON_CSS   # 이 페이지는 공용 시트를 안 읽으므로 규칙을 같이 싣는다(정본 site_nav)
_NAV_A = re.compile(r'<a class="nav-btn(?: on)?"(?: aria-current="page")? href="([^"]*)"')
_NAV_BLOCK = re.compile(r'<nav class="bottomnav">.*?</nav>(?:\s*<script src="/find\.js[^>]*></script>)?', re.S)   # 찾기 태그(site_nav.find_tag)까지
_FOOTER_CSS = re.compile(r'((?:^|[}\s])footer\{[^}]*?font-size:)[\d.]+px')
_NAV_BTN_CSS = re.compile(r'((?:^|[}\s])\.nav-btn\{[^}]*?font-size:)[\d.]+px')
# 뼈대 CSS 주석의 옛 문장들 → 지금 문장. 앞의 것은 A5 이전, 뒤의 것은 A5(2026-09-27 1차 배포) 문장이다.
_NAV_NOTES_OLD = ('활성 탭 없음 — 주간 지도는 네 탭 어디에도 속하지 않는다(퀴즈 뷰와 같은 처리).',
                  "활성 탭은 '통계' — 홈 통계 탭의 기본 화면이 주간 시세다(생성기 put_nav 가 켠다, 2026-09-27).")
_NAV_NOTE = ("활성 탭은 '%s' — 홈 %s 탭의 기본 화면이 주간 시세다(생성기 put_nav 가 켠다, 2026-09-27)."
             % (N.LABEL[NAV_TAB], N.LABEL[NAV_TAB]))


def share_version(p):
    """주간 공유 카드의 판 = 그 카드 머리에 찍힌 발표일. make_weekly_share 도 이 함수로 날짜를 찍는다.

    카드 파일은 매주 같은 이름이라, 이미지 주소로 미리보기를 보관하는 카카오톡·네이버에는 지난주 지도가
    남는다(VIRAL-2). og:image 주소에 이 값을 쿼리(?v=)로 붙여 주마다 다른 주소로 만든다. 파일 이름에 넣지
    않은 이유: 매주 share/ 에 파일이 쌓이고, 감시가 조사일을 읽는 고정 주소도 바뀐다.
    """
    return pub(p)


PNG_SIG = b'\x89PNG\r\n\x1a\n'


def png_text(path):
    """PNG 파일의 tEXt 청크 → {키: 값}. 파일이 없거나 PNG 가 아니면 {}."""
    try:
        with open(path, 'rb') as f:
            raw = f.read()
    except OSError:
        return {}
    return png_text_bytes(raw)


def png_text_bytes(raw):
    """PNG 바이트의 tEXt 청크 → {키: 값}. PNG 가 아니면 {}.

    PIL 없이 읽는다 — 이 생성기와 감시(check_freshness.live_card_basis)는 pip 앞, 설치 없이 돈다. 두 코드가 이 함수
    하나로 카드 메타를 읽는다(전수 리뷰 통합 — 예전엔 같은 읽기를 두 벌 적었다). 청크는 [길이4][타입4][데이터][CRC4]
    배열이고 tEXt 데이터는 키와 값을 NUL 하나로 이은 것이다.
    """
    if raw[:8] != PNG_SIG:
        return {}
    out, i = {}, 8
    while i + 8 <= len(raw):
        n = int.from_bytes(raw[i:i + 4], 'big')
        typ = raw[i + 4:i + 8]
        if typ == b'IEND':
            break
        if typ == b'tEXt':
            k, _, v = raw[i + 8:i + 8 + n].partition(b'\x00')
            out[k.decode('latin-1')] = v.decode('latin-1')
        i += 12 + n
    return out


def card_version(root=None):
    """디스크에 **실제로 구워진** 주간 카드의 판(PNG 메타 agongmap-pub = 카드 머리의 발표일). 읽지 못하면 None."""
    return png_text(os.path.join(root or ROOT, *SHARE_REL.split('/'))).get('agongmap-pub') or None


def share_img(W, root=None):
    """og:image·twitter:image·공유 버튼 그림의 주소 — 카드?v=**카드가 실제로 그린 판**.

    예전엔 판을 데이터(최신 주차의 발표일)에서만 셈했다. 카드 생성기는 배치에서 게이트 뒤에 돌고 실패해도 경고로만
    넘어가므로, 카드가 안 구워진 회차엔 새 판 주소(?v=새 발표일)가 지난 카드를 가리킨 채 커밋됐다. 카카오톡·네이버는
    이미지 주소 단위로 미리보기를 보관하므로, 그때 긁힌 옛 그림이 새 판 주소에 붙어 그 주 내내 나갔다 — ?v= 가 막으려던
    바로 그 상태다(전수리뷰 #85). 이제 판은 카드 PNG 메타에서 읽는다: 카드가 실패하면 주소는 옛 판 그대로(그림과
    주소가 같은 판)이고, 카드가 구워지면 make_weekly_share 가 restamp_share 로 같은 회차 안에 주소를 새 판으로 고친다.
    카드 파일이나 메타가 없을 때만(저장소 밖 임시 폴더 등) 데이터의 발표일로 둔다.
    """
    v = card_version(root) or share_version(W['rows'][-1]['p'])
    return '%s?v=%s' % (SHARE_IMG, v)


_SHARE_IMG_RE = re.compile(re.escape(SHARE_IMG) + r'\?v=[0-9A-Za-z-]+')


def restamp_share(root=None):
    """카드를 구운 **뒤** 카드 주소의 판(?v=)을 카드 메타의 판으로 고쳐 쓴다 → 고친 파일 목록.

    페이지(/weekly/)와 홈 데이터(split_data 의 ADV.weekly.share)는 카드보다 먼저 구워지므로(카드는 pillow 가 깔리는
    게이트 뒤), 카드가 새로 구워진 회차엔 그 둘이 아직 지난 판을 가리킨다. 카드 생성기가 성공한 직후 이 함수를 불러
    같은 커밋 안에서 주소를 맞춘다. 판 말고는 아무것도 바꾸지 않는다.
    """
    root = root or ROOT
    v = card_version(root)
    if not v:
        return []
    names = [os.path.join('weekly', 'index.html'), 'data-core.js'] + sorted(
        f for f in (os.listdir(root) if os.path.isdir(root) else []) if re.match(r'^data-[\w-]+\.json$', f))
    done = []
    for rel in names:
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            continue
        with io.open(path, encoding='utf-8', newline='') as f:
            old = f.read()
        new = _SHARE_IMG_RE.sub(SHARE_IMG + '?v=' + v, old)
        if new != old:
            with io.open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(new)
            done.append(rel.replace(os.sep, '/'))
    return done


def share_campaign(p):
    """공유 링크의 회차(utm_campaign) — 'week_' + 발표일(YYYYMMDD). og:image 판(share_version)과 같은 날짜다.

    카카오톡은 페이지 주소 단위로 미리보기를 보관하므로(VIRAL-2) 링크 주소가 주마다 달라야 새로 긁어 간다.
    """
    return 'week_' + share_version(p).replace('-', '')


def share_payload(W, root=None):
    """주간 공유 내용 — /weekly/ 공유 버튼과 홈 주간 격자 공유 버튼(split_data → ADV.weekly.share)이 **이것 하나**를 쓴다.

    돌려주는 것: {'p': 조사일, 'ct': 'weekly', 'url': 공유 링크, 'title', 'text', 'img': 카드 주소(?v=발표일), 'w', 'h',
    'btn': 카카오 피드 버튼 글자}. 결론을 못 만드는 주(시도 값이 반도 없음)는 None — 반쯤 빈 카드를 보내지 않는다.
    """
    rows = W.get('rows') or []
    c = conclusion(W)
    if not rows or c is None:
        return None
    p = rows[-1]['p']
    regs = W.get('regions') or []
    ma = rows[-1].get('ma') or []
    i = regs.index('전국') if '전국' in regs else len(ma)
    nation = ma[i] if i < len(ma) else None
    text = c['text'] + ('' if nation is None else ' · 전국 %s%%' % pv2(nation))
    return {'p': p, 'ct': 'weekly', 'url': PS.link(SITE + '/weekly/', SHARE_SOURCE, share_campaign(p)),
            'title': '이번 주 아파트 시세 · %s 발표' % md(pub(p)), 'text': text,
            'img': share_img(W, root), 'w': SHARE_SIZE[0], 'h': SHARE_SIZE[1],
            'btn': '이번 주 시세 보기'}


def share_html(W, root=None):
    d = share_payload(W, root)
    return PS.block(d, '') if d else ''   # 버튼 위 권유 문구('단톡방에 보내 보세요')는 뺐다(2026-10-03 대표 요청 — 군더더기)


# ── 시군구 전체 표(C10②·SEO-2③, 2026-09-27) ───────────────────────────────────────────────────
# 예전엔 시군구 값이 TOP 3 여섯 곳만 HTML 에 있고 나머지는 홈 해시(/#stats-market)의 스크립트 지도로 넘겼다 — 검색엔진이
# 보는 이 페이지에는 '우리 동네' 답이 없었다. 홈 TOP 10 과 같은 대상(SGG_QNAME 에 이름이 있고 값이 있는 시군구)을 전부
# 굽는다. 순위·이동은 weekly_moves.rank_moves(홈 TOP 10 sggRanks 와 같은 규칙, 블로그도 같은 함수)가 낸다.
# 표는 접어 둔다(<details>) — 펼치지 않아도 HTML 에 있어 검색엔진은 읽고, 사람은 결론·TOP 3 뒤에 긴 표를 밀어내지 않는다.
TABLE_CSS = ('.sggt summary{cursor:pointer;font-size:15px;font-weight:600;color:var(--ink);padding:12px 0;'
             'border-top:1.5px solid var(--ink);border-bottom:1px solid var(--line)}'
             '.sggt .tbl{overflow-x:auto}'
             '.sggt table{width:100%;border-collapse:collapse;font-size:13.5px;font-variant-numeric:tabular-nums}'
             '.sggt thead th{font-size:13px;font-weight:600;color:var(--muted);text-align:right;padding:8px 5px;'
             'border-bottom:1.5px solid var(--ink);white-space:nowrap;cursor:pointer;user-select:none}'
             '.sggt thead th:first-child,.sggt tbody th{text-align:left}'
             '.sggt tbody th{font-weight:400;color:var(--ink);padding:7px 5px;border-bottom:1px solid var(--line)}'
             '.sggt td{padding:7px 5px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap;color:var(--ink2)}'
             '.sggt td.up{color:var(--up2)}.sggt td.dn{color:var(--dn2)}'
             '.sggt .note{font-size:var(--fs-dense);line-height:1.6;color:var(--muted);margin:10px 0 0}'   # 문장은 14px(11-07 reports-12)
             # 본문 링크가 브라우저 기본 파랑이었다(백로그 36-9) — 사이트 링크 어휘(먹색 + 옅은 밑줄)
             '.note a:not([class]),p a:not([class]){color:var(--ink);text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px}')


# 시군구 전체 표의 앵커. 시도 리포트 주간 표(make_sido_pages, D4)의 '전국 시군구 전체 표 →' 가 이 주소로 온다. 표가 접힌
# <details> 안이라 앵커로 들어오면(또는 같은 페이지에서 해시가 바뀌면) 펼치는 짧은 스크립트를 함께 싣는다.
TABLE_ID = 'sgg-table'
TABLE_URL = '/weekly/#' + TABLE_ID
TABLE_OPEN_JS = ('<script>(function(){function o(){if(location.hash==="#%s"){var d=document.getElementById("%s");'
                 'if(d){d.open=true;d.scrollIntoView();}}}o();addEventListener("hashchange",o);})();</script>' % (TABLE_ID, TABLE_ID))


def _pct_cell(v):
    k = sign(v)
    return '<td%s>%s</td>' % ((' class="%s"' % k) if k else '', pv2(v))


def table_html(W, Q):
    """시군구 전체 표 구역(스타일·정렬 스크립트 포함). 시군구 값이 없으면 빈 문자열."""
    import make_indicator_pages as I   # 정렬 스크립트 정본(SORT_SCRIPT). 쓸 때 가져온다
    S = W.get('sgg') or {}
    ranks = WM.rank_moves(S, Q)
    if not ranks:
        return ''
    srow = S['rows'][-1]
    je = srow.get('je') or []
    idx = {c: i for i, c in enumerate(S['codes'])}
    prev_p = S['rows'][-2]['p'] if len(S['rows']) > 1 else None
    trs = []
    for c, v, r, d in ranks:
        j = idx[c]
        jv = je[j] if j < len(je) else None
        trs.append('<tr><th scope="row">%s</th>%s%s<td>%d</td><td data-v="%s">%s</td></tr>'
                   % (html.escape(Q[c]), _pct_cell(v), _pct_cell(jv), r, '' if d is None else d, WM.move_text(d)))
    basis = '%s 조사 · %s 발표' % (md(srow['p']), md(pub(srow['p'])))
    how = ('순위는 매매 변동률 순(1 = 가장 많이 오른 곳)이고, 전주 대비는 %s 순위와의 차입니다(▲ 순위 상승).'
           % (('지난주(%s 조사)' % md(prev_p)) if prev_p else '지난주'))
    return '\n'.join([
        '<section class="sggt"><div class="wrap">',
        '  <h2>시군구 전체 표</h2>',
        '  <p class="sub">매매·전세가격 전주 대비(%%) · 시군구 %d곳 · %s</p>' % (len(ranks), basis),
        '  <details id="%s"><summary>시군구 %d곳 펼쳐 보기</summary>' % (TABLE_ID, len(ranks)),
        '  <div class="tbl"><table id="utable" aria-label="시군구 주간 매매·전세 변동률">'
        '<thead><tr><th scope="col">시군구</th><th scope="col" data-num>매매</th><th scope="col" data-num>전세</th>'
        '<th scope="col" data-num>순위</th><th scope="col" data-num>전주 대비</th></tr></thead><tbody>',
        '\n'.join(trs),
        '  </tbody></table></div>',
        '  <p class="note">%s 표두를 누르면 정렬합니다.</p>' % how,
        '  </details>',
        # RET-7: 두 주기를 느슨하게 잇는다 — 타일에 판정 칩을 붙이지 않고 한 줄로 시도 리포트 목록(/zone/)에 보낸다.
        # 가는 곳이 시도 목록이라 문구도 '시도별'이다('이 지역'이라 적으면 그 시군구의 리포트로 가는 줄 안다 — 3차 검토).
        '  <p class="note"><a class="go40" href="/zone/">시도별 공급 판정 보기 →</a></p>',   # 누름 면 40px(MAP_CSS)
        '</div></section>',
        '<style>%s</style>' % TABLE_CSS,
        I.SORT_SCRIPT,
        TABLE_OPEN_JS,
    ])


def put_share_image(s, W, root=None):
    url = share_img(W, root)
    s = put_meta(s, 'property', 'og:image', url)
    return put_meta(s, 'name', 'twitter:image', url)


def _put_after(s, anchor, add):
    """anchor 바로 뒤에 add 를 한 번 넣는다. anchor 가 정확히 하나가 아니면 멈춘다.

    예전엔 `if X not in s: s = s.replace(anchor, anchor + X, 1)` 꼴이었다. 뼈대의 anchor 글자가 바뀐 회차에는
    replace 가 조용히 아무것도 안 해 스타일이 몇 회차째 빠진 채 배포돼도 알 길이 없었다(백로그 59).
    """
    n = s.count(anchor)
    if n != 1:
        raise SystemExit('weekly/index.html 에서 넣을 자리를 하나 찾지 못했다(%d개): %.40r' % (n, anchor))
    nl = '\r\n' if '\r\n' in s else '\n'
    return s.replace(anchor, anchor + nl + add, 1)


def _put_after_first(s, anchor, add):
    """첫 anchor 뒤에 add 를 넣는다(여러 개여도 첫 자리만 — `<style>` 은 페이지에 여럿일 수 있다). 새 줄은 add 뒤에
    붙인다(옛 `<style>` + css + 줄바꿈 꼴 그대로 — 바이트가 달라지면 산출물 대조 시험이 흔들린다).
    anchor 가 아예 없으면 멈춘다 — 예전처럼 조용히 아무것도 안 넣지 않는다(백로그 59)."""
    i = s.find(anchor)
    if i < 0:
        raise SystemExit('weekly/index.html 에서 넣을 자리를 찾지 못했다: %.40r' % anchor)
    nl = '\r\n' if '\r\n' in s else '\n'
    j = i + len(anchor)
    return s[:j] + add + nl + s[j:]


def put_nav(s):
    """하단 탭바를 정본(site_nav)으로 갈아 끼우고 NAV_TAB(시세) 탭 하나만 켠다. 예전엔 켜진 탭이 없어 블로그 독자가
    착지하는 이 페이지가 사이트의 어느 메뉴인지 보이지 않았다(IA-6). 탭 라벨도 정본을 따른다(C2) — 옛 뼈대처럼
    켜짐 표시만 바꾸면 '통계' 라벨이 이 페이지에만 남는다. 공용 시트를 안 읽는 페이지라 켜진 색 규칙도 여기서 챙긴다."""
    blocks = _NAV_BLOCK.findall(s)
    if len(blocks) != 1 or _NAV_A.findall(blocks[0]).count(NAV_ON) != 1:
        raise SystemExit('weekly/index.html 하단 탭바에서 %s 탭을 찾지 못했다(%s)'
                         % (NAV_ON, [_NAV_A.findall(b) for b in blocks]))
    nav = N.bottomnav(NAV_TAB)
    if '\r\n' in s:
        nav = nav.replace('\n', '\r\n')
    s = _NAV_BLOCK.sub(lambda m: nav, s)
    if NAV_ON_CSS not in s:
        s = _put_after(s, '.nav-btn svg{display:block}', NAV_ON_CSS)
    if N.NAV_FOCUS_CSS not in s:     # 탭바 키보드 초점(백로그 36-8) — 뼈대는 배치 산출물이라 여기서 넣는다
        s = _put_after(s, NAV_ON_CSS, N.NAV_FOCUS_CSS)
    # 읽는 문장 14px(2026-11-06 대표 결정 — 11-12 접근성 점검에서 뼈대의 서울 구 요약 줄·링크 카드 설명이 13px 로 남아 있었다).
    s = s.replace('  .sub{font-size:13px;', '  .sub{font-size:14px;', 1)
    s = s.replace('.links a span{display:block;font-size:13px;', '.links a span{display:block;font-size:14px;', 1)
    # 대체 글꼴(웹 글꼴이 늦게 와 화면이 밀리는 것 줄이기, 정본 site_nav.FONT_FALLBACK_CSS — 2026-11-12 배포 점검·대표 결정)
    if N.FONT_FALLBACK_CSS not in s:
        s = _put_after_first(s, '<style>', N.FONT_FALLBACK_CSS)
    s = s.replace("font-family:'Pretendard Variable','Pretendard',-apple", 'font-family:' + N.FONT_STACK_HEAD + '-apple')
    if N.NAV_SCROLL_PAD_CSS not in s:     # 초점이 탭바 밑에 숨지 않게(2026-11-12 접근성 점검)
        s = _put_after(s, NAV_ON_CSS, N.NAV_SCROLL_PAD_CSS)
    if HEAD_DESKTOP_CSS not in s:    # 데스크톱 머리 위 빈칸(백로그 36-9)
        s = _put_after(s, NAV_ON_CSS, HEAD_DESKTOP_CSS)
    # 탭 라벨 글자 크기도 정본(site_nav.LABEL_PX — 홈 화면 글자 하한 13px, 2026-09-28)으로 맞춘다. 뼈대 <style> 은 배치 산출물이라
    # PR 로 고치지 않고 여기서 고쳐 쓴다(옛 뼈대 11.5px).
    rules = _NAV_BTN_CSS.findall(s)
    if len(rules) != 1:
        raise SystemExit('weekly/index.html 에서 하단 탭 글자 규칙(.nav-btn{…font-size…})을 찾지 못했다(%d개)' % len(rules))
    s = _NAV_BTN_CSS.sub(lambda m: m.group(1) + '%gpx' % N.LABEL_PX, s)
    # 푸터 글자도 13px 하한(백로그 36-3 — 옛 뼈대 12.5px). 뼈대는 배치 산출물이라 여기서 고쳐 쓴다.
    s = _FOOTER_CSS.sub(lambda m: m.group(1) + '%gpx' % N.FOOTER_PX, s)
    for old in _NAV_NOTES_OLD:
        s = s.replace(old, _NAV_NOTE)
    return GT.put(put_desk(put_brand(s)))     # GA 내부 트래픽 표식(백로그 48) — 뼈대 머리는 배치 산출물이라 여기서 맞춘다


_ROOT_OPEN = re.compile(r':root\{--ink:#131e24;')
_BRAND_RUN = re.compile(r'--brand:#[0-9a-fA-F]{6};(?:--[\w-]+:#[0-9a-fA-F]{6};)*?--mark-ink:#[0-9a-fA-F]{6};')
_UP2 = re.compile(r'(--up2:)#[0-9a-fA-F]{6}')
_DN2 = re.compile(r'(--dn2:)#[0-9a-fA-F]{6}')
_INK_BG = re.compile(r'((?:\.bottomnav|\.cta)\{[^}]*?background:)var\(--ink\)')


def put_brand(s):
    """틀 강조색(2026-11-11 대표 결정 B안, 정본 site_nav.BRAND_TOKENS) — 뼈대 <style> 은 배치 산출물이라 PR 로 고치지 않고 여기서
    맞춘다: 첫 :root 에 강조색 토큰을 싣고, 탭바·큰 단추(.cta) 바탕을 먹색에서 남색으로. 이미 맞으면 그대로 둔다."""
    if s.count(N.BRAND_TOKENS + ';') != 1:
        s = _BRAND_RUN.sub('', s)     # 값이 바뀐 옛 토큰 줄은 걷고 정본으로 다시 싣는다(겹쳐 쌓이지 않게)
        if len(_ROOT_OPEN.findall(s)) != 1:
            raise SystemExit('weekly/index.html 에서 :root 토큰 자리를 찾지 못했다')
        s = _ROOT_OPEN.sub(lambda m: m.group(0) + N.BRAND_TOKENS + ';', s, count=1)
    s = _INK_BG.sub(lambda m: m.group(1) + 'var(--brand)', s)
    # 흰 바탕 등락 글자(표·순위·머리 숫자)는 데이터 의미색 정본 한 벌(site_nav.UP_INK·DN_INK, 2026-11-11 색 감사).
    s = _UP2.sub(lambda m: m.group(1) + N.UP_INK, s)
    # 머리 결론 숫자도 같은 한 벌 — 상승만 지도 빨강(--up)이고 하락은 --dn2 라 짝이 어긋났다(2026-11-12 디자인 마감 점검).
    s = s.replace('h1 em.up{color:var(--up)}', 'h1 em.up{color:var(--up2)}')
    return _DN2.sub(lambda m: m.group(1) + N.DN_INK, s)


_DESK_LINK = re.compile(r'<link rel="stylesheet" href="/desk\.css[^"]*"[^>]*>(?:<style data-motion>.*?</style>)?')
_BODY_TAG = re.compile(r'<body\b[^>]*>')


def put_desk(s):
    """데스크톱 틀(desk.css, 2026-10-06): 정본 링크(site_nav.desk_link — 주소에 내용 해시)를 싣고 <body data-desk="weekly">
    로 왼쪽 결론+지도·오른쪽 순위·표 배치를 고른다. 뼈대는 배치 산출물이라 여기서 갈아 끼운다(옛 해시 링크는 바꾼다)."""
    nl = '\r\n' if '\r\n' in s else '\n'
    link = N.desk_link()
    if _DESK_LINK.search(s):
        s = _DESK_LINK.sub(lambda m: link, s, count=1)
    else:
        if s.count('</head>') != 1:
            raise SystemExit('weekly/index.html 에서 </head> 를 찾지 못했다')
        s = s.replace('</head>', link + nl + '</head>', 1)
    if len(_BODY_TAG.findall(s)) != 1:
        raise SystemExit('weekly/index.html 에서 <body> 를 찾지 못했다')
    return _BODY_TAG.sub(lambda m: N.desk_body('weekly'), s, count=1)


def build(W, Q):
    regs = W['regions']
    miss = [z for z in SZ.DISPLAY_ORDER if z not in regs]
    if miss:
        raise SystemExit('주간 계열에 없는 지역: %s — 결론에서 그 지역이 조용히 빠진다' % ', '.join(miss))
    row = W['rows'][-1]
    p = row['p']
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', p or ''):
        raise SystemExit('주간 최신 회차 날짜 형식이 다르다: %r' % p)
    val = {r: row['ma'][i] for i, r in enumerate(regs)}
    sido = [(z, val[z]) for z in SIDO if val.get(z) is not None]
    if len(sido) < len(SIDO) // 2:
        raise SystemExit('시도 값이 %d곳뿐이다 — 반쯤 빈 결론을 굽지 않는다' % len(sido))
    nation = val.get('전국')
    survey, release = md(p), md(pub(p))
    datestr = '%s 조사 · %s 발표' % (survey, release)
    when, stale_js = when_line(W, p)

    # ── 결론 한 줄: 규칙은 conclusion() 하나 — 홈 띠·홈 주간 구역 h2 와 같은 문장이다(B1·IA-4)
    c = conclusion(W)
    best = c['best']
    h1 = h1_html(c)
    # 머리에는 광역(시도) 단위를 싣지 않는다 — 시도 타일·방향 표지·'방향이 바뀐 곳' 줄·시도 집계 리드 문장('시도 16곳 중 …')을
    # 모두 걷고 결론 제목과 시군구 지도만 둔다(2026-10-02·10-03 대표 요청). 뼈대 <style> 은 손으로 관리하는 자리라 지도
    # 규칙(MAP_CSS)은 HEAD 표식 안에 싣는다(배치가 매주 다시 쓴다).
    svg, sp = week_map(W)
    # week_map 이 그린 타일과 같은 목록으로, 테두리를 실제로 그렸을 때만 — 묶인 칸이 모두 값이 없으면 테두리 없이 범례만 섰다(코드 리뷰 26차)
    pk = permit_key(sp, tile=nation_tile()) if 'data-pz' in svg else ''
    cap_when = '' if sp == p else ' · %s 조사 기준' % md(sp)
    # 홈 주간 시세 지도 범례와 같은 말: 두 줄이면 '위 = 매매 · 아래 = 전세'(2026-10-20)
    two = bool(W['sgg']['rows'][-1].get('je'))
    map_what = ('매매·전세가격 전주 대비%s</span><span>위 = 매매 · 아래 = 전세' if two else '매매가격 전주 대비%s') % cap_when
    head = '\n'.join([
        '  <p class="eyebrow"><span class="wk-label">%s</span> · %s · 한국부동산원 주간 통계</p>'
        % (WR.week_label(p, year=True), when),
        '  <h1>%s</h1>' % h1,
        '  ' + stale_js,
        # 지도 규칙은 지도 **앞**에 둔다 — 160KB 지도 뒤에 두면 '옆으로 밀어' 줄이 기본 16px 로 먼저 그려졌다가 13px 로 줄며
        # 지도가 7px 올라갔다(375px CLS 0.145, 2026-11-12 배포 점검).
        '  <style>%s</style>' % MAP_CSS,
        '  <div class="minimap">',
        # 좁은 화면의 '옆으로 밀어 전체 보기'는 지도 **위**에도 — 아래 캡션만으로는 1,100px 높이 지도 꼭대기에서 오른쪽(강원·경북·부산)이
        # 있는지 몰랐다(2026-11-07 디자인 검수 reports-7). 넓은 화면은 지도가 다 들어와 보이지 않는다(MAP_CSS).
        '    <p class="mm-swipe-top">옆으로 밀어 전체 보기 →</p>',
        '    <div class="mm-scroll">%s</div>' % svg,
        # 범례는 왼쪽 하락 → 오른쪽 상승(시세 가로축 정본, 2026-10-06) — 홈 시세 지도 wg-key 와 같은 방향(전수리뷰 X2-9·Z2-7)
        '    <div class="mm-cap"><span><i style="background:#3a7bd5"></i>하락</span>'
        '<span><i style="background:#e0564a"></i>상승</span><span>시군구 %s</span>'
        '<span>지역을 누르면 주간 그래프<span class="mm-swipe"> · 옆으로 밀어 전체 보기</span></span>%s'
        '<a class="go" href="/#stats-market-week-rank">TOP 10 →</a></div>' % (map_what, pk and '<span>%s</span>' % pk),   # 시세 탭 순위 보기(2026-10-10)
        '  </div>',
    ])

    # ── 시군구 TOP 3 (홈 TOP 10 과 같은 대상: SGG_QNAME 에 이름이 있고 값이 있는 곳)
    S = W['sgg']
    srow = S['rows'][-1]
    sgg = [(Q[c], srow['ma'][i]) for i, c in enumerate(S['codes'])
           if c in Q and i < len(srow['ma']) and srow['ma'][i] is not None]
    if len(sgg) < 10:
        raise SystemExit('시군구 값이 %d곳뿐이다 — TOP 3 를 굽지 않는다' % len(sgg))
    su, sd = top3(sgg)
    sgg_note = '매매가격 전주 대비 · 시군구 %d곳' % len(sgg)
    if srow['p'] != p:
        sgg_note += ' · %s 조사 기준' % md(srow['p'])

    # ── 서울 구별
    se = W['seoul']
    serow = se['rows'][-1]
    gu = [(g, serow['ma'][i]) for i, g in enumerate(se['regions'])
          if i < len(serow['ma']) and serow['ma'][i] is not None]
    gu_up, gu_dn = top3(gu)
    gu_text = count_text('서울 %d개 구' % len(gu), [v for _, v in gu]) + '.'
    if serow['p'] != p:
        gu_text += ' (%s 조사 기준)' % md(serow['p'])

    answer = '\n'.join([
        '<section class="ans"><div class="wrap">',
        '  <h2>시군구 상승·하락 TOP 3</h2>',
        '  <p class="sub">%s · %s</p>' % (sgg_note, datestr),
        '  <div class="rk2">%s%s</div>' % (
            rank_list('▲ 상승', 'up', su, '이번 주 오른 시군구가 없다'),
            rank_list('▼ 하락', 'dn', sd, '이번 주 내린 시군구가 없다')),
        '  <h2 class="h2-gap">서울 구별</h2>',
        '  <p class="sub">%s</p>' % gu_text,
        '  <div class="rk2">%s%s</div>' % (
            rank_list('▲ 상승', 'up', gu_up, '이번 주 오른 구가 없다'),
            rank_list('▼ 하락', 'dn', gu_dn, '이번 주 내린 구가 없다')),
        '  <a class="cta" href="/#stats-market-week-rank">전체 TOP 10 보기</a>',   # 시세 탭 순위 보기로 바로(2026-10-10 — 지도는 이 페이지 머리에 있다)
        '</div></section>',
    ])

    # 설명문·og 의 지역도 결론과 같은 화면 이름(c['who'] = SZ.disp, 백로그 46)이다 — 예전엔 best[0](키)를 넣어 전남광주가
    # 가장 크게 움직인 주에 h1 은 '광주·전남', 검색 설명·og·RSS(make_feed 가 이 desc 를 옮긴다)는 '전남광주'로 갈렸고 게이트가
    # 그 주 데이터 커밋을 막았다(전수리뷰 X2-2·Z2-1·T3-7·T3-8). who 는 보합 주에 None 이다 — 그 주엔 둘 다 '시도 모두 보합'.
    who = c['who']
    desc_bits = ['%s 기준 이번 주 아파트 매매가격은' % datestr]
    desc_bits.append(('전국 %s%%, ' % pv2(nation) if nation is not None else '')
                     + ('%s %s%%로 %s.' % (who, pv2(best[1]), '가장 크게 올랐다' if pv2r(best[1]) > 0 else '가장 크게 내렸다')
                        if who is not None else '시도 모두 보합이다.'))
    if su:
        desc_bits.append('시군구 상승 1위 %s %s%%%s.' % (su[0][0], pv2(su[0][1]),
                         (', 하락 1위 %s %s%%' % (sd[0][0], pv2(sd[0][1]))) if sd else ''))
    desc = ' '.join(desc_bits) + ' 한국부동산원 주간 통계로 전국 시군구·서울 구별 변동률을 본다.'
    # 전국 값이 없는 주(R-ONE 부분 응답)엔 desc·리드·공유 문구처럼 전국 조각을 뺀다 — '전국 ·%' 를 굽지 않는다(전수리뷰 #29).
    og = '%s · %s%s. 시군구·서울 구별 변동률 지도.' % (
        datestr, ('전국 %s%%, ' % pv2(nation)) if nation is not None else '',
        '%s %s%%' % (who, pv2(best[1])) if who is not None else '시도 모두 보합')
    return head, answer, desc, og


def ensure_block(s, name, after, nl):
    """표식 구간 WK:name 이 없으면 WK:after 구간 바로 뒤에 빈 구간을 만든다 — 뼈대(생성 페이지)를 PR 로 고치지 않고
    생성기가 첫 배치에서 자리를 낸다(생성 페이지를 PR 에 싣지 않는 규칙. 뼈대 CSS 를 채우는 put_nav 와 같은 방식)."""
    if '<!--WK:%s-->' % name in s:
        return s
    end = '<!--/WK:%s-->' % after
    if s.count(end) != 1:
        raise SystemExit('weekly/index.html 에 %s 가 %d개다 — WK:%s 자리를 낼 수 없다' % (end, s.count(end), name))
    return s.replace(end, end + nl + '<!--WK:%s-->' % name + nl + '<!--/WK:%s-->' % name, 1)


def put(s, name, body, nl):
    pat = re.compile(r'(<!--WK:%s-->)(.*?)(<!--/WK:%s-->)' % (name, name), re.S)
    n = len(pat.findall(s))
    if n != 1:
        raise SystemExit('weekly/index.html 에 WK:%s 표식이 %d개다 — 1개여야 한다' % (name, n))
    return pat.sub(lambda m: m.group(1) + nl + body.replace('\n', nl) + nl + m.group(3), s)


def put_meta(s, key, attr, text):
    pat = re.compile(r'(<meta %s="%s" content=")[^"]*(">)' % (key, re.escape(attr)))
    if len(pat.findall(s)) != 1:
        raise SystemExit('weekly/index.html 에서 %s 메타를 찾지 못했다' % attr)
    return pat.sub(lambda m: m.group(1) + html.escape(text, quote=True) + m.group(2), s)


def put_dataset_url(s):
    """구조화 데이터 Dataset 의 url 을 이 페이지(canonical)로. 예전엔 '/#stats-market' 이라 검색엔진에는 홈
    주소('/')였다 — 주간 시세 검색어를 홈과 나눠 가지면서 정작 이 페이지를 가리키지 않았다(SEO-2①)."""
    canon = re.findall(r'<link rel="canonical" href="([^"]+)">', s)
    if len(canon) != 1:
        raise SystemExit('weekly/index.html 에서 canonical 을 찾지 못했다')
    # [^{}] — Dataset 자신의 url 만 잡는다. '.*?' 였으면 Dataset 의 url 줄이 빠졌을 때 그 뒤 중첩 객체(creator 등)의
    # url 을 조용히 덮어쓰고 개수 검사(==1)도 통과했다(1차 배포 검토). 이제는 못 찾아 SystemExit 로 드러난다.
    pat = re.compile(r'("@type":\s*"Dataset",[^{}]*?"url":\s*")[^"]*(")', re.S)
    if len(pat.findall(s)) != 1:
        raise SystemExit('weekly/index.html 에서 Dataset url 을 찾지 못했다 — 구조화 데이터 모양이 바뀌었는지 볼 것')
    return pat.sub(lambda m: m.group(1) + canon[0] + m.group(2), s)


def coverage_start(W):
    """Dataset 기간의 시작 달 'YYYY-MM' — 주간 계열 첫 조사일과 (있으면) 월간 계열 첫 달 가운데 이른 것."""
    firsts = [str(W['rows'][0]['p'])[:7].replace('.', '-')]
    if W.get('mfirst'):
        firsts.append(W['mfirst'][:7].replace('.', '-'))
    return min(firsts)


def put_coverage(s, W):
    """구조화 데이터 Dataset 의 temporalCoverage 를 데이터에서 굽는다. 뼈대의 손 값 '2025/..' 는 주간(2023-10~)·월간(2016-10~)
    어느 계열과도 맞지 않았다(전수리뷰 overflow)."""
    pat = re.compile(r'("temporalCoverage":\s*")[^"]*(")')
    if len(pat.findall(s)) != 1 or s.find('"@type": "Dataset"') < 0 or s.find('"temporalCoverage"') < s.find('"@type": "Dataset"'):
        raise SystemExit('weekly/index.html 에서 Dataset temporalCoverage 를 찾지 못했다')
    return pat.sub(lambda m: m.group(1) + coverage_start(W) + '/..' + m.group(2), s)


# ── '더 둘러보기'(전수리뷰 Z2-8) ─────────────────────────────────────────────────────────────────────
# 뼈대는 배치 산출물이라 PR 로 고칠 수 없어, 2026-10-06 용어 통일(적정물량, 판정 부족·균형·여유, 해마다 입주 적음·보통·많음)이
# 이 구역에만 닿지 않았다('적정수요 대비 부족·과잉', 손으로 박은 '2026·2027'). 생성기가 링크와 설명을 통째로 굽는다.
# 시도 수는 모델에서 세고, 신호등 낱말은 SZ.LIGHT 에서, 연도는 적지 않는다(/moveins/ 머리 연도는 실적 분기와 함께 움직인다).
JUDGE_WORDS = '부족·균형·여유'   # 판정 낱말(CLAUDE.md 화면 설계 원칙 — 신호등 낱말과 겹치지 않는 판정 쪽 이름)


def more_links():
    light = '·'.join(w for _, (_, w) in sorted(SZ.LIGHT.items()))
    return [
        ('/#stats', '부동산 데이터 통계', '실거래지수·전세가율·인허가·입주물량까지 지역·기간별로'),
        ('/zone/', '시도별 공급 분석', '%d개 시도의 %s 판정, 준공 실적과 착공으로' % (len(SIDO), JUDGE_WORDS)),
        ('/moveins/', '아파트 입주물량', '시도별 연간 입주, 1년 적정물량과 견준 %s' % light),
        ('/monthly/', '이달의 통계', '매달 발표되는 매매·인허가·입주물량·미분양·전세가율, 시도별 한 화면'),
        ('/jeonse-ratio/', '전세가율 현황', '매매가 대비 전세가 — 시도별 최신값과 1년 변화'),
        ('/cycle/', '아파트 사이클 리포트', '집값은 돌고 돈다 — 데이터로 검증한 6개 고리'),
    ]


_MORE = re.compile(r'(<h2>더 둘러보기</h2>\s*<div class="links">)(.*?)(\s*</div>)', re.S)


def more_html(nl='\n'):
    return ''.join(nl + '    <a href="%s">%s<span>%s</span></a>' % (html.escape(u), html.escape(t), html.escape(d))
                   for u, t, d in more_links())


def put_more(s):
    nl = '\r\n' if '\r\n' in s else '\n'
    if len(_MORE.findall(s)) != 1:
        raise SystemExit("weekly/index.html 에서 '더 둘러보기' 링크 묶음을 찾지 못했다")
    return _MORE.sub(lambda m: m.group(1) + more_html(nl) + m.group(3), s, 1)


# 뼈대 스타일의 범례 견본 모서리 2px 는 디자인 두 값 규칙(audit_design.RADIUS_OK: 0·3px) 밖이다(전수리뷰 #89 후속 overflow).
_CAP_RADIUS = re.compile(r'(\.mm-cap i\{[^}]*border-radius:)\s*2px')


FOOTER_SRC = '한국부동산원 R-ONE 전국주택가격동향조사'


MIN_PX = 13


def put_min_font(s):
    """뼈대 <style> 의 13px 미만 글자를 13px 로(2026-10-31 디자인 리뷰 2차 — /weekly/ 머리 일정 줄·TOP 3 기준 줄·지도 캡션·
    'TOP 10 →' 이 12~12.5px 로 남아 있었다). 뼈대는 손으로 관리하는 자리지만 배치가 매 회차 이 함수를 지나게 해 손이 옛 값을
    되살려도 다음 회차에 맞춰진다. SVG 글자 규칙(fill: 을 쓰는 규칙, CLAUDE.md 하한의 제외)과 svg 선택자는 건드리지 않는다.
    test_page_min_font 가 구워진 /weekly/ 를 잰다."""
    def fix(m):
        sel, body = m.group(1), m.group(2)
        if 'svg' in sel or 'fill:' in body:
            return m.group(0)
        return sel + '{' + re.sub(r'font-size:\s*1[0-2](?:\.\d+)?px', 'font-size:%dpx' % MIN_PX, body) + '}'
    # 선택자를 [^{}]+ 로 넓힌다 — 예전 [^{}<>]+ 는 자식 결합자(>)가 든 규칙을 통째로 건너뛰어, 그 규칙의 12px 이 남았다(백로그 59).
    return re.sub(r'(<style[^>]*>.*?</style>)',
                  lambda st: re.sub(r'([^{}]+)\{([^{}]*)\}', fix, st.group(1)), s, flags=re.S)


def put_footer(s):
    """푸터를 사이트 공용 정본(site_nav.site_footer)으로 — 뼈대의 옛 한 줄 푸터에는 개인정보처리방침·면책이 없었다
    (2026-10-30 디자인 리뷰). 뼈대를 손으로 고치지 않고 매 회차 이 함수가 굽는다."""
    pat = re.compile(r'<footer(?: class="sitefoot")?>.*?</footer>', re.S)   # 정본이 class 를 단 뒤(2026-10-31)에도 다시 찾는다
    if len(pat.findall(s)) != 1:
        raise SystemExit('weekly/index.html 에서 <footer> 를 하나 찾지 못했다')
    nl = '\r\n' if '\r\n' in s else '\n'
    return pat.sub(lambda m: N.site_footer(FOOTER_SRC, ai=True).replace('\n', nl), s, 1)   # ai: AI 작성 고지(site_nav.AI_NOTICE)


def put_source(s):
    pat = re.compile(r'(<h2>숫자의 출처</h2>\s*<p>)(.*?)(</p>)', re.S)
    if len(pat.findall(s)) != 1:
        raise SystemExit("weekly/index.html 에서 '숫자의 출처' 문단을 찾지 못했다")
    return pat.sub(lambda m: m.group(1) + SOURCE_TEXT + m.group(3), s)


# ── 검색어 정렬(홈 마케팅 검수 B4·SEO-3①·SEO-4, 2026-09-27) ────────────────────────────────────────
# title 이 생성기가 안 쓰는 고정 문구('이번 주 아파트 시세 지도…')라, 배치가 멈추면 검색 결과에 '이번 주' 제목 아래 지난
# 발표가 보였고 사람들이 실제로 치는 '주간아파트가격동향'·'9월 셋째 주'가 제목에 없었다. 블로그 주간 글 제목 라벨과 같은
# 말(TITLE_KW)과 같은 주차 서수(weekly_release.week_label)를 굽는다 — 블로그가 링크로 보내는 페이지가 같은 주를 같은 이름으로
# 부른다. 연도를 붙여 갱신이 늦어도 '날짜가 박힌 지난주'로 보이게 한다. og:title·twitter:title·JSON-LD name 도 같은 값.
TITLE_KW = '주간 아파트가격 동향'   # 한국부동산원 보도자료 이름 — 발행된 블로그 주간 글 제목 라벨도 이 말이다


def titles(p):
    """(title, og:title) — '주간 아파트가격 동향 2026년 9월 셋째 주 | 아파트 시세 지도 | 아공맵'."""
    lab = '%s %s' % (TITLE_KW, WR.week_label(p, year=True))
    return '%s | 아파트 시세 지도 | 아공맵' % lab, '%s · 전국·서울 아파트 시세 지도' % lab


def put_titles(s, p):
    title, og = titles(p)
    pat = re.compile(r'(<title>)[^<]*(</title>)')
    if len(pat.findall(s)) != 1:
        raise SystemExit('weekly/index.html 에서 <title> 을 찾지 못했다')
    s = pat.sub(lambda m: m.group(1) + html.escape(title, quote=False) + m.group(2), s)
    s = put_meta(s, 'property', 'og:title', og)
    s = put_meta(s, 'name', 'twitter:title', og)
    # JSON-LD WebPage 자신의 name([^{}] — 중첩 객체 isPartOf·about 의 name 은 건드리지 않는다)
    pat = re.compile(r'("@type":\s*"WebPage",[^{}]*?"name":\s*")[^"]*(")', re.S)
    if len(pat.findall(s)) != 1:
        raise SystemExit('weekly/index.html 에서 WebPage name 을 찾지 못했다')
    return pat.sub(lambda m: m.group(1) + og.replace('\\', '\\\\').replace('"', '\\"') + m.group(2), s)


def put_ld_dates(s, pub_iso):
    """JSON-LD WebPage 에 발표일을 datePublished·dateModified 로(SEO-4). 이 페이지는 발표마다 새 판이 되므로 둘 다 발표일이다.
    뼈대에 없으면 WebPage 의 @type 줄 뒤에 넣고, 있으면 값만 바꾼다(zone·monthly·moveins·cycle 은 이미 있었다)."""
    for key in ('dateModified', 'datePublished'):   # 넣을 때는 @type 바로 뒤에 차례로 끼우므로 역순
        pat = re.compile(r'("%s":\s*")[^"]*(")' % key)
        n = len(pat.findall(s))
        if n == 1:
            s = pat.sub(lambda m: m.group(1) + pub_iso + m.group(2), s)
            continue
        if n > 1:
            raise SystemExit('weekly/index.html 에 %s 가 %d개다' % (key, n))
        at = re.compile(r'("@type":\s*"WebPage",)([ \t]*\r?\n[ \t]*)')
        if len(at.findall(s)) != 1:
            raise SystemExit('weekly/index.html 에서 JSON-LD WebPage 를 찾지 못했다')
        s = at.sub(lambda m: m.group(1) + m.group(2) + '"%s": "%s",' % (key, pub_iso) + m.group(2), s, 1)
    return s


# ── 해설 글 칸의 **자리**(총괄 결정 2026-10-30) ───────────────────────────────────────────────────────────
# 이 칸은 2026-09-27부터 네이버 블로그 최신 주간 글을 가리켰다(홈 마케팅 검수 B5·RET-4·SEO-8). 2026-10-26 대표
# 결정으로 블로그에 주간 해설을 더 올리지 않게 되자 그 줄은 묵은 글만 가리켰고, 사이트에 같은 일을 하는 글
# (/column/ 반박 편 — 공직자 발언을 주간 시세와 입주 물량으로 따지는 글)이 생겼다. 그래서 칸의 내용은
# make_content_pages 가 채운다(`WEEKLY_COLUMN`). 여기서는 **자리만** 낸다.
#
# ⚠️ 왜 내용을 여기서 채우지 않나: column 글은 발행 워크플로로 아무 날에나 올라오고, 이 생성기는 주 1회 돈다.
#    여기서 채우면 글이 올라온 날부터 다음 목요일까지 묵은 글이 걸린다. 배치 순서도 이 생성기가 먼저다
#    (run_weekly_update.bat·update-cloud.yml 모두 make_weekly_page → make_content_pages). 그 덕에 아래
#    'N개 시도' 치환이 글 제목을 고쳐 인용하는 일도 구조적으로 생기지 않는다(전수리뷰 #26과 같은 결함).
_COL_ANCHOR = re.compile(r'(<section><div class="wrap">\s*<h2>더 둘러보기</h2>)')
_COL_MARK = re.compile(r'(<!--WK:COLUMN-->.*?<!--/WK:COLUMN-->)', re.S)
_BLOG_MARK = re.compile(r'(<!--WK:BLOG-->)(.*?)(<!--/WK:BLOG-->)\s*', re.S)


def put_sido_count(s):
    """뼈대 문구의 'N개 시도'를 모델 수로 맞춘다(CLAUDE.md 데이터 원칙) — '전국 16개 시도'가 통합 뒤에도 남는 결함.

    ⚠️ 해설 칸(WK:COLUMN) 안은 건드리지 않는다. 그 안은 글 제목이라, 치환이 닿으면 '5개 시도만 올랐습니다'를
       '16개 시도만'으로 고쳐 인용한다(전수리뷰 #26에서 옛 블로그 칸이 그랬다). 칸을 채우는 쪽은
       make_content_pages 이고, 이 생성기는 그 구간을 읽지도 쓰지도 않는다.
    """
    parts = _COL_MARK.split(s)   # 홀수 조각이 표식 구간이다(split 이 잡은 묶음)
    return ''.join(p if i % 2 else re.sub(r'(?<!\d)\d+개 시도', '%d개 시도' % len(SIDO), p)
                   for i, p in enumerate(parts))


def put_column_slot(s):
    """옛 블로그 칸을 걷고, 콘텐츠 생성기가 채울 빈 자리를 '더 둘러보기' 앞에 낸다.

    이미 자리가 있으면 **안을 들여다보지 않는다** — 그 안은 make_content_pages 의 것이다.
    """
    nl = '\r\n' if '\r\n' in s else '\n'
    s = _BLOG_MARK.sub('', s, 1)        # 옛 칸(표식째) 철거. 없으면 아무 일도 없다
    if '<!--WK:COLUMN-->' in s:
        return s
    mark = '<!--WK:COLUMN-->' + nl + '<!--/WK:COLUMN-->' + nl + nl
    if len(_COL_ANCHOR.findall(s)) == 1:
        return _COL_ANCHOR.sub(lambda x: mark + x.group(1), s, 1)
    if s.count('</main>') == 1:
        return s.replace('</main>', mark + '</main>', 1)
    raise SystemExit('weekly/index.html 에서 해설 글 칸을 넣을 자리를 찾지 못했다')


def render(s, W, Q, root=None):
    """root: 공유 카드를 읽을 저장소 뿌리(시험이 임시 폴더를 준다). 없으면 ROOT."""
    nl = '\r\n' if '\r\n' in s else '\n'
    head, answer, desc, og = build(W, Q)
    s = put(s, 'HEAD', head, nl)
    s = put(s, 'ANSWER', answer, nl)
    # 공유 버튼(B8)·시군구 전체 표(C10②) — 표식이 없던 뼈대에는 ANSWER 뒤에 자리를 낸다
    s = put(ensure_block(s, 'SHARE', 'ANSWER', nl), 'SHARE', share_html(W, root), nl)
    s = put(ensure_block(s, 'TABLE', 'SHARE', nl), 'TABLE', table_html(W, Q), nl)
    s = put_meta(s, 'name', 'description', desc)
    s = put_meta(s, 'property', 'og:description', og)
    s = put_dataset_url(s)
    s = put_coverage(s, W)             # Dataset 기간 시작을 데이터에서(overflow)
    s = put_source(s)
    s = put_footer(s)                  # 공용 푸터(2026-10-30 디자인 리뷰)
    s = put_min_font(s)                # 글자 하한 13px(2026-10-31 디자인 리뷰 2차)
    s = put_more(s)                    # '더 둘러보기' 링크·설명(전수리뷰 Z2-8)
    s = _CAP_RADIUS.sub(lambda m: m.group(1) + 'var(--r-touch)', s)
    p = W['rows'][-1]['p']
    s = put_titles(s, p)               # title·og:title·twitter:title·WebPage name 에 연도·주차(B4)
    s = put_ld_dates(s, pub(p))        # JSON-LD 발표일(B4)
    s = put_sido_count(s)              # 뼈대의 'N개 시도'(해설 칸 안은 건드리지 않는다)
    s = put_column_slot(s)             # 해설 글 칸의 자리(내용은 make_content_pages)
    s = put_share_image(s, W, root)   # og:image·twitter:image 에 카드가 그린 판(A7·전수리뷰 #85)
    s = put_nav(s)              # 하단 탭바 정본·'시세' 탭 켜기(A5·C2)
    s = RM.ensure(s)            # 검색 로봇 메타 max-image-preview:large(D2) — 뼈대에 없으면 viewport 뒤에 넣는다
    return s


def carry_column(out, prev):
    """해설 글 칸(WK:COLUMN)의 **내용**은 make_content_pages 의 것이다 — 지난 산출물에 채워져 있으면 그대로 옮긴다.
    이 생성기만 따로 돌려도 칸이 비지 않게(배치에서는 뒤에 make_content_pages 가 다시 채운다)."""
    got = _COL_MARK.findall(prev or '')
    if len(got) != 1:
        return out
    return _COL_MARK.sub(lambda m: got[0], out, 1)


def main():
    W, Q = load()
    skel = io.open(TEMPLATE, encoding='utf-8', newline='').read()
    s = io.open(PAGE, encoding='utf-8', newline='').read() if os.path.exists(PAGE) else ''
    out = carry_column(render(skel, W, Q), s)
    if out != s:
        io.open(PAGE, 'w', encoding='utf-8', newline='').write(out)
        print('wrote weekly/index.html (%s)' % W['rows'][-1]['p'])
    else:
        print('weekly/index.html 변경 없음 (%s)' % W['rows'][-1]['p'])


if __name__ == '__main__':
    main()
