# -*- coding: utf-8 -*-
"""콘텐츠 글의 화면 조각(2026-12-01 대표 승인 시안) — 한눈에 그림, 시세 세 칸, 표의 세 모양, 절 이동, 위치 축, 도시 비교표.

왜 바꿨나(글 110편 실측, 2026-12-01): 막대 그림 값 643개 가운데 330개가 휴대폰에서 숨었고, 같은 숫자가 핵심 숫자 상자·숫자 카드·막대·
연도 표에 네 번 나왔으며, 밀어야 보이는 표가 76개(51개는 열의 절반 이상이 숨음), 낱말 가운데서 줄이 꺾이는 글이 101편(316곳)이었다. 단지·GTX 글은
휴대폰에서 9,000px 안팎인데 절 사이를 옮겨 다닐 길이 없었다.

숫자는 content_tables 가 모으고 여기서는 마크업만 짓는다(그림·표·문장이 같은 수를 말하게). 페이지 조립은 make_content_pages 가 한다.
표준 라이브러리만 쓴다(생성기는 설치 없이 돈다).
"""
import html
import json
import re

import content_tables as CT


def _num(n):
    return format(int(n), ',')


def dots(t):
    """출처·날짜 줄의 ' · ' 는 앞 조각에 붙인다 — 좁은 칸에서 다음 줄이 '· 한국부동산원' 처럼 점으로 시작했다."""
    return html.escape(t).replace(' · ', '\u00a0· ')


def _lv(pct):
    """퍼센트 → 신호등 색 키(lo·ok·hi). 문턱의 정본은 sido_zones(70·130) — 여기에 숫자를 적지 않는다."""
    import sido_zones as SZ
    return SZ.light_of(pct)[0]


def light_keys():
    """신호등 범례 한 줄 — '■ 70% 미만 ■ 70~130% ■ 130% 초과'(sido_zones.light_rng)."""
    import sido_zones as SZ
    return ''.join('<span><i class="%s"></i>%s</span>' % (k, rng) for k, rng, _lab in SZ.light_legend())


# ── 한눈에 그림 ─────────────────────────────────────────────────────────────
def glance_html(g):
    """해마다 입주와 적정물량 대비를 한 줄씩 — 막대·세대·퍼센트가 있는 **표**다(읽는 장치와 AI 가 숫자를 그대로 읽는다).

    세로선이 적정물량(100%)이고 막대 길이와 색은 그 해의 퍼센트다. 값은 모두 글자로 있어 색·길이는 거드는 것뿐이다.
    g 는 content_tables.glance 의 답.
    """
    top = max([r['pct'] for r in g['rows'] if r['pct'] is not None] + [100])
    line = '<u style="left:%.1f%%"></u>' % (100.0 / top * 100)
    body = []
    for r in g['rows']:
        head = '<th scope="row">%s%s</th>' % (r['y'], ('<small>%s</small>' % html.escape(r['part'])) if r['part'] else '')
        if r['n'] is None or (r['n'] == 0 and not g['sido']):
            bar, rest = '', '<td class="oe" colspan="2">%s</td>' % ('공개 전' if r['n'] is None else CT.NO_MOVEIN)
        else:
            bar = '<i class="%s" style="width:%.1f%%"></i>' % (_lv(r['pct']), r['pct'] / float(top) * 100)
            rest = '<td>%s세대</td><td class="op">%d%%</td>' % (_num(r['n']), r['pct'])
        body.append('<tr>%s<td class="ob" aria-hidden="true"><span class="ot">%s%s</span></td>%s</tr>' % (head, bar, line, rest))
    out = ['<figure class="one"><figcaption>%s 해마다 입주, 한 해 적정물량 대비</figcaption>' % html.escape(g['name']),
           '<table><colgroup><col class="oc-y"><col><col class="oc-n"><col class="oc-p"></colgroup>'
           '<thead><tr><th scope="col">연도</th><td></td><th scope="col">입주</th><th scope="col">적정물량 대비</th></tr></thead>'
           '<tbody>%s</tbody></table>' % ''.join(body)]
    if g['total']:
        out.append('<p class="ototal"><span>%s <span class="nb">%s세대</span></span><span>적정물량의 <strong>%s</strong></span></p>'
                   % (html.escape(g['total']['label']), _num(g['total']['n']), html.escape(g['total']['pct'])))
    if g['extra']:
        out.append('<p class="oext">그 밖에 공개된 입주: %s</p>' % ' · '.join(
            '<span class="nb">%s %s세대</span>' % (html.escape(p), _num(n)) for p, n in g['extra']))
    part = next((r for r in g['rows'] if r['part']), None)
    out.append('<p class="oleg"><span class="ok-l">세로선은 한 해 적정물량 %s세대%s</span>%s</p>'
               % (_num(g['need']), (', %s년은 %s 몫' % (part['y'], html.escape(part['part']))) if part else '', light_keys()))
    out.append('<p class="cnote">%s<br>%s</p></figure>' % (dots(g['need_src']), dots(g['src'])))
    return ''.join(out)


def glance_says(g, value):
    """핵심 숫자 상자의 값이 그림에 이미 있나 — 있으면 상자를 두지 않는다(같은 수가 위아래로 두 번 섰다)."""
    m = re.search(r'\d[\d,]*(?:\.\d+)?', value or '')
    if not m:
        return False
    nums = {_num(g['need'])} | {_num(r['n']) for r in g['rows'] if r['n']} | {str(r['pct']) for r in g['rows'] if r['pct']}
    if g['total']:
        nums |= {_num(g['total']['n']), g['total']['pct'].rstrip('%')}
    return m.group(0) in nums


# ── 시세 세 칸 ──────────────────────────────────────────────────────────────
def price_html(cells):
    """매매·전세·12주 매매 세 칸. 색은 흰 바탕 등락 글자 한 벌(.up·.dn — site_nav.UP_INK·DN_INK)이고 방향은 글자에도 있다."""
    return '<dl class="price">%s</dl>' % ''.join(
        '<div><dt>%s</dt><dd><b%s>%s</b>%s</dd></div>' % (
            html.escape(c['k']), ' class="%s"' % c['d'] if c['d'] else '', html.escape(c['v']),
            '<span>%s</span>' % html.escape(c['s']) if c['s'] else '') for c in cells)


# ── 원고 표의 세 모양 ───────────────────────────────────────────────────────
STEP_HEADS = (('시점', '단계'), ('날짜', '단계'), ('날짜', '내용'))
TIGHT_COLS = 5         # 열이 이만큼 이상이면 휴대폰에서 카드나 압축표로 바꾼다(그 아래는 표 그대로 들어온다)
MANY_COLS = 8          # 이만큼이면 본문 단(640px)에 들어가지 않는다 — 그 글은 한 단(read)으로 두고 표를 960px 로 편다
CARD_ROWS = 2          # 줄이 이 이하이고
CARD_COLS = 6          # 열이 이 이하면 카드(칸을 모두 펼침), 그 밖은 압축표(이름 + 핵심 두 열, 누르면 나머지) — 카드는 한 장이 230px 라 넉 장이면 화면 하나를 넘는다


def table_kind(head, rows):
    """'step'(시점·단계) · 'kv'(이름·값) · 'cards' · 'tight' · 'grid'(그대로)."""
    h = tuple(head)
    if h in STEP_HEADS:
        return 'step'
    if h == ('항목', '값', '기준') or (len(h) == 2 and h[0] in ('항목', '구분')):
        return 'kv'
    if len(h) >= TIGHT_COLS:
        return 'cards' if len(rows) <= CARD_ROWS and len(h) <= CARD_COLS else 'tight'
    return 'grid'


def kv_html(head, rows, inline):
    """이름·값 목록 — 값이 문장인 두세 열 표. 오른쪽에 붙은 값이 줄마다 다른 자리에서 시작해 훑을 수 없었다."""
    cap = '<p class="kv-h">%s</p>' % inline(head[1]) if len(head) == 2 and head[1] != '값' else ''
    out = []
    for r in rows:
        r = list(r) + [''] * (3 - len(r))
        out.append('<div><dt>%s</dt><dd>%s%s</dd></div>' % (
            inline(r[0]), inline(r[1]), '<small>%s</small>' % inline(r[2]) if r[2] else ''))
    return '%s<dl class="kv%s">%s</dl>' % (cap, ' kv-t' if len(head) == 2 else '', ''.join(out))


_NEXT = re.compile(r'^다음|예정|목표')


def _when(text, year_now):
    """단계 칸의 시점 → (해, 달) 또는 None. '26.9.23 ~ 10.30'·'2026-10'·'24.12.23'·'2030년 2분기'·'2024년'·'18'."""
    t = text.strip()
    m = re.match(r'^(\d{4})년(?:\s*(\d)분기)?', t)
    if m:
        return int(m.group(1)), (int(m.group(2)) - 1) * 3 + 1 if m.group(2) else 1
    m = re.match(r'^(\d{2}|\d{4})(?:[.\-](\d{1,2}))?(?![\d])', t)
    if not m:
        return None
    y = int(m.group(1))
    y = y if y > 99 else 2000 + y if y <= (year_now % 100) + 30 else 1900 + y
    return y, int(m.group(2) or 1)


def step_html(head, rows, inline, updated=''):
    """단계 줄 — 지난 단계는 채운 점, 앞으로의 단계는 빈 점, 마지막으로 지난 단계에 '최근' 표지.

    앞으로인지는 첫 칸이 말한다('다음'·'예정'·'목표') — 또는 시점이 글의 갱신일보다 뒤다. '최근'은 단계 표에만 단다(날짜·내용 표는 그 동네의
    소식이 섞여 있어 사업이 거기까지 왔다는 뜻이 되지 않는다).
    """
    y, m = (int(updated[:4]), int(updated[5:7])) if re.match(r'^\d{4}-\d{2}', updated or '') else (0, 0)
    ahead = []
    for r in rows:
        w = _when(r[0], y) if y else None
        ahead.append(bool(_NEXT.search(r[0])) or bool(w and w > (y, m)))
    last = max([i for i, a in enumerate(ahead) if not a], default=None)
    out = []
    for i, r in enumerate(rows):
        cls = 'next' if ahead[i] else 'now' if i == last and head[1] == '단계' else ''
        out.append('<li%s><span class="st">%s</span><span class="sb">%s%s</span></li>' % (
            ' class="%s"' % cls if cls else '', inline(r[0]), inline(r[1]), '<em>최근</em>' if cls == 'now' else ''))
    return '<ol class="step">%s</ol>' % ''.join(out)


# 휴대폰 카드·압축표의 이름표는 열 머리를 줄여 쓴다(넓은 화면의 머리는 원고 그대로).
_SHORT = (
    (re.compile(r'^(?:20)?(\d{2})년 (.+?) 건수(?:\(제외\))?·(?:범위·)?중위값$'), r'\1년 \2 실거래'),
    (re.compile(r'^전세 실거래 건수(?:\(제외\))?·중위값\((?:20)?(\d{2})년 (.+?)\)$'), r'전세 실거래(\1년 \2)'),
    (re.compile(r'^(세 낀 매물 갭)\(.+\)$'), r'\1'),
    (re.compile(r'^(필요 현금)\(.+\)$'), r'\1'),
    (re.compile(r'^매매 실거래\((.+)\)$'), r'매매 실거래(\1)'),
)


def short_head(t):
    for pat, to in _SHORT:
        if pat.match(t):
            return pat.sub(to, t)
    return t


def key_head(t):
    """압축표 머리 — 값이 중위값인 열은 머리가 '중위'를 말하고 칸에서는 그 낱말을 뺀다(좁은 칸에서 '중위 12억 / 6,000' 으로 갈렸다)."""
    if t.startswith('매매 실거래'):
        return '실거래 중위'
    if t.startswith('전세') and ('중위값' in t or t.startswith('전세(')):      # '전세 매물'(호가)·'전세가율'은 중위값이 아니다(2026-12-25 전체 리뷰)
        return '전세 중위'
    s = short_head(t)
    return s.replace('실거래', '중위') if '중위값' in t and s != t else s


# 나누는 자리는 쉼표 + 빈칸뿐이다 — 천 단위 쉼표('31억 8,000만')에서 자르면 '중위 000만' 이 된다(2026-12-01 화면 확인에서 났다).
_V_TRADE = re.compile(r'^(\d+건(?:\([^)]*\))?)\s+(.+?),\s+(?:중위\s+)?(\S.*)$')          # 24건(1) 27억~36억, 30억 200만
_V_COUNT = re.compile(r'^(\d+건(?:\([^)]*\))?),\s+(\S.*)$')                             # 10건, 29억 8,000만~34억
_V_ONE = re.compile(r'^(\d+건(?:\([^)]*\))?)\s+(\S.*)$')                                  # 13건 10.3억~11.5억
_V_MED = re.compile(r'^(중위\s+.+?)\s*\((\d+건)\)$')                                      # 중위 5억 2,000 (16건)
_V_TAIL = re.compile(r'^(\S.*?)\s+\(([^)]*건[^)]*)\)$')                                   # 7억 2,000 (5/30, 1건)


def cell_parts(head, text):
    """값 칸 → (큰 글, 작은 글). 건수·범위는 작게, 중위값·값은 크게 — 한 칸에 세 값이 한 줄로 이어져 어느 것이 값인지 안 보였다."""
    t = text.strip()
    m = _V_TRADE.match(t)
    if m and ('중위값' in head or '중위' in t or '실거래' in head):
        return '중위 ' + m.group(3), '%s %s' % (m.group(1), m.group(2))
    m = _V_COUNT.match(t)
    if m:
        return ('중위 ' if '중위값' in head and '중위' not in t else '') + m.group(2), m.group(1)
    m = _V_MED.match(t)
    if m:
        return m.group(1), m.group(2)
    m = _V_TAIL.match(t)
    if m:
        return m.group(1), m.group(2)
    m = _V_ONE.match(t)
    if m:
        return m.group(2), m.group(1)
    return t, ''


# 압축표에서 이름 옆에 남길 두 열 — 앞의 것일수록 먼저(열 머리로 고른다). 하나도 안 걸리면 앞의 두 값 열.
_KEYS = (r'^매매 실거래|^2026년 .*중위값|^중위값', r'^필요 현금', r'^2025년 .*중위값', r'^실거주 매물', r'^전세(?! 매물)', r'^입주 예정', r'^배정초|^가까운 초',
         r'^세대수 등급', r'역 .*(?:거리|도보)$', r'^건수', r'^세대수$')


def key_cols(head):
    """압축표의 핵심 두 열(열 번호, 원고 순서)."""
    got = []
    for pat in _KEYS:
        for j, h in enumerate(head):
            if j and j not in got and re.search(pat, h):
                got.append(j)
                break
        if len(got) == 2:
            break
    for j in range(1, len(head)):
        if len(got) < 2 and j not in got:
            got.append(j)
    return sorted(got[:2])


def row_name(head, row):
    """행 이름 → (이름, 곁말, 열에서 가져온 곁말인가). 이름의 괄호('30평형(전용 76.79㎡, 2,674세대)')는 작은 줄로, 역세권 표는 평형·도보를 작은 줄로."""
    name = row[0]
    m = re.match(r'^([^(]+)\((.+)\)$', name)
    if m:
        return m.group(1).strip(), m.group(2), False
    by = dict(zip(head, row))
    if '평형' in by and '역 도보' in by:
        return name, '%s · 도보 %s' % (re.sub(r'\(.*', '', by['평형']).strip(), by['역 도보']), True
    return name, '', False


def rt_table(head, rows, inline, kind):
    """휴대폰에서 카드('cards')나 압축표('tight')로 바뀌는 표. 넓은 화면에서는 보통 표다(값 칸은 큰 글 + 작은 글 두 줄).

    압축표에서 나머지 칸을 펴는 단추는 스크립트가 단다(POST_JS) — 스크립트가 없으면 예전처럼 옆으로 미는 표다(html.js 일 때만 접는다).
    역할(role)을 적어 둔다: 칸을 grid 로 바꿔도 읽는 장치가 표로 읽게.
    """
    keys = key_cols(head) if kind == 'tight' else []
    cls = {keys[0]: 'k1', keys[1]: 'k2'} if keys else {}

    def th(j, h):
        c = cls.get(j)
        lab = key_head(h)
        both = ('<span class="hl">%s</span><span class="hs">%s</span>' % (inline(h), inline(lab))) if c and lab != h else inline(h)
        return '<th scope="col" role="columnheader"%s>%s</th>' % (' class="%s"' % (c or ('kn' if not j else 'kx')) if keys else '', both)
    cash = ' cash' if keys and head[keys[1]].startswith('필요 현금') else ''      # 값이 짧은 열(필요 현금)이면 이름 칸을 넓힌다
    many = ' many' if len(head) >= MANY_COLS else ''
    out = ['<div class="ctab rt %s%s%s"><table role="table"><thead role="rowgroup"><tr role="row">%s</tr></thead><tbody role="rowgroup">'
           % (kind, cash, many, ''.join(th(j, h) for j, h in enumerate(head)))]
    for r in rows:
        name, sub, dup = row_name(head, r)
        cells = ['<th scope="row" role="rowheader">%s%s</th>' % (
            inline(name), '<small%s>%s</small>' % (' class="dup"' if dup else '', inline(sub)) if sub else '')]
        for j, c in list(enumerate(r))[1:]:
            big, small = cell_parts(head[j] if j < len(head) else '', c)
            k = cls.get(j) or ('kx' if keys else '')
            if j in cls and '중위' in key_head(head[j]) and '~' in big and ', ' not in big and '중위' not in big:
                small = ('범위 ' + small).strip()      # 거래가 한두 건이라 범위만 적은 칸 — 휴대폰 머리가 '중위'라 그대로 두면 범위를 중위값으로 읽는다(2026-12-26). '범위, 중위값'을 함께 적은 칸에는 붙이지 않는다
            nw = ' nw' if len(big) <= NB_MAX else ''                    # 짧은 값만 한 줄로 못 박는다('아직 매매 실거래 없음(입주 직후)'이 열을 넓혔다)
            big, small = inline(big), inline(small)
            big = re.sub(r'\((중위 [^()<>]{1,14})\)', r'<span class="nb">(\1)</span>', big)
            if big.startswith('중위 '):
                big = '<span class="md">중위 </span>' + big[3:]
            m = re.match(r'^(\d+건(?:\([^)]*\))?) (\S.*)$', small)      # 건수와 범위가 같이 있으면 압축표에서는 범위만(펴면 건수도)
            if m:
                small = '<span class="cnt">%s </span>%s' % m.groups()
            cells.append('<td role="cell"%s data-th="%s"><span class="tv%s">%s%s</span></td>' % (
                ' class="%s"' % k if k else '', html.escape(short_head(head[j]) if j < len(head) else ''), nw, big,
                ' <em>%s</em>' % small if small else ''))
        out.append('<tr role="row">%s</tr>' % ''.join(cells))
    out.append('</tbody></table></div>')
    return ''.join(out)


# ── 낱말 가운데서 줄이 꺾이지 않게 ──────────────────────────────────────────
# 한글은 낱말 단위로 줄을 바꾸지만(word-break:keep-all) '%'·')'·'·'·'~'·'㎡' 앞뒤는 브라우저가 끊을 수 있는 자리로 본다 — '72%' 에서 끊겨 다음
# 줄이 '이고'로 시작하거나 '매매 / ·전세', '1월 / ~2026년'으로 갈렸다(글 110편 중 101편, 316곳). 그 자리를 nowrap 조각으로 묶는다(여는 괄호 앞에서 줄을
# 바꾸는 것은 그대로 둔다). 보이지 않는 글자(U+2060)를 넣지 않는 까닭: 복사한 글과 검색 색인에 그 글자가 섞인다.
# 돈은 '9억 8,000만'이 한 덩어리다 — 범위('9억 8,000만~11억 7,000만')를 물결표 앞뒤 낱말로만 묶으면 '9억 / 8,000만~11억 / 7,000만'으로 갈렸다.
# 긴 범위와 표 안의 범위는 물결표 **뒤**에서 줄을 바꾼다(브라우저는 물결표 앞에서 바꾼다).
_MONEY = r'[0-9][0-9.,]*억 [0-9][0-9,]*만?'
_TOK = r'[가-힣0-9A-Za-z.,]{1,8}'
_NB = re.compile(r'[가-힣0-9A-Za-z.,~+\-]{0,8}[%)㎡²](?=[가-힣])[가-힣]{1,8}'
                 + r'|(?:' + _MONEY + '|' + _TOK + ')~(?:' + _MONEY + '|' + _TOK + ')[%㎡²]?'
                 + r'|[가-힣0-9A-Za-z.]{1,8}(?:·[가-힣0-9A-Za-z.]{1,8})+[%㎡²]?'
                 + r'|' + _MONEY
                 + r'|[0-9.,]{1,8}[㎡²]')
NB_MAX = 14            # 이보다 긴 묶음은 좁은 화면에서 넘치므로 '가운뎃점 앞에서만 안 끊기게' 잘게 묶는다
_SKIP = re.compile(r'^<(/?)(script|style|svg|code|button)\b', re.I)


def nobreak(h):
    """HTML 의 글자 부분에서 끊기면 안 되는 자리를 <span class="nb">로 묶는다. 태그·스크립트·SVG 안은 건드리지 않는다."""
    out, skip, tab = [], 0, 0
    for part in re.split(r'(<[^>]+>)', h):
        if part.startswith('<'):
            m = _SKIP.match(part)
            if m:
                skip = max(0, skip + (-1 if m.group(1) else 1))
            m = re.match(r'<(/?)table\b', part)
            if m:
                tab = max(0, tab + (-1 if m.group(1) else 1))
            out.append(part)
            continue
        out.append(part if skip or not part.strip() else _NB.sub(lambda m: _nb(m.group(0), tab), part))
    return ''.join(out)


def _nb(t, tab):
    """끊기면 안 되는 조각 하나 → 마크업. 표 안의 범위와 긴 범위는 물결표 뒤에서 줄을 바꿀 수 있게 둘로 나눈다(nm 은 휴대폰 표에서도 안 끊긴다)."""
    a, wave, b = t.partition('~')
    if wave and '·' not in t and (tab or len(t) > NB_MAX):
        return '<span class="nm">%s~</span><wbr><span class="nm">%s</span>' % (a, b)
    if re.match(_MONEY + '$', t):
        return '<span class="nm">%s</span>' % t
    if len(t) <= NB_MAX:
        return '<span class="nb">%s</span>' % t
    return ''.join('<span class="nb">%s·</span>' % x for x in t.split('·')[:-1]) + t.split('·')[-1]


# ── 절 이동 ─────────────────────────────────────────────────────────────────
_JUMP = (
    (r'(20\d\d)년 이후', r'\1년 이후'),
    (r'(20\d\d)년.*어느 구', r'\1년 구별'),
    (r'(20\d\d)년.*(?:입주|들어오|새 아파트)', r'\1년 입주'),
    (r'청약', '청약'),
    (r'어느 단지가 입주', '입주 단지'),
    (r'집값은 앞으로', '전망'),
    (r'아파트값|시세(?!와 공급)', '시세'),
    (r'미분양', '미분양'),
    (r'고른 기준|이렇게 셌', '기준'),
    (r'핵심 숫자', '핵심 숫자'),
    (r'계획안', '계획안'),
    (r'사업 단계|사업 경과|정비 단계', '사업 단계'),
    (r'학군', '학군'),
    (r'출퇴근', '출퇴근'),
    (r'도보 15분', '도보 15분'),
    (r'생활 인프라', '생활'),
    (r'채울 .*블록', '새 블록'),
    (r'토허제', '토허제'),
    (r'같은 .*(?:오르|오른)', '구별 시세'),
    (r'(\d+억대)', r'\1'),
    (r'신축', '신축'),
    (r'대단지', '대단지'),
    (r'24평형', '24평형'),
    (r'국평', '국평'),
    (r'나머지 단지', '나머지'),
    (r'호재', 'GTX 호재'),
    (r'입주 물량', '입주 물량'),
    (r'공급', '공급'),
)
JUMP_MAX = 11


def _clip(t):
    """절 제목 → 짧은 이름표: 쉼표·쌍점 앞까지, 길면 낱말 단위로 JUMP_MAX 자까지 자르고 '…'."""
    t = re.split(r'[:,]', t)[0].strip()
    out = ''
    for w in t.split(' '):
        if out and len(out) + 1 + len(w) > JUMP_MAX:
            return out + '…'
        out = (out + ' ' + w).strip()
    return out


def jump_labels(titles):
    """절 제목들 → 이름표들. 규칙이 같은 이름을 두 번 내면 뒤의 것은 제목에서 줄인 이름을 쓴다. 그래도 같으면 제목 그대로다."""
    out, seen = [], set()
    for t in titles:
        lab = next((re.sub(r'^.*?(?:%s).*$' % pat, to, t) for pat, to in _JUMP if re.search(pat, t)), None) or _clip(t)
        for cand in (lab, _clip(t), t):
            if cand not in seen:
                lab = cand
                break
        seen.add(lab)
        out.append(lab)
    return out


def toc_html(items):
    """(휴대폰 절 이동 줄, 넓은 화면 목차). items = [(앵커, 제목, 이름표)]. 절이 셋이 안 되면 둘 다 빈 글자다."""
    if len(items) < 3:
        return '', ''
    nav = '<nav class="pjump" aria-label="이 글의 절">%s</nav>' % ''.join(
        '<a href="#%s">%s</a>' % (i, html.escape(lab)) for i, _t, lab in items)
    toc = '<nav class="ptoc" aria-label="목차"><ol>%s</ol></nav>' % ''.join(
        '<li><a href="#%s">%s</a></li>' % (i, html.escape(t)) for i, t, _lab in items)
    return nav, toc


# 절 이동 줄·목차의 지금 절 표시와 압축표의 줄 펼치기. 없어도 글은 다 읽힌다(링크는 앵커, 압축표는 html.js 일 때만 접힌다).
POST_JS = """<script>(function(){
var J=document.querySelector('.pjump'),A=[].slice.call(document.querySelectorAll('.pjump a,.ptoc a')),M={},T=[],cur=null,wait=false;
A.forEach(function(a){var i=a.getAttribute('href').slice(1),t=document.getElementById(i);if(!t)return;if(!M[i]){M[i]=[];T.push(t);}M[i].push(a);});
function mark(){wait=false;if(!T.length)return;
  var wide=window.matchMedia('(min-width:1024px)').matches,y=(wide?52:0)+(J&&J.offsetHeight?J.offsetHeight:0)+40,b=T[0];
  T.forEach(function(t){if(t.getBoundingClientRect().top<=y)b=t;});
  if(window.innerHeight+window.scrollY>=document.documentElement.scrollHeight-2)b=T[T.length-1];
  if(b===cur)return;cur=b;
  A.forEach(function(a){a.removeAttribute('aria-current');});
  M[b.id].forEach(function(a){a.setAttribute('aria-current','true');
    if(J&&J.contains(a)&&J.scrollWidth>J.clientWidth)J.scrollLeft=a.offsetLeft-(J.clientWidth-a.offsetWidth)/2;});}
function ask(){if(!wait){wait=true;window.requestAnimationFrame(mark);}}
window.addEventListener('scroll',ask,{passive:true});window.addEventListener('resize',ask);mark();
[].forEach.call(document.querySelectorAll('.ctab.tight tbody tr'),function(r){
  var h=r.querySelector('th'),b=document.createElement('button'),n=h.firstChild?h.firstChild.textContent:'';
  b.type='button';b.className='rt-b';b.setAttribute('aria-expanded','false');b.setAttribute('aria-label',n+' 자세히');h.appendChild(b);
  b.addEventListener('click',function(){b.setAttribute('aria-expanded',r.classList.toggle('open')?'true':'false');});});
})();</script>"""

# html.js 는 그리기 전에 단다 — 늦게 달면 펼친 표가 먼저 보였다가 접히며 화면이 밀린다.
JS_FLAG = '<script>document.documentElement.classList.add("js")</script>'


# ── 단지 위치 그림 ──────────────────────────────────────────────────────────
OSM_URL = 'https://www.openstreetmap.org/copyright'


def map_meta(svg):
    """위치 그림(make_place_maps 가 그린 SVG)의 이름표 자료. 없거나 깨졌으면 None."""
    m = re.search(r'<metadata>(.*?)</metadata>', svg or '', re.S)
    try:
        d = json.loads(html.unescape(m.group(1))) if m else None
        return d if d and d['labels'] and d['bar'] else None
    except (ValueError, KeyError, TypeError):
        return None


def walk_min(text, name):
    """글에 적힌 '대치역 도보 4~10분'·'학여울역 동문 도보 7분' → '도보 4~10분'. 없으면 빈 글자 — 시간은 원고가 정본이라 그림에 적어 두지 않는다."""
    m = re.search(re.escape(name) + r'(?:\s[가-힣]+)?\s+도보\s+(\d+(?:~\d+)?분)', text)
    return '도보 ' + m.group(1) if m else ''


def map_html(svg, src, alt, text):
    """단지 위치 그림 — 글자 없는 그림 위에 이름표를 HTML 로 얹는다(SVG 글자는 휴대폰 폭에서 7~10px 로 줄었다). text 는 그 글의 본문 글자.

    이름표는 읽는 장치에 들려주지 않고(그림의 대체 글이 같은 이름을 말한다) 확대 창도 달지 않는다(그림이 이미 단 폭이다). 자료가 없으면 None.
    """
    d = map_meta(svg)
    if not d:
        return None
    out, names = [], []
    for x in d['labels']:
        at = 'left:%.2f%%;top:%.2f%%' % (x['x'] * 100, x['y'] * 100)
        t = html.escape(x['t'])
        if x['k'] == 'own':
            out.append('<b class="mp-own" style="%s">%s</b>' % (at, t))
            continue
        names.append(x['t'])
        if x['k'] == 'sc':
            out.append('<i class="mp-sc" style="%s"></i>' % at)
        elif x['k'] == 'out':
            out.append('<i class="mp-go" style="%s;--deg:%ddeg">→</i>' % (at, x['deg']))
        else:
            no = x.get('no') or ''
            out.append('<i class="mp-st%s" style="%s">%s</i>' % ('' if len(no) == 1 else ' mp-w' if no else ' mp-n', at, html.escape(no)))
        w = walk_min(text, x['t']) if x['k'] != 'sc' else ''
        out.append('<span class="mp-tx m%s%s" style="%s">%s%s</span>' % (x['side'], ' mp-far' if len(x.get('no') or '') > 1 else '', at, t,
                                                                         '<small>%s</small>' % w if w else ''))
    out.append('<span class="mp-k%s" style="width:%.2f%%">%dm</span>' % (' mp-kl' if 'l' in d['bar'][2:] else '', d['bar'][0] * 100, d['bar'][1]))
    return ('<figure class="cfig mpf"><div class="mp"><img src="%s" alt="%s" width="640" height="430" loading="lazy"><div class="mp-lab" aria-hidden="true">%s</div></div>'
            '<figcaption>%s · 지도 자료 <a href="%s" target="_blank" rel="noopener">© OpenStreetMap 기여자</a></figcaption></figure>'
            % (html.escape(src), html.escape('%s: %s' % (alt, ', '.join(names)) if names else alt), ''.join(out), html.escape(alt), OSM_URL))


# ── 위치 축과 가까운 도시 ───────────────────────────────────────────────────
AXIS_CAP = 250         # 축의 오른쪽 끝(%). 더 큰 값은 끝에 모은다('250% 이상')


def _axis_x(pct):
    return min(pct, AXIS_CAP) * 100.0 / AXIS_CAP


def place_html(label, me, rows, near, year):
    """'○○ N곳 가운데 △△' — 같은 시도 글들의 그 해 퍼센트를 한 축에 놓고, 아래에 가까운 도시를 링크로 단다(이전·다음 글 대신).

    label 은 무리 이름('경기'), me=(이름, 퍼센트), rows=[(이름, 퍼센트)](me 포함), near=[{'name','href','pct','n','sub'}].
    축은 왼쪽 부족 → 오른쪽 여유(사이트 공통 방향)이고 경계는 신호등 문턱이다.
    """
    import sido_zones as SZ
    if not near and len(rows) < 3:
        return ''
    out = ['<section class="place" id="place"><h2>%s %d곳 가운데 %s</h2>' % (html.escape(label), len(rows), html.escape(me[0]))
           if me[1] is not None and len(rows) >= 3 else '<section class="place" id="place"><h2>가까운 도시</h2>']
    if me[1] is not None and len(rows) >= 3:
        out.append('<p class="pl-s">%s년 입주, 한 해 적정물량 대비(글이 있는 곳)</p>' % year)
        n = [sum(1 for _m, p in rows if SZ.light_of(p)[0] == k) for k in ('lo', 'ok', 'hi')]
        rng = SZ.light_rng()
        aria = '%s %d곳 가운데 %s의 자리: %s년 입주 적정물량의 %d%%. %s' % (
            label, len(rows), me[0], year, me[1], ', '.join('%s %d곳' % (rng[k], c) for k, c in zip(('lo', 'ok', 'hi'), n)))
        ticks = ''.join('<i style="left:%.1f%%"></i>' % _axis_x(p) for m, p in rows if m != me[0])
        x = _axis_x(me[1])
        side = ' pl-a' if x < 14 else ' pl-z' if x > 86 else ''
        lo, hi = _axis_x(SZ.OCC_LO_PCT), _axis_x(SZ.OCC_HI_PCT)
        out.append('<div class="pl-x" role="img" aria-label="%s"><span class="pl-b" style="--a:%.1f%%;--b:%.1f%%"></span>%s'
                   '<b class="pl-m" style="left:%.1f%%"></b><span class="pl-l%s" style="left:%.1f%%">%s %d%%</span>'
                   '<small style="left:0" class="pl-0">0%%</small><small style="left:%.1f%%">%d%%</small><small style="left:%.1f%%">%d%%</small>'
                   '<small class="pl-9">%d%% 이상</small></div>'
                   % (html.escape(aria), lo, hi, ticks, x, side, x, html.escape(me[0]), me[1], lo, SZ.OCC_LO_PCT, hi, SZ.OCC_HI_PCT, AXIS_CAP))
    if near:
        if me[1] is not None and len(rows) >= 3:
            out.append('<h3>%s</h3>' % ('다른 광역시·도' if near[0].get('zone') else '가까운 도시'))
        out.append('<ul class="near">%s</ul>' % ''.join(
            '<li><a href="%s"><span>%s <i>%s</i></span>%s</a></li>' % (
                c['href'], html.escape(c['name']), html.escape(c['sub']),
                ('<b><s class="%s"></s>%d%%</b>' % (_lv(c['pct']), c['pct'])) if c['pct'] is not None else '<b>–</b>') for c in near))
    out.append('</section>')
    return ''.join(out)


# ── 도시 비교표(/city/ 목록) ────────────────────────────────────────────────
def tail_of(title, name):
    """목록의 짧은 문장 — 제목에서 도시 이름과 '아파트 (분양·)입주물량,' 머리를 뗀 나머지. 이름만 떼도 문장이 되는 제목은 그대로 둔다."""
    t = re.sub(r'^(?:20\d\d년 )?%s 아파트 (?:분양·)?입주물량,\s*' % re.escape(name), '', title)
    if t == title:
        t = re.sub(r'^%s\s+' % re.escape(name), '', title)
    return t


def _pill(y):
    if y['pct'] is None:
        return '<td class="ct-n"><span aria-label="아직 공개되지 않음">–</span></td>'
    return '<td><span class="pc %s">%d%%%s</span></td>' % (_lv(y['pct']), y['pct'], '<sup>*</sup>' if y['part'] else '')


SORTS = (('zone', '지역별'), ('low', '부족한 순'), ('new', '최신 글'))


def city_table(groups, years, notes):
    """도시 비교표. groups = [(시도 화면 이름, [{'name','href','sub','tail','years','date'}])], years = ['2027', …], notes = 표 아래 한두 줄.
    이름 밑 줄은 휴대폰에서는 첫 해 세대 수(sub), 넓은 화면과 '최신 글' 정렬에서는 제목에서 온 문장(tail)이다.

    시도마다 tbody 하나다 — 거르기는 tbody 를, 정렬은 줄을 옮긴다(CITY_JS). 스크립트가 없으면 시도 묶음 그대로 다 보인다.
    """
    out = ['<div class="cmp"><div class="cmp-t"><div class="cseg" role="group" aria-label="정렬">%s</div><p class="cleg">%s</p></div>'
           % (''.join('<button type="button" data-s="%s" aria-pressed="%s"%s>%s</button>'
                      % (k, 'true' if not i else 'false', ' class="on"' if not i else '', lab) for i, (k, lab) in enumerate(SORTS)), light_keys()),
           '<table class="ct"><colgroup><col>%s</colgroup><thead><tr><th scope="col">도시</th>%s</tr></thead>'
           % ('<col class="cy">' * len(years), ''.join('<th scope="col">%s</th>' % y for y in years))]
    for sido, rows in groups:
        out.append('<tbody data-z="%s"><tr class="g"><th colspan="%d" scope="colgroup">%s<i>%d곳</i></th></tr>'
                   % (html.escape(sido), len(years) + 1, html.escape(sido), len(rows)))
        for r in rows:
            p = r['years'][0]['pct']
            out.append('<tr data-p="%s" data-d="%s"><th scope="row"><a href="%s"><b>%s<i class="zn">%s</i></b><span class="cs">%s</span>'
                       '<span class="ctl"><span>%s</span></span></a></th>%s</tr>'
                       % ('' if p is None else p, r['date'], r['href'], html.escape(r['name']), html.escape(sido), html.escape(r['sub']),
                          nobreak(html.escape(r['tail'])), ''.join(_pill(y) for y in r['years'])))
        out.append('</tbody>')
    out.append('</table>%s</div>' % ''.join('<p class="cnote">%s</p>' % html.escape(n) for n in notes))
    return ''.join(out)


def city_filter(groups):
    """시도 거르기 한 줄 — '전체 N곳'과 시도 단추. 도시 칩 줄은 없다(도시 이름이 표에 다 있다)."""
    n = sum(len(rows) for _s, rows in groups)
    return ('<noscript><style>.cf-one,.cseg{display:none!important}</style></noscript>'
            '<nav class="cityf js cf-one" aria-label="지역으로 찾기"><div class="cf-s">'
            '<button type="button" class="rchip on" data-z="" aria-pressed="true">전체 %d곳</button>%s</div></nav>'
            % (n, ''.join('<button type="button" class="rchip cf-sd" data-z="%s" aria-pressed="false">%s<small>%d</small></button>'
                          % (html.escape(s), html.escape(s), len(rows)) for s, rows in groups)))


CITY_JS = """<script>(function(){
var t=document.querySelector('table.ct');if(!t)return;
var B=[].slice.call(t.tBodies),R=[],flat=document.createElement('tbody'),z='',s='zone';flat.className='flat';
B.forEach(function(b){[].slice.call(b.rows).forEach(function(r){if(!r.classList.contains('g'))R.push({r:r,b:b,p:r.getAttribute('data-p'),d:r.getAttribute('data-d'),i:R.length});});});
function draw(){
  B.forEach(function(b){b.hidden=s!=='zone'||(!!z&&b.getAttribute('data-z')!==z);});
  t.classList.toggle('ct-new',s==='new');
  R.forEach(function(x){x.b.appendChild(x.r);x.r.hidden=false;});
  if(s==='zone'){if(flat.parentNode)t.removeChild(flat);return;}
  var q=R.slice().sort(s==='low'?function(a,b){var x=a.p===''?1e9:+a.p,y=b.p===''?1e9:+b.p;return x-y||a.i-b.i;}
    :function(a,b){return a.d<b.d?1:a.d>b.d?-1:a.i-b.i;});
  q.forEach(function(x){x.r.hidden=!!z&&x.b.getAttribute('data-z')!==z;flat.appendChild(x.r);});
  t.appendChild(flat);
}
function press(list,on){[].forEach.call(list,function(x){var y=x===on;x.classList.toggle('on',y);x.setAttribute('aria-pressed',y?'true':'false');});}
var S=document.querySelectorAll('.cseg button'),F=document.querySelectorAll('.cf-one .rchip');
[].forEach.call(S,function(b){b.addEventListener('click',function(){s=b.getAttribute('data-s');press(S,b);draw();});});
[].forEach.call(F,function(b){b.addEventListener('click',function(){
  z=b.classList.contains('on')?'':b.getAttribute('data-z');press(F,[].filter.call(F,function(x){return x.getAttribute('data-z')===z;})[0]);draw();});});
})();</script>"""


# ── 스타일 ──────────────────────────────────────────────────────────────────
# make_content_pages.EXTRA_CSS 뒤에 붙는다. 넓은 화면(1200px 이상)의 두 단은 desk.css 의 post 배치가 짠다.
BLOCK_CSS = """
/* ── 글 틀(2026-12-01 대표 승인 시안) ── 신호등 세 색은 지역 허브(.zl-d)와 같은 값이다 */
:root{--lo:#ff5a4f;--ok:#ffc233;--hi:#3ecf7a;--card:#fff}
.nb,.nm{white-space:nowrap}
.post-head{padding:24px 0 6px}
.post-head .crumb{font-size:13px;line-height:1.6;color:var(--ink2);margin:0 0 8px;padding-right:44px}
.post-head h1{text-wrap:balance;margin:0}
.post-head .cmeta{margin:8px 0 0}
.phead .ctldr,.phead .caud{margin-bottom:12px}
.pside{margin:0 0 18px}
.pside .ckey{margin:0}
.ptoc{display:none}
.cbody p{text-wrap:pretty}
.cbody h2{text-wrap:balance;line-height:1.35}
.cbody h2,.csrc-s h2,.cfaq h2,.place h2{scroll-margin-top:8px}
/* 절 이동 줄 — 스크롤하면 위에 붙는다(시도 리포트 .zjump 와 같은 꼴). 본문 좌우 여백까지 펴서 밀 때 끝이 잘려 보이게 한다. */
.pjump{position:sticky;top:0;z-index:10;display:flex;gap:2px;overflow-x:auto;scrollbar-width:none;background:var(--paper);
 border-bottom:1px solid var(--line);margin:0 -22px 18px;padding:0 13px}
.pjump::-webkit-scrollbar{display:none}
.pjump a{flex:none;display:inline-flex;align-items:center;min-height:44px;padding:0 9px;font-size:14px;color:var(--ink2);text-decoration:none;
 border-bottom:2px solid transparent;margin-bottom:-1px}
.pjump a:hover{color:var(--ink)}
.pjump a[aria-current]{color:var(--brand);font-weight:600;border-bottom-color:var(--brand)}
.pjump a:focus-visible{outline:2px solid var(--ink);outline-offset:-3px}
.pjump+.cbody>:first-child{margin-top:0}
html:has(.pjump){scroll-padding-top:56px}
/* 표·그림 밑 출처는 한 규칙(13px, 위 8px) — 본문 문단 규칙이 이겨 15px 로 붙어 서 있던 336곳을 맞춘다 */
.cbody p.cnote,.cnote{font-size:13px;line-height:1.55;color:var(--muted);margin:8px 0 0}
.cbody .ctab+p.cnote{margin:-8px 0 18px}
/* 한눈에 그림 — 막대 왼쪽이 0, 세로선이 적정물량(100%) */
.one{position:relative;border:1px solid var(--line);border-radius:3px;background:var(--card);padding:14px 16px 12px;margin:0}
.cbody .one{margin:0 0 18px}
.one figcaption{font-size:15px;font-weight:600;line-height:1.45;margin:0 0 4px}
.one table{table-layout:fixed;font-variant-numeric:tabular-nums}
.one .oc-y{width:50px}.one .oc-n{width:78px}.one .oc-p{width:54px}
.one thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}   /* 열 머리는 읽는 장치용 — 제목이 이미 무엇을 무엇과 견주는지 말한다 */
.one tbody th,.one tbody td{border:0;padding:8px 0;white-space:nowrap;vertical-align:middle;line-height:1.25}
.one tbody th{font-size:14px;font-weight:600;text-align:left}
.one tbody th small{display:block;font-size:13px;font-weight:400;color:var(--ink2)}
.one tbody td{font-size:14px;text-align:right}
.one .ot{position:relative;display:block;height:14px;margin-right:12px;background:var(--paper2)}
.one .ot i{position:absolute;left:0;top:0;bottom:0}
.one .ot u{position:absolute;top:-5px;bottom:-5px;border-left:2px solid var(--ink);margin-left:-2px}
.one .op{font-size:16px;font-weight:700}
.one .oe{color:var(--ink2)}
.one p{margin:0}
.one .ototal{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:2px 12px;border-top:1px solid var(--line);margin:6px 0 0;padding:9px 0 0;font-size:14px;line-height:1.5}
.one .ototal strong{font-size:20px;font-weight:700;background:linear-gradient(transparent 58%,var(--mark) 58%);padding:0 2px}
.one .oext{font-size:13px;line-height:1.55;color:var(--ink2);margin:6px 0 0}
.one .oleg{display:flex;flex-wrap:wrap;gap:2px 10px;font-size:13px;line-height:1.55;color:var(--ink2);margin:8px 0 0}
.oleg i,.cleg i{display:inline-block;width:10px;height:10px;margin-right:4px;vertical-align:-1px}
.oleg .ok-l{flex-basis:100%}
.one .cnote{margin:4px 0 0}
.lo{background:var(--lo)}.ok{background:var(--ok)}.hi{background:var(--hi)}
/* 시세 세 칸 */
.price{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));border:1px solid var(--line);border-radius:3px;background:var(--card);margin:0 0 14px}
.price div{padding:10px 12px;border-left:1px solid var(--line);min-width:0}
.price div:first-child{border-left:0}
.price dt{font-size:13px;line-height:1.5;color:var(--ink2)}
.price dd{margin:0}
.price dd b{display:block;font-size:20px;font-weight:700;line-height:1.35;font-variant-numeric:tabular-nums}
.price dd span{display:block;font-size:13px;line-height:1.4;color:var(--ink2)}
@media (max-width:359px){.price div{padding:9px 8px}.price dd b{font-size:18px}}
/* 이름·값 목록 */
.kv-h{font-size:14px;font-weight:600;margin:0 0 6px}
.cbody p.kv-h{font-size:14px;margin:0 0 6px}
.kv{margin:0 0 18px;border-top:1.5px solid var(--ink)}
.kv div{display:grid;grid-template-columns:100px minmax(0,1fr);gap:0 12px;padding:10px 0;border-bottom:1px solid var(--line)}
.kv dt{font-size:14px;line-height:1.6;color:var(--ink2)}
.kv dd{margin:0;font-size:15px;font-weight:600;line-height:1.5}
.kv.kv-t dd{font-weight:400}
.kv dd small{display:block;font-size:13px;font-weight:400;line-height:1.5;color:var(--ink2)}
@media (min-width:600px){.kv div{grid-template-columns:150px minmax(0,1fr)}}
/* 단계 줄 */
.cbody .step{list-style:none;margin:0 0 18px;padding:0}
.cbody .step li{position:relative;display:grid;grid-template-columns:92px minmax(0,1fr);gap:0 14px;padding:0 0 14px 22px;font-size:15px;line-height:1.5}
.step li::before{content:"";position:absolute;left:3px;top:6px;width:11px;height:11px;border-radius:50%;background:var(--brand)}
.step li::after{content:"";position:absolute;left:8px;top:19px;bottom:-4px;border-left:2px solid var(--brand)}
.cbody .step li:last-child{padding-bottom:2px}
.step li:last-child::after{display:none}
.step li.next::before{background:var(--paper);border:2px solid var(--muted);box-sizing:border-box}
.step .st{color:var(--ink2);font-size:14px;line-height:1.6;font-variant-numeric:tabular-nums}
.step .sb{font-weight:600;min-width:0}
.step li.next .sb{font-weight:400}
@media (min-width:600px){.cbody .step li{grid-template-columns:132px minmax(0,1fr)}}
.step em{font-style:normal;font-size:13px;font-weight:600;line-height:1.4;color:var(--brand);border:1px solid var(--brand);border-radius:3px;padding:0 6px;margin-left:8px;white-space:nowrap}
/* 열 머리는 자리가 모자랄 때만 줄을 바꾼다(모자라지 않으면 표가 100% 라 한 줄이다) */
.ctab thead th{white-space:normal;line-height:1.4}
@media (max-width:374px){.ctab:not(.rt) td,.ctab:not(.rt) .nm{white-space:normal}}
/* 휴대폰에서 모양이 바뀌는 표 — 넓은 화면에서는 큰 글 아래 작은 글 두 줄 */
.ctab.rt th,.ctab.rt td{white-space:normal;line-height:1.45;padding:8px 7px}
.ctab.rt thead th{vertical-align:bottom}
.ctab.rt thead th:first-child{text-align:left}
.ctab.rt td em{display:block;font-style:normal;font-size:13px;color:var(--ink2)}
.ctab.rt th small{display:block;font-size:13px;font-weight:400;color:var(--ink2)}
.ctab.rt .hs,.ctab.rt .dup{display:none}
@media (min-width:601px){
  .ctab.rt th[scope=row]{min-width:6.5em}
  .ctab.rt td{min-width:3.2em}
  .ctab.cards td{min-width:5.2em}
  .ctab.many .k1 .nw,.ctab.many .k2 .nw,.ctab.tight.many th[scope=row]{white-space:nowrap}
  .ctab.many .k1 em,.ctab.many .k2 em{white-space:normal}
  .ctab.tight.many th,.ctab.tight.many td{padding:8px 5px}
}
/* 태블릿(한 단)에서는 이 표들만 화면 폭까지 편다 — 516px 단에 갇혀 여섯 열부터 옆으로 밀어야 했다 */
@media (min-width:601px) and (max-width:1023px){.ctab.rt{position:relative;left:50%;transform:translateX(-50%);width:calc(100vw - 44px);max-width:960px}}
/* 열이 많은 표는 데스크톱에서 단 밖으로 960px 까지 편다(두 단 배치의 글에는 없다 — make_content_pages._wide) */
@media (min-width:1024px){.ctab.tight.many{width:min(960px,calc(100vw - 96px))}}
.rt-b{display:none}
@media (max-width:600px){
  .ctab th[scope=row]{white-space:normal;overflow-wrap:anywhere;min-width:4.5em}
  .ctab .tx{overflow-wrap:anywhere;min-width:5em}
  .ctab .nb{white-space:normal}
  .ctab.cards,.js .ctab.tight{overflow:visible;background:none}
  .ctab.cards table,.ctab.cards tbody,.js .ctab.tight table,.js .ctab.tight thead,.js .ctab.tight tbody{display:block}
  .ctab.cards thead{display:none}
  .ctab.cards tr{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:10px 14px;border:1px solid var(--line);border-radius:3px;background:var(--card);padding:12px 14px;margin:0 0 10px}
  .ctab.cards th[scope=row],.js .ctab.tight th[scope=row]{position:static;background:none;border:0;padding:0;text-align:left;white-space:normal;min-width:0}
  .ctab.cards th[scope=row]{grid-column:1/-1;display:block;font-size:16px;font-weight:600}
  .ctab.cards td{display:block;border:0;padding:0;text-align:left;white-space:normal;min-width:0;font-size:15px;font-weight:600;font-variant-numeric:tabular-nums}
  .ctab.cards td::before{content:attr(data-th);display:block;font-size:13px;font-weight:400;line-height:1.5;color:var(--ink2)}
  .ctab.rt td em{font-weight:400;white-space:normal}
  .js .ctab.tight thead tr,.js .ctab.tight tbody tr{display:grid;grid-template-columns:minmax(0,1fr) 100px 100px 14px;gap:0 6px}
  .js .ctab.tight.cash thead tr,.js .ctab.tight.cash tbody tr{grid-template-columns:minmax(0,1fr) 98px 84px 14px}
  .ctab.rt th .nb{white-space:normal}
  .js .ctab.tight thead tr{border-bottom:1.5px solid var(--ink);padding:0 0 6px;align-items:end}
  .js .ctab.tight thead th{border:0;padding:0;text-align:right;white-space:normal;line-height:1.35}
  .js .ctab.tight thead th.kn{text-align:left}
  .js .ctab.tight thead th.kx,.js .ctab.tight tbody td.kx,.js .ctab.tight .hl{display:none}
  .js .ctab.tight .hs{display:inline}
  .js .ctab.tight .dup{display:block}
  .js .ctab.tight .k1{grid-column:2;grid-row:1}
  .js .ctab.tight .k2{grid-column:3;grid-row:1}
  .js .ctab.tight tbody tr{position:relative;align-items:center;border-bottom:1px solid var(--line);padding:9px 0;min-height:48px}
  .js .ctab.tight tbody tr::after{content:"";grid-column:4;grid-row:1;justify-self:end;margin-right:3px;width:7px;height:7px;border-right:1.5px solid var(--muted);border-bottom:1.5px solid var(--muted);transform:rotate(45deg) translate(-2px,-2px)}
  .js .ctab.tight th[scope=row]{grid-column:1;grid-row:1;display:block;font-size:15px;font-weight:600;line-height:1.35;overflow-wrap:anywhere;z-index:auto}
  .js .ctab.tight td{display:block;border:0;padding:0;text-align:right;white-space:normal;min-width:0;font-size:15px;font-weight:600;line-height:1.35;font-variant-numeric:tabular-nums}
  .js .ctab.tight td em{font-size:13px;letter-spacing:-.01em}
  .js .ctab.tight .k1 .md,.js .ctab.tight .k2 .md,.js .ctab.tight tr:not(.open) .cnt{display:none}
  .js .ctab.tight tr.open{gap:8px 6px;background:var(--card);margin:0 -10px;padding:9px 10px 12px;border:1px solid var(--line);border-radius:3px}
  .js .ctab.tight tr.open::after{transform:rotate(225deg) translate(-2px,-2px)}
  .js .ctab.tight tr.open td.kx{display:grid;grid-column:1/-1;grid-template-columns:132px minmax(0,1fr);gap:0 10px;text-align:left;font-size:14px;line-height:1.5}
  .js .ctab.tight tr.open td.kx::before{content:attr(data-th);font-size:13px;font-weight:400;line-height:1.6;color:var(--ink2)}
  .js .ctab.tight tr.open td.kx em{display:inline;margin-left:4px}
  .js .ctab.tight .rt-b{display:block;position:absolute;inset:0;width:100%;min-height:44px;border:0;padding:0;background:none;cursor:pointer}
  .js .ctab.tight .rt-b:focus-visible{outline:2px solid var(--ink);outline-offset:-2px}
}
/* 단지 위치 그림 — 이름표는 그림 위의 글자라 폭이 좁아져도 13px 밑으로 줄지 않는다 */
.mp{position:relative;border:1px solid var(--line);border-radius:3px;overflow:hidden}
.mp img{display:block;width:100%;height:auto;margin:0}
.mp-lab>*{position:absolute;font-style:normal;white-space:nowrap;line-height:1.3;text-shadow:0 0 3px var(--paper),0 0 3px var(--paper),0 0 3px var(--paper),0 0 4px var(--paper)}
.mp-own{transform:translate(-50%,-50%);font-size:15px;font-weight:700;color:var(--brand)}
.mp-lab>.mp-st{transform:translate(-50%,-50%);box-sizing:border-box;min-width:20px;height:20px;border:2px solid var(--ink);border-radius:50%;background:var(--card);font-size:13px;font-weight:700;line-height:16px;text-align:center;text-shadow:none}
.mp-lab>.mp-w{border-radius:3px;padding:0 3px}
.mp-lab>.mp-n{min-width:14px;height:14px}
.mp-sc{transform:translate(-50%,-50%);box-sizing:border-box;width:13px;height:13px;border:2px solid var(--card);border-radius:50%;background:var(--brand)}
.mp-go{transform:translate(-50%,-50%) rotate(var(--deg));font-size:20px;font-weight:700;color:var(--ink)}
.mp-tx{font-size:13px;color:var(--ink)}
.mp-tx small{display:block;font-size:13px;color:var(--ink2)}
.mp-tx.mr{transform:translate(var(--g,13px),-50%)}
.mp-tx.ml{transform:translate(calc(-100% - var(--g,13px)),-50%);text-align:right}
.mp-far{--g:20px}
.mp-tx.mt{transform:translate(-50%,calc(-100% - 12px));text-align:center}
.mp-tx.mb{transform:translate(-50%,12px);text-align:center}
.mp-kl.mp-kl{right:auto;left:10px}
.mp-k{right:10px;bottom:8px;border-bottom:2px solid var(--ink2);font-size:13px;color:var(--ink2);text-align:center}
/* 위치 축과 가까운 도시 */
.place{border-top:1px solid var(--line);margin:32px 0 0;padding:20px 0 0}
.place h2{font-size:20px;margin:0 0 2px;line-height:1.35}
.place h3{font-size:15px;font-weight:600;margin:18px 0 0}
.place .pl-s{font-size:13px;line-height:1.6;color:var(--ink2);margin:0}
.pl-x{position:relative;height:72px;margin:8px 4px 0}
.pl-b{position:absolute;left:0;right:0;top:34px;height:8px;background:linear-gradient(90deg,var(--lo) 0 var(--a),var(--ok) var(--a) var(--b),var(--hi) var(--b))}
.pl-x>i{position:absolute;top:30px;width:2px;height:16px;margin-left:-1px;background:rgba(19,30,36,.45)}
.pl-m{position:absolute;top:26px;width:6px;height:24px;margin-left:-3px;background:var(--ink);box-shadow:0 0 0 2px var(--paper)}
.pl-l{position:absolute;top:0;transform:translateX(-50%);white-space:nowrap;font-size:14px;font-weight:600;line-height:1.4}
.pl-l.pl-a{transform:none;margin-left:-3px}.pl-l.pl-z{transform:translateX(-100%);margin-left:3px}
.pl-x small{position:absolute;top:52px;transform:translateX(-50%);white-space:nowrap;font-size:13px;line-height:1.4;color:var(--ink2)}
.pl-x small.pl-0{transform:none}.pl-x small.pl-9{left:auto;right:0;transform:none}
.near{list-style:none;margin:4px 0 0;padding:0}
.near a{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:44px;border-bottom:1px solid var(--line);text-decoration:none;color:var(--ink);font-size:15px}
.near li:last-child a{border-bottom:0}
.near a:hover span{text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px}
.near a:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.near i{font-style:normal;font-size:13px;color:var(--ink2);margin-left:4px}
.near b{flex:none;font-weight:600;font-variant-numeric:tabular-nums}
.near s{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px;text-decoration:none}
/* 도시 비교표 */
.cf-one{margin:0 0 16px}
.cmp-t{display:flex;align-items:center;justify-content:space-between;gap:8px 12px;flex-wrap:wrap;margin:0 0 8px}
.cseg{display:inline-flex;border:1px solid var(--line);border-radius:3px;background:var(--card);overflow:hidden}
.cseg button{border:0;border-left:1px solid var(--line);background:none;min-height:40px;padding:0 14px;font:inherit;font-size:14px;color:var(--ink2);cursor:pointer}
.cseg button:first-child{border-left:0}
.cseg .on{background:var(--brand);color:var(--paper);font-weight:600}
.cseg button:focus-visible{outline:2px solid var(--ink);outline-offset:-3px}
.cleg{display:flex;gap:4px 10px;flex-wrap:wrap;font-size:13px;color:var(--ink2);margin:0}
table.ct{table-layout:fixed;font-variant-numeric:tabular-nums}
.ct .cy{width:56px}
.ct thead th{position:sticky;top:0;z-index:2;background:var(--paper);text-align:center;padding:8px 0;cursor:default}
.ct thead th:first-child{text-align:left}
.ct .g th{font-size:15px;font-weight:700;text-align:left;padding:18px 0 6px;border-bottom:1px solid var(--line)}
.ct .g i{font-style:normal;font-weight:400;font-size:13px;color:var(--ink2);margin-left:6px}
.ct tbody td,.ct tbody th[scope=row]{padding:9px 0;vertical-align:middle;text-align:center;white-space:normal}
.ct tbody th[scope=row]{text-align:left}
.ct a{display:block;min-height:40px;text-decoration:none;color:var(--ink);padding-right:10px}
.ct a b{display:block;font-size:16px;font-weight:600;line-height:1.35}
.ct a span{font-size:14px;line-height:1.45;color:var(--ink2)}
.ct .cs{display:block}
.ct .ctl{display:none;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.ct.ct-new .cs{display:none}
.ct.ct-new .ctl{display:-webkit-box}
.ct a:hover b{text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px}
.ct a:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.ct .zn{display:none}
.ct .flat .zn{display:inline;font-style:normal;font-weight:400;font-size:13px;color:var(--ink2);margin-left:6px}
.pc{display:inline-block;min-width:48px;padding:6px 0;font-size:14px;font-weight:600;line-height:1.3;color:var(--ink)}
.pc.lo{background:rgba(255,90,79,.26)}.pc.ok{background:rgba(255,194,51,.34)}.pc.hi{background:rgba(62,207,122,.30)}
.pc sup{font-size:13px;line-height:0}
.ct-n{color:var(--muted)}
.cmp .cnote{margin:10px 0 0}
@media (min-width:768px){
  .ct .cy{width:96px}
  .ct a{display:grid;grid-template-columns:170px minmax(0,1fr);align-items:center;gap:14px}
  .ct .cs{display:none}
  .ct .ctl{display:-webkit-box;-webkit-line-clamp:1;font-size:15px}
  .ct tbody td,.ct tbody th[scope=row]{padding:6px 0}
}
@media (min-width:1024px){.ct thead th{top:52px}.pjump{top:52px}html:has(body[data-desk] .pjump){scroll-padding-top:112px}}
@media (min-width:1200px){html:has(body[data-desk=post] .pjump){scroll-padding-top:76px}}
@media print{.pjump,.ptoc,.rt-b,.cseg,.cf-one{display:none!important}}
"""
