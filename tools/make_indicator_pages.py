# -*- coding: utf-8 -*-
"""지표별 정적 랜딩 페이지 생성기 — /jeonse-ratio/(전세가율), /moveins/(입주물량).

zone 페이지와 같은 모델: 배치가 실데이터를 표·요약 문장으로 구워 넣은 완결
페이지를 재생성한다. 빈 차트 껍데기(thin content)가 아니라 JS 없이도 내용이
온전해야 검색엔진이 지표 페이지로 인정한다. 대상 지표는 검색 수요가 실재하는
것만 — 기본통계 전 계열을 페이지로 찍으면 얇은 유사 페이지 무더기가 된다
(2026-07-29 사용자 합의: 전세가율·입주물량 2종만).

결정성: 본문 날짜는 전부 데이터 시점에서 유도한다. JSON-LD dateModified·sitemap lastmod 만 **내용이 바뀐 날**(KST
오늘)이고, /zone/·/monthly/ 와 같은 make_sido_pages.keep_dates 가 날짜만 다른 재생성을 옛 파일 그대로 둔다 — 데이터가 안
바뀐 실행은 바이트 동일 출력 → git diff 없음 → 커밋 없음(전수 리뷰 #18: 예전엔 데이터 기준월 1일을 dateModified 로 적어,
그 판이 생길 수 없는 과거 날짜를 말하고 본문이 바뀐 회차에도 lastmod 가 안 움직였다).

실행: python tools/make_indicator_pages.py   # 생성 + sitemap 갱신
"""
import datetime
import html as _html
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sido_zones as SZ  # noqa: E402
import kst as KST  # noqa: E402  오늘(KST) — 생성기가 찍는 날짜의 단일 출처
import site_nav as N  # noqa: E402  하단 탭바 정본(C2)
import robots_meta as RM  # noqa: E402  검색 로봇 메타 정본(D2)
import ga_tag as GT  # noqa: E402  GA 내부 트래픽 표식 정본(백로그 48)
import adv_io as AIO  # noqa: E402  data.js ADV·STATS 읽기 정본(백로그 61-A)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = 'https://www.agongmap.co.kr'
PUBLISHED = '2026-07-29'   # 페이지 최초 공개일(고정)

# 2026-09-10 광주·전남 통합으로 16곳이 됐다(이름은 이력상 SIDO17을 유지).
# ⚠️ 순서는 화면 표시용이라 손으로 둔다. 다만 **집합**은 모델과 같아야 한다 —
# 여기서 한 곳이 빠지면 아래 nat26/nat27 전국 합계가 그만큼 적게 나오는데, 표는
# 멀쩡해 보인다. 2026-09-12 에 같은 유형이 세 군데서 나왔다(사이클 전세가율 차트
# 355d767 · 홈 표 모드 MATRIX_REGIONS · 홈 주간 타일). 전부 '모르는 지역을 조용히
# 건너뛰는' 구조였고 아무것도 빨개지지 않았다. 그래서 시작할 때 대조하고 죽는다.
SIDO17 = ['서울', '경기', '인천', '부산', '대구', '전남광주', '대전', '울산', '세종',
          '강원', '충북', '충남', '전북', '경북', '경남', '제주']
_MODEL = set(z for z in SZ.ORDER if z not in SZ.AGG)
if set(SIDO17) != _MODEL:
    raise SystemExit('SIDO17이 모델과 다르다 — 차이 %s (sido_zones.ORDER 기준으로 맞출 것)'
                     % sorted(set(SIDO17) ^ _MODEL))


def load():
    adv = AIO.load_adv(os.path.join(ROOT, 'data.js'))
    # 전세가율은 기본통계 파일(data-rest.json)에서 읽는다 — split_data 가 원천 계열을 그대로 싣는다. 예전엔 홈 코어
    # (data-core.js)의 STATS 를 읽었는데, 홈 첫 화면이 쓰지 않아 2026-09-27 코어에서 뺐다(홈 마케팅 검수 B11 다이어트).
    sts = json.load(io.open(os.path.join(ROOT, 'data-rest.json'), encoding='utf-8'))['STATS']
    return adv, sts


def num(v):
    # JS Math.round와 같은 half-up. 파이썬 기본 round()는 은행가 반올림이라
    # 같은 값이 홈과 1 차이가 났다(2026-08-08 감사, zone 페이지와 같은 원인).
    import math as _m
    return format(int(_m.floor(float(v) + 0.5)), ',')


def updown(a, b, tol=0.03):
    """방향어는 반드시 데이터로 판정한다.

    ⚠️ 2026-08-01 실사고: '줄어든다'를 본문에 박아뒀는데 데이터가 105,950 →
    115,411(증가)로 바뀌어 라이브에 정반대 문장이 걸렸다. 매주 재생성되는
    페이지에 방향·비교 단정어를 하드코딩하면 언젠가 반드시 뒤집힌다.
    변화폭이 tol(기본 3%) 안이면 '거의 그대로'로 — 1% 차이를 '늘어난다'고
    쓰면 그것도 과장이다."""
    if not a or not b:
        return '이어진다'
    if abs(b - a) <= abs(a) * tol:
        return '거의 그대로다'
    return '늘어난다' if b > a else '줄어든다'


def ga(w):
    """주격 조사 — 받침 있으면 '이', 없으면 '가' (전남이/경기가)."""
    c = ord(w[-1])
    return w + ('이' if 0xAC00 <= c <= 0xD7A3 and (c - 0xAC00) % 28 else '가')


def neun(w):
    """보조사 — 받침 있으면 '은', 없으면 '는' (세종은/제주는)."""
    c = ord(w[-1])
    return w + ('은' if 0xAC00 <= c <= 0xD7A3 and (c - 0xAC00) % 28 else '는')


def names_text(names):
    """지역 이름 여럿을 문장 속 나열로 — ['서울'] → '서울', ['서울', '세종'] → '서울과 세종', 셋 이상 → '서울, 세종과 제주'.
    조사(ga·neun)는 부르는 쪽이 끝 이름 뒤에 붙인다. '·'로 잇지 않는다 — 화면 이름 '광주·전남'이 셋으로 읽힌다(전수리뷰 Z1-10)."""
    if len(names) == 1:
        return names[0]
    c = ord(names[-2][-1])
    wa = '과' if 0xAC00 <= c <= 0xD7A3 and (c - 0xAC00) % 28 else '와'
    return '%s%s %s' % (', '.join(names[:-1]), wa, names[-1])


def shown1(v):
    """전세가율 표시값(소수 첫째 자리) — 표 칸('%.1f%%')과 같은 값. 가장 높은·낮은 곳의 동률을 이 값으로 가린다(전수리뷰 Z1-10)."""
    return float('%.1f' % v)


# 표두를 눌러 정렬하는 스크립트(id="utable" 표 하나에 붙는다). SHELL 페이지(/moveins/·/jeonse-ratio/)와 /weekly/ 시군구
# 전체 표(make_weekly_page.table_html)가 같은 것을 쓴다 — 정렬 관례를 한 곳에 둔다(홈 마케팅 검수 C10②, 2026-09-27).
SORT_SCRIPT = """<script>
(function(){
  var t=document.getElementById('utable'); if(!t) return;
  var tb=t.tBodies[0], ths=t.tHead.rows[0].cells, cur=-1, dir=1;
  /* 칸에 data-v 가 있으면 그 값으로 정렬한다 — '▲3'·'▼2' 처럼 글자로는 부호가 안 읽히는 칸(/weekly/ 순위 이동).
     ⚠️ 예전엔 parseFloat(...)||-1e9 라 0 이 '값 없음'(-1e9)으로 밀려 맨 끝에 섰다 — 주간 변동률 표는 0.00 이
     흔하다(홈 마케팅 검수 C10②, 2026-09-27). 숫자가 아닐 때만 맨 끝으로 보낸다. */
  function val(row,k,isNum){
    var c=row.cells[k], d=c.getAttribute('data-v'), s=(d!=null?d:c.textContent).trim();
    if(!isNum) return s;
    var n=parseFloat(s.replace(/[^0-9.-]/g,''));
    return isNaN(n) ? -1e9 : n;
  }
  /* 마우스로만 정렬되던 것을 키보드에서도 되게 한다 — 안내문이 '표두를 누르면 정렬'인데
     탭으로는 표두에 닿지도 않았다(2026-08-08 감사). aria-sort로 현재 정렬 상태도 알린다. */
  Array.prototype.forEach.call(ths, function(h,i){
    h.setAttribute('scope','col');
    /* ⚠️ role="button"을 주면 columnheader 역할이 사라져 열 머리 연결이 끊기고
       aria-sort도 무효가 된다(columnheader/rowheader에서만 유효). 키보드 접근은
       tabindex + keydown으로 충분하다(2026-08-08 감사). */
    h.tabIndex=0;
    h.setAttribute('aria-sort','none');
    h.title='누르면 이 열로 정렬';
    function sort(){
      var isNum=h.hasAttribute('data-num');
      dir=(cur===i)?-dir:-1; cur=i;
      var rows=Array.prototype.slice.call(tb.rows).filter(function(r){return !r.classList.contains('agg')});
      var aggs=Array.prototype.slice.call(tb.rows).filter(function(r){return r.classList.contains('agg')});
      rows.sort(function(a,b){var x=val(a,i,isNum),y=val(b,i,isNum);return (x<y?-1:x>y?1:0)*dir;});
      aggs.concat(rows).forEach(function(r){tb.appendChild(r);});
      Array.prototype.forEach.call(ths,function(o){o.setAttribute('aria-sort','none');});
      h.setAttribute('aria-sort', dir>0?'ascending':'descending');
    }
    h.addEventListener('click', sort);
    h.addEventListener('keydown', function(e){
      if(e.key==='Enter'||e.key===' '){ e.preventDefault(); sort(); }
    });
  });
  /* 행 머리(지역명)를 프로그램적으로 붙인다 — 20열 표에서 이게 없으면 스크린리더가
     칸을 읽을 때 어느 지역인지 말하지 않는다. */
  Array.prototype.forEach.call(tb.rows, function(r){
    var c=r.cells[0]; if(!c || c.tagName==='TH') return;
    var th=document.createElement('th'); th.scope='row'; th.innerHTML=c.innerHTML;
    th.className=c.className; c.parentNode.replaceChild(th,c);
  });
})();
</script>"""


# ---- 공통 템플릿 ----------------------------------------------------------
# zone 페이지와 같은 뼈대·팔레트. CSS 인라인(자기완결) — app.css에 묶지 않는 건
# zone 페이지와 같은 이유(페이지 단독 캐시·앱 셸과 수명 분리).
# 하단 탭바는 '시세'(식별자 stats, /#stats) 탭을 켠다(.nav-btn.on) — 이 뼈대를 쓰는 /monthly/·/moveins/·/jeonse-ratio/ 는
# 홈 시세 탭 아래의 읽을거리인데 켜진 탭이 없어 사이트의 어느 메뉴인지 보이지 않았다(홈 마케팅 검수 A5·IA-6 1단계,
# 2026-09-27). 탭바 마크업·라벨은 site_nav.bottomnav 가 정본이다(C2 — '통계' → '시세').
SHELL = """<!DOCTYPE html>
<html lang="ko">
<head>
<!-- charset은 <head> 첫 줄이어야 한다 — 인코딩 프리스캔이 앞 1024바이트만 보는데
     아래 한글 주석이 앞에 끼면 선언이 그 밖으로 밀린다(2026-08-15 리뷰). -->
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
if(localStorage.getItem('ga_off'))window['ga-disable-G-3FJNG6G1F3']=true;
}catch(e){}
</script>
__GAINT__
<script async src="https://www.googletagmanager.com/gtag/js?id=G-3FJNG6G1F3"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());__GACFG__</script>
<meta name="viewport" content="width=device-width, initial-scale=1.0">
__ROBOTS__
<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.css" media="print" onload="this.media='all'">
<noscript><link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.css"></noscript>
<title>__TITLE__</title>
<meta name="description" content="__DESC__">
<link rel="canonical" href="__URL__">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="icon" type="image/png" href="/app_icon.png">
<meta name="theme-color" content="__THEME__">
<meta property="og:type" content="article">
<meta property="og:title" content="__OGTITLE__">
<meta property="og:description" content="__DESC__">
<meta property="og:url" content="__URL__">
<meta property="og:image" content="https://www.agongmap.co.kr/og-brand.png">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">__LD__</script>
<style>@font-face{font-family:'Agong Fallback';src:local('Noto Sans CJK KR'),local('NotoSansCJKkr-Regular'),local('Noto Sans KR'),local('NotoSansKR-Regular');size-adjust:94%;ascent-override:101%;descent-override:26.4%;line-gap-override:0%;unicode-range:U+1100-11FF,U+3130-318F,U+AC00-D7A3}

:root{--ink:#131e24;--ink2:#4c5f66;--paper:#f4f6f5;--paper2:#e9edeb;--muted:#5e6f74;--line:#c4cec9;--up:#a93226;--dn:#1a5276;__TOKENS__;__BRAND__;__SERIES__}
*{margin:0;padding:0;box-sizing:border-box}
b,strong{font-weight:600}
body{background:var(--paper);color:var(--ink);word-break:keep-all;overflow-wrap:break-word;
 font-family:'Pretendard Variable','Pretendard','Agong Fallback',-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;
 line-height:1.75;-webkit-font-smoothing:antialiased;padding-bottom:66px}
.wrap{max-width:var(--col-read);margin:0 auto;padding:0 22px}
header{padding:44px 0 24px;text-align:center}
.chip{display:inline-block;font-size:13px;font-weight:600;color:#fff;background:var(--brand);padding:5px 14px;margin-bottom:14px}
h1{font-size:var(--h1-doc);font-weight:700;letter-spacing:-.02em;line-height:1.28;margin-bottom:12px}
.lead{font-size:var(--fs-read);color:var(--ink2)}
.big{font-size:clamp(34px,9vw,48px);font-weight:700;letter-spacing:-.02em;margin:6px 0 2px}
.bigsub{font-size:13.5px;color:var(--muted)}
/* 머리 기준 줄의 조각은 통째로 넘긴다 — 구분점이 줄 끝에 매달리거나 '+1.0%p' 만 홀로 둘째 줄에 떨어졌다(2026-11-07 디자인 검수 indicators-8).
   큰 숫자의 단위는 숫자 옆에(indicators-9 — /moveins/ 의 236,618 이 세대인지 괄호 끝까지 읽어야 알았다). */
.bigsub .nw{white-space:nowrap}.bigsub .bigd{display:inline-block;margin-top:2px;font-size:var(--fs-dense);color:var(--ink2);font-weight:600}
.big small{font-size:.42em;font-weight:500;color:var(--muted);margin-left:4px;letter-spacing:0}
section{padding:20px 0}
h2{font-size:20px;font-weight:700;letter-spacing:-.02em;margin-bottom:10px}
/* 절 경계가 보이게 제목 위 여백(2026-10-30 디자인 리뷰 — 앞 문단·주석 밑에 붙어 있었다). 첫 절은 머리 바로 아래라 빼지 않는다. */
section+section h2{margin-top:12px}
@media(min-width:1024px){.tbl-wrap.tbl-narrow{max-width:560px}}
.note-more{margin-top:4px}.note-more summary{font-size:var(--fs-dense);color:var(--muted);cursor:pointer}.note-more .note{color:var(--ink2)}
/* /moveins/ 표는 375px 에서 여섯 열이 넘쳐 뒤 두 해가 잘렸다 — 좁은 화면은 지난해 열을 숨겨 다섯 열로(표 아래 주석이 밝힌다).
   연 적정물량 열은 남긴다 — '62% 적음'의 분모라 숨기면 비율을 검산할 수 없었다(2026-11-07 디자인 검수 indicators-2). */
@media(max-width:480px){#utable.mv th:nth-child(3),#utable.mv td:nth-child(3){display:none}}
/* 네 열로 줄여도 375px 에서 28px 넘쳤다(2026-10-31 디자인 리뷰 2차) — 긴 머리('2026 적정물량 대비')는 두 줄로 접고 칸 여백을 줄인다. */
@media(max-width:480px){#utable.mv thead th{white-space:normal;line-height:1.3}#utable.mv th,#utable.mv td{padding:7px 3px}#utable.mv th:first-child,#utable.mv td:first-child{padding-left:0}}
p{margin-bottom:12px;font-size:var(--fs-read)}
p:last-child{margin-bottom:0}
/* 표 아래 주석·접는 칸 본문은 문장이라 14px(2026-11-06 대표 결정 — 읽는 글 14px, 11-07 디자인 검수 indicators-1) */
.note{font-size:var(--fs-dense);color:var(--muted);line-height:1.6;margin-top:8px}
/* 본문 링크가 브라우저 기본 파랑이었다(백로그 36-9) — 사이트 링크 어휘(먹색 + 옅은 밑줄) */
.note a:not([class]),p a:not([class]){color:var(--ink);text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px}
.tbl-wrap{overflow-x:auto;margin:6px 0 2px;background:
  linear-gradient(to right,var(--paper) 30%,rgba(255,255,255,0)) left center/24px 100% no-repeat local,
  linear-gradient(to left,var(--paper) 30%,rgba(255,255,255,0)) right center/24px 100% no-repeat local,
  radial-gradient(farthest-side at 0 50%,rgba(0,0,0,.2),transparent) left center/10px 100% no-repeat scroll,
  radial-gradient(farthest-side at 100% 50%,rgba(0,0,0,.2),transparent) right center/10px 100% no-repeat scroll}
/* ↑ 넘침 표시(백로그 36-5) — 가로로 밀 것이 남은 쪽 가장자리에 그림자 */
table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
/* ⚠️ thead에 한정한다. 행 머리(지역명)를 th로 바꾸면서 이 규칙이 tbody까지 먹어
   모든 줄이 표두처럼 렌더됐다(2026-08-08 감사). */
thead th{font-size:13px;font-weight:600;color:var(--muted);text-align:right;padding:7px 8px;border-bottom:1.5px solid var(--ink);white-space:nowrap;cursor:pointer;user-select:none}
tbody th{font-weight:400;color:var(--ink);font-size:14px;padding:7px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
th:first-child,td:first-child{text-align:left}
td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
tr.agg td,tr.agg th{background:var(--paper2);font-weight:600}
.up{color:var(--up)}.dn{color:var(--dn)}.mut{color:var(--muted)}
.links{display:grid;gap:10px;margin-top:6px}
.links a{display:block;background:#fff;border:1px solid var(--line);padding:13px 16px;text-decoration:none;color:var(--ink);font-weight:600;font-size:14.5px}
.links a span{display:block;font-weight:400;font-size:14px;color:var(--muted);margin-top:2px}
.links a:hover{border-color:var(--ink)}
footer{padding:28px 0 40px;font-size:13px;color:var(--muted);text-align:center}
:where(main) :where(p,li,dd,td)>a:not([class]){color:var(--brand);text-decoration:underline;text-underline-offset:2px}
footer a{color:var(--ink2)}
.disc{margin-top:10px;font-size:13px;line-height:1.6;color:var(--muted)}
.bottomnav{position:fixed;bottom:0;left:0;right:0;height:62px;background:var(--brand);display:flex;justify-content:center;z-index:100;box-shadow:0 -4px 18px rgba(22,32,58,.28)}
.nav-btn{flex:1;max-width:220px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;color:#97a0b8;font-size:""" + ("%gpx" % N.LABEL_PX) + """;font-weight:600;text-decoration:none}
.nav-btn:focus-visible{outline:2px solid #fff;outline-offset:-4px}   /* 탭바 키보드 초점(백로그 36-8, 정본 site_nav.NAV_FOCUS_CSS) */
@media(max-width:1023px){html{scroll-padding-bottom:72px}}   /* 초점이 탭바 밑에 숨지 않게(정본 site_nav.NAV_SCROLL_PAD_CSS) */
.nav-btn svg{display:block}
.nav-btn.on{color:#fff}
.nav-btn:hover{color:#fff}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
.skip{position:absolute;left:8px;top:-60px;z-index:100;padding:10px 14px;background:var(--ink);color:#fff;font-weight:600;font-size:14px;text-decoration:none;border-radius:3px}
.skip:focus{top:8px;outline:2px solid #fff;outline-offset:2px}
</style>
__DESKLINK__
</head>
__DESKBODY__
<a class="skip" href="#main">본문으로 건너뛰기</a>
__BODY__
__FOOTER__

""" + N.bottomnav('stats') + """

""" + SORT_SCRIPT + """
</body>
</html>
"""


# 조판 치수 토큰(백로그 24-6)은 app.css :root 가 정본이다. 이 껍데기는 app.css 를 읽지 않으므로
# 생성할 때 그 선언을 그대로 옮겨 싣는다 — 손으로 옮긴 사본은 정본이 바뀌어도 조용히 남는다.
TYPE_TOKENS = ('--h1-report', '--h1-doc', '--col-read', '--col-wide', '--fs-read', '--fs-dense')


def type_tokens(css=None):
    if css is None:
        css = io.open(os.path.join(ROOT, 'app.css'), encoding='utf-8').read()
    out = []
    for name in TYPE_TOKENS:
        got = re.findall(r'(?<![\w-])' + re.escape(name) + r'\s*:\s*([^;]+);', css)
        if len(got) != 1:
            raise SystemExit('app.css 에서 %s 선언을 하나로 찾지 못했다(%d개)' % (name, len(got)))
        out.append('%s:%s' % (name, got[0].strip()))
    return ';'.join(out)


def fill(shell, desk='wide', **kw):
    out = shell.replace('__TOKENS__', type_tokens()).replace('__BRAND__', N.BRAND_TOKENS).replace('__SERIES__', N.SERIES_TOKENS).replace('__ROBOTS__', RM.TAG)   # 검색 로봇 메타(D2) — /monthly/ 도 이 뼈대
    out = out.replace('__THEME__', N.THEME_COLOR)   # 브라우저 머리 색 정본(site_nav.THEME_COLOR)
    out = out.replace('__GAINT__', GT.INTERNAL_SCRIPT).replace('__GACFG__', GT.config_call())   # GA 내부 트래픽 표식(백로그 48)
    # 데스크톱 틀(desk.css, 2026-10-06): 지표 두 쪽은 표 단을 넓히고(wide), /monthly/ 는 왼쪽 목차(doc)
    out = out.replace('__DESKLINK__', N.desk_link()).replace('__DESKBODY__', N.desk_body(desk))
    # 푸터는 사이트 공용 정본(site_nav.site_footer — 링크 줄에 개인정보처리방침, 2026-10-30 디자인 리뷰). src 는 그 페이지의
    # 자료 기관이고, 빈 값이면 자료 줄을 뺀다(콘텐츠 허브·글은 본문에 출처가 있다).
    out = out.replace('__FOOTER__', N.site_footer(kw.pop('src', ''), ai=kw.pop('ai', False)))   # ai: AI 작성 고지(site_nav.AI_NOTICE)
    for k, v in kw.items():
        out = out.replace('__' + k.upper() + '__', v)
    # 랜드마크: 머리글 뒤부터 바닥글 앞까지가 본문이다(2026-09-18 접근성 점검 — 어느 페이지에도 <main> 이 없었다).
    if '<main' not in out and '</header>' in out and '<footer' in out:
        out = out.replace('</header>', '</header>\n<main id="main">', 1).replace('<footer', '</main>\n<footer', 1)
    return out


def not_before_pub(iso):
    """dateModified가 datePublished보다 과거가 되지 않게 막는다 — 공개일 하한만 맡는다.
    전수 리뷰 #18 뒤로 두 페이지의 dateModified·lastmod 는 **내용이 바뀐 날(KST)**이다(main 의 keep_dates). 예전엔 '마지막 실적
    분기'에서 왔는데, 그 분기가 공개일보다 앞서 '2026-07-29 발행 · 2026-06-01 수정'이라는 불가능한 조합이 나갔다(2026-08-07 감사).
    지금도 옛 판의 날짜를 물려받는 길에서 같은 조합이 생기지 않게 둔다(전수리뷰 Z1-13 — 독스트링이 #18 전 동작을 적고 있었다)."""
    return max(iso, PUBLISHED)


def ld_pack(headline, desc, url, crumb_name, modified, kind='Article'):
    """페이지 JSON-LD 한 벌. kind='CollectionPage' 는 글 목록 페이지(콘텐츠 허브)다 — 글이 아니라 목록이라
    mainEntityOfPage 대신 url 을 싣는다(2026-11-12 SEO 점검)."""
    modified = not_before_pub(modified)
    page = {
        "@context": "https://schema.org", "@type": kind,
        "headline": headline,
        "description": desc,
        "datePublished": PUBLISHED, "dateModified": modified,
        "author": {"@type": "Organization", "name": "아공맵"},
        "publisher": {"@type": "Organization", "name": "아공맵"},
    }
    page["mainEntityOfPage" if kind == 'Article' else "url"] = url
    return json.dumps([page, {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "아공맵", "item": SITE + '/'},
            {"@type": "ListItem", "position": 2, "name": crumb_name},
        ],
    }], ensure_ascii=False, indent=2)


# /moveins/ 표 아래 주석의 데이터 시점 문구. 감시(check_freshness)가 이 문구로 라이브 페이지의 시점을 데이터와
# 대조한다 — dateModified 는 '내용이 바뀐 날'이라 시점을 말하지 않는다(전수 리뷰 #18). 두 코드가 이 상수 하나를 쓴다.
MOVEINS_BASIS = '%s년 %s분기까지 준공 실적'


# ---- 전세가율 (/jeonse-ratio/) --------------------------------------------
# 전세가율 기준월에 값이 전부 있어야 하는 지역. /jeonse-ratio/ 는 전국 머리 숫자와 시도 표를 그린다.
JEONSE_NEED = ('전국',) + tuple(SIDO17)


def _warn(msg):
    """배치 로그에 경고를 남긴다. GitHub Actions 에서는 실행 화면의 주석(::warning::)으로도 뜬다."""
    print(('::warning::' if os.environ.get('GITHUB_ACTIONS') else '  ⚠️ ') + msg)


def jeonse_ref_index(j, need):
    """전세가율 기준월의 열 번호 — need 의 지역이 **전부** 채워진 마지막 달.

    /jeonse-ratio/(build_jeonse)와 /cycle/ 전세가율 차트(refresh_cycle_data.build_jratio)가 이 규칙 하나로
    달을 고른다. merge_basic 은 새 달을 전 지역 None 열로 먼저 만들고 원천이 준 지역만 채운다. 원천이 행
    이름을 바꾸거나(2026.06 지방권, 2026.07 6대광역시·9개도가 그렇게 비었다) 통합 지역을 다시 쪼개면 최신
    열에 필요한 지역이 빈다. 예전엔 dates[-1] 을 그대로 읽어 build_jeonse 가 TypeError, build_jratio 가 0
    나누기·RuntimeError 로 죽었고, 둘 다 배치에서 `exit 1` 이라 그날 데이터 커밋 전체가 막혔다(2026-09-26
    데이터 감사). '원천 분류가 바뀐 달은 보류한다'는 원칙대로 직전 완비 달을 쓰고 건너뛴 달은 경고로 남긴다.
    화면에는 실제로 읽은 달이 찍히므로 감시(check_freshness 파생 페이지 대조)가 데이터 최신월과의 차이를
    경보로 올린다. 완비 달이 하나도 없으면 멈춘다 — 모델과 원천이 통째로 어긋났다는 뜻이다.
    """
    dates, ser = j['dates'], j['series']

    def ok(r, k):
        s = ser.get(r) or []
        return k < len(s) and s[k] is not None
    for k in range(len(dates) - 1, -1, -1):
        if all(ok(r, k) for r in need):
            if k != len(dates) - 1:
                held = ['%s(%s 없음)' % (dates[i], ', '.join(r for r in need if not ok(r, i)))
                        for i in range(k + 1, len(dates))]
                _warn('전세가율 최신 %d개월을 보류하고 %s 기준으로 굽는다 — %s'
                      % (len(held), dates[k], '; '.join(held)))
            return k
    raise RuntimeError('전세가율에 %s 이(가) 전부 채워진 달이 없다 — 원천 분류가 바뀌었는지 확인'
                       % ', '.join(need))


def bubble_jeonse(j, regions):
    """버블밴드(홈 통계 탭 renderBubbleSec)·블로그 월세수익률이 쓰는 전세가율 — (기준월 'YYYY.MM', {지역: 값}).

    기준월은 /jeonse-ratio/·/monthly/·/cycle/ 과 같은 정본 jeonse_ref_index(JEONSE_NEED)다. 그 달에 빈 지역(집계 행 등)은
    뺀다. 예전 홈은 지역마다 '마지막 비결측 값'을 읽어, 새 달이 일부 지역만 채워진 회차에 같은 날 /jeonse-ratio/ 과 다른
    전세가율로 월세수익률을 냈다(전수리뷰 H2-6·#106). 완비 달이 없으면 (None, {}) — 버블밴드는 그 회차에 숨는다.
    """
    if not j or not j.get('dates') or not j.get('series'):
        return None, {}
    try:
        k = jeonse_ref_index(j, JEONSE_NEED)
    except RuntimeError:
        return None, {}
    out = {}
    for r in regions:
        s = j['series'].get(r) or []
        if k < len(s) and s[k] is not None:
            out[r] = s[k]
    return j['dates'][k], out


def bubble_payload(bubble, j):
    """ADV.bubble 에 버블밴드용 전세가율(jp 기준월·jr 지역값)을 더한 사본 — split_data 가 통계 탭 파일에 싣는다."""
    regions = bubble.get('regions') or list((bubble.get('conv') or {}).keys())
    jp, jr = bubble_jeonse(j, regions)
    return dict(bubble, jp=jp, jr=jr)


def jeonse_delta(cur, ago):
    """전세가율 '1년 전 대비' 변화(%p) — **표시값(소수 첫째 자리)끼리의 차**. 없으면 None.

    /jeonse-ratio/ 표·머리·가장 크게 오른 곳과 시도 리포트 카드(make_sido_pages.next_links)가 이 함수 하나를 쓴다(전수 리뷰
    #16). 예전엔 원값 차를 반올림해, 같은 줄에 찍힌 두 값(78.7% · 77.2%)의 차가 1.5 인데 변화 칸은 +1.6%p 였다(전남광주처럼
    둘째 자리까지 있는 가중평균 계열). 차가 -0.05~0 이면 한쪽은 '-0.0%p', 다른 쪽은 '+0.0%p' 로 부호도 갈렸다 — +0.0 으로 없앤다.
    """
    if cur is None or ago is None:
        return None
    return round(shown1(cur) - shown1(ago), 1) + 0.0


# 전세가율 원천 표기의 정본 — 작성 기관(한국부동산원)과 배포 창구(KOSIS)를 함께 적는다. /jeonse-ratio/ 의 주석·푸터와 /monthly/
# 전세가율 절이 이것 하나를 쓴다(전수리뷰 Z2-12 — /monthly/ 는 수집 계열 source 칸 'KOSIS 매매가격 대비 전세가격비'를 그대로 써
# 기관명이 빠졌다. 미분양의 UN_SOURCE 와 같은 이유로 수집 칸 대신 정본을 쓴다).
JR_SOURCE = 'KOSIS·한국부동산원 「매매가격 대비 전세가격비」'


def build_jeonse(sts, today=None):
    j = sts['전세가율']
    dates, ser = j['dates'], j['series']
    li = jeonse_ref_index(j, JEONSE_NEED)
    prd = SZ.month_text(dates[li])        # '2026년 5월' — 읽는 자리라 날짜 두 단계의 긴 꼴(백로그 36-1)
    today = today or KST.today_iso()    # dateModified 후보 — 내용이 옛 판과 같으면 main 의 keep_dates 가 옛 날짜를 둔다

    # 1년 전 칸은 인덱스 차(li-12)가 아니라 라벨로 찾는다 — 빠진 달이 있으면 13달 전과 견주게 된다(감사 #17).
    ya = SZ.month_back(dates, li, 12)

    def at(name, i):
        if i is None or name not in ser:
            return None
        v = ser.get(name) or []
        return v[i] if i < len(v) else None

    aggs = ['전국', '수도권', '지방']
    rows, vals = [], []
    for name in aggs + SIDO17:
        cur, ago = at(name, li), at(name, ya)
        if cur is None:
            continue
        d = jeonse_delta(cur, ago)
        if name in SIDO17:
            vals.append((name, cur, d))
        rows.append((name, cur, ago, d))
    # 시도는 현재값 내림차순, 집계 3행은 상단 고정
    body_rows = [r for r in rows if r[0] in aggs] + \
        sorted([r for r in rows if r[0] not in aggs], key=lambda r: -r[1])

    def cell_d(d):
        if d is None:
            return '<td class="mut">·</td>'
        cls = 'up' if d > 0 else 'dn' if d < 0 else 'mut'
        return '<td class="%s">%+.1f%%p</td>' % (cls, d)

    trs = []
    for name, cur, ago, d in body_rows:
        trs.append('<tr%s><td>%s</td><td>%.1f%%</td><td>%s</td>%s</tr>' % (
            ' class="agg"' if name in aggs else '', SZ.disp(name), cur,   # 화면 이름(백로그 46)
            '·' if ago is None else '%.1f%%' % ago, cell_d(d)))

    nat = at('전국', li)
    nat_ago = at('전국', ya)
    # 1년 전 값이 없으면 그 비교 문구만 뺀다. 예전엔 None 과 빼기를 해 생성기가 죽었고, 배치는 그날 커밋을 통째로 막았다.
    nat_d = jeonse_delta(nat, nat_ago)
    # 가장 높은·낮은 곳(그리고 1년 새 가장 크게 오른 곳)은 **표시값**(소수 첫째 자리)으로 가리고, 표시값이 같은 곳은 모두 적는다(전수리뷰
    # Z1-10). 원값 max/min 은 같은 '52.3%' 가운데 한 곳(서울)만 골라 표 맨 아래의 세종을 뺐고(2026.08), 원값이 갈리는 표시값 동률
    # (2026.05 전남광주 78.72·경북 78.7)에는 표만 보는 사람에게 근거 없는 1위를 말했다. 나열 순서는 표와 같다(전세가율 내림차순).
    order = sorted(vals, key=lambda v: -v[1])
    top, bot = max(shown1(v[1]) for v in vals), min(shown1(v[1]) for v in vals)
    his = [v for v in order if shown1(v[1]) == top]
    los = [v for v in order if shown1(v[1]) == bot]
    moved = [v for v in order if v[2] is not None]
    upv = max(v[2] for v in moved) if moved else None   # 변화는 이미 표시값끼리의 차(jeonse_delta)
    ups = [v for v in moved if v[2] == upv]
    # 문장·설명 메타에 찍는 이름도 화면 이름이다(백로그 46) — 조사(이/가·은/는)도 화면 이름 끝 글자로 센다('광주·전남이').
    # 예전엔 표 행만 disp 를 거쳐, 전남광주가 최고·최저·최대 상승인 달(2026.05 실데이터)에 키가 그대로 나가 게이트가 그날 데이터
    # 커밋을 막았다(전수리뷰 X2-1·Z1-1). 여럿이면 '서울과 세종'처럼 잇고 조사는 끝 이름에 붙는다.
    hi_n, lo_n = names_text([SZ.disp(v[0]) for v in his]), names_text([SZ.disp(v[0]) for v in los])
    natd_desc = '' if nat_d is None else '로 1년 전보다 %+.1f%%p' % nat_d
    natd_sub = '' if nat_d is None else '<br><span class="nw bigd">1년 전 대비 %+.1f%%p</span>' % nat_d   # 변화량은 제 줄(indicators-8)
    # 오른 곳이 없으면(가장 큰 변화가 0 이하 — 모든 시도가 그대로이거나 내린 해) '가장 크게 오른 곳'을 말하지 않는다(전수리뷰 B2).
    # 변화는 표시값(소수 첫째 자리)끼리의 차라 표의 '+0.0%p' 와 같은 기준이다.
    upm_p = ('' if upv is None or upv <= 0 else
             '1년 새 가장 크게 오른 곳은 <strong>%s(%+.1f%%p)</strong>. ' % (names_text([SZ.disp(v[0]) for v in ups]), upv))

    title = '전세가율이란 — 전국·시도별 아파트 전세가율 현황 %s | 아공맵' % prd
    desc = ('전세가율은 매매가 대비 전세가 비율. %s 기준 전국 아파트 전세가율은 %.1f%%%s. '
            '%s %.1f%%로 가장 높고 %s %.1f%%. 시도별 현황과 사이클 신호로서의 의미를 데이터로 정리했다.'
            ) % (prd, nat, natd_desc or '다', ga(hi_n), top, neun(lo_n), bot)
    url = SITE + '/jeonse-ratio/'

    body = """<header class="wrap">
  <div class="chip">지표 해설</div>
  <h1>전세가율 — 매매가 대비 전세가,<br>실수요의 체온계</h1>
  <div class="big">%(nat).1f%%</div>
  <div class="bigsub"><span class="nw">전국 아파트 전세가율</span> <span class="nw">· %(prd)s 기준</span>%(natd)s</div>
</header>

<section class="wrap">
  <h2>시도별 현황 (%(prd)s)</h2>
  <div class="tbl-wrap"><table id="utable" aria-label="시도별 전세가율 현황">
    <thead><tr><th>지역</th><th data-num>전세가율</th><th data-num>1년 전</th><th data-num>변화</th></tr></thead>
    <tbody>
%(trs)s
    </tbody>
  </table></div>
  <div class="note">표두를 누르면 정렬. 자료: %(jrsrc)s, 매월 갱신.</div>
</section>

<section class="wrap">
  <h2>지금 표에서 읽히는 것</h2>
  <p>가장 높은 곳은 <strong>%(hi)s %(hiv).1f%%</strong>, 가장 낮은 곳은 <strong>%(lo)s %(lov).1f%%</strong>다. 서울처럼 전세가율이 낮은 시장은 매매가가 거주 가치보다 기대에 기대어 있다는 뜻이고(투자성 시장), 전세가율이 높은 지방 시장은 가격이 실수요에 붙어 있어 갭이 작다(실거주성 시장).</p>
  <p>%(upm)s전세가율 상승은 사이클에서 중요한 신호다 — <strong>공급이 부족하면 전세가 먼저 오르고, 전세가율이 차오르면 매매를 밀어 올린다.</strong> 갭투자 비용이 줄어드는 지점이기도 하다. 이 연결고리는 20년 국가 통계로 검증해 리포트에 정리해 뒀다.</p>
</section>

<section class="wrap">
  <h2>전세가율이란</h2>
  <p><strong>전세가율 = 전세가 ÷ 매매가 × 100.</strong> 매매가 10억 아파트의 전세가 6억이면 전세가율 60%%다.</p>
  <p>전세가에는 시세차익 기대가 없다 — 세입자는 오를 것 같다고 전세금을 더 내지 않는다. 그래서 전세가는 <strong>거주 가치의 순수한 값</strong>이고, 전세가율은 매매가에 낀 기대(프리미엄)가 얼마나 되는지를 보여준다. 전세가율이 낮을수록 매매가에 미래 기대가 많이 반영된 것이고, 높을수록 가격이 실거주 가치에 붙어 있는 것이다.</p>
</section>

<section class="wrap">
  <h2>더 보기</h2>
  <div class="links">
    <a href="/#stats-adv-bubble">버블밴드<span>전세가율로 계산한 지역별 고평가·저평가 밴드</span></a>
    <a href="/#stats-basic">기본통계 차트<span>전세가율 2012년부터 월별 추이를 지역별로</span></a>
    <a href="/moveins/">아파트 입주물량<span>전세가율을 움직이는 원인 — 시도별 입주 예정</span></a>
    <a href="/zone/">시도별 공급 분석<span>__NSIDO__개 시도의 부족·여유를 등급으로</span></a>
    <a href="/cycle/">아파트 사이클 리포트<span>전세가율이 매매를 미는 고리, 데이터 검증</span></a>
  </div>
</section>
""" % dict(nat=nat, natd=natd_sub, prd=prd, trs='\n'.join(trs),
           hi=hi_n, hiv=top, lo=lo_n, lov=bot, upm=upm_p, jrsrc=JR_SOURCE)

    html = fill(SHELL, title=title, ogtitle='전세가율 — 전국 %.1f%%, 시도별 현황' % nat,
                desc=desc, url=url, body=body,
                ld=ld_pack('전세가율 — 전국·시도별 현황과 의미', desc, url, '전세가율', today),
                src=JR_SOURCE,
                nsido=str(len(SIDO17)))   # 본문을 넣은 뒤에 치환되도록 마지막에 둔다
    return html, not_before_pub(today)


# ---- 입주물량 (/moveins/) --------------------------------------------------
# 준공 실적이 끝난 뒤의 분기는 착공 실적을 3년(12분기) 밀어 추정한 값이다(표 아래 주석·SZ.CONV). 제목·설명에
# 그 사실을 붙이는 문구의 정본(C9). 바꾸면 test_moveins_term 이 title·description·og 에서 이 값을 찾는다.
MOVEINS_EST = '착공 기준 추정'


def pct_shown(t, rf):
    """충족률의 표시 정수(half-up, num() 과 같은 반올림). 표 칸(pct_cell)과 해설 문장이 이 값 하나를 쓴다(전수 리뷰 #23 —
    문장은 파이썬 round() 라 x.5 에서 표와 1%p 갈렸다). 색(부족·과잉)도 이 표시값으로 SZ.occ_level 이 정한다."""
    return int(num(t / rf * 100).replace(',', ''))


def est_regions_text():
    """적정물량을 추정한 지역 — '서울·경기·인천과 세종·제주'. SZ.EST 에서 SZ.DISPLAY_ORDER 순서로(전수 리뷰 #20 — 손 목록이었다).
    수도권 추정과 나머지 추정을 '과/와'로 잇는다."""
    est = [z for z in SZ.DISPLAY_ORDER if z in SZ.EST]
    cap = [z for z in est if SZ.REGION[z] == '수도권']
    rest = [z for z in est if SZ.REGION[z] != '수도권']
    if cap and rest:
        last = ord(cap[-1][-1])
        wa = '과' if 0xAC00 <= last <= 0xD7A3 and (last - 0xAC00) % 28 else '와'
        return '%s%s %s' % ('·'.join(cap), wa, '·'.join(rest))
    return '·'.join(est)


# ── '도시별 입주 예정 단지' 칸의 **자리**(총괄 결정 2026-10-30) ───────────────────────────────────────────
# 이 칸은 2026-10-07부터 네이버 블로그의 도시 입주물량 편을 가리켰다(백로그 37). 네이버 발행이 끝나
# (10-26·10-29 대표 결정) 묵은 글만 남았고, 같은 주제의 글이 사이트에 생겼다(/city/ 도시 입주물량 편).
# 그래서 내용은 make_content_pages 가 채운다(`write_moveins_cities`). 여기서는 자리만 낸다.
#
# ⚠️ 왜 여기서 채우지 않나: 배치가 이 생성기를 **먼저** 돌리고 콘텐츠 생성기를 뒤에 돌린다
#    (update-cloud.yml·run_weekly_update.bat 모두). 여기서 글 목록을 읽으면 '구워진 글만' 셀 수밖에 없어,
#    그 회차에 처음 구워지는 새 도시 글이 하루 늦게 뜬다. /weekly/ 해설 칸과 같은 나눔이다.
CITY_START, CITY_END = N.SLOT_MOVEINS_CITY     # 정본은 site_nav(keep_dates 가 이 구간을 가리고 견준다)


def city_html():
    """칸의 자리(빈 표식 쌍). 안쪽은 make_content_pages 가 채우고, 이 생성기는 들여다보지 않는다."""
    return '%s\n%s\n\n' % (CITY_START, CITY_END)


def build_moveins(adv, today=None):
    o = adv['occupancy']
    regs, rows = o['regions'], o['rows']
    # ⚠️ o['ref']는 '분기' 적정물량이다(통계탭 occCls가 분기값과 직접 비교,
    # UI 문구도 '분기 적정물량'). 연간 표에서는 반드시 ×4로 환산할 것 —
    # 안 하면 수도권이 '과잉 224%'로 나와 사이트 전체 서사와 정반대가 된다.
    ref = {k: (v * 4 if v else None) for k, v in o['ref'].items()}
    idx = {r: i for i, r in enumerate(regs)}
    last_act = [r['p'] for r in rows if not r.get('e')][-1]     # 마지막 실적 분기 '2026Q2'
    today = today or KST.today_iso()    # dateModified 후보 — 옛 판과 내용이 같으면 main 의 keep_dates 가 옛 날짜를 둔다(#18)
    # 머리 연도(Y)는 **마지막 실적 분기의 해**다. 표는 Y−1(실적)·Y(실적+예정)·Y+1(예정) 세 해.
    # 예전엔 '2026'을 문자로 박아 2027년이 와도 2026년을 머리로 내걸었다(2026-09-23 전체 점검).
    # 달력 날짜가 아니라 데이터에서 읽는 이유: 1~5월에는 그해 1분기 실적이 아직 없어, 달력을
    # 따르면 실적이 한 분기도 없는 해를 '올해 입주물량'으로 내건다. Y+1 은 착공을 12분기 밀어
    # 추정하므로 늘 채워진다.
    y0 = int(last_act[:4])
    years = [str(y0 - 1), str(y0), str(y0 + 1)]
    Y, Y1 = years[1], years[2]

    def ytot(name, y):
        i = idx[name]
        vs = [r['v'][i] for r in rows if r['p'].startswith(y) and r['v'][i] is not None]
        return sum(vs) if vs else None

    def pct_cell(t, rf):
        if t is None or not rf:
            return '<td class="mut">·</td>'
        # ⚠️ 이 값은 '적정물량 대비 몇 %'다. 39%에 ' 부족'을 붙이면
        # '39% 모자라다'로 읽히는데 실제로는 61% 모자란 것이다(2026-08-07 감사). 그래서 뒤에는 판정 낱말이 아니라
        # 신호등 낱말(적음·보통·많음, SZ.LIGHT — 같은 문턱이다)을 붙인다(2026-10-06 대표 결정, 백로그 36-2).
        # ⚠️ 색은 **표시값 기준**으로 판정한다. raw로 가르면 69.6%가 '70% 충족'으로
        # 찍히면서 '70% 미만' 색을 받아, 같은 페이지의 범례와 어긋난다
        # (충남이 실제로 그랬다, 2026-08-08 감사). 문턱은 홈 통계 탭과 같은 정본 SZ.OCC_LO_PCT·OCC_HI_PCT(대표 결정 ③).
        p = pct_shown(t, rf)
        lv = SZ.occ_level(p)
        cls = {-1: 'up', 1: 'dn', 0: 'mut'}[lv]
        return '<td class="%s">%s%% %s</td>' % (cls, format(p, ','), SZ.LIGHT[lv][1])

    # ⚠️ regs에는 전국·수도권·지방 집계 3종이 섞여 있다. 그대로 정렬하면 '시도별'
    # 표에 전국·지방이 시도인 척 들어가 이중계상된다(2026-08-07 감사).
    # 수도권만 맨 위 집계행으로 두고 나머지 집계는 뺀다.
    order = ['수도권', '서울', '경기', '인천'] + sorted(
        [r for r in SIDO17 if r not in ('서울', '경기', '인천')],
        key=lambda r: -(ytot(r, Y) or 0))
    trs = []
    for name in order:
        t = {y: ytot(name, y) for y in years}
        rf = ref.get(name)
        # 판정 열(적정물량 대비)을 지역 바로 뒤에 둔다 — 375px 에서 맨 끝이던 이 열이 화면 밖이었다(백로그 36-5).
        trs.append('<tr%s><td>%s</td>%s%s<td>%s</td></tr>' % (
            ' class="agg"' if name == '수도권' else '', SZ.disp(name), pct_cell(t[Y], rf),   # 화면 이름(백로그 46)
            ''.join('<td>%s</td>' % ('·' if t[y] is None else num(t[y])) for y in years),
            '·' if not rf else num(rf)))

    nat26 = sum(ytot(r, Y) or 0 for r in SIDO17)       # 이름은 이력상 26·27 — 값은 Y·Y+1 이다
    nat27 = sum(ytot(r, Y1) or 0 for r in SIDO17)
    sudo = {y: ytot('수도권', y) for y in years}
    shorts = sorted([(r, (ytot(r, Y) or 0) / ref[r] * 100)
                     for r in SIDO17 if ref.get(r)], key=lambda x: x[1])
    # 가장 적은·많은 곳은 표 칸과 같은 표시 정수(pct_shown)로 가리고, 같은 표시값이면 모두 적는다(전수리뷰 Z1-10 정본 결정 — 동률은 다 적는다).
    # 가장 적은 곳도 적정물량 이상(100% 이상)이면 '적정물량에 가장 못 미치는 곳'이 사실이 아니라 '적정물량 대비 가장 적은 곳'으로 쓴다
    # (전수리뷰 Z1 overflow — 지금은 세종 0% 라 해당 없지만 모든 시도가 적정물량 이상인 해에 틀린 말이 된다).
    shown = [(r, pct_shown(ytot(r, Y) or 0, ref[r])) for r, _ in shorts]
    lo1p, hi1p = shown[0][1], shown[-1][1]
    lo1 = names_text([SZ.disp(r) for r, p in shown if p == lo1p])
    hi1 = names_text([SZ.disp(r) for r, p in reversed(shown) if p == hi1p])
    lo_head = '적정물량에 가장 못 미치는 곳은' if lo1p < 100 else '적정물량 대비 가장 적은 곳은'

    # 검색 수요가 있는 '입주물량'은 머리에 두고, 이 숫자가 분양 단지 목록이 아니라 '착공 기준 추정'이라는 것을
    # title·description(og 포함)에서 드러낸다(홈 마케팅 검수 C9·SEO-5). 블로그는 추정치를 입주물량이라 부르지
    # 않는다 — 사이트는 검색어를 유지하는 대신 이 표시로 그 차이를 메운다. 표시 문구는 MOVEINS_EST 하나다.
    title = '아파트 입주물량 — %s·%s 전국 시도별 %s | 아공맵' % (Y, Y1, MOVEINS_EST)
    desc = ('아파트 입주물량은 준공(사용승인) 뒤 실제로 입주가 시작되는 물량. 준공 실적 이후 분기는 %s으로, '
            '%s년 전국 %s세대, %s년 %s세대 예정. 수도권은 %s→%s세대. 적정물량과 견준 시도별 적음·많음과 '
            '전세·매매에 미치는 영향을 정리했다.') % (
        MOVEINS_EST, Y, num(nat26), Y1, num(nat27), num(sudo[Y] or 0), num(sudo[Y1] or 0))
    url = SITE + '/moveins/'

    # 머리 해의 네 분기가 모두 준공 실적이면(해가 바뀌고 1분기 실적이 나오기 전 석 달쯤) '추정'이라 적지 않는다(2026-12-25 전체 리뷰)
    est_y = any(r.get('e') for r in rows if r['p'].startswith(Y))

    body = """<header class="wrap">
  <div class="chip">지표 해설</div>
  <h1>아파트 입주물량 —<br>공급이 시장에 도착하는 순간</h1>
  <div class="big">%(nat26)s<small>세대</small></div>
  <div class="bigsub">%(Y)s년 전국 입주물량(준공 실적%(est)s) <span class="nw">· %(Y1)s년 %(nat27)s세대</span></div>
</header>

<section class="wrap">
  <h2>시도별 연간 입주물량 (세대)</h2>
  <div class="tbl-wrap"><table id="utable" class="mv" aria-label="시도별 연간 입주물량">
    <thead><tr><th>지역</th><th data-num>%(Y)s 적정물량 대비</th><th data-num>%(Y0)s</th><th data-num>%(Y)s</th><th data-num>%(Y1)s</th><th data-num>적정물량/<wbr>년</th></tr></thead>
    <tbody>
%(trs)s
    </tbody>
  </table></div>
  <div class="note">%(basis)s, 이후는 <b>착공 실적을 %(lead_y)s 뒤로 밀어</b> 추정 · 표두를 누르면 정렬 · 좁은 화면은 %(Y0)s년 열을 숨깁니다</div>
  <details class="note-more"><summary>추정 방법·연도 기준 자세히</summary><div class="note">이후 분기는 착공 실적을 %(lead_y)s 뒤로 밀어 추정한 값입니다(전환율 %(conv)s — 착공한 물량의 약 %(convp)d%%가 %(lead_y)s 뒤 준공). 연도는 달력 연도(1~12월)입니다. 지역 리포트의 해마다 신호등은 판정 기준 분기 다음 4분기씩 세어 같은 해라도 값이 다를 수 있습니다. 적정물량은 가격이 하락에서 상승으로 돌아선 시점의 입주물량을 실측해 잡은 분기 값을 연환산(×4)한 고정 상수이며, %(est_txt)s는 추정치입니다. 자료: 국토교통부 주택건설실적(준공·착공), 분기마다 갱신.</div></details>
</section>

%(city)s<section class="wrap">
  <h2>지금 표에서 읽히는 것</h2>
  <p>%(Y)s년 입주가 %(lo_head)s <strong>%(lo1)s(적정물량의 %(lo1p)d%%)</strong>, 가장 많은 곳은 <strong>%(hi1)s(적정물량의 %(hi1p)d%%)</strong>다. 공급이 적정물량의 %(occ_lo)d%%를 밑돌면 전세부터 조여드는 구간, %(occ_hi)d%%를 넘으면 입주장이 전세를 누르는 구간으로 본다. 이 비율은 한 해(1~12월)의 입주만 보므로, 지난 %(back_y)s 쌓인 부족과 앞으로 %(lead_y)s을 함께 보는 <a href="/zone/">지역 판정</a>과 다를 수 있다.</p>
  <p>수도권은 %(Y)s년 %(sudo26)s세대에서 %(Y1)s년 %(sudo27)s세대로 %(sudodir)s. 시도 안에서도 시군구별로 사정이 갈리므로, 이 수치는 시장의 방향을 보는 값이지 개별 단지의 사정을 말해 주지 않는다.</p>
</section>

<section class="wrap">
  <h2>입주물량이란</h2>
  <p><strong>준공(사용승인)을 마치고 실제 입주가 시작되는 아파트 물량</strong>이다. 인허가·착공이 '공급 예고'라면 입주는 <strong>공급의 도착</strong>이다 — 열쇠를 받은 집주인과 세입자가 시장에 실물로 등장한다.</p>
  <p>입주가 몰리면 가장 먼저 눌리는 건 매매가 아니라 <strong>전세</strong>다. 잔금을 치르려는 집주인들이 전세를 한꺼번에 내놓기 때문이다. 반대로 입주 절벽이 오면 전세부터 마르고, 전세가율이 차오르며 매매를 민다. 그래서 입주물량은 아파트 사이클의 타이밍을 읽는 핵심 지표다.</p>
</section>

<section class="wrap">
  <h2>더 보기</h2>
  <div class="links">
    <a href="/#stats-adv-occ">입주물량 차트<span>분기별 추이를 적정물량과 견줘 지역별로</span></a>
    <a href="/zone/">시도별 공급 분석<span>__NSIDO__개 시도의 부족·여유를 등급으로</span></a>
    <a href="/jeonse-ratio/">전세가율<span>입주물량이 움직이는 결과 — 시도별 현황</span></a>
    <a href="/cycle/">아파트 사이클 리포트<span>입주 → 전세 → 매매로 이어지는 고리, 데이터 검증</span></a>
  </div>
</section>
""" % dict(nat26=num(nat26), nat27=num(nat27), trs='\n'.join(trs),
           basis=MOVEINS_BASIS % (last_act[:4], last_act[5:]),
           conv='%.3f' % SZ.CONV, convp=int(round(SZ.CONV * 100)),
           lo1=lo1, lo1p=lo1p, hi1=hi1, hi1p=hi1p, lo_head=lo_head,
           # 연수·추정 지역·문턱은 모델 상수에서(전수 리뷰 #20, 대표 결정 ③)
           lead_y='%g년' % (SZ.LEAD_Q / 4.0), back_y='%g년' % (SZ.BACKLOG_WINDOW / 4.0), est_txt=est_regions_text(),
           occ_lo=SZ.OCC_LO_PCT, occ_hi=SZ.OCC_HI_PCT,
           sudo26=num(sudo[Y] or 0), sudo27=num(sudo[Y1] or 0),
           sudodir=updown(sudo[Y], sudo[Y1]), Y0=years[0], Y=Y, Y1=Y1, est='+' + MOVEINS_EST if est_y else '',
           city=city_html())

    html = fill(SHELL, title=title,
                ogtitle='아파트 입주물량 — %s' % ('%s년 전국 %s세대(%s 포함)' % (Y, num(nat26), MOVEINS_EST) if est_y else
                                                 '%s년 전국 %s세대, %s년은 %s' % (Y, num(nat26), Y1, MOVEINS_EST)),
                desc=desc, url=url, body=body,
                ld=ld_pack('아파트 입주물량 — 시도별 입주 예정과 의미', desc, url, '입주물량', today),
                src='국토교통부 주택건설실적(준공·착공)',
                nsido=str(len(SIDO17)))   # 본문을 넣은 뒤에 치환되도록 마지막에 둔다
    return html, not_before_pub(today)


# ---- sitemap ---------------------------------------------------------------
def update_sitemap(entries, gone=()):
    """entries: [(path('/moveins/'), lastmod_iso)] — 있으면 lastmod 갱신, 없으면 추가. gone: 페이지를 지운 path — 그 url 줄도 뺀다."""
    p = os.path.join(ROOT, 'sitemap.xml')
    x = io.open(p, encoding='utf-8').read()
    for path in gone:
        x = re.sub(r'\s*<url>\s*<loc>%s</loc>(?:(?!</url>).)*</url>' % re.escape(SITE + path), '', x, flags=re.S)
    for path, lm in entries:
        loc = SITE + path
        pat = r'(<loc>%s</loc>\s*<lastmod>)[^<]*(</lastmod>)' % re.escape(loc)
        bare = r'(<loc>%s</loc>)(?!\s*<lastmod>)' % re.escape(loc)
        if re.search(pat, x):
            x = re.sub(pat, r'\g<1>%s\g<2>' % lm, x)
        elif re.search(bare, x):
            # lastmod 가 없는 줄(손으로 넣은 url)은 그 자리에 lastmod 를 단다. 예전엔 '없다'로 보고 url 을 하나 더 붙여 같은 주소가
            # 두 번 실렸다(2026-11-13 전수 리뷰 G4 — 지금 sitemap 에는 그런 줄이 없어 아직 드러나지 않았다).
            x = re.sub(bare, r'\g<1>\n    <lastmod>%s</lastmod>' % lm, x, count=1)
        else:
            block = ('\n  <url>\n    <loc>%s</loc>\n    <lastmod>%s</lastmod>\n'
                     '    <changefreq>weekly</changefreq>\n    <priority>0.8</priority>\n  </url>'
                     % (loc, lm))
            x = x.replace('</urlset>', block + '\n</urlset>')
    io.open(p, 'w', encoding='utf-8', newline='\n').write(x)


# 손으로 관리하는 페이지 — 생성기가 없어서 sitemap lastmod 를 아무도 안 고쳤다. /faq/ 는 08-06 모델
# 개편으로 본문이 바뀌었는데 07-16 에 멈춰 있었고, /privacy/ 는 lastmod 가 아예 없었다(2026-09-23 점검,
# 백로그 29). 배치마다 그 파일의 마지막 커밋 날짜로 따라간다. /cycle/ 는 데이터 칸을 배치가 갈아끼우므로
# refresh_cycle_data 가 따로 맞춘다.
# 퀴즈 랜딩 세 장(/burini-test/ 등)은 2026-11-14 퀴즈 제거로 빠졌다 — 그 주소는 홈으로 넘기는 noindex 페이지다.
HAND_PAGES = (('/faq/', 'faq/index.html'), ('/about/', 'about/index.html'),
              ('/privacy/', 'privacy/index.html'))


def _git(root, *args):
    import subprocess
    try:
        r = subprocess.run(['git'] + list(args), cwd=root, capture_output=True, timeout=30,
                           encoding='utf-8', errors='replace')
    except Exception:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def hand_lastmods(root=None):
    """[(경로, 마지막 커밋 날짜)] — 날짜를 믿을 수 없는 파일은 뺀다.

    ⚠️ 얕은 클론(배치 커밋 잡은 fetch-depth 200)에서 창 밖의 파일은 경계 커밋이 파일을 통째로
    '추가'한 것처럼 보여, 그 커밋 날짜가 마지막 수정일로 잘못 나온다. 경계 커밋(.git/shallow)이면 뺀다.
    ⚠️ shallow 파일 위치는 `--git-path shallow` 로 묻는다. `--git-dir` 에 'shallow' 를 붙이면 작업
    트리(git worktree)에서는 .git/worktrees/<이름>/shallow 라는 없는 파일을 보게 되어 경계 커밋을
    믿었다 — shallow 는 공통 디렉터리에 있다(2026-09-26 데이터 감사).
    """
    root = root or ROOT
    shallow = set()
    sp = _git(root, 'rev-parse', '--git-path', 'shallow')
    if sp:
        sp = sp if os.path.isabs(sp) else os.path.join(root, sp)
        if os.path.exists(sp):
            shallow = set(io.open(sp, encoding='utf-8').read().split())
    out = []
    for path, rel in HAND_PAGES:
        # 날짜는 커밋 시각을 KST 로 바꿔 읽는다(전수 리뷰 #22). '%cs' 는 커미터 시간대 날짜라, +0000 으로 기록되는 클라우드
        # 세션·병합 커밋은 KST 00~09시 수정이 전날로 찍혔다(812a17d: 09-27 18:09 UTC = 09-28 03:09 KST). 다른 생성기는 KST.
        got = _git(root, 'log', '-1', '--format=%H %ct', '--', rel)
        if not got:
            continue
        sha, ct = got.split()
        day = KST.today_iso(datetime.datetime.fromtimestamp(int(ct), datetime.timezone.utc))
        if sha in shallow:
            continue
        out.append((path, day))
    return out


def bump_sitemap(entries, root=None):
    """entries 의 lastmod 를 **앞으로만** 옮긴다(없으면 넣는다). 날짜가 뒤로 가는 일은 없다."""
    p = os.path.join(root or ROOT, 'sitemap.xml')
    x = io.open(p, encoding='utf-8').read()
    for path, lm in entries:
        loc = SITE + path
        m = re.search(r'<loc>%s</loc>\s*<lastmod>([^<]*)</lastmod>' % re.escape(loc), x)
        if m:
            if m.group(1) < lm:
                x = x[:m.start(1)] + lm + x[m.end(1):]
            continue
        # lastmod 가 없는 항목(한 줄로 적힌 /privacy/ 등)은 loc 뒤에 넣는다
        m = re.search(r'<loc>%s</loc>' % re.escape(loc), x)
        if m:
            x = x[:m.end()] + '<lastmod>%s</lastmod>' % lm + x[m.end():]
    io.open(p, 'w', encoding='utf-8', newline='\n').write(x)


def main():
    import make_sido_pages as SP   # 날짜 굽기·물려받기 규칙(keep_dates) — /zone/·/monthly/ 와 같은 함수(쓸 때 가져온다)
    adv, sts = load()
    today = KST.today_iso()
    out = []
    for sub, (html, lm) in (
            ('jeonse-ratio', build_jeonse(sts, today)),
            ('moveins', build_moveins(adv, today))):
        d = os.path.join(ROOT, sub)
        os.makedirs(d, exist_ok=True)
        fp = os.path.join(d, 'index.html')
        # 날짜만 다른 재생성은 옛 판(과 그 날짜)을 그대로 둔다. 내용이 바뀌면 dateModified·lastmod 가 오늘이 된다(#18).
        html, lm, _ = SP.keep_dates(html, SP.read_old(fp), lm)
        io.open(fp, 'w', encoding='utf-8', newline='\n').write(html)
        out.append(('/%s/' % sub, lm))
    update_sitemap(out)
    hand = hand_lastmods()
    bump_sitemap(hand)
    print('indicator pages: %s' % ', '.join('%s(%s)' % e for e in out))
    print('hand pages lastmod: %s' % ', '.join('%s(%s)' % e for e in hand))


if __name__ == '__main__':
    main()
