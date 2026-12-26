# -*- coding: utf-8 -*-
"""시도(집계 포함, 목록은 sido_zones.ORDER)의 공급 상세 페이지와 허브를 만든다.

옛 make_zone_pages.py(생활권 31곳·시군구 페이지·건축HUB 단지 목록)를 대체한다.
지역이 국토부 통계와 같은 단위가 되면서 안분·풀 재배선·단지 수집이 통째로
필요 없어졌고, 페이지도 그만큼 단순해졌다(50KB → 10KB대).

점수는 계산하지 않는다 — tools/sido_zones.py가 빌드 시점에 계산해 ADV.sido로
싣고, 여기서는 그걸 읽어 그리기만 한다. 홈(index.html)도 같은 값을 읽으므로
두 화면이 갈릴 수 없다(옛 이중구현 미러와 그 감시 도구가 사라진 이유).

사용: python tools/make_sido_pages.py
"""
import io
import json
import math
import os
import re
import shutil
import sys
import urllib.parse

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import sido_zones as SZ                                            # noqa: E402
import make_weekly_page as MW    # noqa: E402  주간 표기(반올림·조사일·발표일)를 /weekly/와 같이
import kst as KST                # noqa: E402  오늘(KST) — 생성기가 찍는 날짜의 단일 출처
import site_nav as N             # noqa: E402  하단 탭바 정본(홈 마케팅 검수 C2)
import weekly_moves as WM        # noqa: E402  시군구 순위·방향·연속의 정본(/weekly/ 표·블로그 초안과 같은 함수, D4)
import robots_meta as RM          # noqa: E402  검색 로봇 메타 정본(홈 마케팅 검수 D2)
import ga_tag as GT               # noqa: E402  GA 내부 트래픽 표식 정본(백로그 48)
import adv_io as AIO              # noqa: E402  data.js ADV·STATS 읽기 정본(백로그 61-A)

SITE = 'https://www.agongmap.co.kr'
OUT = os.path.join(ROOT, 'zone')
GA = GT.GA_ID
# 표 시작. 홈 통합표(split_data.TABLE_FROM, 홈 TB_FROM 거울)와 같은 지점이어야 한다 —
# 두 화면이 같은 지역을 다른 구간으로 그리면 숫자를 맞춰보는 사람이 어긋난 걸 본다. 정본 SZ.TABLE_FROM_YEAR(전수리뷰 X1 overflow).
TABLE_FROM = SZ.qidx(SZ.TABLE_FROM_YEAR, 1)

# 등급 색. 라벨은 여기 적지 않는다 — 정본 sido_zones.GRADE_LABS 에서 만든다(전수 리뷰 #17·#115). 예전엔 라벨을 손으로 옮긴
# 사본이라, 사다리를 바꿀 때 GRADE_LABS·홈만 고치면 리포트 배지·제목·허브만 옛 이름으로 남고 아무것도 빨개지지 않았다.
# 라벨은 2026-08-15 PM 결정으로 한 칸 올렸다. 색은 등급 키에 묶여 있어 그대로 둔다(심각도 순서가 보존된다).
# ⚠️ 등급마다 붙어 있던 고정 설명문을 2026-09-13에 걷었다. g1의 '필요한 만큼 들어오고 있습니다'가 바로 아래
# '누적 순부족 50,579세대'와 정면으로 부딪혀 경기 리포트가 반대로 읽혔다(PM 요청 ①). 이제 설명은 지역마다 그 지역의
# 비율로 만든다 — verdict_line() 참조.
# 부족 세 단계는 지도(홈 supplyFill)와 같은 빨강 계열의 짙기로 가른다(2026-11-11 색 감사 — '부족'만 노랑이라 지도의 연한 빨강과
# 다른 색으로 읽혔고, 노랑은 해마다 입주 신호등의 '보통'과도 겹쳤다).
GRADE_COLOR = {'g4': '#a93226', 'g3': '#c0392b', 'g2': '#e08a7d', 'g1': '#5e6f74', 'g0': '#1a5276'}
# 판정 보류(SZ.NO_GRADE_KEY)는 사다리 밖이라 막대 구간·범례(_bands·gauge_legend_html — GRADE_KEYS 만 돈다)에는 없고, 배지·제목만 쓴다.
GRADE_COLOR[SZ.NO_GRADE_KEY] = '#5e6f74'
GRADE_TXT = {k: (SZ.GRADE_LABS[k], GRADE_COLOR[k]) for k in SZ.GRADE_KEYS + (SZ.NO_GRADE_KEY,)}
# 집계 3종은 '지역'이 아니라 묶음이라 설명이 달라야 한다
# 시도 수는 모델에서 센다(CLAUDE.md "사람이 센 수를 박지 않는다"). 이 파일의 '16개 시도'
# 문구는 전부 이 값을 쓴다 — '지방'만 세고 '전국'은 리터럴이던 것을 2026-09-23 점검에서 맞췄다.
N_SIDO = len([z for z in SZ.ORDER if z not in SZ.AGG])
AGG_NOTE = {
    '전국': '전국 %d개 시도를 합친 값입니다.' % N_SIDO,
    '수도권': '서울·경기·인천을 합친 값입니다.',
    # ⚠️ 숫자를 박지 않는다. 2026-09-10 광주·전남 통합으로 17→16이 되면서
    #    전국은 고쳤는데 여기만 14로 남아 라이브가 틀린 수를 말했다.
    '지방': '수도권을 뺀 %d개 시도를 합친 값입니다.' % len(
        [z for z in SZ.ORDER if z not in SZ.AGG and SZ.REGION[z] == '지방']),
}

# 산식이 그 지역과 구조적으로 안 맞는 곳의 공시. est(추정치) 안내문과는 다르다 —
# est는 "값이 좀 부정확할 수 있다"는 방법론 얘기라 싣지 않기로 했지만(2026-08-08
# 사용자), 이건 "이 지역에선 지표 자체를 다르게 읽어야 한다"는 판정 정보다.
#
# 세종 근거(2026-08-08 역검증, 저점 3개 전수):
#   과거 가격 저점 직전 3년 공급이 적정의 5.7배(2015)·5.9배(2019)·2.2배(2023).
#   당시 세대수로 잣대를 다시 재도 10.7배·6.8배·2.1배 — 더 나빠진다. 도시가
#   공급으로 만들어져 세대가 공급을 따라 들어온 곳이라(2015년 8.2만 → 현재
#   16.6만 세대) '세대가 수요를 정한다'는 전제의 인과가 반대다.
#   대전과 통합하는 안도 실측 후 기각: 세종을 못 고치고(통합 저점 1.99배)
#   대전의 정확한 보정(0.90·0.93)만 망친다. 성장이 끝나가며 배율이 수렴 중
#   (5.9 → 2.2)이라 앞으로는 맞아갈 수 있다 — 그때 이 공시를 다시 판단할 것.
# 참고 2행(미분양·인허가) 안내문 — **정본은 여기 하나**다. 홈 index.html의
# TB_REFNOTE는 이 사전을 손으로 옮긴 거울이고, 어긋나면 테스트가 깨진다
# (test_refnote_copy_is_identical_on_home_and_zone). 홈은 정적 파일이라
# 생성기가 주입할 수 없어, 등급 JS 미러와 같은 방식으로 잠근다.
# 미분양 출처 기관(전수 리뷰 #21). 참고 행 안내(REFNOTE)와 '어떻게 계산했나'가 이 한 값을 쓴다 — 한 페이지가 같은 계열을
# '국토교통부'와 '한국부동산원'으로 달리 말했다. 주택 미분양 현황은 국토교통부가 작성하는 통계다(한국부동산원 R-ONE 은
# 배포 창구). 홈 TB_REFNOTE 거울(test_refnote_copy_is_identical_on_home_and_zone)과 홈 산출 방법도 이 기관명을 쓴다.
UN_SOURCE = '국토교통부'
# 리포트 머리 기준 줄의 출처 — 기준 줄은 '시점 기준 · 출처' 한 양식이다(2026-10-06 대표 결정, 전수리뷰 Z1 overflow: 머리는 '… 기준 · 분기마다
# 갱신'이라 출처가 없었다). 판정은 준공·착공 실적만으로 낸다. 갱신 주기는 바로 아래 첫 문단(summary_parts)이 말한다.
BASIS_SRC = '국토교통부 준공·착공 실적'
REFNOTE = {
    # 정의·이유는 sido_zones 정본(UNSOLD_NATURE·UNSOLD_RANK_WHY, 전수리뷰 Z2-6)
    'un': '미분양은 ' + SZ.UNSOLD_NATURE + '입니다(' + UN_SOURCE + ' 월간 집계). '
          + SZ.UNSOLD_RANK_WHY + ' 순위 계산에 다시 넣으면 이중계산이라, '
          '참고로만 보여줍니다.',
    # 2026-09-13 대표 결정: 인허가는 허수가 많아 참고로만 본다는 점을 분명히 한다.
    # 기간을 단정하지 않는다(2026-09-15): 사업 단위 인허가→입주 시차는 측정된 적이 없다.
    'pm': '인허가는 "짓겠다"고 허가받은 단계의 물량입니다. ' + SZ.PERMIT_NATURE + '아 참고로만 봅니다. '
          '월별 들쭉날쭉이 커서 최근 12개월 합으로 묶어 연간 적정물량과 견주고, 순위 계산에는 착공만 씁니다.',
}


def zone_js():
    """지역 리포트 전부가 공유하는 표 동작 스크립트 — /zone/zone.js로 나간다.

    예전엔 이 코드가 페이지마다 인라인으로 들어가 20벌 구워졌다(장당 +2.2KB,
    배포 44KB). 지역과 무관하게 완전히 같은 코드라 한 파일로 뺀다. 지역 페이지는
    이미 공유 app.css를 부르므로 '자기완결' 제약은 CSS에만 걸려 있었다.

    ⚠️ REFNOTE 문구가 이제 HTML이 아니라 이 파일에만 있다. 그래서 부르는 쪽은
    내용 해시를 단 URL을 쓴다(zone_js_src) — 캐시 갈림과 lastmod 갱신이 거기 걸려
    있으니 태그를 손으로 `/zone/zone.js`로 되돌리지 말 것.
    """
    return (
        '/* 지역 페이지 표 동작 — make_sido_pages.zone_js()가 생성한다. 직접 고치지 말 것. */\n'
        '(function(){\n'
        '/* 안내 문구는 make_sido_pages.REFNOTE 정본을 그대로 실어 손으로 옮기지 않는다. */\n'
        'var ZREFNOTE=' + json.dumps(REFNOTE, ensure_ascii=False) + ';\n'
        'document.querySelectorAll(".ztb tfoot tr.zref").forEach(function(tr){\n'
        'tr.addEventListener("click",function(){\n'
        'var p=document.getElementById("zrefnote");if(!p)return;\n'
        'var k=tr.getAttribute("data-ref");\n'
        'if(!p.hidden&&p.dataset.k===k){p.hidden=true;}\n'
        'else{p.dataset.k=k;p.textContent=ZREFNOTE[k]||"";p.hidden=false;\n'
        '/* 탭한 행이 화면 맨 밑이면 설명이 폴드 아래 열린다(모바일) —\n'
        '   nearest라 이미 보이면 안 움직인다. */\n'
        'p.scrollIntoView({block:"nearest"});}\n'
        'document.querySelectorAll(".ztb tfoot .rbtn").forEach(function(b){\n'
        'var own=b.parentNode.parentNode.getAttribute("data-ref");\n'
        'b.setAttribute("aria-expanded",'
        '(!p.hidden&&own===p.dataset.k)?"true":"false");});});});\n'
        '/* 시세 지도 주간·월간(zone_map, 2026-10-10) — 단추(data-zm)와 같은 값의 묶음(.zm)만 보인다. 지도가 상자보다 넓을 때만\n'
        '   \'옆으로 밀어 전체 보기\'를 켠다(홈 syncSwipe 와 같은 생각 — 숨은 묶음은 넓이가 0 이라 보일 때 다시 잰다). */\n'
        '/* 밀어 보는 분기표의 가장자리 흐림 — /weekly/ 와 같은 MW.CUE_JS(2026-10-31 디자인 리뷰 2차). */\n'
        + MW.CUE_JS + '\nvar CUES=[];document.querySelectorAll(".ztb-scroll").forEach(function(s){CUES.push(cueBox(s));});\n'
        '/* 표의 기본 화면을 맨 아래(미래 분기)로 — 공급을 보러 온 사람이 매번\n'
        '   28행을 내리게 하지 않는다(2026-08-11 사용자). 과거는 올리면 된다.\n'
        '   ⚠️ cueBox 가 상자를 .cue 로 감싼 **뒤**에 둔다 — 요소를 옮기면 scrollTop 이 0 으로 돌아가 데스크톱에서 2017~2020 행만\n'
        '   보였다(2026-11-07 디자인 검수 reports-0, 10-31 회귀). */\n'
        'document.querySelectorAll(".ztb-scroll").forEach(function(e){'
        'e.scrollTop=e.scrollHeight});\n'
        'function zmSwipe(){document.querySelectorAll(".zwk .mm-scroll").forEach(function(s){'
        'var p=s.parentNode,n=(p&&p.classList&&p.classList.contains("cue"))?p:s,c=n.nextElementSibling,h=c&&c.querySelector(".zm-swipe");'
        'if(h)h.hidden=!(s.scrollWidth>s.clientWidth+1);});CUES.forEach(function(f){f();});}\n'
        'document.querySelectorAll(".zm-seg button[data-zm]").forEach(function(b){'
        'b.addEventListener("click",function(){var k=b.getAttribute("data-zm");\n'
        'document.querySelectorAll(".zm-seg button[data-zm]").forEach(function(x){var on=x===b;'
        'x.classList.toggle("on",on);x.setAttribute("aria-pressed",on?"true":"false");});\n'
        'document.querySelectorAll(".zm[data-zm]").forEach(function(m){m.hidden=m.getAttribute("data-zm")!==k;});\n'
        'zmSwipe();});});\n'
        'zmSwipe();window.addEventListener("resize",zmSwipe);\n'
        '/* 이 지역 글 — 앞 POSTS_CAP 편만 보이고 나머지는 단추로 편다(make_sido_pages.POSTS_SLOT, 2026-11-07 디자인 검수 reports-3). */\n'
        'document.querySelectorAll(".zposts").forEach(function(sec){var g=sec.querySelector(".kgrid");'
        'if(!g||g.children.length<=' + str(POSTS_CAP) + ')return;var n=g.children.length;sec.classList.add("zp-cut");'
        'var b=document.createElement("button");b.type="button";b.className="zp-more";b.textContent="글 "+n+"편 모두 보기";'
        'b.addEventListener("click",function(){sec.classList.remove("zp-cut");b.remove();});'
        'g.parentNode.insertBefore(b,g.nextSibling);});\n'
        '/* 절 이동 줄(jump_nav) — 글 묶음이 있는 장에 \'글\' 칸을 끼우고, 지금 읽는 절에 aria-current 를 단다. 칸이 줄 밖이면 보이게 민다. */\n'
        'var J=document.querySelector(".zjump");if(J){var PS=document.querySelector(".zposts"),C0=J.querySelector("a[href=\'#calc\']");\n'
        'if(PS&&C0){PS.id="posts";C0.insertAdjacentHTML("afterend","<a href=\'#posts\'>글</a>");}\n'
        'var JA=[].slice.call(J.querySelectorAll("a")),JS=JA.map(function(a){return document.getElementById(a.getAttribute("href").slice(1));}),JK=-2,JT=0;\n'
        'var spy=function(){JT=0;var k=-1,y=J.getBoundingClientRect().bottom+24;JS.forEach(function(s,i){if(s&&s.getBoundingClientRect().top<=y)k=i;});\n'
        'if(k===JK)return;JK=k;JA.forEach(function(a,i){if(i===k)a.setAttribute("aria-current","true");else a.removeAttribute("aria-current");});\n'
        'var w=J.firstElementChild,c=JA[k];if(w&&c)w.scrollLeft=c.offsetLeft-w.clientWidth/2+c.offsetWidth/2;};\n'
        'window.addEventListener("scroll",function(){if(!JT)JT=setTimeout(spy,80);},{passive:true});window.addEventListener("resize",spy);spy();}\n'
        '})();\n')


def zone_js_src():
    """`/zone/zone.js?v=<내용 해시>` — 쿼리에 해시를 다는 이유가 둘이다.

    ① **lastmod가 따라 움직인다.** REFNOTE 문구가 이제 HTML엔 없어서, 문구만
       고치면 리포트가 모두 바이트 동일이 되고 keep_dates가 '안 바뀜'으로 판정한다.
       그러면 보이는 글이 바뀌었는데 dateModified·sitemap lastmod는 얼어붙는다
       (2026-08-15 리뷰). 해시를 태그에 실으면 HTML이 함께 바뀐다.
    ② **캐시가 알아서 갈린다.** sw.js 정적 자산은 cache-first라 옛 파일이 한 번
       더 나올 수 있는데, URL이 달라지면 캐시 미스라 새로 받는다. VERSION 상향에
       기대지 않아도 된다.
    """
    import hashlib
    return '/zone/zone.js?v=' + hashlib.sha1(
        zone_js().encode('utf-8')).hexdigest()[:8]


def unsold_warn(row):
    """판정과 미분양이 어긋날 때의 경고문 — **정본은 여기 하나**다.

    미분양은 순위 산식에 안 들어간다(결과값이라 이중계상). 다만 판정과
    어긋나면 그 사실을 숨기지 않는다 — 제주가 '매우 부족'인데 미분양이
    적정물량의 2.4배인 건 읽는 사람이 알아야 한다(2026-08-07).

    네이버 초안 생성기도 이걸 읽어 간다. 사본을 두면 사이트는 경고하는데
    블로그는 "가격을 밀어올리는 힘"이라고 쓰는 사고가 난다(2026-08-14).
    """
    return ('부족으로 나오지만 <b>미분양이 %s세대</b> 쌓여 있습니다'
            '(분기 적정물량의 %s). 지을 데가 없어서가 아니라 '
            '안 팔려서 안 짓는 것일 수 있습니다.'
            % (num(row['unsold']), umx(row['um'])))


def umx(v):
    """미분양 배수 표기 — 한 페이지 안에서 같은 값이 다르게 보이지 않게 한 곳에서만
    정한다(2026-08-12 리뷰: 같은 값이 카드 0.38배 / 표 0.4배로 갈렸다).
    1 미만은 소수 둘째 자리까지 — 0.01배(세종)를 '0.0배'로 뭉개면 0과 구별이 안 된다.
    1 이상은 첫째 자리로 충분하다(2.4배).
    분기는 원값이 아니라 **첫째 자리로 반올림한 표기**로 정한다 — 0.996을 원값(<1)으로
    가르면 '1.00배'가 되어 1.0의 '1.0배'와 자릿수가 갈린다(2026-08-13 리뷰 경계 케이스).
    그 갈림은 정본 SZ.um_times 하나다 — 판정의 미분양 경고(uwarn)도 같은 함수로 켠다(전수리뷰 Z1-6).
    """
    s = '%.1f' % v
    if SZ.um_times(v):
        return s + '배'
    # 1 미만은 퍼센트(2026-09-15 점검후속 ⑤: '분기 적정물량의 0.05배'는 읽기 어렵다)
    pct = rnd(v * 100)
    if pct < 1:
        return '1% 미만' if v > 0 else '0%'
    return '%d%%' % pct


def refbtn(label):
    """참고 행 라벨 — 진짜 <button>이라야 키보드로 도달·실행된다(2026-08-12 리뷰).
    tr에 tabindex를 얹는 방법도 있지만 Enter/Space 처리와 역할 안내를 직접 다시
    만들어야 해서, 브라우저가 이미 다 해주는 버튼을 쓴다. ⓘ는 aria-hidden —
    스크린리더에는 버튼이라는 사실 자체가 안내라 기호를 두 번 읽힐 필요가 없다."""
    return ('<button type="button" class="rbtn" aria-expanded="false" '
            'aria-controls="zrefnote">%s<i class="ri" aria-hidden="true">ⓘ</i>'
            '</button>' % label)


MODEL_LIMIT_NOTE = {
    '세종': '⚠ 세종은 2012년 출범한 계획도시로, 도시가 공급과 함께 커진 곳입니다. '
            '공급으로 사이클을 읽는 이 지표가 세종의 과거와는 잘 맞지 않았습니다 — '
            '가격이 바닥이던 시기에도 공급이 기준의 2~6배씩 들어와 있었습니다. '
            '세종의 판정은 참고로만 보세요.',
}


def _cut(x, H=None):
    """컷 값을 문장에 넣을 모양으로. 비율 문구(ratio_text)와 같은 단위('1년 적정물량의 N배', 2026-10-05 안 A′)로 쓴다."""
    return SZ.cut_mult(x, H)


def _euro(word):
    """받침에 맞는 조사 으로/로(ㄹ 받침은 '로'). 등급 이름을 정본에서 읽으므로 조사도 이름을 따라간다."""
    last = word[-1] if word else ''
    if not ('가' <= last <= '힣'):
        return '로'
    j = (ord(last) - 0xAC00) % 28
    return '으로' if j and j != 8 else '로'


def verdict_line(row, H):
    """리포트 머리의 판정 설명 — 그 지역의 비율과, 그 비율이 왜 그 등급인지.

    등급 규칙의 숫자는 SZ.GRADE_CUTS에서 가져온다. 컷을 옮기면 문장이 따라 바뀐다.
    계산법 공개가 핵심 가치라 '균형'이라는 말 뒤에 기준을 같이 적는다.
    """
    if row.get('grade') == SZ.NO_GRADE_KEY:      # 판정 보류 — 비율·규칙 문장 대신 보류 이유(정본 SZ.NO_GRADE, 2026-12-11)
        return SZ.NO_GRADE[row['z']]
    c = SZ.GRADE_CUTS
    L = SZ.GRADE_LABS          # 등급 이름은 정본에서 읽는다(전수 리뷰 #115 — 규칙 문장 속 세 번째 손 사본)
    rule = {
        'g4': '%s 이상이라 %s%s 분류합니다' % (_cut(c[0], H), L['g4'], _euro(L['g4'])),
        'g3': '%s 이상이라 %s%s 분류합니다' % (_cut(c[1], H), L['g3'], _euro(L['g3'])),
        'g2': '%s 이상이라 %s%s 분류합니다' % (_cut(c[2], H), L['g2'], _euro(L['g2'])),
        'g1': '%s에 못 미쳐 %s%s 분류합니다' % (_cut(c[2], H), L['g1'], _euro(L['g1'])),
        'g0': '모자라는 몫이 없어 %s%s 분류합니다' % (L['g0'], _euro(L['g0'])),
    }[row['grade']]
    # 지난 창 재고의 부호로 문장 갈래를 고른다 — '숫자로 보면'의 식(formula_text)과 같은 정수·같은 갈래(B2·TRUST-2).
    inow = rnd(row['inow']) if 'inow' in row else None
    return '%s. %s.' % (SZ.ratio_text(row['ratio'], H, full=True, inow=inow), rule)


def split_block(sp):
    """리포트 머리의 세 줄 블록(2026-09-13 대표 결정 A안·인허가 참고·추정 표기).

    문구는 sido_zones.split_text()가 만들어 결과 행에 구워 싣는다. 여기서는 형태만
    입힌다. 세 번째 줄(인허가)은 앞 두 줄(실적·착공 기반)과 **같은 무게로 두지 않는다**
    — 참고 칩·옅은 글씨·허수 안내를 한 덩어리로 붙인다. 적정물량에 못 미쳐도 경보 색을
    쓰지 않고 참고 신호 안에서만 강조한다. 인허가를 경보처럼 보여주면 '참고로만'이라는
    결정과 부딪친다(8/11에 넣었던 빨간 창 너머 경고 박스를 여기로 흡수했다).
    """
    if not sp:
        return ''
    out = ['<div class="zsplit">']
    for lab, txt in sp['rows']:
        if txt:
            out.append('<p class="zs-row"><b>%s</b><span>%s</span></p>' % (esc(lab), esc(txt)))
    out.append('</div>')
    return ''.join(out)


def split_ref_block(sp):
    """3년 너머(인허가 참고)·적정물량 추정 표기 — 해마다 입주 막대 **아래** 접는 칸(2026-10-30 디자인 리뷰: 375px 첫 화면에서
    판정 막대보다 참고 줄·허수 안내·추정 주석이 먼저 보였다. 설명은 콘텐츠 아래). 접은 칸의 제목에 무엇이 들었는지 적어
    두므로 참고값이 사라지지는 않는다. 막대의 '3년 너머' 칸(회색)이 같은 값을 그림으로 보인다."""
    if not sp or not (sp.get('ref') or sp.get('est_note')):
        return ''
    out, heads = [], []
    if sp.get('ref'):
        lab, txt, dec, thin = sp['ref']
        heads.append(lab)
        body = esc(txt)
        if thin:
            body += ' <strong>적정물량에 못 미칩니다.</strong>'
        if dec:
            body += '<small>%s</small>' % esc(dec)
        out.append('<p class="zs-row zs-ref%s"><b><em class="zchip">참고</em>%s</b><span>%s</span></p>'
                   % (' zs-thin' if thin else '', esc(lab), body))
        out.append('<p class="zs-note">%s</p>' % esc(sp['ref_note']))
    if sp.get('est_note'):
        heads.append('적정물량 추정')
        out.append('<p class="zs-est"><em class="zchip">추정</em>%s</p>' % esc(sp['est_note']))
    return ('<details class="zmore"><summary>참고 · %s</summary><div class="zsplit">%s</div></details>'
            % (esc('·'.join(heads)), ''.join(out)))


# 시도 안의 편차는 이 지표로 볼 수 없다(2026-09-13 PM 요청 ④ 조사 결론).
# 국토부 공급 실적표 6종(준공·착공·인허가의 유형별·부문별·지역별)이 모두 시도까지만
# 나누고, 시군구로 받던 건축HUB 경로는 2026-08-06에 폐기했다(착공일이 준공 뒤에야
# 채워지고 준공예정이 착공 기준의 1.29~1.68배로 부풀어 있었다). 시군구 적정물량도
# 원천이 없어 인구로 나누면 안분이 된다. 그래서 편차가 있다는 사실만 적는다.
# 세종은 시·군·구가 없는 단일 행정구역이라 이 문장이 사실이 아니어서 뺀다.
INNER_SPREAD_NOTE = ('시도 전체를 합친 값입니다. 같은 시도 안에서도 시·군·구마다 '
                     '공급 사정이 크게 다를 수 있습니다.')
NO_INNER_UNITS = ('세종',)

# 합쳐진 판정 단위. 옛 이름 → 통합 이름. 옛 URL 안내 페이지가 쓴다.
# ⚠️ 통합 리포트·월간·사이클·FAQ 본문에는 병합 설명을 두지 않는다. 전남광주를 한 곳으로
# 보는 건 당연해 따로 알릴 일이 아니다(2026-09-15 사용자 결정, test_no_merge_explainer).
MERGED_INTO = {'광주': '전남광주', '전남': '전남광주'}


DATE_RE = re.compile(r'\d{4}-\d{2}-\d{2}')
# 리포트 머리의 '페이지 수정 2026년 11월 6일'(읽는 꼴 — 2026-11-07 디자인 검수 reports-8)도 keep_dates 가 가린다. 이 자리만 가린다 —
# 본문의 다른 '…년 …월 …일'이 바뀌면 내용이 바뀐 것이다.
PAGE_DAY_RE = re.compile(r'(?<=페이지 수정 )\d{4}년 \d{1,2}월 \d{1,2}일')


# 뒤 단계(make_content_pages)가 채우는 표식 구간 — 정본은 site_nav.LATE_SLOTS. 견줄 때만 비운다(파일은 그대로 둔다).
_LATE_SLOT_RES = tuple((a, b, re.compile(re.escape(a) + r'.*?' + re.escape(b), re.S)) for a, b in N.LATE_SLOTS)


def _mask_slots(html):
    for a, b, rx in _LATE_SLOT_RES:
        html = rx.sub(lambda m, a=a, b=b: a + b, html)
    return html


def _mask_dates(html):
    return PAGE_DAY_RE.sub('@', DATE_RE.sub('@', _mask_slots(html)))


# 주소에 내용 해시가 붙는 공용 조각 — 해시만 바뀐 것은 그 페이지의 내용이 바뀐 것이 아니다.
# 글 공유 카드 주소·공유 링크 회차도 같다(카드가 새로 생기거나 판이 바뀐 것이지 글이 바뀐 것이 아니다, 2026-12-25).
ASSET_RE = re.compile(r'/(find\.js|desk\.css)\?v=\w+|(/share/)(?:post|section)-[\w.-]+\.png\?v=[\w-]+|(utm_campaign=post_)\w+')


def _swap_assets(old_html, new_html):
    """옛 페이지의 공용 조각 주소만 새 판 것으로(그 밖은 옛 글자 그대로) — find.js 한 글자를 고친 날 리포트·지표 23쪽의
    dateModified·'페이지 수정'·sitemap lastmod 가 모두 그날로 올랐다(2026-12-01 리뷰)."""
    now = {m.group(m.lastindex): m.group(0) for m in ASSET_RE.finditer(new_html)}
    return ASSET_RE.sub(lambda m: now.get(m.group(m.lastindex), m.group(0)), old_html)


def read_old(path):
    try:
        return io.open(path, encoding='utf-8').read()
    except IOError:
        return None


def ld_date(html, key='dateModified'):
    """페이지 JSON-LD 의 datePublished·dateModified 값('YYYY-MM-DD'). 없으면 None.

    keep_dates(시도 리포트·허브·/monthly/ 가 날짜를 굽고 물려받는 규칙)와 /feed.xml(make_feed — 새 판의 발행일을 그
    페이지의 dateModified 에서 읽는다)이 **같은 눈**으로 읽는다(홈 마케팅 검수 D1 검토 B1).
    """
    m = re.search(r'"%s":\s*"(\d{4}-\d{2}-\d{2})"' % key, html or '')
    return m.group(1) if m else None


def keep_dates(new_html, old_html, today):
    """내용이 같고 날짜만 다르면 **옛 페이지를 그대로** 돌려준다.

    ⚠️ 이게 없으면 데이터가 안 바뀐 날에도 리포트·허브 전부와 sitemap의 lastmod가 날짜만
    달라진 채 매일 커밋된다(옛 make_zone_pages가 같은 이유로 갖고 있던 장치인데
    2026-08-06 재편 때 빠뜨렸다). 검색엔진에도 '매일 전부 갱신'이라는 틀린 신호가
    간다. 날짜(YYYY-MM-DD 와 머리의 '페이지 수정 …일')만 가려내고 비교한다.

    ⚠️ 뒤 단계가 채우는 표식 구간(site_nav.LATE_SLOTS — '이 지역 글', /moveins/ 도시 글 칸)도 양쪽에서 비우고
    견준다. 새 판은 늘 빈 쌍이고 옛 판은 채워진 구간이라, 안 가리면 데이터가 그대로인 날에도 전부 '바뀜'이 되어
    이 장치가 통째로 꺼진다(2026-11-13 전수 리뷰 — 시도 리포트 전부와 /moveins/ 가 날짜만 바뀐 채 매일 커밋됐다).
    같다고 본 날은 옛 판(채워진 구간 그대로)을 돌려주고, 그 구간은 뒤 단계가 다시 맞춘다. 그래서 글 목록만 바뀐
    날은 dateModified 가 움직이지 않는다 — 이 날짜는 리포트 본문(데이터)이 바뀐 날이다.

    돌려주는 값: (채택할 HTML, 그 페이지의 lastmod, 내용이 실제로 바뀌었나)

    ⚠️ 세 번째 값이 필요하다. lastmod == today로 '바뀌었나'를 판정하면, 옛 날짜가
    마침 오늘일 때(같은 날 두 번 생성) 안 바뀐 페이지도 바뀐 것으로 센다.
    """
    if not old_html:
        return new_html, today, True
    old_html = _swap_assets(old_html, new_html)
    if _mask_dates(new_html) == _mask_dates(old_html):
        return old_html, (ld_date(old_html) or today), False
    # ⚠️ 내용이 바뀌어도 **최초 발행일은 물려받는다**. 안 그러면 갱신 회차마다
    # datePublished가 오늘로 다시 찍혀, 8월에 색인된 페이지가 9월에 '어제 처음
    # 발행됨, 수정 이력 없음'이라고 선언한다(2026-08-07 감사).
    pub = ld_date(old_html, 'datePublished')
    if pub:
        new_html = new_html.replace('"datePublished": "%s"' % today,
                                    '"datePublished": "%s"' % pub, 1)
    return new_html, today, True


def esc(s):
    return (str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;'))


def rnd(v):
    """JS Math.round와 같은 half-up. 파이썬 기본 round()는 은행가 반올림이라
    비율이 정확히 x.5인 칸에서 홈(Math.round)과 1%p 어긋났다 — 1,000칸 중 7칸
    (부산 25Q2 88.5%: zone 88% vs 홈 89%, 2026-08-08 감사)."""
    return int(math.floor(float(v) + 0.5))


def num(v):
    return format(rnd(v), ',')


def pct1(v):
    """가격 변동률 표기. 홈의 tbPv와 같은 규칙 — **반올림 결과로 부호를 정한다**.
    '%+.1f'는 -0.04를 '-0.0%'로 만드는데, 0.0인데 부호만 붙은 값은 '변동 없음'이 아니라
    오류처럼 읽힌다. 홈만 고쳐 놔서 zone 20장에 136칸이 남아 있었다(2026-08-08 감사).
    파이썬 round()는 은행가 반올림이라 0.15가 홈(+0.2%)과 갈리므로 rnd()를 쓴다."""
    r = shown1(v)
    return ('%+.1f%%' % r) if r != 0 else '0.0%'


def shown1(v):
    """가격 변동률의 **표시값**(소수 첫째 자리, half-up). 칸의 글자(pct1)와 칸의 색(tint)이 같은 값을 본다.

    예전엔 색만 원값으로 칠해, 글자는 '0.0%' 인데 바탕이 빨강·파랑인 칸이 리포트 19장에 127칸 있었다(원값 0.03 → 글자 0.0,
    색은 최소 알파). 홈 표는 split_data 가 소수 첫째 자리로 실은 값으로 칠해 같은 칸이 무색이다(2026-11-13 전수 리뷰).
    """
    return rnd(v * 10) / 10.0


def disp_tot(row, H):
    """화면에 찍는 누적 순부족. ADV의 tot는 반올림 전 값들로 계산돼서, 카드에 찍은
    정수 셋(적정·공급·재고)으로 검산하면 1~2세대가 남는다. 허브 목록과 상세 카드가
    **같은 정수**를 쓰도록 여기서 한 번만 만든다(2026-08-08 감사에서 4곳이 갈렸다)."""
    if 'dtot' in row:
        return row['dtot']
    return rnd(row['ref']) * H - rnd(row['fut']) - rnd(row['inow'])


def signed(v):
    """부족은 −, 과잉은 + 로 보여준다(홈 표기와 같은 부호 규칙)."""
    d = -v
    return ('−' if d < 0 else '+') + num(abs(d))


def load():
    adv, stats = AIO.load(os.path.join(ROOT, 'data.js'))
    # 판정 화면 문구(ctxt 등)는 지금의 정본 함수로 다시 굽는다 — data.js 의 문구는 다음 배치까지 옛말일 수 있다
    # (sido_zones.refresh_texts, 홈 data-core 도 split_data 가 같은 함수로 굽는다).
    if (adv.get('sido') or {}).get('zones'):
        SZ.refresh_texts(adv['sido'])
    return adv, stats


def price_quarters(adv):
    """{분기 인덱스: {지역: [매매, 전세, 월세]}} — 월별 변동률을 분기로 합친다(정본 sido_zones.price_periods).

    ⚠️ 석 달이 다 찬 항목만 합을 낸다 — 달이 모자라면 None('–'), 세 항목이 다 없으면 지역 키가 없다. 예전엔 값이 있는 달만
    더해 전남광주 2025Q2(6월 결측)가 4·5월 두 달 합으로 찍히고 색이 칠해졌다(전수 리뷰 #15). 홈 표는 split_data 가 같은
    함수로 실어 준 합을 읽는다(#110).
    """
    out = {}
    for key, regs in SZ.price_periods(adv.get('monthly') or {}, 'q').items():
        out[SZ.qidx(int(key[:4]), int(key[5:]))] = regs
    return out


def series(stats, z, calc):
    """지역 하나의 분기별 공급 — (분기 인덱스, 값, 미래 여부) 목록."""
    L = SZ.qidx(int(calc['L'][:4]), int(calc['L'][5:]))
    dn = SZ.quarterly(stats, '준공', z)
    st = SZ.quarterly(stats, '착공', z)
    rows = []
    for i in range(TABLE_FROM, L + calc['H'] + 1):
        if i <= L:
            rows.append((i, dn.get(i, 0), False))
        else:
            # ⚠️ 여기서 반올림하지 않는다. 홈(index.html)은 raw에서 세대수와 %를
            # 각각 반올림하는데, 여기서 먼저 굳히면 경남 27Q2가 1349.822 → 1350 →
            # 22.5% → 23%가 되어 홈의 22%와 갈린다(2026-08-08 감사, 1,000칸 중 1칸).
            rows.append((i, st.get(i - calc['lead'], 0) * calc['conv'], True))
    return rows


def _today():
    """페이지 JSON-LD·sitemap·홈 도장에 찍는 오늘(KST).

    러너는 TZ=UTC 라 date.today() 는 00~09시 KST 에 전날을 준다. /cycle/ 은 KST 를 찍어 한 배치 커밋 안에서
    날짜가 하루 갈렸다(2026-09-26 데이터 감사). head() 와 main() 이 **같은 함수**를 불러야 keep_dates 의
    datePublished 치환('"datePublished": 오늘')이 맞물린다.
    """
    return KST.today_iso()


def head(z, desc, title, url=None, crumb=None, desk='report'):
    """⚠️ url을 안 넘기면 z를 지역명으로 보고 /zone/{z}/ 를 만든다. 허브처럼
    z 자리에 제목을 넘기는 곳은 반드시 url을 주어야 한다 — 안 그러면 canonical·
    og:url·JSON-LD가 존재하지 않는 /zone/시도별%20공급/ 을 가리킨다(2026-08-07 감사)."""
    u = url or (SITE + '/zone/' + urllib.parse.quote(z) + '/')
    today = _today()
    ld = [
        {"@context": "https://schema.org", "@type": "Article", "headline": title,
         "description": desc,
         "datePublished": today,
         "dateModified": today,
         "author": {"@type": "Organization", "name": "아공맵"},
         "publisher": {"@type": "Organization", "name": "아공맵"},
         "mainEntityOfPage": u},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "아공맵", "item": SITE + "/"},
            {"@type": "ListItem", "position": 2, "name": "시도 공급 분석", "item": SITE + "/zone/"}]
            + ([] if crumb is False else
               [{"@type": "ListItem", "position": 3, "name": SZ.disp(z), "item": u}])},
    ]
    # 글의 주제 장소(about)는 판정 단위일 때만 싣는다 — 허브는 z 자리에 제목('시도별 공급')을 넘겨, 없는 장소가 구조화 데이터에
    # 실렸다(전수리뷰 Z1-12). 이름은 화면 이름(백로그 46).
    if z in SZ.ORDER:
        ld[0]["about"] = {"@type": "Place", "name": SZ.disp(z)}
    # 허브(crumb=False)는 글이 아니라 리포트 목록이다 — CollectionPage(2026-11-12 SEO 점검).
    if crumb is False:
        ld[0]["@type"] = "CollectionPage"
        ld[0]["url"] = ld[0].pop("mainEntityOfPage")
    return '''<!DOCTYPE html>
<html lang="ko">
<head>
<!-- charset은 <head> 첫 줄이어야 한다. 인코딩 프리스캔이 문서 앞 1024바이트만
     보는데, 아래 한글 주석이 앞에 끼면 선언이 그 밖으로 밀려 헤더를 안 주는
     환경(file://·단순 정적 서버)에서 한글이 통째로 깨진다(2026-08-15 리뷰). -->
<meta charset="UTF-8">
<!-- 기기 단위 GA 제외: ?ga_off=1 로 한 번 들어온 기기는 이후 전송하지 않는다
     (되돌리기 ?ga_off=0). 개발자 본인 트래픽이 Direct 세션의 절반을 차지해
     블로그 유입 측정이 불가능했다. GA 콘솔의 IP 제외는 데스크톱만 커버되고
     모바일 데이터는 CGNAT이라 불가능해서 기기 쪽에 스위치를 둔다.
     ⚠️ gtag 로더보다 반드시 먼저 실행돼야 한다 — 뒤에 두면 안 먹는다. -->
<script>
try{var _p=new URLSearchParams(location.search);
if(_p.has('ga_off')){if(_p.get('ga_off')==='0')localStorage.removeItem('ga_off');
else localStorage.setItem('ga_off','1');}
if(localStorage.getItem('ga_off'))window['ga-disable-%(ga)s']=true;
}catch(e){}
</script>
%(ga_int)s
<script async src="https://www.googletagmanager.com/gtag/js?id=%(ga)s"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());%(ga_cfg)s</script>
<meta name="viewport" content="width=device-width, initial-scale=1.0">
%(robots)s
<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.css" media="print" onload="this.media='all'">
<noscript><link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.css"></noscript>
<!-- 표 동작(기본 스크롤·참고 행 토글). head에서 부르는 이유는 발견 시점을 앞당겨
     defer 대기창을 줄이기 위해서다 — 본문 끝에 두면 문서를 거의 다 읽은 뒤에야
     받기 시작해, 느린 회선에서 표가 위에 그려졌다 아래로 튀는 구간이 생긴다
     (2026-08-15 리뷰). defer라 실행은 파싱 완료 후이므로 마크업 전제는 그대로다. -->
<script src="%(zjs)s" defer></script>
<title>%(title)s | 아공맵</title>
<meta name="description" content="%(desc)s">
<link rel="canonical" href="%(url)s">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="icon" type="image/png" href="/app_icon.png">
<meta name="theme-color" content="%(theme)s">
<meta property="og:type" content="article">
<meta property="og:title" content="%(title)s">
<meta property="og:description" content="%(desc)s">
<meta property="og:url" content="%(url)s">
<meta property="og:image" content="%(ogimg)s">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">%(ld)s</script>
<link rel="stylesheet" href="/app.css">
%(desk_link)s
</head>
%(desk_body)s
<a class="skip" href="#main">본문으로 건너뛰기</a>
''' % {'ga': GA, 'theme': N.THEME_COLOR, 'ga_int': GT.INTERNAL_SCRIPT, 'ga_cfg': GT.config_call(), 'zjs': zone_js_src(), 'robots': RM.TAG,
       # 데스크톱 틀(desk.css): 리포트는 왼쪽 판정 요약·오른쪽 표, 허브는 글 단 그대로(site_nav.DESK_KINDS)
       'desk_link': N.desk_link(), 'desk_body': N.desk_body(desk),
       'title': esc(title), 'desc': esc(desc), 'url': u, 'site': SITE,
       'ogimg': zone_card(z),
       'ld': json.dumps(ld, ensure_ascii=False)}


def zone_card(z):
    """지역 카드(make_zone_cards.py 산출물 — 사람이 돌린다)의 og:image 주소. 없으면 브랜드 카드로 떨어진다 — 카드를 아직 안 구웠거나
    지역이 새로 생긴 회차에도 미리보기가 깨지지 않게.

    주소에 카드 **내용 해시**를 ?v= 로 붙인다(전수리뷰 Z1-5 — /weekly/·/monthly/ 카드의 ?v= 와 같은 까닭). 카카오톡·네이버는 미리보기
    그림을 주소 단위로 오래 보관해, 같은 주소에 다시 구운 카드(화면 이름 '광주·전남'·정본 용어 '적정물량')가 이미 퍼진 미리보기에
    닿지 않았다. 카드가 바뀌면 리포트 HTML 도 바뀌어 dateModified·sitemap lastmod 가 따라온다(keep_dates). GitHub Pages 는 쿼리를 무시한다.
    """
    p = os.path.join(ROOT, 'share', 'zone-%s.png' % z)
    if not os.path.exists(p):
        return SITE + '/og-brand.png'
    import hashlib
    with open(p, 'rb') as f:
        v = hashlib.sha1(f.read()).hexdigest()[:8]
    return SITE + '/share/zone-' + urllib.parse.quote(z) + '.png?v=' + v


def share_section(z):
    """지역 공유. 지역 단톡방이 이 리포트의 자연 유통 경로라 공유를 한 번의 탭으로
    만든다. 카카오 SDK는 싣지 않는다 — 지역 페이지는 SEO 랜딩이라 가벼워야 하고,
    Web Share API를 쓰면 모바일에서 카톡 포함 네이티브 시트가 열려 결과가 같으면서
    스크립트가 0바이트다. 링크만 건너가면 카톡이 og:image(share/zone-<지역>.png)를
    읽어 지역명 카드를 띄운다. 데스크톱은 클립보드로 폴백한다."""
    e = esc(SZ.disp(z))
    return (
        '<section class="zshare"><div class="wrap">'
        '<p class="zsub" style="text-align:center;margin-bottom:10px">'
        '이 지역에 관심 있는 사람에게 보내보세요</p>'
        '<button class="zshare-btn" onclick="shareZone()">'
        '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true">'
        '<path fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round" d="M4 12v7a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-7M12 3v13M8 7l4-4 4 4"/>'
        '</svg>%s 리포트 공유하기</button>'
        '</div></section>'
        '<style>.zshare{padding:4px 0 26px}'
        '.zshare-btn{display:flex;align-items:center;justify-content:center;gap:8px;'
        'width:100%%;max-width:400px;margin:0 auto;background:#fff;color:var(--ink);'
        'border:1.5px solid var(--ink);border-radius:3px;cursor:pointer;font-family:inherit;'
        'font-size:15px;font-weight:600;padding:13px 20px}</style>'
        '<script>function shareZone(){'
        'var nm=%s,rk=%s;'
        'var u=location.origin+location.pathname+'
        '"?utm_source=zone_share&utm_medium=viral&utm_campaign=zone";'
        'var t=nm+" 아파트 공급 분석 — 아공맵";'
        'var x=nm+"의 적정물량과 앞으로 들어올 집, 국가 통계로 확인해보세요.";'
        'try{gtag("event","share",{content_type:"zone",'
        'method:navigator.share?"web_share":"copy",region:rk});}catch(e){}'
        'if(navigator.share){navigator.share({title:t,text:x,url:u}).catch(function(){});return;}'
        'var b=document.querySelector(".zshare-btn");'
        'function done(m){if(!b)return;if(b._o==null)b._o=b.innerHTML;b.textContent=m;'
        'clearTimeout(b._t);b._t=setTimeout(function(){b.innerHTML=b._o;},2000);}'
        'if(navigator.clipboard&&navigator.clipboard.writeText){'
        'navigator.clipboard.writeText(t+"\\n"+u).then(function(){done("링크가 복사됐어요");})'
        '.catch(function(){done("복사 실패 — 주소창을 복사하세요");});}'
        'else{done("복사 실패 — 주소창을 복사하세요");}}</script>'
        % (e, json.dumps(SZ.disp(z), ensure_ascii=False), json.dumps(z, ensure_ascii=False)))


# 그 지역을 다룬 콘텐츠 글 묶음이 들어오는 자리(백로그 50). 이 생성기는 **빈 표식만** 굽고, 안쪽은
# make_content_pages 가 원고의 region 을 읽어 채운다 — 홈 '최근 리포트' 와 같은 방식이다. 두 생성기의
# 순서에 기대지 않으려고 이렇게 나눴다(시도 페이지가 먼저 구워져도 다음 단계에서 채워진다).
# 자리는 '숫자로 보면' 바로 뒤다(2026-11-07 디자인 검수 reports-3 — 맨 끝 '다른 지역' 칸 18장 뒤라 경기는 375px 에서 8,300px 아래였다).
# 글이 POSTS_CAP 편을 넘으면 zone.js 가 앞 POSTS_CAP 편만 보이고 '글 N편 모두 보기' 단추를 단다(스크립트 없이는 모두 보인다).
POSTS_SLOT = ''.join(N.SLOT_ZONE_POSTS)
POSTS_CAP = 4
ZONE_SRC = '국토교통부 주택건설실적(준공·착공) · 한국부동산원 「전국주택가격동향조사」 월간 아파트'


def _foot(ai):
    return '''</main>
''' + N.site_footer(ZONE_SRC, ai=ai) + '''

''' + N.bottomnav('zone') + '''
</body>
</html>
'''


# 시도 리포트는 판정·해석 문장이 있어 푸터에 AI 작성 고지를 싣고(site_nav.AI_NOTICE, 2026-11-18 대표 결정), 허브는 목록이라 싣지 않는다.
FOOT = _foot(False)
FOOT_REPORT = _foot(True)


def tint(v, scale):
    """홈 표와 같은 색 규칙(home-app.js tintA) — 0.00일 때만 무색, 아니면 최소 0.13은 물든다. 최대 알파 0.78: 0.8 에서는 가장 진한
    빨강 칸 위 먹색 글자가 4.40:1 이었다(2026-11-12 접근성 점검)."""
    if v is None or v == 0:
        return 'transparent'
    a = (0.13 + 0.87 * min(1.0, abs(v) / float(scale))) * 0.78
    return ('rgba(198,58,48,%.3f)' if v > 0 else 'rgba(38,110,180,%.3f)') % a


def _write_merged_stub(path, old, new):
    """통합으로 사라진 지역의 옛 주소에 남기는 안내 페이지.

    GitHub Pages는 301을 못 주므로 canonical + meta refresh로 대신한다.
    ⚠️ noindex를 걸지 않는다 — 검색엔진이 canonical을 읽고 새 주소로 옮겨야
    하는데, noindex면 그 신호를 보기 전에 색인에서 빼버린다.
    """
    url = SITE + '/zone/' + urllib.parse.quote(new) + '/'
    nd = SZ.disp(new)   # 화면 이름 정본(백로그 46) — 주소는 키 그대로
    # 원천이 무엇을 했는지는 사실대로 쓴다 — 원천(국토교통부·KOSIS) 표의 통합 단위 이름은 '전남광주'라, '광주·전남 하나로 발표'라 쓰면
    # 원천 표에 없는 이름을 원천의 말처럼 내세운다(전수리뷰 Z1-9). 키를 화면에 내지 않고 '광주와 전남의 … 한 단위로 묶어'로 쓴다.
    # 묶인 지역은 MERGED_INTO 에서 모은다(손 목록 금지).
    parts = [o for o, n in MERGED_INTO.items() if n == new]
    both = ('·'.join(parts[:-1]) + _wa(parts[-2]) + ' ' + parts[-1]) if len(parts) > 1 else new
    h = ('<!doctype html><html lang="ko"><head><meta charset="utf-8">'
         '<meta name="viewport" content="width=device-width,initial-scale=1">'
         + RM.TAG +   # 검색 로봇 메타 정본(D2) — 통합 안내도 큰 미리보기 조건을 같이 싣는다
         '<title>%s 아파트 공급 분석 — %s%s 통합 | 아공맵</title>'
         '<link rel="canonical" href="%s">'
         '<meta http-equiv="refresh" content="3;url=%s">'
         '<meta name="description" content="%s의 공급 통계는 %s 페이지에서 볼 수 있습니다.">'
         '<link rel="icon" type="image/svg+xml" href="/favicon.svg">'   # 없으면 /favicon.ico 404
         '<link rel="stylesheet" href="/app.css"></head><body>'
         '<main class="wrap" style="max-width:640px;margin:12vh auto;text-align:center">'
         '<h1 style="font-size:20px">%s %s%s 합쳐졌습니다</h1>'
         '<p style="line-height:1.7;color:var(--muted)">국토교통부가 2026년 7월분부터 '
         '<b>%s</b>의 공급 통계를 한 단위로 묶어 발표하기 시작했습니다. 시군구 단위 자료가 없어 '
         '두 지역을 따로 계산할 수 없게 되어, 아공맵도 판정 단위를 합쳤습니다.</p>'
         '<p style="margin-top:22px"><a href="%s" style="display:inline-block;'
         'background:var(--ink);color:var(--paper);padding:12px 22px;border-radius:3px;'
         'text-decoration:none">%s 공급 분석 보기</a></p>'
         '<p style="font-size:12px;color:var(--muted);margin-top:18px">3초 뒤 자동으로 이동합니다.</p>'
         '</main></body></html>') % (old, nd, _euro(nd), url, url, old, nd, old + _topic(old), nd, _euro(nd), both, url, nd)
    io.open(os.path.join(path, 'index.html'), 'w', encoding='utf-8',
            newline='\n').write(h)


def _topic(word):
    """받침에 맞는 보조사 은/는. '%s는'으로 고정해 두었더니 통합 안내 페이지가
    '전남는 전남광주로 합쳐졌습니다'로 나갔다(2026-09-15 디자인 검수)."""
    last = word[-1]
    if not ('가' <= last <= '힣'):
        return '는'
    return '은' if (ord(last) - 0xAC00) % 28 else '는'


def _wa(word):
    """받침에 맞는 접속 조사 와/과(_topic 과 같은 판정) — '광주와 전남'. 한글로 안 끝나면 '와'."""
    last = word[-1] if word else ''
    if not ('가' <= last <= '힣'):
        return '와'
    return '과' if (ord(last) - 0xAC00) % 28 else '와'


def _iga(word):
    """받침에 맞는 주격 조사 이/가(_topic 과 같은 판정). 한글로 안 끝나면 '가'."""
    last = word[-1] if word else ''
    if not ('가' <= last <= '힣'):
        return '가'
    return '이' if (ord(last) - 0xAC00) % 28 else '가'


# ── <main> 첫 문단(D3) ────────────────────────────────────────────────────────────────────────
def summary_parts(z, row, calc, lab):
    """meta description 과 <main> 첫 숫자 문단이 **같이** 쓰는 조각 [(글, 굵게 1|0)] — 홈 마케팅 검수 D3·SEO-4.

    네이버 스니펫은 <main> 첫 구역에서 나오는데, 예전 첫 구역은 '숫자로 보면'이라는 칸 제목뿐이라 색인된 리포트 대부분이
    '숫자로 보면 ; 누적 순부족 ; …'처럼 숫자 없이 보였다. 설명 메타(head)와 이 문단이 한 목록에서 나오므로 둘의 세대수가
    갈릴 수 없다(test_zone_weekly 가 19장 전부 대조). 헤더의 판정 문장(verdict_line)은 그대로 둔다.
    ⚠️ 주간 갱신처럼 쓰지 않는다. 배치는 매일 돌지만 판정은 분기 실적으로 정해져 분기마다 바뀐다(2026-09-15 점검후속 ④).
    """
    d_tot = disp_tot(row, calc['H'])
    # 판정(등급 이름)을 먼저 말하고 세대수 문구를 잇는다 — ctxt 가 괄호로 끝나서('…부족(1년 적정물량의 4.2배)') 예전처럼 그 뒤에
    # '(매우 부족)'을 붙이면 괄호가 겹쳤다(2026-10-05). 판정 보류 지역은 쌓인 부족 세대수(ctxt)를 말하지 않는다 — 첫 문단·설명 메타가
    # '판정 보류'와 '24,967세대 부족'을 나란히 말하면 보류한 판정을 숫자로 다시 하는 셈이다(2026-12-11).
    if row.get('grade') == SZ.NO_GRADE_KEY:
        lead = [('%s 아파트 공급은 판정을 보류합니다' % SZ.disp(z), 0)]
    else:
        lead = [('%s 아파트 공급 판정은 %s입니다. ' % (SZ.disp(z), lab), 0), (row.get('ctxt') or signed(d_tot), 1)]
    return lead + [
            ('. 앞으로 %.0f년 착공 기준 공급 ' % (calc['H'] / 4.0), 0), ('%s세대' % num(rnd(row['fut'])), 1),
            (', 분기 적정물량 ', 0), ('%s세대' % num(rnd(row['ref'])), 1),
            ('. %s 기준, 국토교통부 준공·착공 실적으로 분기마다 갱신.' % (calc.get('Ltxt') or calc['L']), 0)]


def summary_text(parts):
    """조각 → 설명 메타 문장(태그 없음)."""
    return ''.join(t for t, _ in parts)


def summary_html(parts):
    """조각 → <main> 첫 문단. 글자는 summary_text 와 같고 숫자 조각만 굵게."""
    return ('<section class="zsum"><div class="wrap"><p>%s</p></div></section>'
            % ''.join(('<b>%s</b>' if b else '%s') % esc(t) for t, b in parts))


# ── 시군구 주간 표(D4) ────────────────────────────────────────────────────────────────────────
# 19장이 표를 뺀 본문을 크게 공유하고 있어(요청서 D4 — 5-gram Jaccard 0.69~0.88) 매주 바뀌는 그 지역만의 본문을 늘린다.
# 숫자는 weekly_moves 가 낸다: 순서 = sgg_ranks(홈 TOP 10·/weekly/ 표와 같은 규칙), 방향·연속 = direction·streak(발표 표기
# 반올림 뒤 셈 — 블로그 초안 표지와 같은 함수), 12주 누적 = cum_window·cum_change. 반올림 표기는 MW.pv2(사이트 pv2r).
# 집계 3장(전국·수도권·지방)은 많이 오른 곳·많이 내린 곳 AGG_TOP 곳씩만 싣는다(요청서 D4).
AGG_TOP = 5
WK_CSS = ('.ztb th small.zbase{display:block;font-size:13px;font-weight:400;color:var(--muted);white-space:nowrap}'
          # 375px 분기표 — '적정 대비' 열 머리의 바탕 줄(nowrap)·미래 줄의 '착공 기준 추정'·참고 행 주석(nowrap)·'인허가 1년ⓘ' 단추가
          # 앞 세 칸을 280px 로 벌려, 바로 위 .zsub 가 말하는 색 칸(매매·전세·월세)이 화면 밖이었다(2026-11-07 디자인 검수 reports-1).
          # 좁은 화면에서만 그 넷을 줄바꿈하게 하고 칸 여백을 줄인다 — 바탕 줄은 열 머리에 그대로 둔다(2026-10-21 대표 지적).
          '@media (max-width:600px){.ztb th,.ztb td{padding:5px 6px}.ztb th small.zbase{white-space:normal}'
          '.ztb td.zfut{white-space:normal;word-break:keep-all;line-height:1.45}'
          '.ztb tfoot .rbtn{padding:0 6px;white-space:normal;word-break:keep-all;line-height:1.3}}'
          '.zsum p{font-size:var(--fs-dense);line-height:1.75;color:var(--ink2)}.zsum b{color:var(--ink);font-weight:600}'
          '.zcell b span{color:var(--ink)}'
          # '시세도 함께' 칸(next_links) — .zcell 을 링크로 쓴다. 누르는 칸이라 바탕이 반응하고 끝에 화살표를 단다.
          'a.zcell{text-decoration:none;color:var(--ink);transition:background .12s}a.zcell:hover{background:var(--paper2)}'
          'a.zcell b::after{content:" →";color:var(--ink2)}'
          'a.zcell strong{display:block;font-size:21px;font-weight:700;letter-spacing:-.01em;margin:3px 0 5px;color:var(--ink);'
          'font-variant-numeric:tabular-nums}a.zcell small{display:block;font-size:13px;color:var(--muted);line-height:1.55}'
          'a.zcell strong.up{color:#a93226}a.zcell strong.dn{color:var(--gwaing)}'
          '.zposts.zp-cut .kgrid>:nth-child(n+%d){display:none}' % (POSTS_CAP + 1) +
          '.zp-more{display:inline-flex;align-items:center;min-height:40px;margin-top:10px;padding:0 14px;font:inherit;font-size:14px;'
          'font-weight:600;color:var(--ink);background:var(--paper);border:1px solid var(--line);border-radius:var(--r-touch);cursor:pointer}'
          '.zp-more:hover{background:var(--paper2)}.zp-more:focus-visible{outline:2px solid var(--ink);outline-offset:2px}'
          # 막대 아래 접는 칸(3년 너머·추정, split_ref_block) — 제목 한 줄만 보이고 펼치면 참고 줄이 나온다.
          '.zmore{margin-top:12px;border-top:1px solid var(--line);padding-top:8px}'
          '.zmore summary{font-size:13px;color:var(--muted);cursor:pointer;padding:10px 0}'   # 누름 면 40px(11-12 접근성 점검 — 23px 였다)
          '.zmore .zsplit{margin-top:6px;border-top:0;padding-top:0}'
          '.zwk-lead{font-size:var(--fs-dense);line-height:1.75;color:var(--ink2);margin:6px 0 12px}'
          # 가로로 넘치는 표(375px 에서 전세 칸)는 오른쪽 가장자리에 그림자가 진다 — 끝까지 밀면 사라진다(배경 local/scroll 겹침).
          '.zwk-scroll{overflow-x:auto;border:1px solid var(--line);margin-bottom:6px;'
          'background:linear-gradient(to left,var(--paper) 40%,rgba(244,246,245,0)) right/28px 100% no-repeat local,'
          'radial-gradient(farthest-side at 100% 50%,rgba(19,30,36,.22),rgba(19,30,36,0)) right/12px 100% no-repeat scroll}'
          # 시군구 칸은 머리·몸 모두 붙박이(가로로 밀어도 이름이 남고, 둘째 머리줄이 그 위로 걸치지 않는다)
          '.zwk .ztb td:first-child,.zwk .ztb thead tr:first-child th:first-child{position:sticky;left:0;background:var(--paper);z-index:1}'
          '.zwk .ztb td:first-child{color:var(--ink);font-size:13px}'
          '.zwk .ztb thead tr:first-child th:first-child{z-index:2}'
          '.zwk .ztb th:not(:first-child),.zwk .ztb thead tr+tr th{position:static}.zwk .ztb th,.zwk .ztb td{padding:5px 2px 5px 3px;font-size:13px}'
          # 375px 에서 표가 칸 하나만큼(약 70px) 넘쳐 전세 '연속' 칸이 잘렸다(2026-10-30 디자인 리뷰) — 칸 여백을 줄이고
          # 지역 이름·'연속(주)' 머리는 두 줄로 접히게 둔다. 그래도 넘치는 긴 이름 지역은 오른쪽 그림자가 알린다.
          '.zwk .ztb td:first-child{white-space:normal;min-width:3.6em;max-width:5.6em;word-break:keep-all}'
          '.zwk .ztb thead tr+tr th{white-space:normal;word-break:keep-all;min-width:2.6em}'
          # 연속 칸의 '▲156 이상'(계열 첫 값까지 닿은 연속)은 두 줄로 접는다 — 한 줄이면 그 칸만 77px 로 벌어졌다.
          '.zwk .ztb td:nth-child(4),.zwk .ztb td:nth-child(7){white-space:normal;word-break:keep-all}'
          '.zwk-none{font-size:var(--fs-dense);color:var(--muted);margin:0 0 6px}'
          '.zwk .ztb thead tr:first-child th{text-align:center}.zwk .ztb thead tr:first-child th:first-child{text-align:left}'
          '.zwk .ztb thead tr+tr th:first-child{text-align:right}'
          '.zwk .ztb .up{color:#a93226}.zwk .ztb .dn{color:var(--gwaing)}'
          '.zwk h3{font-size:14px;font-weight:600;margin:14px 0 6px}'
          '.zyear{font-size:var(--fs-dense);line-height:1.7;color:var(--ink2);margin-top:12px}.zyear b{color:var(--ink);margin-right:4px}'
          # 시세 지도(zone_map): 주간·월간 단추는 홈 .gt(app.css), 지도 상자는 /weekly/ 머리 지도와 같은 .mm-scroll(MW.MAP_BOX_CSS)
          '.zm-seg{margin:2px 0 12px}.zm-cap{font-size:13px;line-height:1.6;color:var(--muted);margin:8px 0 12px}'
          + MW.MAP_BOX_CSS + MW.CUE_CSS)   # 분기표 가장자리 흐림(zone.js cueBox)의 규칙 — app.css 에서 지도용을 걷으며 함께 사라졌던 것(2026-12-25)


def _wk_cell(v):
    k = MW.sign(v)
    return '<td%s>%s</td>' % ((' class="%s"' % k) if k else '', MW.pv2(v))


def _wk_streak(s, o):
    k = 'up' if s > 0 else ('dn' if s < 0 else '')
    return '<td%s>%s</td>' % ((' class="%s"' % k) if k else '', WM.streak_text(s, o))


def _wk_table(rows, label, unit='시군구'):
    """unit — 첫 칸 머리. 세종처럼 시·군·구가 없는 한 줄 표는 '지역'(전수리뷰 Z1-7)."""
    head = ('<div class="zwk-scroll"><table class="ztb" aria-label="%s"><thead>'
            '<tr><th rowspan="2">%s</th><th colspan="3">매매</th><th colspan="3">전세</th></tr>'
            '<tr>%s%s</tr></thead><tbody>'
            % (esc(label), esc(unit), *(['<th>주간</th><th>%d주</th><th>연속(주)</th>' % WM.CUM_WEEKS] * 2)))
    body = ''.join('<tr><td>%s</td>%s%s%s%s%s%s</tr>'
                   % (esc(r['name']), _wk_cell(r['ma']), _wk_cell(r['ma12']), _wk_streak(r['sma'], r['oma']),
                      _wk_cell(r['je']), _wk_cell(r['je12']), _wk_streak(r['sje'], r['oje'])) for r in rows)
    return head + body + '</tbody></table></div>'


def _wk_lead(z, rows):
    """표 위 요약 — 오른 곳·내린 곳 수, 가장 많이 오른·내린 곳, 12주 누적 맨 앞·맨 뒤, 연속 N주 이상 곳 수.
    전부 표의 행(zone_table)에서 센다. 방향은 WM.direction(표시값 부호, 0.00 은 보합)."""
    pct = lambda v: MW.pv2(v) + '%'
    if len(rows) == 1:
        r = rows[0]
        s = r['sma']
        # 방향 낱말은 /weekly/·블로그 표지와 같은 WM.tag(전수리뷰 Z1-7) — 'N주 연속'은 STREAK_MIN 주부터, 막 돌아선 주는 '상승 전환'.
        # 예전엔 연속 1주에도 '매매는 1주 연속 상승입니다'라 썼다(세종은 방향이 자주 바뀌어 최근 52주 중 20주가 그랬다).
        t = r.get('tma')
        if t and t[2] >= WM.STREAK_MIN:
            tail = '매매는 %s입니다.' % t[1]
        elif t:
            tail = '매매는 이번 주 %s입니다.' % t[1]
        elif s:
            tail = '매매는 이번 주 %s입니다.' % ('상승' if s > 0 else '하락')
        else:
            tail = '매매는 이번 주 보합입니다.'
        # 값이 없는 조각은 뺀다('전세 ·%' 를 찍지 않는다)
        now = ['%s %s' % (k, pct(r[m])) for k, m in (('매매', 'ma'), ('전세', 'je')) if r[m] is not None]
        cum = ['%s %s' % (k, pct(r[m])) for k, m in (('매매', 'ma12'), ('전세', 'je12')) if r[m] is not None]
        return ('이번 주 %s 아파트 %s. %s%s'
                % (esc(r['name']), ', '.join(now),
                   ('최근 %d주 누적은 %s입니다. ' % (WM.CUM_WEEKS, ', '.join(cum))) if cum else '', tail))
    def tied(rs, key):
        """맨 앞과 표시값이 같은 곳을 모두 — 홈 '이번 주' 묶음(weekly_moves.week_brief)과 같은 이름 줄을 쓴다."""
        top = MW.pv2r(rs[0][key])
        return WM.who_text(r['name'] for r in rs if MW.pv2r(r[key]) == top)
    d = [WM.direction(r['ma']) for r in rows]
    out = ['%s 시군구 %d곳 가운데 이번 주 매매가 오른 곳은 %d곳, 내린 곳은 %d곳, 보합은 %d곳입니다.'
           % (esc(SZ.disp(z)), len(rows), d.count(1), d.count(-1), d.count(0))]
    ends = []
    if d[0] == 1:
        ends.append('가장 많이 오른 곳은 %s(%s)' % (esc(tied(rows, 'ma')), pct(rows[0]['ma'])))
    if d[-1] == -1:
        ends.append('가장 많이 내린 곳은 %s(%s)' % (esc(tied(rows[::-1], 'ma')), pct(rows[-1]['ma'])))
    if ends:
        out.append(', '.join(ends) + '입니다.')
    c12 = [r for r in rows if r['ma12'] is not None]
    if len(c12) >= 2:
        by = sorted(c12, key=lambda r: -r['ma12'])
        hi, lo = tied(by, 'ma12'), tied(by[::-1], 'ma12')
        if MW.pv2r(by[0]['ma12']) == MW.pv2r(by[-1]['ma12']):      # 두 끝이 같은 값이면(제주처럼 두 곳뿐인 장) 높고 낮은 곳이 없다
            out.append('최근 %d주 누적 매매는 %d곳 모두 %s입니다.' % (WM.CUM_WEEKS, len(by), pct(by[0]['ma12'])))
        else:
            out.append('최근 %d주 누적 매매는 %s(%s)%s 가장 높고 %s(%s)%s 가장 낮습니다.'
                       % (WM.CUM_WEEKS, esc(hi), pct(by[0]['ma12']), _iga(hi), esc(lo), pct(by[-1]['ma12']), _iga(lo)))
    up = sum(1 for r in rows if r['sma'] >= WM.STREAK_MIN)
    dn = sum(1 for r in rows if r['sma'] <= -WM.STREAK_MIN)
    out.append('매매가 %d주 이상 연속 오른 곳은 %d곳, 연속 내린 곳은 %d곳입니다.' % (WM.STREAK_MIN, up, dn))
    return ' '.join(out)


def short_name(z, name):
    """시도 리포트 표에서는 이름표 앞의 시도 이름을 뗀다('서울 서대문구' → '서대문구') — 그 시도 페이지라 겹치는 말이고,
    375px 에서 표가 한 화면에 들어온다. 집계 장·전남광주('광주 동구')는 앞말이 페이지 이름과 달라 그대로 둔다."""
    pre = z + ' '
    return name[len(pre):] if name.startswith(pre) and len(name) > len(pre) else name


# ── 시세 지도(2026-10-10 대표 요청) — 홈 시세 탭·/weekly/ 의 전국 시군구 타일 지도를 그 지역 칸만 잘라 시세 구역 머리에 둔다.
# 주간·월간 두 장을 단추(zone.js)로 바꾼다(기본 주간). 칸을 누르면 홈 시세 탭의 그 지역 그래프(주간 MW.MAP_HREF·월간 아래 주소).
ZM = {'week': ('주간', MW.MAP_HREF), 'month': ('월간', '/#stats-market-month~%s')}
ZM_SEG = ('<div class="gt zm-seg" role="group" aria-label="지도 주기">'
          '<button type="button" class="on" aria-pressed="true" data-zm="week">주간</button>'
          '<button type="button" aria-pressed="false" data-zm="month">월간</button></div>')


def zone_map_ctx():
    """잘라 낼 전국 배치(홈 NATION_TILE)와 만색 기준(홈 WK_MAP_REF·MO_MAP_REF) — 19장에 한 번 읽어 함께 쓴다.
    못 읽으면 None — 지도만 빼고 굽는다(생성기를 죽이지 않는다)."""
    try:
        return {'tile': MW.nation_tile(), 'ref': MW.map_refs()}
    except (SystemExit, Exception) as e:   # _home_const 는 못 찾으면 SystemExit
        print('  ⚠️ 홈 지도 상수를 못 읽어 시도 리포트의 시세 지도를 뺀다: %s' % e)
        return None


def zone_tile(nation, z):
    """전국 배치에서 z 의 칸을 둘러싼 상자만 잘라 왼쪽 위로 붙인 배치(홈 NATION_TILE 모양) + 'dim'(상자 안 이웃 지역 칸 코드).
    드는 칸은 시군구 표와 같은 판정(WM.in_zone)이다 — 전국은 전부, 수도권·지방은 그 권역 시도의 칸(SZ.REGION), 시도는 그 시도 칸
    (홈 sggZoneOf 의 거울 sgg_zone 이라 전남광주는 광주 구·전남 시군을 함께). 이웃 칸은 흐리게 자리만 채운다(sgg_map_svg dim — 경기는 가운데 서울·인천 자리가
    비어 보였다). 전국 머리 칸(a0)은 전국 장에만. 칸이 하나뿐이면(세종 — 시 전체 한 칸) 지도가 표 한 줄보다 나을 게 없어 None."""
    def has(c):
        return (z == '전국' and c == 'a0') or WM.in_zone(c, z)   # 표(WM.zone_names)와 같은 판정 + 전국 장의 전국 칸
    own = [x for x in nation['t'] if has(x[0])]
    if len(own) < 2:
        return None
    x0, y0 = min(x[2] for x in own), min(x[3] for x in own)
    x1, y1 = max(x[2] for x in own), max(x[3] for x in own)
    t = [x for x in nation['t'] if x0 <= x[2] <= x1 and y0 <= x[3] <= y1 and (has(x[0]) or x[0] != 'a0')]   # 전국 칸은 전국 장에만
    return {'cols': x1 - x0 + 1, 'rows': y1 - y0 + 1, 't': [[c, nm, x - x0, y - y0, h] for c, nm, x, y, h in t],
            'dim': [x[0] for x in t if not has(x[0])],
            'pz': nation.get('pz') or []}     # 테두리·범례가 받은 타일의 지정 목록을 읽게(sgg_map_svg·permit_key, 코드 리뷰 27차)


def zone_map(z, k, S, tile, ctx):
    """잘라 낸 시세 지도 한 장 → (시점, 그림 + 아래 범례 한 줄). 그림은 /weekly/ 머리 지도와 같은 sgg_map_svg(홈 sggMapSvg 의
    거울)이고, 줄은 홈 drawNationMap 과 같다 — 매매·전세, 월세는 원천(월간)에 있을 때만. 최대 폭은 전국 지도와 칸 크기가 같게
    줄인다(작은 시도가 화면 가득 커지지 않게). 계열이 없거나 그 지역 칸에 값이 하나도 없으면 (None, '')."""
    word, href = ZM[k]
    try:
        row = S['rows'][-1]
        mets = ['ma', 'je'] + (['wo'] if isinstance(row.get('wo'), list) else [])
        vals = [{c: (row.get(m) or [])[i] if i < len(row.get(m) or []) else None for i, c in enumerate(S['codes'])}
                for m in mets]
        p = row['p']
    except (KeyError, IndexError, TypeError):
        return None, ''
    if not any(v.get(t[0]) is not None for v in vals for t in tile['t'] if t[0] not in tile['dim']):
        return None, ''
    names = ['매매', '전세', '월세'][:len(mets)]
    svg = MW.sgg_map_svg(vals, names, ctx['ref'][k], href=lambda c: href % c, tile=tile,
                         label='%s 시군구 %s 변동률 지도' % (SZ.disp(z), word),
                         max_w=round(MW.map_view_w(tile) * MW.MAP_MAX_W / MW.map_view_w(ctx['tile'])), dim=tile['dim'], at=p)
    pzk = MW.permit_key(p, [t[0] for t in MW.drawn_tiles(tile, vals, tile['dim'])], tile=tile)   # 테두리를 긋는 칸과 같은 칸으로
    pos = ('위', '가운데', '아래') if len(names) == 3 else ('위', '아래')
    return p, ('<div class="mm-scroll">%s</div><p class="zm-cap">%s · 지역을 누르면 그래프'
               '<span class="zm-swipe" hidden> · 옆으로 밀어 전체 보기</span>%s</p>'
               % (svg, ' · '.join('%s = %s' % x for x in zip(pos, names)), pzk and ' · ' + pzk))


def weekly_section(z, weekly, names, monthly=None, maps=None):
    """그 시도(집계면 권역)의 시군구 주간 표 구역. 시군구 계열이 없거나 한 주뿐이면 빈 문자열 — 생성기를 죽이지 않고
    표만 뺀다(배치 중단 금지, 2026-09-26 감사 15번 유형).

    세종은 시·군·구가 없는 단일 행정구역이라(NO_INNER_UNITS) 원천의 '세종' 한 줄이 곧 시 전체다 — 제목에서 '시군구'를 빼고
    한 줄 요약으로 쓴다. 전남광주는 원천이 따로 내는 광주 구·전남 시군을 한 표에 모은다(sgg_zone). 집계 3장은 많이 오른 곳·
    많이 내린 곳 AGG_TOP 곳씩(곳이 2×AGG_TOP 이하면 전부).

    maps(zone_map_ctx)가 있으면 구역 머리에 그 지역만 잘라 낸 시세 지도를 둔다(2026-10-10). 월간 지도까지 있으면 제목이
    '주간·월간'이 되고 단추로 주간 묶음(기준 줄·지도·요약·표)과 월간 묶음(기준 줄·지도)을 바꾼다 — 기본은 주간이라 단추를
    누르지 않으면(스크립트 없이도) 예전과 같은 주간 구역이다. 세종처럼 칸이 하나뿐이면 지도 없이 예전 모양.
    """
    S = (weekly or {}).get('sgg') or {}
    if not names:
        return ''
    try:
        rows = WM.zone_table(S, names, z)
    except (KeyError, IndexError, TypeError, ValueError):
        rows = []
    if not rows:
        return ''
    for r in rows:
        r['name'] = short_name(z, r['name'])
    p = S['rows'][-1].get('p')
    try:
        basis = '%s 조사 · %s 발표 · ' % (MW.md(p), MW.md(MW.pub(p)))
    except Exception:          # 조사일 모양이 틀어져도 표는 굽는다(날짜 줄만 뺀다)
        basis = ''
    single = len(rows) == 1
    tile = zone_tile(maps['tile'], z) if maps else None
    _, wmap = zone_map(z, 'week', S, tile, maps) if tile else (None, '')
    mp, mmap = zone_map(z, 'month', (monthly or {}).get('sgg') or {}, tile, maps) if tile else (None, '')
    if single:
        title = '%s 주간 아파트 시세' % SZ.disp(z)
    else:
        title = '%s 시군구 %s 아파트 시세' % (SZ.disp(z), '주간·월간' if mmap else '주간')
    h = ['<section class="zwk" id="weekly-sgg"><div class="wrap"><h2>%s</h2>' % esc(title)]
    if mmap:
        h.append(ZM_SEG + '<div class="zm" data-zm="week">')
    h += ['<p class="zsub">%s한국부동산원 주간 아파트가격 동향 · 전주 대비(%%)%s</p>'
          % (basis, '' if single else ' · 시군구 %d곳' % len(rows)),
          wmap,
          '<p class="zwk-lead">%s</p>' % _wk_lead(z, rows)]
    split = z in SZ.AGG and len(rows) > 2 * AGG_TOP
    if split:
        # 오른 표에는 오른 곳만, 내린 표에는 내린 곳만(표시값 부호 — WM.direction). 모자라면 그만큼, 없으면 표 대신 한 줄.
        for key, word, d, pool in (('up', '오른', 1, rows), ('dn', '내린', -1, rows[::-1])):
            pick = [r for r in pool if WM.direction(r['ma']) == d][:AGG_TOP]
            if pick:
                h.append('<h3>매매가 가장 많이 %s %d곳</h3>' % (word, len(pick)))
                h.append(_wk_table(pick, '%s 시군구 매매 %s 상위 %d곳' % (SZ.disp(z), '상승' if d > 0 else '하락', len(pick))))
            else:
                h.append('<h3>매매가 %s 곳</h3><p class="zwk-none">이번 주 매매가 %s 시군구는 없습니다.</p>' % (word, word))
        order = '위 표는 많이 오른 곳부터, 아래 표는 많이 내린 곳부터 적었습니다. '
    elif single:   # 세종 — 시·군·구가 없는 단일 행정구역이라 표 머리·읽어 줄 이름에서도 '시군구'를 뺀다(전수리뷰 Z1-7)
        h.append(_wk_table(rows, '%s 주간 매매·전세 변동률' % SZ.disp(z), unit='지역'))
        order = ''
    else:
        h.append(_wk_table(rows, '%s 시군구 주간 매매·전세 변동률' % SZ.disp(z)))
        order = '이번 주 매매 변동률이 큰 곳부터 적었습니다. '
    h.append('<p class="zsub">%s%d주는 최근 %d주 변동률을 이어 곱한 누적이고, 연속은 발표 표기(소수 '
             '둘째 자리)로 같은 방향이 이어진 주 수입니다. <a href="%s">전국 시군구 전체 표 →</a></p>'
             % (order, WM.CUM_WEEKS, WM.CUM_WEEKS, MW.TABLE_URL))
    if mmap:
        # 월간 묶음 — 기준 줄은 /monthly/·홈 월간과 같은 읽는 꼴('2026년 8월', 날짜 두 단계)
        try:
            mbasis = esc(SZ.month_text(mp)) + ' 기준 · '
        except Exception:      # 기준월 모양이 틀어져도 지도는 굽는다(날짜만 뺀다 — 주간 기준 줄과 같은 물러섬)
            mbasis = ''
        h.append('</div><div class="zm" data-zm="month" hidden>'
                 '<p class="zsub">%s한국부동산원 월간 아파트가격 동향 · 전월 대비(%%)</p>%s'
                 '<p class="zsub"><a href="/#stats-market-month">전국 시군구 월간 지도 →</a></p></div>'
                 % (mbasis, mmap))
    h.append('</div></section>')
    return ''.join(h)


def next_links(z, weekly, stats):
    """리포트 끝에서 '이 지역 이번 주 시세는?'으로 가는 길(2026-09-15 점검 후속 ⑤).

    판정 문구·카드는 건드리지 않고 하단에만 둔다(판정 영역은 데이터 세션 몫). 값은 저장분(data.js)에서
    읽고, 표기는 그 값을 싣는 페이지와 같은 규칙을 쓴다 — 주간은 make_weekly_page(사이트 pv2r 반올림,
    조사일·발표일 병기), 전세가율은 /jeonse-ratio/ 와 같은 소수 첫째 자리와 1년 전 대비 %p.
    ⚠️ 값이 없으면 그 칸을 싣지 않는다. '매매 ·%' 같은 빈 칸을 인쇄하지 않는다.
    카드 아래에 '최근 12개월' 한 줄(미분양·전세가율, year_line)을 붙인다(홈 마케팅 검수 D4).
    """
    cards = []
    w = weekly or {}
    regs, rows = w.get('regions') or [], w.get('rows') or []
    if rows and z in regs:
        i, row = regs.index(z), rows[-1]
        ma = (row.get('ma') or [])[i] if i < len(row.get('ma') or []) else None
        je = (row.get('je') or [])[i] if i < len(row.get('je') or []) else None
        parts = [(k, v) for k, v in (('매매', ma), ('전세', je)) if v is not None]
        if parts:
            try:
                when = ['%s 조사 · %s 발표' % (MW.md(row['p']), MW.md(MW.pub(row['p'])))]
            except Exception:   # 조사일 모양이 틀어져도 카드는 굽는다 — 날짜만 뺀다(weekly_section 기준 줄과 같은 물러섬, 전수리뷰 Z1 overflow)
                when = []
            # 칸은 '숫자로 보면'과 같은 .zcell — 첫 값(매매, 없으면 전세)이 큰 숫자, 나머지 값과 기준일은 아래 줄(2026-11-07 디자인
            # 검수 reports-6: 13px 회색 한 줄이라 같은 페이지 안에서 숫자 위계가 둘이었다). 부호 색은 주간 표와 같은 MW.sign.
            (k0, v0), rest = parts[0], parts[1:]
            sg = MW.sign(v0)
            # 값·아래 줄은 strong·small — 칸 하나가 한 덩어리 글로 읽힌다(span·i 로 나누면 '1년 전 대비 …%p · 9월 기준' 같은 조각이
            # 다른 장과 우연히 같아져 공통 문장 비율 시험(test_zone_weekly D4)이 데이터에 따라 흔들렸다).
            cards.append('<a class="zcell" href="/weekly/"><b>이번 주 %s</b><strong%s>%s%%</strong><small>%s</small></a>'
                         % (k0, (' class="%s"' % sg) if sg else '', MW.pv2(v0),
                            ' · '.join(['%s %s%%' % (k, MW.pv2(v)) for k, v in rest] + when)))
    j = (stats or {}).get('전세가율') or {}
    ser, dates = (j.get('series') or {}).get(z), j.get('dates') or []
    li = jeonse_index(j) if ser and dates else None
    if li is not None:
        cur = ser[li] if li < len(ser) else None
        ya = SZ.month_back(dates, li, 12)     # 라벨로 1년 전 칸을 찾는다(li-12 는 빠진 달이 있으면 13달 전 — 감사 #17)
        ago = ser[ya] if ya is not None and ya < len(ser) else None
        if cur is not None:
            import make_indicator_pages as I   # 변화량은 /jeonse-ratio/ 표와 같은 함수(표시값의 차, 전수 리뷰 #16)
            d = I.jeonse_delta(cur, ago)
            chg = '' if d is None else '1년 전 대비 %+.1f%%p · ' % d
            cards.append('<a class="zcell" href="/jeonse-ratio/"><b>전세가율</b><strong>%.1f%%</strong><small>%s%s 기준</small></a>'
                         % (cur, chg, esc(SZ.month_text(dates[li]))))
    year = year_line(z, stats)
    if not cards and not year:
        return ''
    return ('<section id="price"><div class="wrap"><h2>%s 시세도 함께</h2>%s%s</div></section>'
            % (esc(SZ.disp(z)), ('<div class="zgrid zmk">%s</div>' % ''.join(cards)) if cards else '', year))


# 전세가율 기준월 한 번 계산해 둔다(19장이 같은 STATS 를 읽는다 — 보류 경고가 장마다 찍히지 않게). [계열 객체, 열 번호]
_JREF = [None, None]


def jeonse_index(j):
    """전세가율 기준월의 열 번호 — /jeonse-ratio/ 와 같은 함수(make_indicator_pages.jeonse_ref_index)·같은 필요 지역(JEONSE_NEED).

    예전 이 칸은 dates[-1] 을 읽어, 원천이 최신 달 일부 지역을 비운 달(보류 달)에는 /jeonse-ratio/ 와 다른 달을 말하거나
    칸이 사라졌다. 같은 값을 재는 두 화면이 같은 함수를 쓴다(홈 마케팅 검수 D4 '12개월 한 줄'과 함께 맞춤).
    완비 달이 하나도 없으면 None — 생성기를 죽이지 않고 칸만 뺀다(배치 중단 금지, 2026-09-26 감사 15번 유형)."""
    if _JREF[0] is j:
        return _JREF[1]
    import make_indicator_pages as I   # 쓸 때 가져온다(지표 생성기 모듈 — 읽기만 한다)
    try:
        k = I.jeonse_ref_index(j, I.JEONSE_NEED)
    except (RuntimeError, KeyError, TypeError, AttributeError):
        k = None
    _JREF[:] = [j, k]
    return k


YEAR_MONTHS = 12   # '최근 12개월' 한 줄의 창(달)


def _span(dates, i, k=YEAR_MONTHS):
    """dates[i] 부터 k 달 앞까지의 열 번호(오래된 달 → i). 달은 라벨로 센다(SZ.month_back) — 빠진 달은 건너뛴다."""
    out = [SZ.month_back(dates, i, n) for n in range(k, 0, -1)] + [i]
    return [x for x in out if x is not None]


def year_line(z, stats):
    """'최근 12개월' 한 줄 — 미분양과 전세가율의 12개월 전 → 기준월, 그 사이 가장 많던(미분양)·범위(전세가율).

    기준월은 같은 페이지의 다른 칸과 같다: 미분양은 '숫자로 보면' 카드와 같은 SZ.unsold_latest(그 지역의 최신 값),
    전세가율은 위 카드·/jeonse-ratio/ 와 같은 jeonse_index. 12개월 전 칸은 SZ.month_back(라벨)로 찾는다. 양 끝 값이
    없으면 그 항목만 빼고, 둘 다 없으면 빈 문자열(홈 마케팅 검수 D4).
    """
    parts = []
    u = (stats or {}).get('미분양') or {}
    useries, udates = (u.get('series') or {}).get(z) or [], u.get('dates') or []
    uv, up = SZ.unsold_latest(stats or {}, z)
    if uv is not None and up in udates:
        i = udates.index(up)
        j = SZ.month_back(udates, i, YEAR_MONTHS)
        a = useries[j] if j is not None and j < len(useries) else None
        if a is not None:
            txt = '미분양 %s세대(%s) → %s세대(%s)' % (num(a), esc(SZ.month_text(udates[j])), num(uv), esc(SZ.month_text(up)))
            span = [(useries[k], udates[k]) for k in _span(udates, i) if k < len(useries) and useries[k] is not None]
            mx = max(span, key=lambda x: x[0])
            if rnd(mx[0]) > max(rnd(a), rnd(uv)):
                txt += ', 가장 많던 달 %s세대(%s)' % (num(mx[0]), esc(SZ.month_text(mx[1])))
            parts.append(txt)
    jr = (stats or {}).get('전세가율') or {}
    jseries, jdates = (jr.get('series') or {}).get(z) or [], jr.get('dates') or []
    li = jeonse_index(jr) if jseries and jdates else None
    if li is not None and li < len(jseries) and jseries[li] is not None:
        ya = SZ.month_back(jdates, li, YEAR_MONTHS)
        a = jseries[ya] if ya is not None and ya < len(jseries) else None
        if a is not None:
            vals = [jseries[k] for k in _span(jdates, li) if k < len(jseries) and jseries[k] is not None]
            parts.append('전세가율 %.1f%%(%s) → %.1f%%(%s), 그 사이 %.1f~%.1f%%'
                         % (a, esc(SZ.month_text(jdates[ya])), jseries[li], esc(SZ.month_text(jdates[li])), min(vals), max(vals)))
    if not parts:
        return ''
    return '<p class="zyear"><b>최근 %d개월</b> %s</p>' % (YEAR_MONTHS, ' · '.join(parts))


def page_title(z, calc, lab, p=''):
    """시도 리포트 제목 — '2026년 서울 아파트 공급물량 전망, 3년 적정물량 대비 매우 부족'(홈 마케팅 검수 B4·SEO-7, 2026-09-27).

    예전 '서울 아파트 공급 분석 — 매우 부족'은 팀이 확인한 검색 형태(연도 + 지역 + 아파트 공급물량 + 전망, 08-14 네이버
    실측 — 블로그 지역 편 제목도 이 형태다)를 따르지 않았다. '전망'은 공급 물량의 전망이라 가격 예측이 아니다.
    연도는 sido_zones.outlook_year(p) — '전망하는 해', 10월부터 다음 해(09-27 대표 결정). p 는 주간 최신 조사일이고 블로그 지역 편
    제목과 같은 함수·같은 원천이다. 조사일이 없으면 연도를 뺀다(블로그와 같다). '3년'은 판정 창(H),
    등급 말은 GRADE_TXT(= 배지)에서 읽는다 — 손으로 적지 않는다.
    head() 가 이 값을 <title>·og:title·JSON-LD headline 에 그대로 쓴다(세 곳이 한 값). '보다' 대신 '대비'인 이유:
    '균형'·'공급 여유' 등급에서도 문장이 된다.
    """
    yr = SZ.outlook_year(p)
    if z in SZ.NO_GRADE:     # 판정 보류 지역은 등급 말 없이 '… 공급물량 전망'까지만(2026-12-11 — '적정물량 대비 판정 보류'는 문장이 아니다)
        return '%s%s 아파트 공급물량 전망' % ((yr + '년 ') if yr else '', SZ.disp(z))
    return '%s%s 아파트 공급물량 전망, %s 적정물량 대비 %s' % ((yr + '년 ') if yr else '', SZ.disp(z), '%g년' % (calc['H'] / 4.0), lab)


# 리포트의 절 이동 줄(2026-12-01 참고 사이트 검토) — 375px 에서 8,300px 인 장에 안에서 옮겨 다닐 길이 없었다. 첫 문단(<main> 첫 요소는
# 숫자 문단이라는 D3 규칙) 바로 뒤에 두고 스크롤하면 위에 붙는다. 실제로 있는 절만 싣고('시세'·'시군구'가 없는 장이 있다), '글'은
# 뒤 단계(make_content_pages)가 채운 장에서만 zone.js 가 끼운다. 지금 읽는 절 표시(aria-current)도 zone.js 다.
JUMP = (('calc', '숫자'), ('quarter', '분기표'), ('price', '시세'), ('weekly-sgg', '시군구'), ('others', '다른 지역'))
_JUMP_SLOT = '<!--ZJUMP-->'


def jump_nav(page):
    """그 장에 있는 절만 싣는다. 시군구가 하나뿐인 장(세종)의 시군구 절은 제목이 '주간 아파트 시세'라 칸 이름도 '주간'이다(전수리뷰 Z1-7)."""
    one = re.search(r'id="weekly-sgg">.*?<h2>([^<]*)</h2>', page, re.S)
    lab = {'weekly-sgg': '주간'} if one and '시군구' not in one.group(1) else {}
    links = ''.join('<a href="#%s">%s</a>' % (i, esc(lab.get(i, t))) for i, t in JUMP if 'id="%s"' % i in page)
    return '<nav class="zjump" aria-label="이 리포트의 절"><div class="wrap">%s</div></nav>' % links


def build_page(z, calc, stats, pq, others, weekly=None, names=None, monthly=None, maps=None):
    """시도 리포트 한 장. names 는 시군구 이름표(SGG_QNAME, /weekly/ 와 같은 MW.load 의 것) — 없으면 시군구 주간 표를 뺀다."""
    row = [x for x in calc['zones'] if x['z'] == z][0]
    lab, color = GRADE_TXT[row['grade']]
    rows = series(stats, z, calc)
    L = SZ.qidx(int(calc['L'][:4]), int(calc['L'][5:]))
    fut = [r for r in rows if r[2]]
    yrs = calc['H'] / 4.0
    # 연수 문자열은 모델 상수에서 만든다(전수 리뷰 #19 — '지난 4년'·'3년 뒤로 밀어'·'3년 너머'가 박혀 있어, 창·리드를
    # 바꾸면 같은 카드 안에서 식은 새 연수, 제목은 옛 연수를 말했다).
    win_y = '%g년' % (SZ.BACKLOG_WINDOW / 4.0)     # 지난 재고 창
    lead_y = '%g년' % (SZ.LEAD_Q / 4.0)            # 착공 → 준공 리드(착공을 밀어 추정하는 길이)
    ahead_y = '%g년' % (calc['H'] / 4.0)           # 판정 창 = split_text 의 '… 너머' 줄 이름
    # ⚠️ 카드 세 개는 **서로 검산이 되어야 한다**. 예전엔 '앞으로 3년 공급'만 분기별
    # 반올림의 합(fut_sum)이라 ADV.sido의 fut과 1~2세대 어긋났고, 같은 페이지의
    # '어떻게 계산했나' 산식으로 검산하면 20곳 중 12곳이 안 맞았다(2026-08-08 감사).
    # 표시할 정수로 먼저 고정하고, 누적 순부족은 그 정수들로 계산한다.
    d_ref, d_fut, d_inow = rnd(row['ref']), rnd(row['fut']), rnd(row['inow'])
    d_tot = disp_tot(row, calc['H'])
    fut_sum = d_fut

    # 설명 메타와 <main> 첫 숫자 문단(D3)은 같은 조각에서 나온다 — summary_parts 참고.
    parts = summary_parts(z, row, calc, lab)
    desc = summary_text(parts)
    title = page_title(z, calc, lab, SZ.latest_survey({'weekly': weekly}))

    Lq = SZ.qidx(int(calc['L'][:4]), int(calc['L'][-1]))
    yrs_z = SZ.yearly_supply(stats, z, Lq, calc['H'])   # 해마다 막대(머리 아래)
    h = [head(z, desc, title)]
    h.append('<header class="zhead"><div class="wrap">'
             '<nav class="crumb"><a href="/">아공맵</a> › <a href="/zone/">시도 공급 분석</a> › <b>%s</b></nav>'
             # h1 에 판정까지(2026-11-12 SEO 점검·대표 결정) — 제목(title)의 판정 낱말은 37~42자째라 검색 결과에서 잘린다.
             '<h1>%s 아파트 공급, %s</h1>'
             '<p class="zlead"><span class="sc-tier %s">%s</span> %s'
             '<span class="zbasis">%s 기준 · %s</span>'
             # 화면에도 페이지 수정일을 적는다(백로그 50 요청 2.4) — JSON-LD dateModified 와 같은 값이다.
             # keep_dates 가 날짜를 가려 비교하므로, 이 줄 때문에 매일 새 판이 되지는 않는다.
             # 읽는 꼴(SZ.day_long, 날짜 두 단계 — 11-07 디자인 검수 reports-8). JSON-LD 는 ISO 그대로다.
             '<span class="zbasis">페이지 수정 %s</span></p>'
             % (esc(SZ.disp(z)), esc(SZ.disp(z)), esc(lab), row['grade'], esc(lab), esc(verdict_line(row, calc['H'])),
                esc(calc.get('Ltxt') or calc['L']), esc(BASIS_SRC), esc(SZ.day_long(_today()))))
    # 머리의 큰 신호등은 뺐다(2026-10-06 리뷰·대표 결정) — 바로 아래 해마다 막대와 같은 값을 두 번 보여 줬고 375px 머리가 1,040px
    # 이었다. 막대 아래에 상태 글자(적음·보통·많음)를 붙여 한 그림으로 합쳤다(outlook_cells).
    # 지난 4년·앞으로 3년·3년 너머(참고) + 추정 표기. 창 너머 신호(2026-08-11 사용자)의
    # 빨간 경고 박스는 2026-09-13 대표 결정으로 이 블록의 참고 줄에 흡수했다 —
    # 인허가는 허수가 많아 경보로 보여주면 '참고로만'과 부딪친다. split_block() 참조.
    h.append(position_strip(z, calc))
    h.append(split_block(row.get('split')))
    h.append(outlook_block(yrs_z, row.get('pbr'), calc['H']))
    h.append(split_ref_block(row.get('split')))
    if row.get('uwarn'):
        h.append('<p class="zwarn">⚠ %s</p>' % unsold_warn(row))
    # est(적정물량 추정 지역)는 이제 표기한다 — 2026-09-13 대표 결정으로 2026-08-08의
    # 숨김 결정을 뒤집었다(경기처럼 추정 여부가 해석을 좌우하는 경우가 생겼다). 카드에는
    # 결론만('추정' + 한 줄) 두고 방법론은 '어떻게 계산했나'가 맡는다. 목록은 SZ.EST에서
    # 파생된 row['est']를 쓴다 — 여기에 지역 이름을 적지 않는다.
    if z in MODEL_LIMIT_NOTE:
        h.append('<p class="zwarn">%s</p>' % esc(MODEL_LIMIT_NOTE[z]))
    if z in AGG_NOTE:
        h.append('<p class="znote">%s</p>' % esc(AGG_NOTE[z]))
    elif z not in NO_INNER_UNITS:
        h.append('<p class="znote">%s</p>' % esc(INNER_SPREAD_NOTE))
    # 홈 그래프 연동 — 이 지역을 보고 홈으로 돌아가면 그래프가 이 지역으로
    # 열린다(2026-08-08 사용자). sessionStorage라 탭을 닫으면 사라진다.
    h.append('<script>try{sessionStorage.setItem("agong_gr",%s)}catch(e){}</script>'
             % json.dumps(z, ensure_ascii=False))
    # 이 페이지만 쓰는 스타일(첫 문단·카드 제목 안 숫자·주간 표·12개월 줄). <main> 첫 요소가 숫자 문단이어야 해서(D3) 여기 둔다.
    h.append('<style>%s</style>' % WK_CSS)
    h.append('</div></header><main id="main">')
    # <main> 첫 요소 = 설명 메타와 같은 조각의 숫자 문단(D3). 네이버 스니펫이 여기서 나온다.
    h.append(summary_html(parts))
    h.append(_JUMP_SLOT)

    # ── 핵심 수치 ──
    # id="calc" — 홈 산출 방법 첫 항목이 이 식 블록으로 링크한다(/zone/전국/#calc, 홈 마케팅 검수 B2·TRUST-2②).
    h.append('<section id="calc"><div class="wrap"><h2>숫자로 보면</h2><div class="zgrid">')
    # 적정물량 카드는 분기값이 아니라 **산식에 실제로 들어가는 3년치**로 보여준다
    # (2026-08-08 사용자: "누적 순부족이 어떻게 계산된 숫자인지 직관적으로 와닿지
    # 않는다"). 분기값과의 다리는 부제(분기 X호 × H분기)가 놓는다 — 홈 표의
    # 적정물량 행은 분기값이라 숫자가 다른 게 정상임을 화면이 스스로 말해야 한다.
    d_need = d_ref * calc['H']
    # 누적 순부족 부제 = 화면의 세 정수로 그대로 검산되는 등식. 재고가 음수(모자람)면
    # '지난 4년 쌓인 부족'을 더하는 식으로 풀어 이중 부호를 읽는 사람에게 떠넘기지 않는다.
    # 부호를 쓰지 않고 말로 푼다(2026-09-15 점검후속 ⑤: 음수 재고와 '더하기 부족' 등식이
    # 부호를 두 번 뒤집어 읽혔다). 등식은 여전히 카드의 세 정수로 검산된다.
    # 식의 이름은 sido_zones.formula_text 정본 — 홈 산출 방법·홈 카드 ⓘ·블로그 지역 편이 같은 말을 쓴다
    # (홈 마케팅 검수 B2·C4·TRUST-2, 2026-09-27). 예전 '적정 − 공급'은 홈의 '3년 적정물량'과 이름이 달랐다.
    eq = '= ' + SZ.formula_text(calc['H'], SZ.BACKLOG_WINDOW, d_need, d_fut, d_inow)
    for k, v, note in (
        # ⚠️ 부호를 뒤집지 않는다. tot는 '양수=부족'인데 signed()로 −를 붙이면
        # 부제의 등식(적정 − 공급 ∓ 재고)으로 검산했을 때 부호가 반대가 된다
        # (2026-08-07 감사).
        # 여유 지역은 제목도 '누적 여유'다 — '누적 순부족 13,237세대 여유'는 제목과 값이 반대 말을 했다(2026-10-06 리뷰).
        # 값 끝의 '부족'·'여유'는 제목이 이미 말해 뺀다 — 붙이면 값이 두 줄로 접혀 같은 줄 칸과 기준선이 어긋났다(2026-11-12 디자인
        # 마감 점검, 375·1280px 모두).
        (('누적 순부족', '%s세대' % num(d_tot)) if d_tot >= 0
         else ('누적 여유', '%s세대' % num(-d_tot))) + (eq,),
        (('지난 %s 쌓인 부족' % win_y, num(-d_inow) + '세대',
          '준공이 적정물량보다 적어 쌓인 몫(멸실을 뺀 값)') if d_inow < 0 else
         ('지난 %s 남은 재고' % win_y, num(d_inow) + '세대',
          '준공이 적정물량보다 많아 남은 몫(멸실을 뺀 값)')),
        ('앞으로 %.0f년 공급' % yrs, num(fut_sum) + '세대',
         '이미 착공한 물량을 %s 뒤로 밀어 추정' % lead_y),
        # '추정' 표지는 설명 줄 머리에 둔다 — 칸 제목에 두면 375px 에서 제목이 접혀 같은 줄 숫자 높이가 갈렸다(11-12 디자인 마감 점검).
        ('앞으로 %.0f년 적정물량' % yrs,
         num(d_need) + '세대',
         ('<em class="zchip">추정</em> ' if row.get('est') else '')
         + ('분기 %s세대 × %d분기' % (num(d_ref), calc['H']))
         + ('<br>이 지역은 기준표에 없어 적정물량을 추정했습니다.' if row.get('est') else '')),
        ('미분양', (num(row['unsold']) + '세대') if row.get('unsold') is not None else '–',
         # ⚠️ '기준 · 분기 적정물량' 접두는 check_freshness의 파생 페이지 감시가
         # 정규식으로 잡는 문자열이다 — 문구를 바꿀 땐 그 패턴을 보존할 것. 달은 읽는 꼴('2026년 6월', 백로그 36-1)이고
         # 감시는 SZ.basis_month 로 옛 꼴('2026.06')과 함께 읽는다.
         ('%s 기준 · 분기 적정물량(%s세대)의 %s'
          % (SZ.month_text(calc.get('unsold_prd') or ''), num(d_ref), umx(row['um'])))
         if row.get('um') is not None else '자료 없음'),
    ):
        # 값(<span>)을 칸 제목 <b> 안에 둔다(D3) — 검색 스니펫이 '누적 순부족'만 뽑지 않고 '누적 순부족 311,689세대 부족'을
        # 뽑게. 겉모습은 그대로다(.zcell span 이 block·큰 글자, 색은 WK_CSS 의 .zcell b span).
        h.append('<div class="zcell"><b>%s <span>%s</span></b><i>%s</i></div>' % (k, v, note))
    h.append('</div></div></section>')
    h.append(POSTS_SLOT)   # 이 지역 글(make_content_pages 가 채운다) — 판정 숫자 바로 뒤

    # ── 기간별 표 ──
    h.append('<section id="quarter"><div class="wrap"><h2>%s의 분기별 공급</h2>'
             '<p class="zsub">칸 색은 실적 구간에서는 가격 변동(매매·전세·월세), '
             '미래 구간에서는 적정물량 대비 모자란 정도입니다.</p>'
             '<div class="ztb-scroll"><table class="ztb" aria-label="%s의 분기별 공급">'
             # '적정 대비' 퍼센트의 바탕(분기 적정물량 세대수)을 열 머리에 적는다 — 퍼센트만으로는 몇 세대가 100% 인지
             # 몰라 표를 읽기 어려웠다(2026-10-21 대표 지적). 값은 '숫자로 보면' 카드의 '분기 N세대'와 같은 d_ref.
             '<thead><tr><th>기간</th><th>공급</th><th>적정 대비<small class="zbase">%s세대<wbr>=100%%</small></th>'
             '<th>매매</th><th>전세</th><th>월세</th></tr></thead><tbody>'
             % (esc(SZ.disp(z)), esc(SZ.disp(z)), num(d_ref)))
    first_fut = True
    for i, v, isfut in rows:
        cls = ''
        if isfut and first_fut:
            cls = ' class="znow"'; first_fut = False
            # 실적/추정 경계는 홈 표와 같은 '말하는 밴드'(2026-08-14 검수) —
            # 같은 개념이 화면마다 다른 방식이면 안 된다. 문구는 sticky로
            # 가로 스크롤에도 시야에 남는다.
            h.append('<tr class="ztb-nowrow"><td colspan="6"><span>'
                     '▼ 아래는 착공 실적으로 추정한 미래입니다</span></td></tr>')
        pct = rnd(v / float(row['ref']) * 100) if row['ref'] else 0
        gap = (1 - v / float(row['ref'])) if row['ref'] else None
        p = (pq.get(i) or {}).get(z)
        if isfut:
            cells = ('<td style="background:%s">%d%%</td>' % (tint(gap, 1), pct)
                     + '<td colspan="3" class="zfut">착공 기준 추정</td>')
        else:
            cells = ('<td>%d%%</td>' % pct) + ''.join(
                '<td style="background:%s">%s</td>'
                % (tint((shown1(p[n]) if (p and p[n] is not None) else None), 2),
                   pct1(p[n]) if (p and p[n] is not None) else '–')
                for n in (0, 1, 2))
        h.append('<tr%s><td>%s</td><td>%s</td>%s</tr>'
                 % (cls, SZ.qlabel(i), num(v), cells))
    h.append('</tbody>')
    # 참고 2행(2026-08-11 사용자) — 홈 표의 미분양·인허가 줄과 같은 자리를 여기도
    # 만든다. 둘 다 순위 산식 밖이고(미분양=결과값·이중계상, 인허가=착공 대비 부풂)
    # 색·표식은 두르지 않는다(2026-08-08 사용자). 위 칸은 분기 값인데 미분양은
    # 시점 재고, 인허가는 최근 12개월 합이라 라벨과 설명 칸에 창을 박는다.
    foot = []
    if row.get('unsold') is not None:
        foot.append('<tr class="zref" data-ref="un"><td>%s</td><td>%s</td><td>%s</td>'
                    '<td colspan="3" class="zfut">%s 기준 · %s</td></tr>'
                    % (refbtn('미분양'), num(row['unsold']),
                       umx(row['um']) if row.get('um') is not None else '–',
                       SZ.month_text(calc.get('unsold_prd') or ''),
                       SZ.UNSOLD_NATURE))   # 정의는 sido_zones 정본(10-24 업계 표현)
    if row.get('pm12') is not None:
        # 기준 달(창의 끝)은 미분양 행처럼 적는다 — 판정(calc)이 실은 permit_prd. 다음 배치 전의 옛 판정에는 없어 그때는 뺀다.
        # 퍼센트는 화면 정수 정본 rnd(half_up) — '%.0f' 는 짝수 쪽 반올림이라 x.5 에서 홈(Math.round)과 갈렸다(전수리뷰 X2 overflow).
        foot.append('<tr class="zref" data-ref="pm"><td>%s</td><td>%s</td><td>%s</td>'
                    '<td colspan="3" class="zfut">%s착공 전 단계의 선행 물량</td></tr>'
                    % (refbtn('인허가 1년'), num(row['pm12']),
                       ('%d%%' % rnd(row['pmr'] * 100)) if row.get('pmr') is not None else '–',
                       ('%s 기준 · ' % SZ.month_text(calc['permit_prd'])) if calc.get('permit_prd') else ''))
    if foot:
        h.append('<tfoot>' + ''.join(foot) + '</tfoot>')
    # 표 아래 설명 문단은 2026-08-11 사용자 결정으로 삭제 — 굵은 줄은 보면 알고,
    # 미분양·인허가는 행을 누르면 열리는 탭 안내(zrefnote)가 설명을 맡는다.
    h.append('</table></div>'
             '<p class="tb-refnote" id="zrefnote" aria-live="polite" hidden></p>')
    # 표의 기본 화면을 맨 아래(미래 분기)로 — 공급을 보러 온 사람이 매번 28행을
    # 내리게 하지 않는다(2026-08-11 사용자). 과거가 궁금하면 위로 올리면 된다.
    # 참고 행 탭 안내(2026-08-11 사용자) — 데스크톱 호버가 없는 모바일에서도
    # 행을 누르면 표 아래에 설명이 열린다. 홈 표의 TB_REFNOTE와 같은 문구.
    # 안내 문구는 REFNOTE 정본을 JSON으로 그대로 실어 손으로 옮기지 않는다.
    h.append('</div></section>')

    # ── 산출 방법 ──
    # 인허가가 착공보다 얼마나 많은지는 매 회차 데이터로 잰다(전수 리뷰 #112 — '15%쯤'이 박혀 있었다). 잴 수 없으면 구절을 뺀다.
    pover = SZ.permit_over_start_pct(stats)
    pover_txt = ('같은 해 착공보다 %d%%쯤 많고 ' % pover) if pover is not None else ''
    # 접어 둔다(2026-10-06 리뷰·대표 결정) — 펼친 채로는 375px 에서 865px 라 시세·시군구 표·다른 지역을 아래로 밀었다.
    h.append('<section><div class="wrap"><details class="zhow"><summary><h2>어떻게 계산했나</h2></summary>'
             '<p>칸의 숫자는 그 분기에 <b>준공된</b> 아파트 세대수입니다(국토교통부 주택건설 준공실적). '
             '아직 오지 않은 분기는 <b>착공 실적을 %(lead)s 뒤로 밀어</b> 추정했습니다 — '
             '착공한 것의 %(convp)d%%가 %(lead)s 뒤 준공되는 게 %(conv_from)d년 이후 실측입니다. '
             '판정에 인허가는 쓰지 않습니다. 삽을 안 뜬 계획이 섞여 %(pover)s'
             '해마다 크게 흔들리기 때문입니다. 위의 \'%(ahead)s 너머\' 줄은 최근 %(pwin)s 인허가를 그 지역의 '
             '착공 비율로 환산한 <b>참고</b> 값입니다. 서울·경기처럼 기준표에 없는 지역은 '
             '적정물량을 추정했고, 그 지역은 \'추정\'으로 표시합니다.</p>'
             '<p>누적 순부족은 <b>%(formula)s</b>입니다(지난 %(win)s 동안 적정물량보다 더 지었으면 남은 재고를 뺍니다). '
             '재고에서는 멸실(철거)을 뺐지만 <b>앞으로 헐릴 집은 빼지 않았습니다</b> — '
             '재건축 시기를 미리 알 방법이 없어서입니다. 그만큼 부족이 덜 잡힙니다.</p>'
             # ⚠️ '0은 자료 없음이 아니다' 문단을 두지 않는다(2026-08-15 사용자).
             # 넣었던 근거는 "결측은 –로 쓰면서 0은 맨숫자라 헷갈린다"였는데,
             # 실측하니 **–가 20페이지 전체에서 0번** 나온다 — 대비 대상이 화면에
             # 없는 채로 없는 오해를 만들어놓고 푸는 문장이었다. 0은 그냥 0으로
             # 읽힌다. '경계선 위는 준공, 아래는 착공'도 이 절 첫 문단이 이미 말한다.
             '<p><b>미분양</b>은 %(un_nat)s입니다(%(un_src)s). '
             '순위 계산에는 넣지 않습니다 — 결과값이라 공급에서 빼면 이중으로 세고 부호도 반대가 됩니다. '
             '판정을 읽는 맥락으로만 씁니다.</p>'
             '<p>공급 기준이며 가격 예측이 아닙니다. 금리가 크게 움직이면 공급 신호는 가격에 묻힙니다.</p>'
             '</details></div></section>'
             # 전환율·기준 연도는 모델 상수에서 읽는다(2026-09-23 점검 — '96%·15년치'가 박혀 있었다). 기준 연도는 CONV 를 잰
             # 첫 착공 연도(CONV_START_FROM)다 — 착공÷인허가를 재는 CONV_FROM(2012)이 아니다(전수 리뷰 #111).
             % {'lead': lead_y, 'convp': round(calc['conv'] * 100), 'conv_from': SZ.CONV_START_FROM,
                'pover': pover_txt, 'ahead': ahead_y, 'formula': esc(SZ.formula_text(calc['H'])),
                'win': win_y, 'un_src': UN_SOURCE, 'un_nat': SZ.UNSOLD_NATURE, 'pwin': SZ.win_years(SZ.PERMIT_WIN)})

    h.append(next_links(z, weekly, stats))
    h.append(weekly_section(z, weekly, names, monthly, maps))

    # ── 다른 지역 ──
    h.append('<section id="others"><div class="wrap"><h2>다른 지역</h2><div class="zlinks">')
    for o in others:
        if o['z'] == z:
            continue
        if o['grade'] == SZ.NO_GRADE_KEY:     # 판정 보류 — 허브와 같은 칸(no_grade_cell)
            h.append(no_grade_cell(o))
            continue
        # 허브와 같은 칸 — 판정 태그 대신 해마다 입주 신호등(2026-10-05 대표 결정)
        h.append('<a href="/zone/%s/"><b>%s</b>%s<i class="zv %s">%s</i></a>'
                 % (urllib.parse.quote(o['z']), esc(SZ.disp(o['z'])),
                    lights_html(SZ.yearly_supply(stats, o['z'], Lq, calc['H']) if stats else []), o['grade'],
                    card_html(o) if o.get('ctxt') else esc(o['rtxt'])))
    h.append('</div><p class="zsub" style="margin-top:14px">'
             '<a class="zback" href="/">← 전국 공급 표로 돌아가기</a></p></div></section>')
    h.append(share_section(z))
    h.append(FOOT_REPORT)
    page = ''.join(h)
    return page.replace(_JUMP_SLOT, jump_nav(page), 1)


def no_grade_cell(o):
    """판정 보류 지역(SZ.NO_GRADE)의 허브·'다른 지역' 칸 — 이름과 '판정 보류'만(2026-12-11 대표 결정). 신호등·쌓인 부족 문구·막대를 싣지
    않는다: 목록에서 '24,967세대 부족'을 말하면 보류한 판정을 숫자로 다시 하는 셈이고, 막대는 판정한 곳 사이의 자리다. 숫자는 그 지역
    리포트가 참고로 싣는다."""
    return ('<a href="/zone/%s/"><b>%s</b><i class="zv %s">%s</i></a>'
            % (urllib.parse.quote(o['z']), esc(SZ.disp(o['z'])), SZ.NO_GRADE_KEY, esc(SZ.GRADE_LABS[SZ.NO_GRADE_KEY])))


def card_html(o):
    """허브·리포트 '다른 지역' 칸의 문구(2026-10-30 디자인 리뷰 — 전국·수도권·지방 칸과 '다른 지역' 칸만 세대수 없이 비율 한 줄
    이라 같은 허브 안에서 칸 양식이 둘이었다. 모든 칸이 정본 ctxt 하나를 쓴다). 허브 시도 칸의 문구 — 글자는 정본 ctxt('311,689세대 부족(1년 적정물량의 4.2배)') 그대로이고, 괄호 덩어리만 줄 안에서
    끊기지 않게 묶는다(2026-10-05 대표 요청 — 좁은 두 칸 격자에서 말이 중간에 끊겼다)."""
    t = o['ctxt']
    i = t.find('(')
    if i <= 0 or not t.endswith(')'):
        return esc(t)
    return '%s<span class="zk">%s</span>' % (esc(t[:i]), esc(t[i:]))


# ── 부족 정도 막대(2026-10-05 대표 요청 — 단위는 같은 날 안 A′로 '1년 적정물량의 N배') ─────────────────────────────────────────────────────────
# '퍼센트가 클수록 나쁜지', '부족 17%와 여유 19%가 어떻게 다른지'가 숫자만으로는 안 보였다. 칸마다 한 축(왼쪽 남음 ↔ 오른쪽
# 모자람) 위에 그 지역의 순부족비를 점으로 찍는다. 구간 경계는 등급 컷(sido_zones.GRADE_CUTS)에서, 색은 등급 색(GRADE_COLOR)에서
# 만든다 — 손으로 적지 않는다. 축 양끝(비율 −1 · 2 = 남음 3배 · 모자람 6배)을 넘는 값은 끝에 붙인다.
GAUGE_LO, GAUGE_HI = -1.0, 2.0


def _gx(r):
    """비율 → 막대 위 가로 위치(%). 왼쪽이 부족, 오른쪽이 여유다(2026-10-06 대표 결정 — '부족할수록 오른쪽'은 같은 칸 신호등
    (적음 → 많음, 왼쪽 → 오른쪽)과 방향이 반대라 헷갈렸다. '오른쪽일수록 공급이 많다'로 홈 지도 범례와 함께 뒤집었다)."""
    return 100.0 * (GAUGE_HI - min(max(r, GAUGE_LO), GAUGE_HI)) / (GAUGE_HI - GAUGE_LO)


def _bands():
    """(등급 키, 비율 아래 끝, 위 끝) — 막대 왼쪽(심한 부족)부터."""
    cuts = sorted(SZ.GRADE_CUTS)                      # 0.0, 0.5, 1.0, 1.5
    edges = [GAUGE_LO] + cuts + [GAUGE_HI]
    keys = list(reversed(SZ.GRADE_KEYS))              # g0 … g4 (비율 오름차순)
    return list(reversed(list(zip(keys, edges, edges[1:]))))


def gauge_bg():
    """막대 바탕 — 등급 구간을 등급 색(옅게)으로 칠한 linear-gradient. 왼쪽이 심한 부족(g4), 오른쪽이 공급 여유(g0)."""
    stops = []
    for k, a, b in _bands():
        c = GRADE_COLOR[k] + '8c'                     # 55% 불투명 — 옅으면 구간이 갈려 보이지 않았다(375px 실측)
        stops.append('%s %.2f%% %.2f%%' % (c, _gx(b), _gx(a)))
    return 'linear-gradient(90deg,%s)' % ','.join(stops)


def gauge_html(o):
    """칸 하나의 부족 정도 막대(장식 — 같은 값을 글자로 이미 말하므로 aria-hidden)."""
    return ('<span class="zg" aria-hidden="true" style="background:%s"><span class="zg-m" style="left:%.1f%%"></span></span>'
            % (gauge_bg(), _gx(o['ratio'])))


def position_strip(z, calc):
    """리포트 머리의 '16개 시도 가운데 위치' 한 축(2026-12-01 참고 사이트 검토). 판정 문장은 '4.2배'가 다른 곳보다 큰지 말하지 못했다 —
    허브 칸의 막대(gauge_bg·_gx, 같은 축·같은 등급 구간) 위에 모든 시도를 눈금으로 찍고 이 지역만 굵은 표지와 이름을 단다.
    순위 숫자는 적지 않는다: 축은 배수이고 순위의 정본은 zone_order(등급군 → 절대량)라 둘이 어긋날 수 있다. 눈금 이름(컷)은 cut_mult."""
    me = [r for r in calc['zones'] if r['z'] == z][0]
    # 판정 보류 지역은 자리를 말하지 않는다 — 제 막대도 없고, 다른 지역 막대에 눈금도 찍지 않는다(2026-12-11). 막대 제목의 시도 수도
    # 판정한 곳만 센다(SZ.graded) — '16개 시도 가운데'라 적고 눈금을 15개만 찍으면 수가 어긋난다.
    if me.get('ratio') is None or not me.get('ctxt') or me.get('grade') == SZ.NO_GRADE_KEY:
        return ''
    pool = SZ.graded(calc['zones'])
    n_pool = len(pool)
    m = SZ.mult_str(SZ.need_mult(me['ratio'], calc['H']))
    lab = '%s %s %s' % (SZ.disp(z), m, me.get('cdir') or '')
    x = _gx(me['ratio'])
    ticks = ''.join('<i style="left:%.1f%%"></i>' % _gx(r['ratio']) for r in pool
                    if r['z'] != z and r.get('ratio') is not None)
    cuts = ''.join('<small style="left:%.1f%%">%s</small>' % (_gx(c), esc(SZ.cut_mult(c, calc['H']) if c else '0'))
                   for c in sorted(SZ.GRADE_CUTS))
    agg = z in SZ.AGG            # 전국·수도권·지방은 시도 가운데 하나가 아니라 견주는 대상이다
    return ('<div class="zpos"><h3>%d개 시도%s 위치</h3>'
            '<div class="zp-a" role="img" aria-label="%s" style="background:%s">%s'
            '<b class="zp-l" style="left:clamp(54px,%.1f%%,calc(100%% - 54px))">%s</b><span class="zp-m" style="left:%.1f%%"></span>'
            '<small class="zp-e">부족</small>%s<small class="zp-e zp-r">여유</small></div></div>'
            % (n_pool, '와 견준' if agg else ' 가운데',
               esc('%d개 시도%s %s의 자리 — %s. 왼쪽일수록 부족, 오른쪽일수록 여유'
                   % (n_pool, '와 견준' if agg else ' 가운데', SZ.disp(z), me['ctxt'])),
               gauge_bg(), ticks, x, esc(lab.strip()), x, cuts))


def gauge_legend_html(H=None):
    """막대 범례 한 줄 — 막대와 같은 순서(왼쪽 심한 부족 → 오른쪽 여유): '4.5배 이상 심각한 부족 · … · 1.5배 미만 균형 · 공급 여유'.
    경계·이름은 등급 컷(cut_mult)·등급 이름에서 만든다. 단위는 판정 문구와 같은 '1년 적정물량의 N배'(2026-10-05 안 A′)."""
    cuts = sorted(SZ.GRADE_CUTS)
    ms = [SZ.cut_mult(c, H) for c in cuts]           # 0배, 1.5배, 3배, 4.5배
    rng = {SZ.GRADE_KEYS[0]: '%s 이상 ' % ms[-1], SZ.GRADE_KEYS[-1]: '', SZ.GRADE_KEYS[-2]: '%s 미만 ' % ms[1]}
    keys = list(reversed(SZ.GRADE_KEYS))
    for i in range(2, len(keys) - 1):
        rng[keys[i]] = '%s~%s ' % (ms[i - 1], ms[i])
    spans = ['<span class="zg-l"><i style="background:%s8c"></i>%s%s</span>'
             % (GRADE_COLOR[k], esc(rng[k]), esc(SZ.GRADE_LABS[k])) for k, _, _ in _bands()]
    return '<p class="zg-legend">%s</p>' % ''.join(spans)


# ── 해마다의 입주 전망(2026-10-05 대표 요청 — '지금보다 1년·2년·3년 뒤가 중요하다') ────────────────────────────────
# 값은 sido_zones.yearly_supply(판정과 같은 식을 네 분기씩 나눈 것). 막대 높이는 적정의 OUT_MAX 배까지, 100% 선을 긋고
# 막대 색은 해마다 입주 신호등(light_of — 입주물량 문턱 70·130%)과 같다. 판정 등급 컷과 다른 값이라 등급 색을 빌리지 않는다.
OUT_MAX = 1.5


def _ob(pct):
    return min(max(pct, 0) / (OUT_MAX * 100.0), 1.0) * 100


def outlook_cells(yrs, ref_pct=None, ref_lab=None):
    """칸 묶음(허브·리포트 공용). ref_pct 를 주면 '3년 너머(인허가 환산, 참고)' 칸을 옅게 하나 더한다."""
    line = 100.0 / OUT_MAX
    cells = []
    # 해마다 칸은 동그라미와 같은 색·이름(light_of)을 막대 아래 글자로도 단다(색만으로 가르지 않는다). '… 너머' 참고 칸은 회색이다 —
    # 판정에 넣지 않는 참고값이고, 바로 위 줄의 강조('적정물량에 못 미칩니다', 문턱 PWARN_CUT 95%)와 신호등 문턱(70·130%)이 달라
    # 82% 가 '못 미칩니다' 아래에서 노랑으로 칠해졌다(2026-10-06 리뷰).
    items = [(y['pct'], '%d년 차 · %s' % (y['n'], light_of(y['pct'])[1]), '', light_of(y['pct'])[0]) for y in yrs]
    if ref_pct is not None:
        items.append((ref_pct, ref_lab, ' zo-ref', 'na'))
    for pct, lab, cls, key in items:
        cells.append('<span class="zo-i%s"><span class="zo-c"><span class="zo-b %s" style="height:%.1f%%"></span>'
                     '<span class="zo-l" style="bottom:%.1f%%"></span></span><span class="zo-p">%d%%</span><small>%s</small></span>'
                     % (cls, key, _ob(pct), line, pct, esc(lab)))
    return ''.join(cells)


def outlook_aria(yrs, ref_pct=None, ref_lab=None):
    """해마다 입주 그림(role=img)의 읽어 줄 글 — 그림 칸과 같은 값: 해마다의 퍼센트와 상태 낱말(적음·보통·많음 — 허브 신호등의
    SZ.lights_aria 와 같은 꼴), '… 너머' 참고 칸이 있으면 그 퍼센트까지(전수리뷰 Z1-11). img 의 자식(막대 아래 상태 글자·회색 칸)은
    보조기술에 읽히지 않아, 예전 글('적정 대비 입주 1년 차 96%, …')로는 그 지역이 적음·보통·많음 가운데 어디인지 들을 수 없었다."""
    out = SZ.lights_aria(yrs)
    if ref_pct is not None:
        out += ', %s(참고) %d%%' % (ref_lab, ref_pct)
    return out


# ── 해마다 입주 신호등(2026-10-05 대표 요청 — '부족·균형 태그보다 신호등 3개로 3년을 한눈에') ─────────────────────────
# 지역 목록 칸(허브·리포트 '다른 지역')의 판정 태그를 대신하고, 시도 리포트 머리에도 둔다. 동그라미 하나가 한 해(1·2·3년 차)이고
# 색은 그해 입주 추정 ÷ 적정물량을 **입주물량 문턱 정본**(sido_zones.occ_level — OCC_LO_PCT·OCC_HI_PCT, 홈 입주물량 표·/moveins/
# 와 같은 70%·130%)으로 가른다. 판정 등급 컷(1.5배)을 빌리지 않는 까닭: 판정은 지난 4년 덜 지은 몫까지 더한 3년 합계라
# 해마다의 입주와 다른 양이다(대표 결정 — 2026-10-05, 70%·130% 안). 동그라미 안 숫자(1·2·3)는 색을 못 가르는 사람도 해를 읽게 한다.
LIGHT = SZ.LIGHT           # 정본은 sido_zones(홈 판정 카드와 같은 값) — 여기서는 이름만 빌린다
light_of = SZ.light_of
lights_aria = SZ.lights_aria


def lights_html(yrs):
    """동그라미 세 개(장식이 아니다 — role=img 와 aria-label 로 해마다 상태·퍼센트를 말한다). 지역 칸(허브·리포트 '다른 지역')용."""
    if not yrs:
        return ''
    dots = ''.join('<span class="zl-d %s">%d</span>' % (light_of(y['pct'])[0], y['n']) for y in yrs)
    return '<span class="zl" role="img" aria-label="%s">%s</span>' % (esc(lights_aria(yrs)), dots)


def lights_legend_html(n):
    """신호등 범례 한 줄 — 문턱·이름은 sido_zones.light_legend(OCC_LO_PCT·OCC_HI_PCT·LIGHT)에서 만든다(손 숫자 금지)."""
    yrs = '·'.join(str(i) for i in range(1, n + 1))
    spans = ''.join('<span class="zg-l"><span class="zl-d %s" aria-hidden="true"></span>%s %s</span>' % (k, r, lab)
                    for k, r, lab in SZ.light_legend())
    return ('<p class="zl-legend"><span class="zl-cap">동그라미: %s</span>%s</p>'
            % (esc(SZ.LIGHT_CAP % yrs), spans))


def outlook_block(yrs, pbr=None, H=None):
    """시도 리포트의 해마다 입주 전망 블록 — 해마다 기간을 밝히고, 3년 너머 인허가 환산(pbr, 참고)을 옅은 칸으로 붙인다."""
    if not yrs:
        return ''
    # 설명은 막대 아래 한 줄(2026-10-06 대표 지적 — 문턱·기간·참고값 설명이 다섯 줄이라 장황했다). 문턱은 막대 아래 상태 글자
    # (적음·보통·많음)가 이미 말하고, 3년 너머가 참고값이라는 말은 바로 위 split 블록의 '참고' 줄이 한다.
    y1 = yrs[0]
    ref_pct = None if pbr is None else SZ.pbr_pct(pbr)   # 리포트 '… 너머' 줄과 같은 정수 — calc 가 원값을 싣는다(전수리뷰 Z1-3)
    beyond = '%g년 너머' % ((SZ.LEAD_Q if H is None else H) / 4.0)   # split_text 의 '… 너머' 줄과 같은 연수
    return ('<div class="zout"><h3>앞으로 해마다 들어올 입주(1년 적정물량 대비)</h3>'
            '<div class="zo zo-lg" role="img" aria-label="%s">%s</div>'
            '<p class="zo-note">가로선 = 1년 적정물량 · 1년 차 = %s~%s · 회색 = 참고값</p></div>'
            % (esc(outlook_aria(yrs, ref_pct, beyond)), outlook_cells(yrs, ref_pct, beyond),
               esc(SZ.quarter_text(y1['from'])), esc(SZ.quarter_text(y1['to']))))


GAUGE_NOTE = '막대: 쌓인 부족이 1년 적정물량의 몇 배인지 — 왼쪽일수록 부족, 오른쪽 파란 구간은 남음.'


def find_box():
    """허브 머리의 찾기 상자 — 콘텐츠 허브와 같은 글자(make_content_pages.FIND_BOX). 모양(.findbox)은 app.css 에 있다."""
    import make_content_pages as CP   # 순환 가져오기를 피해 쓸 때 가져온다(make_content_pages 가 이 모듈을 쓴다)
    return CP.FIND_BOX


def build_hub(calc, stats=None):
    agg = [z for z in calc['zones'] if z['agg']]
    # 시도 목록은 고정 순서로 보여준다(2026-09-13 대표 결정) — calc() 가 이미
    # sido_zones.DISPLAY_ORDER 순서로 zones 를 낸다. 여기서 다시 정렬하지 않는다.
    # 예전의 정렬 토글은 뺐다: 목록은 순위가 아니고, 순위는 zone_order() 가 말한다.
    sido = [z for z in calc['zones'] if not z['agg']]
    Lq = SZ.qidx(int(calc['L'][:4]), int(calc['L'][-1]))
    outl = {z['z']: (SZ.yearly_supply(stats, z['z'], Lq, calc['H']) if stats else []) for z in calc['zones']}
    # 머리 설명(= 설명 메타). 옛 '…정리했습니다. 실적은 국토교통부 준공, 앞으로 12분기는 착공 실적 기준. 기준 2026Q2.'는
    # 끊긴 명사구·분기 수·원시 분기 키가 섞여 지저분했다(2026-10-05 대표 요청) — 연수·기준 분기는 판정 값에서 만든다.
    yrs = '%g년' % (calc['H'] / 4.0)
    desc = ('%d개 시도의 앞으로 %s 아파트 공급이 적정물량에 견줘 얼마나 모자라거나 남는지 보여 줍니다. '
            '지난 공급은 국토교통부 준공 실적, 앞으로 %s은 착공 실적으로 셉니다. %s 기준입니다.'
            % (len(sido), yrs, yrs, calc.get('Ltxt') or calc['L']))
    h = [head('시도별 공급', desc, '시도별 아파트 공급 분석',
              url=SITE + '/zone/', crumb=False, desk='read')]
    h.append('<header class="zhead"><div class="wrap">'
             '<nav class="crumb"><a href="/">아공맵</a> › <b>시도 공급 분석</b></nav>'
             '<h1>시도별 아파트 공급</h1>'
             '<p class="zlead zlead-s">앞으로 %s 공급 · %s 기준<br><span class="z-hint">지역을 누르면 그 지역 리포트가 열립니다.</span></p>'
             '%s</div></header><main id="main">' % (esc(yrs), esc(calc.get('Ltxt') or calc['L']), find_box()))
    # 2026-10-06 대표 요청('텍스트 보다가 볼장 다보고 이탈하겠다'): 머리는 한 줄(긴 설명은 설명 메타에만), 칸을 바로 보이고
    # 막대·동그라미 읽는 법은 목록 아래(.zread)로 내렸다. '누르면 리포트' 안내는 머리 한 줄 — 칸마다 화살표·글을 달지 않는다(10-05 결정).
    ny = max([len(v) for v in outl.values()] or [0])
    h.append('<section><div class="wrap"><h2>전국·수도권·지방</h2><div class="zlinks">')
    # 판정 태그(.sc-tier)는 칸에서 뺐다 — 그 자리를 해마다 입주 신호등이 맡는다(2026-10-05 대표 결정). 판정은 지도 색·리포트 본문에 남는다.
    for o in agg:
        h.append('<a href="/zone/%s/"><b>%s</b>%s<i class="zv %s">%s</i>%s</a>'
                 % (urllib.parse.quote(o['z']), esc(SZ.disp(o['z'])), lights_html(outl[o['z']]), o['grade'],
                    card_html(o) if o.get('ctxt') else esc(o['rtxt']), gauge_html(o)))
    h.append('</div><h2 class="z17">%d개 시도</h2>' % len(sido) +
             ''
             '<div class="zlinks" id="sido-list">')
    for o in sido:
        if o['grade'] == SZ.NO_GRADE_KEY:
            h.append(no_grade_cell(o))
            continue
        # 칸의 data-gi·data-tot(옛 정렬 토글이 읽던 등급·세대수)는 토글을 뺀 뒤 읽는 곳이 없어 걷었다(전수리뷰 Z1 overflow).
        h.append('<a href="/zone/%s/"><b>%s</b>%s<i class="zv %s">%s</i>%s</a>'
                 % (urllib.parse.quote(o['z']), esc(SZ.disp(o['z'])), lights_html(outl[o['z']]), o['grade'],
                    card_html(o), gauge_html(o)))
    h.append('</div></div></section>')
    # 이달의 통계 진입점(2026-09-15 점검 후속 ④) — 매달 정부 통계를 대조하는 사람에게 가장 맞는
    # 화면인데 허브에서 가는 길이 없었다. 예전엔 제 절('매달 발표되는 통계') + 4열 격자에 카드 한 장이라 페이지 끝의 무게만
    # 늘렸다(2026-11-07 디자인 검수 reports-13) — '읽는 법' 아래 한 줄 링크로 둔다.
    h.append('<section class="zread"><div class="wrap"><h2>읽는 법</h2>%s<p class="zg-note">%s</p>%s'
             '<p class="zsub zmonthly"><a href="/monthly/">이달의 통계 →</a> 시도별 매매·인허가·입주물량·미분양·전세가율을 '
             '한 화면에서 봅니다.</p></div></section>'
             % (lights_legend_html(ny) if ny else '',
                esc(GAUGE_NOTE), gauge_legend_html(calc['H'])))
    h.append(FOOT)
    return ''.join(h)


HOME_STAMP = os.path.join(ROOT, 'tools', 'data', '.home_stamp')


def _home_lastmod(today):
    """홈·/weekly/의 lastmod. data-core.js 내용이 바뀐 날만 오늘로 민다.

    두 페이지는 data-core.js(ADV.weekly.sgg 최신 주차, ADV.sido)를 그려서 만든다.
    파일 해시를 도장으로 남겨, 내용이 같은 날은 옛 날짜를 유지한다.

    해시 전에 공유 그림 주소의 판(`share/….png?v=…`)을 가린다. 주간 카드 생성기는 게이트 뒤에 돌며 restamp_share 로
    data-core.js 의 그 판만 고쳐 쓰는데(같은 회차 안에서 카드와 주소를 맞춤), 이 도장은 그보다 먼저 찍혀 커밋되는
    해시와 파일이 어긋났다. 그래서 새 주차 다음 날 내용이 그대로인데도 홈·/weekly/ lastmod 가 한 번 더 오르고 커밋·
    IndexNow 가 생겼다(통합 검토). 판은 카드가 바뀔 때만 바뀌고, 그 회차엔 주간 데이터도 함께 바뀌어 해시가 어차피 달라진다.
    """
    import hashlib
    try:
        raw = io.open(os.path.join(ROOT, 'data-core.js'), 'rb').read()
    except IOError:
        return today
    raw = re.sub(rb'(share/[\w.-]+\.png)\?v=[0-9A-Za-z-]+', rb'\1?v=', raw)
    h = hashlib.sha1(raw).hexdigest()[:16]
    prev = ''
    try:
        prev = io.open(HOME_STAMP, encoding='utf-8').read().strip()
    except IOError:
        pass
    old_h, _, old_d = prev.partition(' ')
    if old_h == h and old_d:
        return old_d
    try:
        os.makedirs(os.path.dirname(HOME_STAMP), exist_ok=True)
        io.open(HOME_STAMP, 'w', encoding='utf-8').write('%s %s' % (h, today))
    except IOError:
        pass
    return today


def update_sitemap(names, lastmods, hub_lastmod, home_lastmod):
    """/zone/ 항목을 통째로 갈아 끼운다.

    옛 생활권 31곳 URL이 남아 있으면 색인에 404가 쌓인다 — 먼저 전부 지우고
    새 시도 목록만 넣는다(리다이렉트는 두지 않기로 함, 2026-08-06 사용자 결정).
    이후 2026-09-10 광주·전남 통합 때는 옛 두 주소(zone/광주/, zone/전남/)를 손으로 만든
    리다이렉트 페이지로 남겼다 — sitemap 에는 넣지 않는다.

    ⚠️ lastmod는 **페이지별로 실제 내용이 바뀐 날**이다. 오늘 날짜를 일괄로 박으면
    안 바뀐 날에도 /zone/ 줄이 전부 매일 달라져 커밋되고, 검색엔진엔 '매일 전부 갱신'이라는
    틀린 신호가 간다. home_lastmod(홈·/weekly/)는 _home_lastmod 도장이 정한 날이라 늘 들어온다 —
    data-core.js 내용이 같으면 옛 날짜, 바뀌면 오늘(전수리뷰 Z1-13: 예전 독스트링의 '아니면 None'은 2026-08-07
    _home_lastmod 도입 전 이야기다).
    """
    p = os.path.join(ROOT, 'sitemap.xml')
    x = io.open(p, encoding='utf-8').read()
    x = re.sub(r'\s*<url>\s*<loc>[^<]*/zone/[^<]*</loc>.*?</url>', '', x, flags=re.S)
    if home_lastmod:
        for loc in ('%s/' % SITE, '%s/weekly/' % SITE):
            x = re.sub(r'(<loc>%s</loc>\s*<lastmod>)[^<]*(</lastmod>)' % re.escape(loc),
                       r'\g<1>%s\g<2>' % home_lastmod, x)
    block = ('\n  <url>\n    <loc>%s/zone/</loc>\n    <lastmod>%s</lastmod>\n'
             '    <changefreq>weekly</changefreq>\n    <priority>0.8</priority>\n  </url>'
             % (SITE, hub_lastmod))
    block += ''.join(
        '\n  <url>\n    <loc>%s/zone/%s/</loc>\n    <lastmod>%s</lastmod>\n'
        '    <changefreq>weekly</changefreq>\n    <priority>0.7</priority>\n  </url>'
        % (SITE, urllib.parse.quote(n), lastmods[n]) for n in names)
    x = x.replace('</urlset>', block + '\n</urlset>')
    io.open(p, 'w', encoding='utf-8', newline='\n').write(x)


def main():
    adv, stats = load()
    calc = adv.get('sido')
    assert calc and calc.get('zones'), 'ADV.sido가 없다 — update_adv_data.py --seed-sido 먼저'
    # ⚠️ 점수(ADV.sido)와 표(STATS)가 같은 시점이어야 한다. sido 가드가 옛 점수를
    # 보존한 회차에 STATS만 새로 들어오면, 한 페이지 안에 옛 등급과 새 표가 섞여
    # 스스로 모순된 페이지가 구워진다(2026-08-07 감사).
    _live = SZ.calc(stats)
    if _live['L'] != calc['L'] or _live['H'] != calc['H']:
        raise SystemExit('ABORT: ADV.sido(실적~%s, %d분기)와 STATS(실적~%s, %d분기)의 '
                         '시점이 다르다 — --seed-sido로 점수를 먼저 맞출 것.'
                         % (calc['L'], calc['H'], _live['L'], _live['H']))
    # ⚠️ L·H는 '전국' 시리즈에서만 나온다. 지역명 개편 등으로 **일부 시도만** 결측이
    # 되면 L·H는 그대로라 위 게이트를 통과하는데, 그 상태로 구우면 등급 카드는 옛
    # 점수(24,297세대 부족)인데 분기 표는 전 칸 0인 자가당착 페이지가 나온다
    # (2026-08-07 감사에서 울산으로 재현). 지역 구성까지 같은지 본다.
    # ⚠️ H는 착공 끝 − 준공 끝 + 리드타임이라, 두 시리즈가 같은 분기에서 끝나야
    # H == lead가 된다. 한쪽만 늦게 들어온 회차(부분 수집)에는 H가 11(착공 늦음) 또는 13(준공 늦음)이
    # 되고 등급이 3곳까지 조용히 바뀌는데 테스트·게이트가 전부 통과했다(2026-08-07·08 감사).
    # 준공(KOSIS DT_MLTM_5373)과 착공(DT_MLTM_5387)은 **다른 표**라 따로 받는다 — 한쪽만 실패하거나 원천이
    # 늦으면 어긋난다(08-07 '착공만 늦게 도착' 사례). 수집 쪽 update_adv_data._hold_horizon 이 먼저 되돌리고,
    # 이 ABORT 는 마지막 방어선이다 — 지우지 않는다(전수리뷰 Z1-13: 예전 주석은 '같은 표의 두 열이라 늘 함께 도착'이라 적었다).
    if _live['H'] != _live['lead']:
        raise SystemExit('ABORT: 준공(~%s)과 착공(~%s)의 끝 분기가 달라 H=%d다(정상 %d) — '
                         '한쪽만 수집된 회차로 보인다. 데이터를 먼저 맞출 것.'
                         % (_live['L'], _live['S'], _live['H'], _live['lead']))
    if _live.get('missing'):
        raise SystemExit('ABORT: STATS 준공·착공에서 %d곳이 결측이다(%s) — 데이터를 '
                         '먼저 복구할 것.' % (len(_live['missing']), ', '.join(_live['missing'])))
    if {z['z'] for z in _live['zones']} != {z['z'] for z in calc['zones']}:
        raise SystemExit('ABORT: ADV.sido의 지역 구성(%d곳)과 STATS로 다시 센 구성(%d곳)이 '
                         '다르다 — --seed-sido로 점수를 먼저 맞출 것.'
                         % (len(calc['zones']), len(_live['zones'])))
    pq = price_quarters(adv)
    names = [z['z'] for z in calc['zones']]
    # 시군구 이름표 — /weekly/ 표와 같은 출처(MW.load: 홈 스크립트의 SGG_QNAME). 못 읽으면 주간 표만 빼고 굽는다.
    try:
        sgg_names = MW.load()[1]
    except (SystemExit, Exception) as e:   # MW.load 는 이름표가 없으면 SystemExit — 이 생성기는 죽지 않는다
        print('  ⚠️ 시군구 이름표를 못 읽어 시도 리포트의 주간 표를 뺀다: %s' % e)
        sgg_names = None
    zm_ctx = zone_map_ctx()   # 시세 지도에 쓰는 홈 상수(전국 배치·만색 기준) — 한 번 읽는다

    # 옛 생활권 디렉터리 정리. 이름이 통째로 바뀌었으므로 남겨두면 stale 페이지가
    # 색인에 그대로 남는다(리다이렉트도 두지 않기로 함 — 2026-08-06 사용자 결정).
    # 통합으로 사라진 지역은 **지우지 않고 안내 페이지로 바꾼다**(2026-09-10).
    # /zone/광주/ 는 검색·블로그·카톡에 남아 있어, 지우면 그 링크가 전부 404가
    # 된다. 사용자가 '광주'를 찾아온 것 자체가 정당한 요청이므로 어디로 갔는지
    # 알려주고 보낸다. canonical을 새 주소로 걸어 검색엔진에도 이전을 알린다.
    # MERGED_INTO는 모듈 수준 정의를 쓴다(병합 안내와 같은 목록).
    gone = []
    if os.path.isdir(OUT):
        for d in os.listdir(OUT):
            p = os.path.join(OUT, d)
            if not os.path.isdir(p) or d in names:
                continue
            if d in MERGED_INTO:
                _write_merged_stub(p, d, MERGED_INTO[d])
                gone.append('%s→안내' % d)
            else:
                shutil.rmtree(p); gone.append(d)
    os.makedirs(OUT, exist_ok=True)

    today = _today()
    lastmods, changed = {}, 0
    for z in names:
        d = os.path.join(OUT, z)
        os.makedirs(d, exist_ok=True)
        fp = os.path.join(d, 'index.html')
        html, lm, ch = keep_dates(build_page(z, calc, stats, pq, calc['zones'], adv.get('weekly'), names=sgg_names,
                                             monthly=adv.get('monthly'), maps=zm_ctx),
                                  read_old(fp), today)
        if ch:
            changed += 1
        lastmods[z] = lm
        io.open(fp, 'w', encoding='utf-8', newline='\n').write(html)
    hub_fp = os.path.join(OUT, 'index.html')
    hub, hub_lm, hub_ch = keep_dates(build_hub(calc, stats), read_old(hub_fp), today)
    io.open(hub_fp, 'w', encoding='utf-8', newline='\n').write(hub)
    # 리포트 전부가 공유하는 표 동작 스크립트. 페이지와 같은 실행에서 함께 써야
    # '마크업은 새 판, 스크립트는 옛 판'이 생기지 않는다.
    io.open(os.path.join(OUT, 'zone.js'), 'w', encoding='utf-8',
            newline='\n').write(zone_js())
    # ⚠️ 홈·/weekly/ lastmod를 zone 변경에만 묶으면 안 된다. 주간 회차가 새로 들어온
    # 날 홈 히어로 지도와 /weekly/ 지도는 실제로 바뀌는데 zone 리포트는 분기 준공·착공만
    # 읽으므로 changed=0이 되고, 두 페이지 lastmod가 영영 안 움직인다(2026-08-07 감사).
    # data-core.js의 내용 해시로 판정한다 — 그게 두 페이지의 실제 입력이다.
    home_lm = _home_lastmod(today)
    update_sitemap(names, lastmods, hub_lm, home_lm)

    print('지역 페이지 %d개 + 허브 (실적~%s, 미래 %d분기) — 내용 변경 %d개'
          % (len(names), calc['L'], calc['H'], changed))
    if gone:
        print('옛 생활권 디렉터리 %d개 삭제: %s' % (len(gone), ', '.join(sorted(gone))))
    return 0


if __name__ == '__main__':
    sys.exit(main())
