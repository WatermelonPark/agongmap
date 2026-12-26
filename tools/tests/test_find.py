# -*- coding: utf-8 -*-
"""지역·글 찾기(find.js·/reports/find.json, 2026-12-01 대표 요청 — 참고 사이트 두 곳 검토).

재현하는 실제 상태(2026-11-30 라이브): 시도 16곳·시군구 180여 곳·글 110편이 있는데 이름으로 찾는 길이 없었다. 글로 들어온 방문자가 자기
동네를 보려면 탭 → 시도 → 표까지 내려가야 했다.

시험은 배치·CI 처럼 생성기를 먼저 돌린 저장소에서 돈다(색인과 생성 페이지를 새 생성기가 구운 것으로 본다). 찾기는 곁가지라, 지금 자료로 색인을
만들 수 없는 날에는 색인 대조를 하지 않고 알리기만 한다 — 그날 데이터 커밋을 막지 않는다. 코드 잘못은 합성 자료 시험이 잡는다.
"""
import io
import json
import os
import re
import sys
import urllib.parse
import warnings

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
    변이(각각 확인): about/index.html 의 태그를 지우면, 태그의 v 를 옛 값으로 두면, bottomnav() 에서 find_tag 를 빼고 구우면 빨개진다.
    픽스처: 구워진 저장소의 모든 html."""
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
    """/weekly/ 는 탭바를 갈아 끼우는 페이지라, 이미 태그가 붙은 판을 다시 구워도 태그가 하나다. 변이(확인): _NAV_BLOCK 의 태그 꼬리를 빼면 빨개진다.
    픽스처: 구워진 /weekly/ 를 한 번 더 굽는다."""
    page = _read('weekly', 'index.html')
    assert page.count('/find.js') == 1
    W, Q = MW.load()
    assert MW.render(page, W, Q).count('/find.js') == 1


def test_asset_hash_change_is_not_a_content_change():
    """공용 조각(find.js·desk.css)의 해시만 바뀐 날은 그 페이지의 내용이 바뀐 것이 아니다 — 새 주소를 싣되 날짜(dateModified·페이지 수정)는 옛 것 그대로다.
    find.js 한 글자를 고친 날 리포트·지표 23쪽의 lastmod 가 모두 그날로 올랐다(2026-12-01 리뷰).
    변이(확인): keep_dates 에서 _swap_assets 부름을 빼면 빨개진다. 픽스처: 해시만 다른 두 판과 본문이 다른 판."""
    old = '<link href="/desk.css?v=11111111"><i>"dateModified": "2030-01-01"</i>본문<script src="/find.js?v=aaaaaaaa"></script>'
    new = '<link href="/desk.css?v=22222222"><i>"dateModified": "2030-02-02"</i>본문<script src="/find.js?v=bbbbbbbb"></script>'
    page, lm, changed = SP.keep_dates(new, old, '2030-02-02')
    assert (lm, changed) == ('2030-01-01', False)
    assert 'find.js?v=bbbbbbbb' in page and 'desk.css?v=22222222' in page and '2030-01-01' in page and '2030-02-02' not in page
    assert SP.keep_dates(new.replace('본문', '새 본문'), old, '2030-02-02')[1:] == ('2030-02-02', True)


# ── 색인 ───────────────────────────────────────────────────────────────────────────────────────────────
def _adv():
    return {'sido': {'zones': [{'z': '서울', 'grade': 'g3'}, {'z': '전남광주', 'grade': 'g2'}, {'z': '전국', 'grade': 'g1'}]},
            'weekly': {'sgg': {'codes': ['a70101', 'b301', 'zz'], 'rows': [{'p': '2030-01-07', 'ma': [9, 9, 9]},
                                                                         {'p': '2030-01-14', 'ma': [-0.125, None, 9]}]}}}


def test_index_is_written_in_the_words_of_the_other_pages():
    """find_index(합성 자료): 시도는 관심 지역 순서의 화면 이름·키 주소·판정 이름, 시군구는 이름표 순서의 이름·코드·판정 단위 이름·이번 주 매매(pv2,
    빼기는 −), 글은 새 글 먼저의 제목·주소·섹션 이름·도시 이름, 값의 조사일. 값이 없는 곳은 빈 칸, 이름표에 없는 코드는 싣지 않는다. 자료가 없으면 그
    칸만 빈다. 변이(각각 확인): 주소를 '/zon/' 으로 바꾸면, 화면 이름 대신 키를 쓰면, pv2 대신 '%.1f' 를 쓰면, 제목 대신 요약을 쓰면, 섹션 이름을 폴더
    이름으로 바꾸면, 지난 행을 읽으면 빨개진다. 픽스처: 시도 셋·시군구 셋(하나는 이름표 밖)·글 둘."""
    metas = [{'title': '옛 글', 'section': 'city', 'slug': 'a', 'date': '2030-01-01', 'updated': '2030-01-01', 'region': '수원', 'summary': '요약'},
             {'title': '새 글', 'section': 'danji', 'slug': 'b', 'date': '2030-02-01', 'updated': '2030-02-01', 'region': '서울 송파', 'summary': '요약'}]
    got = CP.find_index(metas, _adv(), {'a70101': '서울 가구', 'b301': '광주 나구'})
    key = urllib.parse.quote
    assert got['z'] == [['전국', '/zone/%s/' % key('전국'), SZ.GRADE_LABS['g1']], ['서울', '/zone/%s/' % key('서울'), SZ.GRADE_LABS['g3']],
                        [SZ.disp('전남광주'), '/zone/%s/' % key('전남광주'), SZ.GRADE_LABS['g2']]]
    assert got['s'] == [['서울 가구', 'a70101', '서울', '−0.13%'], ['광주 나구', 'b301', SZ.disp('전남광주'), '']]
    assert got['w'] == SZ.day_text('2030-01-14')
    assert [x[:3] for x in got['p']] == [['새 글', '/danji/b/', CP.TOPIC_BY[CP.topic_of(metas[1])][1]], ['옛 글', '/city/a/', CP.TOPIC_BY[CP.topic_of(metas[0])][1]]]
    assert got['p'][1][3] == ' '.join(CP.post_cities(metas[0])) and '수원' in got['p'][1][3] and all(len(x) == 4 for x in got['p'])
    assert CP.find_index([], {}, {}) == {'z': [], 's': [], 'p': [], 'w': ''}


def test_index_says_what_the_other_pages_say():
    """구운 색인(실데이터): 시도·시군구 줄은 다른 화면과 같은 정본의 글자이고 시도 주소에는 페이지가 있다. 글 줄은 실제로 구워진 글만이고(건너뛴 글로
    가는 줄이 없다) 제목이 그 글의 h1, 섹션 이름이 허브 카드와 같다. 지금 자료로 색인을 만들 수 없는 날은 견주지 않고 알린다.
    변이(각각 확인 — 바꾸고 다시 구움): 건너뛴 글을 넣으면, pv2 대신 '%.1f' 로 적으면, z 순서를 바꾸면, 시도 주소를 '/zon/' 으로 바꾸면, 제목을 요약으로
          바꾸면 빨개진다. 픽스처: 생성기를 돌린 저장소."""
    fp = os.path.join(ROOT, 'reports', 'find.json')
    if not os.path.isfile(fp):
        pytest.skip('색인이 없다 — 생성기를 먼저 돌린다(CI 에서는 건너뜀도 실패)')
    j = json.loads(io.open(fp, encoding='utf-8').read())
    adv, names = AIO.load_adv(os.path.join(ROOT, 'data.js')), MW.sgg_names()
    try:
        CP.find_index([], adv, names)
    except Exception as e:      # noqa: BLE001 — 생성기도 같은 까닭으로 지난 판을 두었다(write_find)
        warnings.warn('지금 자료로 찾기 색인을 만들 수 없다: %s' % e)
        return
    # 색인과 다른 화면은 저장된 판정을 정본 함수로 다시 구워 읽는다(write_find·split_data·make_sido_pages 의 refresh_texts) — 다음 배치
    # 전의 data.js 는 판정 보류 지역(SZ.NO_GRADE)의 옛 등급을 싣고 있어, 날것과 견주면 화면이 아니라 묵은 저장분과 견주게 된다(2026-12-11).
    # 이 줄을 빼면 구운 사본에서 제주 줄(색인 '판정 보류' ≠ data.js '심각한 부족')이 빨개지는 것을 실제로 빼서 확인했다.
    SZ.refresh_texts(adv['sido'])
    zs = {z['z']: z for z in adv['sido']['zones']}
    assert [x[0] for x in j['z']] == [SZ.disp(n) for n in SZ.DISPLAY_ORDER if n in zs]
    for name, url, grade in j['z']:
        assert grade == SZ.GRADE_LABS[zs[SZ.key_of(name)]['grade']], name
        assert os.path.isfile(os.path.join(ROOT, *urllib.parse.unquote(url).strip('/').split('/'), 'index.html')), url
    S = adv['weekly']['sgg']
    val = dict(zip(S['codes'], S['rows'][-1]['ma']))
    assert len(j['s']) == len(names)
    for nm, c, z, v in j['s']:
        assert names[c] == nm and z == SZ.disp(WM.sgg_zone(c))
        assert v == ('' if val.get(c) is None else MW.pv2(val[c]).replace('-', '−') + '%'), (nm, v)
    assert j['w'] == SZ.day_text(S['rows'][-1]['p'])
    urls = [x[1] for x in j['p']]
    assert len(urls) == len(set(urls)) > 20
    import html as H
    labels = {t[1] for t in CP.TOPIC_BY.values()}
    for title, url, sec, _cities in j['p']:
        page = os.path.join(ROOT, *url.strip('/').split('/'), 'index.html')
        assert os.path.isfile(page), '없는 글로 가는 줄: %s' % url
        h1 = re.search(r'<h1[^>]*>(.*?)</h1>', io.open(page, encoding='utf-8').read(), re.S).group(1)
        assert H.unescape(re.sub('<[^>]+>', '', h1)).split() == title.split() and sec in labels, (url, title, h1, sec)
    hub = _read('reports', 'index.html')
    assert set(re.findall(r'<a class="kcard" href="([^"]+)"', hub)) == set(urls), '허브의 글 목록과 다르다'


@pytest.mark.parametrize('why', ['깨진 자료', '이름표 없음', '깨진 옛 색인'])
def test_index_failure_keeps_the_last_one_and_does_not_stop_publishing(tmp_path, monkeypatch, why):
    """색인을 못 만들거나 못 쓰면 지난 판을 두고 알린다 — 글 발행과 데이터 커밋은 이어진다(예외도 SystemExit 도 밖으로 나가지 않는다). 옛 색인의 글자가 깨져
    있으면 새로 쓴다. 변이(각각 확인): except 에서 SystemExit 를 빼면, 쓰기를 try 밖에 두면(옛 색인을 글자로 읽으면) 빨개진다.
    픽스처: 깨진 data.js, 이름표를 못 읽는 홈(sgg_names 의 SystemExit), UTF-8 이 아닌 옛 find.json."""
    (tmp_path / 'reports').mkdir()
    monkeypatch.setattr(CP, 'find_index', lambda metas, adv, names: {'z': [], 's': [], 'p': [], 'w': ''})      # 실자료로 못 만드는 날에도 이 시험은 선다
    fp = tmp_path / 'reports' / 'find.json'
    fp.write_bytes('지난 판'.encode('utf-8') if why != '깨진 옛 색인' else b'\xff\xfe\x00')
    (tmp_path / 'data.js').write_text('깨진 파일' if why == '깨진 자료' else _read('data.js'), encoding='utf-8')
    if why == '이름표 없음':
        def boom():
            raise SystemExit('SGG_QNAME 을 못 찾았다')
        monkeypatch.setattr(MW, 'sgg_names', boom)
    warned = []
    monkeypatch.setattr(CP, '_warn', warned.append)
    got = CP.write_find([], root=str(tmp_path))
    if why == '깨진 옛 색인':
        assert got is True and json.loads(fp.read_text(encoding='utf-8'))['p'] == [] and not warned
    else:
        assert got is False and fp.read_text(encoding='utf-8') == '지난 판' and warned


def test_index_is_written_under_the_root_of_the_call(tmp_path, monkeypatch):
    """쓰는 자리는 부른 때의 ROOT 다 — ROOT 를 임시 폴더로 바꾼 시험(test_content_robust 등)이 저장소의 색인을 덮지 않는다.
    변이(확인): 인자 기본값을 root=ROOT 로 되돌리면 저장소 색인이 덮여 빨개진다(2026-12-01 에 실제로 글 2편짜리 색인이 남았다).
    픽스처: 저장소 data.js 사본이 있는 임시 ROOT, 합성 색인."""
    fp = os.path.join(ROOT, 'reports', 'find.json')
    before = io.open(fp, encoding='utf-8').read() if os.path.isfile(fp) else None
    (tmp_path / 'data.js').write_text(_read('data.js'), encoding='utf-8')
    monkeypatch.setattr(CP, 'ROOT', str(tmp_path))
    monkeypatch.setattr(CP, 'find_index', lambda metas, adv, names: {'z': [], 's': [], 'p': ['합성'], 'w': ''})
    try:
        assert CP.write_find([]) is True
        assert json.loads((tmp_path / 'reports' / 'find.json').read_text(encoding='utf-8'))['p'] == ['합성']
        assert (io.open(fp, encoding='utf-8').read() if os.path.isfile(fp) else None) == before, '저장소의 색인을 덮었다'
    finally:
        if before is not None and io.open(fp, encoding='utf-8').read() != before:
            io.open(fp, 'w', encoding='utf-8', newline='\n').write(before)


def test_hub_boxes_are_one_text_and_one_style():
    """지역 허브·콘텐츠 허브 머리의 찾기 상자는 같은 글자·같은 모양이다. 변이(확인): app.css 의 .findbox 규칙을 고치면 빨개진다.
    픽스처: 구워진 두 허브와 app.css."""
    for p in (('zone', 'index.html'), ('reports', 'index.html')):
        assert _read(*p).count(CP.FIND_BOX) == 1, p
    assert CP.FIND_BOX_CSS in _read('app.css') and CP.FIND_BOX_CSS in _read('reports', 'index.html')
    assert SP.find_box() == CP.FIND_BOX and 'data-find' in CP.FIND_BOX


# ── find.js: 합성 문서에 통째로 올린다 ─────────────────────────────────────────────────────────────────
DOM = r'''
var made=[], clicked=[], fetched=[], active=null, MODAL=%(modal)s;
function El(t){ this.tagName=t.toUpperCase(); this.kids=[]; this.at={}; this.className=''; this.txt=''; this.ls={}; this.value=''; this.parentNode=null; made.push(t); }
El.prototype={
  get textContent(){ return this.kids.length?this.kids.map(function(k){ return k.textContent; }).join(''):this.txt; },
  set textContent(v){ this.kids=[]; this.txt=String(v); },
  set innerHTML(v){ this.kids=[]; this.txt=''; this.html=v; },
  get firstChild(){ return this.kids[0]||null; },
  get nextSibling(){ var a=this.parentNode.kids; return a[a.indexOf(this)+1]||null; },
  get classList(){ var me=this; return {contains:function(c){ return (' '+me.className+' ').indexOf(' '+c+' ')>=0; }}; },
  appendChild:function(k){ k.parentNode=this; this.kids.push(k); return k; },
  insertBefore:function(k,r){ k.parentNode=this; var i=r?this.kids.indexOf(r):-1; if(i<0) this.kids.push(k); else this.kids.splice(i,0,k); return k; },
  setAttribute:function(k,v){ this.at[k]=String(v); }, hasAttribute:function(k){ return k in this.at; }, removeAttribute:function(k){ delete this.at[k]; },
  addEventListener:function(t,f){ (this.ls[t]=this.ls[t]||[]).push(f); },
  fire:function(t,e){ e=e||{}; if(!e.target) e.target=this; e.preventDefault=function(){ e.pd=1; }; (this.ls[t]||[]).forEach(function(f){ f(e); }); return e; },
  all:function(){ var o=[]; this.kids.forEach(function(k){ if(k.kids){ o.push(k); o=o.concat(k.all()); } }); return o; },
  querySelectorAll:function(q){ return this.all().filter(function(k){ return k.tagName===q.toUpperCase(); }); },
  closest:function(){ return null; }, focus:function(){ active=this; }, select:function(){}, click:function(){ clicked.push(this.href); }
};
var body=new El('body'), head=new El('head'), skip=new El('a'), main=new El('main'), nav=new El('nav'), ls={};
skip.className='skip'; nav.className='bottomnav'; body.className='%(body)s';
main.className='main'; body.appendChild(skip); body.appendChild(main); body.appendChild(nav);
var document={body:body,head:head,get activeElement(){ return active; },createElement:function(t){ var e=new El(t);
    if(t==='dialog'&&MODAL){ e.showModal=function(){ this.at.open=''; }; e.close=function(){ delete this.at.open; }; } return e; },
  createTextNode:function(t){ return {textContent:t}; },
  querySelector:function(q){ return q==='body>.skip'?skip:q==='.bottomnav'?nav:null; },
  addEventListener:function(t,f){ ls[t]=f; }};
var window={}, timers=[], setTimeout=function(f){ timers.push(f); return timers.length; }, clearTimeout=function(i){ if(i) timers[i-1]=null; };
function tick(){ var a=timers; timers=[]; a.forEach(function(f){ if(f) f(); }); }
var IDXJ=%(idx)s;
var fetch=function(u){ fetched.push(u); return Promise.resolve({ok:true,json:function(){ return IDXJ; }}); };
made=[];
%(src)s
var btn=body.kids.filter(function(k){ return k.className==='fd-btn'; })[0];
function rows(){ return OUT.kids.map(function(k){ return [k.className,k.textContent,k.href||null]; }); }
var BOX,INP,OUT,SAID;
function type(q,c){ INP.value=q; INP.fire('input',{isComposing:!!c}); return rows(); }
(async function(){
  btn.fire('click');
  BOX=body.kids.filter(function(k){ return k.className==='fd'; })[0];
  INP=BOX.all().filter(function(k){ return k.tagName==='INPUT'; })[0]; OUT=BOX.all().filter(function(k){ return k.className==='fd-o'; })[0];
  SAID=BOX.all().filter(function(k){ return k.at.role==='status'; })[0];
  for(var i=0;i<5;i++) await null;
  var out={};
  %(run)s
  process.stdout.write(JSON.stringify(out));
})();
'''
INDEX = {'z': [['전국', '/zone/a/', '부족'], ['서울', '/zone/b/', '매우 부족'], ['경기', '/zone/c/', '균형'], ['전남', '/zone/d/', '부족'], ['광주·전남', '/zone/e/', '부족']],
         's': [['시흥', 'a1', '경기', '+0.01%'], ['수원 영통구', 'a2', '경기', '−0.10%'], ['강릉', 'a3', '강원', '0.00%'], ['서울 중구', 'a4', '서울', '']]
         + [['경기 %d동' % i, 'b%d' % i, '경기', '+0.10%'] for i in range(9)]
         + [['대전 중구', 'c1', '대전', ''], ['대구 중구', 'c2', '대구', ''], ['서울 중랑구', 'c3', '서울', ''], ['청주 흥덕구', 'c4', '충북', ''],
            ['부산 강서구', 'c5', '부산', ''], ['부산 서구', 'c6', '부산', ''], ['파주', 'c7', '경기', '']],
         'p': [['시흥 아파트 입주물량, 적정물량의 72%', '/city/x/', '도시 입주물량', '시흥'], ['분당 재건축', '/danji/y/', '재건축', '성남']], 'w': '11/23'}


def _find(run, body='', modal=True):
    js = DOM % {'modal': 'true' if modal else 'false', 'body': body, 'idx': json.dumps(INDEX, ensure_ascii=False), 'src': _read('find.js'), 'run': run}
    return J.node(js)


def test_results_put_what_matched_first_and_enter_opens_it():
    """결과는 맞은 묶음이 먼저다. 시군구만 맞으면 그 시군구가 든 시도의 공급 리포트를 **뒤에** 덧붙인다 — Enter 는 첫 줄을 여는데, 예전엔 '시흥'+Enter 가
    경기 리포트를 열었다(2026-12-01 리뷰). 시도 이름이 맞으면 시도가 먼저다. 글을 만드는 중(조합)의 Enter·화살표는 입력기 것이다.
    변이(각각 확인): 덧붙이는 시도 묶음을 앞에 두면, isComposing 가드를 빼면, 결과 값의 색 갈래를 뒤집으면 빨개진다. 픽스처: 합성 색인과 합성 문서."""
    g = _find('''out.a=type('시흥'); INP.fire('keydown',{key:'Enter'}); BOX.fire('keydown',{key:'Enter'}); out.go=clicked.slice();
      out.b=type('서울'); out.cls=BOX.all().filter(function(k){ return /^fd-s/.test(k.className); }).map(function(k){ return k.className; });
      INP.focus(); clicked=[]; BOX.fire('keydown',{key:'Enter',isComposing:true}); out.ime=clicked.length; BOX.fire('keydown',{key:'Enter'}); out.enter=clicked;
      out.vals=[type('수원'),type('강릉')].map(function(){ return 0; });''')
    assert [x[1] for x in g['a']] == ['시군구 시세 · 11/23 조사 매매', '시흥+0.01%', '시도 공급 리포트', '경기 아파트 공급균형', '글', '시흥 아파트 입주물량, 적정물량의 72%도시 입주물량']
    assert g['a'][1][2] == '/#stats-market-week~a1' and g['go'] == ['/#stats-market-week~a1'], g['go']
    assert [x[1] for x in g['b']][:2] == ['시도 공급 리포트', '서울 아파트 공급매우 부족'] and g['ime'] == 0 and g['enter'] == ['/zone/b/'], g
    g = _find('''out.up=type('시흥')&&OUT.all().filter(function(k){ return /^fd-s/.test(k.className); })[0].className;
      out.dn=type('수원')&&OUT.all().filter(function(k){ return /^fd-s/.test(k.className); })[0].className;
      out.z=type('강릉')&&OUT.all().filter(function(k){ return /^fd-s/.test(k.className); })[0].className;''')
    assert (g['up'], g['dn'], g['z']) == ('fd-s u', 'fd-s d', 'fd-s')


def test_official_names_find_the_short_ones():
    """정식 이름으로 찾아도 짧은 이름표의 답이 나온다 — '서울시'·'경기도'·'수원시'·'전라남도'가 모두 '없습니다'였다(2026-12-01 리뷰). 있는 그대로 맞으면
    줄이지 않고, 두 글자는 더 줄이지 않는다('대구광역시 중구'가 '대'·'중'이 되어 대전 중구를, '청도'가 청주를 열던 것 — 재검토).
    변이(각각 확인): soft 를 빼면, 도 이름 줄이기를 빼면, 두 글자도 줄이면 빨개진다. 픽스처: 합성 색인(이름이 겹치는 구들)."""
    g = _find('''out.r=[['서울시','서울'],['서울특별시','서울'],['경기도','경기'],['수원시','수원'],['전라남도','전남'],['경기도 시흥시','경기 시흥']].map(function(a){
        return [a[0],JSON.stringify(type(a[0]))===JSON.stringify(type(a[1])),type(a[1]).length]; });
      out.jung=type('중구').map(function(x){ return x[1]; }); out.none=type('없는곳');
      out.two=['대구광역시 중구','서울시 중구','청도','속도'].map(function(q){ return type(q).filter(function(x){ return x[0]==='fd-r'; }).map(function(x){ return x[1]; }); });''')
    assert all(same and n for _q, same, n in g['r']), g['r']
    assert '서울 중구' in g['jung'][1] and len(g['none']) == 1 and '없습니다' in g['none'][0][1]
    assert g['two'] == [['대구 중구'], ['서울 중구', '서울 아파트 공급매우 부족'], [], []], g['two']


def test_results_say_how_many_and_do_not_flicker_while_typing():
    """자른 결과는 몇 곳이 더 있는지 적고, 결과 수를 읽어 준다(role=status). 글자를 만드는 중('시흐')에 맞는 것이 없으면 앞 결과를 **잠깐만** 둔다 —
    조합이 끝나거나 0.4초가 지나면 지금 글자의 답을 그린다. 크롬은 확정할 때 조합 중인 input 만 보내, 두기만 하던 때는 '판교'에 '파'의 결과가 남아
    Enter 가 파주를 열었다(재검토). Enter 는 늘 지금 글자로 다시 찾은 첫 줄을 연다.
    변이(각각 확인): '외 N곳' 줄을 빼면, said 갱신을 빼면, 조합 가드를 빼면, compositionend 처리기를 빼면, 0.4초 다시 그리기를 빼면, Enter 앞의 다시
          찾기를 빼면 빨개진다. 픽스처: 시군구가 열 곳 넘게 맞는 '경기', '파'(파주)에서 '판교'(없음)로 이어 친 조합."""
    g = _find('''out.many=type('경기'); out.said=SAID.textContent; out.before=type('시'); out.hold=type('시흐',true); out.after=type('시흐');
      out.said2=SAID.textContent; out.empty=type(''); out.said3=SAID.textContent;''')
    more = [x for x in g['many'] if x[0] == 'fd-m']
    assert len(more) == 1 and more[0][1].startswith('외 4곳') and sum(x[0] == 'fd-r' for x in g['many']) == 1 + 8, g['many']
    assert g['said'] == '결과 13개' and g['hold'] == g['before'] and '없습니다' in g['after'][0][1] and g['said2'] == '결과 없음', g
    assert g['empty'][0][1] == '시도 공급 리포트' and g['said3'] == ''
    none = [['fd-e', '‘판교’에 맞는 지역이나 글이 없습니다.', None]]
    g = _find('''out.pa=type('파'); out.held=type('판교',true); INP.fire('compositionend'); out.end=rows(); out.said=SAID.textContent;
      type('파'); type('판교',true); tick(); out.late=rows();
      type('파'); type('판교',true); INP.focus(); clicked=[]; BOX.fire('keydown',{key:'Enter'}); out.enter=clicked; out.now=rows();
      type('파'); type('판교',true); type('파',true); tick(); out.kept=rows();''')
    assert g['pa'][1][1].startswith('파주') and g['held'] == g['pa'] and g['end'] == none and g['said'] == '결과 없음', g
    assert g['late'] == none and g['enter'] == [] and g['now'] == none and g['kept'] == g['pa'], g


def test_window_opens_closes_and_sits_where_reading_starts():
    """단추는 본문 건너뛰기 바로 다음(읽는 순서의 맨 앞)이다 — 탭바 앞에 두면 푸터 끝에서 Tab 이 화면 맨 위로 튀었다. 창은 배경을 누르면 닫히되, 입력칸에서
    끌다가 밖에서 놓은 것으로는 닫히지 않는다. dialog 를 모르는 브라우저에서도 열리고 닫힌다. 홈에서는 같은 문서의 해시로 간다. 색인은 한 번만 받는다.
    변이(각각 확인): 단추를 탭바 앞에 넣으면, mousedown 조건을 빼면, shut 을 box.open 으로 보면, HOME 갈래를 빼면 빨개진다. 픽스처: 합성 문서(dialog 를 아는
    것·모르는 것, 홈·다른 페이지)."""
    run = '''out.at=body.kids.map(function(k){ return k.className; }); out.open=BOX.hasAttribute('open');
      BOX.fire('mousedown',{target:INP}); BOX.fire('click',{target:BOX}); out.drag=BOX.hasAttribute('open');
      BOX.fire('mousedown',{target:BOX}); BOX.fire('click',{target:BOX}); out.shut=BOX.hasAttribute('open');
      btn.fire('click'); out.again=BOX.hasAttribute('open'); out.fetched=fetched; out.row=type('시흥')[1][2];'''
    for modal in (True, False):
        g = _find(run, modal=modal)
        assert g['at'][:4] == ['skip', 'fd-btn', 'main', 'bottomnav'], g['at']
        assert (g['open'], g['drag'], g['shut'], g['again']) == (True, True, False, True), (modal, g)
        assert g['fetched'] == ['/reports/find.json'] and g['row'] == '/#stats-market-week~a1'
    assert _find(run, body='home-app')['row'] == '#stats-market-week~a1'


def test_finder_sends_and_stores_nothing():
    """찾은 말을 보내지도 저장하지도 않는다(개인정보처리방침 #ga-auto 의 '찾는 말은 … 보내거나 저장하지 않습니다 · 주소에 남기지 않습니다'가 이 시험에 기댄다).
    보내는 길을 이름으로 막는다 — 만드는 요소는 허용 목록(양식·그림·프레임·스크립트가 없다: 양식을 쓰면 향상된 측정의 양식 이벤트가 모인다), 요청은 색인
    하나, 주소·저장소·신호 API 를 부르지 않는다. 색인의 글자는 HTML 로 읽지 않는다.
    변이(각각 확인): mk('form'), XMLHttpRequest, new Image(), dataLayer.push, location='…', insertAdjacentHTML, gtag(…), '?q=' 를 하나씩 넣으면 빨개진다.
    픽스처: 저장소 find.js 의 글자와, 합성 문서에서 실제로 만든 요소·요청."""
    s = re.sub(r'/\*.*?\*/', '', _read('find.js'), flags=re.S)
    for w in ('gtag', 'gaCfg', 'dataLayer', 'track(', 'localStorage', 'sessionStorage', 'indexedDB', 'caches', 'cookie', 'sendBeacon', 'XMLHttpRequest', 'WebSocket',
              'EventSource', 'navigator', 'Image(', 'Worker(', 'import(', 'eval(', 'Function(', 'pushState', 'replaceState', 'location', 'postMessage', 'open(u',
              'insertAdjacentHTML', 'outerHTML', 'document.write', '.src', '.action', '.submit'):
        assert w not in s, w
    assert re.findall(r'fetch\(([^)]*)\)', s) == ["'/reports/find.json'"], '찾은 말을 주소에 실어 보낸다'
    assert re.findall(r'createElement\(([^)]*)\)', s) == ['tag'] and set(re.findall(r"\bmk\('(\w+)'", s)) <= {
        'dialog', 'div', 'input', 'button', 'p', 'h3', 'a', 'span', 'mark', 'style'}
    assert re.findall(r'\bmk\((?!\')', s) == ['mk('], 'mk 의 첫 인자는 글자여야 한다(정의 하나만 예외)'
    assert re.findall(r'(\w+)\.innerHTML=', s) == ['h', 'b'], '아이콘(고정 글자) 말고 innerHTML 을 쓴다'
    g = _find("type('시흥'); type('없는곳'); out.made=made; out.fetched=fetched;")
    assert not set(g['made']) & {'form', 'img', 'iframe', 'script', 'object', 'embed', 'link', 'video', 'audio'} and g['fetched'] == ['/reports/find.json']


def test_finder_colours_are_the_site_colours():
    """찾기 창의 색은 사이트 색 토큰(app.css :root)과 등락 글자색(site_nav)에 있는 것뿐이다 — 스크립트가 만드는 모양이라 색을 직접 적는다.
    변이(확인): 테두리 색을 #cccccc 로 바꾸면 빨개진다. 픽스처: 저장소 find.js·app.css·site_nav."""
    css = _read('app.css')
    tokens = {v.lower() for v in re.findall(r'--[\w-]+:\s*(#[0-9a-fA-F]{6})\b', css[:css.index('*{')] if '*{' in css else css[:6000])}
    tokens |= {v.lower() for v in re.findall(r'#[0-9a-fA-F]{6}\b', N.BRAND_TOKENS)} | {N.UP_INK, N.DN_INK}
    cols = {c.lower() for c in re.findall(r'#[0-9a-fA-F]{6}\b', _read('find.js'))}
    assert cols and cols <= tokens, cols - tokens


def test_service_worker_asks_the_network_for_the_index_first():
    """색인은 네트워크 먼저(오프라인이면 캐시) — cache-first 면 방금 나간 글이 다음 방문에야 찾아진다. 변이(확인): sw.js 의 조건에서 빼면 빨개진다.
    픽스처: 저장소 sw.js."""
    sw = _read('sw.js')
    block = sw[sw.index("if (url.pathname === '/data.js'"):]
    assert "/reports/find.json" in block[:block.index('networkFirst(req)')]


def test_matching_finds_by_word_by_initials_and_by_every_word():
    """찾기 규칙: 띄어쓰기·가운뎃점을 무시하고, 앞에서 맞은 것을 먼저, 초성만 쓰면 초성끼리, 낱말이 여럿이면 모두 든 것만.
    글자의 맨 앞, 안의 낱말 앞, 그 밖의 안 순서다 — '부산 서구'에 '부산 강서구'가 먼저 나오던 것(재검토).
    변이(각각 확인): score 가 하나만 맞아도 더하면 셋째, cho 를 norm 으로 바꾸면 둘째, pick 의 정렬을 빼면 첫째, 낱말 앞 갈래를 빼면 마지막 단정이 빨개진다.
    픽스처: 앞말이 같은 이름들과 가운뎃점이 든 이름."""
    s = _read('find.js')
    js = s[s.index('  function norm(s)'):s.index('  /* 정식 이름')] + '''
var L=['서울 강서구','부산 강서구','강릉','용인 기흥구','시흥','광주·전남','부산 서구'];
var f=function(q){ return pick(L,q.split(/\\s+/),function(x){return x}); };
process.stdout.write(JSON.stringify([f('강'),f('ㅅㅎ'),f('부산 강서'),f('광주전남'),f('없는곳'),f('기흥구'),f('부산 서구'),f('ㅅㄱ')]));'''
    got = J.node(js)
    assert got[0][0] == '강릉' and set(got[0]) == {'강릉', '서울 강서구', '부산 강서구'}
    assert got[6] == ['부산 서구', '부산 강서구'] and got[7][0] == '부산 서구', got
    assert got[1] == ['시흥'] and got[2] == ['부산 강서구'] and got[3] == ['광주·전남'] and got[4] == [] and got[5] == ['용인 기흥구']


def test_official_name_still_finds_the_region_when_a_post_title_has_it():
    """글 제목에 '서울시'가 들어 있어도 '서울시'는 서울 리포트를 먼저 낸다 — 줄인 이름은 결과가 하나도 없을 때만 써서, 그런 글이 생긴 뒤로 '서울시'가
    글만 냈다(2026-12-25 전체 리뷰). 통합 뒤 이름 '전남광주통합특별시'도 찾고, 줄이면 빈 글자가 되는 '광역시'·'·' 는 모든 줄에 맞지 않는다.
    변이(각각 확인): 지역이 없을 때 다시 찾는 줄을 옛 'n 이 0 일 때'로 되돌리면, 전남광주 바꾸기를 빼면, fit 의 빈 낱말 막기를 빼면 빨개진다.
    픽스처: 합성 색인에 제목이 '서울시'인 글 하나를 더한 것."""
    g = _find('''IDXJ.p.push(['서울시 심의 통과한 단지','/danji/z/','재건축','노원']);
      out.a=type('서울시').map(function(x){ return x[1]; }); out.m=type('전남광주통합특별시').map(function(x){ return x[2]; });
      out.sp=type('서울 특별시').map(function(x){ return x[1]; }); out.e=type('광역시').length; out.dot=type('·').map(function(x){ return x[0]; });''')
    assert g['a'][1].startswith('서울 아파트 공급') and any('심의 통과' in x for x in g['a']), g['a']
    assert '/zone/e/' in g['m'], g['m']
    assert any((x or '').startswith('서울 아파트 공급') for x in g['sp']), g['sp']      # 띄어 쓴 정식 이름 — 줄여서 빈 낱말은 버린다(2026-12-26 재검토)
    assert g['e'] == 1 and 'fd-c' in g['dot'], g
