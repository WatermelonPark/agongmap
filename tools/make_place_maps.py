# -*- coding: utf-8 -*-
"""단지 글 '위치' 그림(content/danji/img/<slug>-place.svg) — 사람이 돌린다(네트워크). 자료는 tools/data/place_specs.json.

왜 우리가 그리나(2026-12-01 대표 결정, 12-08 에 캡처도 허용으로 풀렸지만 위치 그림은 계속 쓴다): 사이트 색으로 그린 위치 그림이다. 지도 자료는 OpenStreetMap(© OpenStreetMap 기여자, ODbL)이고 길·물·공원·
단지 경계·역·학교만 사이트 색으로 그린다. 화면에는 저작자 표기를 그림 밑에 적는다(content_blocks.place_map).

그림에는 글자를 넣지 않는다. 이름표는 SVG 의 <metadata> 에 자리(너비·높이에 대한 비율)로 적어 두고 생성기가 HTML 로 얹는다 — SVG 글자는 휴대폰 폭에서
7~10px 로 줄어 읽히지 않는다. 걸어서 몇 분인지는 여기 적지 않고 생성기가 그 글의 표에서 읽는다(원고가 정본이다).

자료는 한 곳에 한 번만 묻고(Overpass) 받은 것은 tools/cache/place/ 에 둔다(저장소에 올리지 않는다). 서버가 바쁘면 쉬었다 다른 거울에 묻는다.

사용: python tools/make_place_maps.py            글 전부(그림이 없는 것만 자료를 받는다)
      python tools/make_place_maps.py eunma-daechi … 고른 글만
"""
import io
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import content_blocks as CB      # noqa: E402  (walk_min — 그 글에 적힌 걷는 시간)

SPECS = os.path.join(ROOT, 'tools', 'data', 'place_specs.json')
CACHE = os.path.join(ROOT, 'tools', 'cache', 'place')
MIRRORS = ('https://overpass-api.de/api/interpreter', 'https://overpass.private.coffee/api/interpreter',
           'https://maps.mail.ru/osm/tools/overpass/api/interpreter', 'https://overpass.kumi.systems/api/interpreter')
W, H = 640, 430                         # 그림 칸(휴대폰에서는 331px 로 줄어 선다)
PHONE = 331.0                           # 이름표를 놓아 보는 폭(px) — 글자 크기는 줄지 않으므로 좁을 때가 가장 빽빽하다
MIN_M, MAX_M = 620, 2000                # 그림이 담는 너비(m)의 하한·상한
PAD = 0.14                              # 담을 것 둘레의 여백
EDGE = 24                               # 역·학교 표지가 칸 끝에서 떨어져야 하는 거리(그림 px)
C = {'bg': '#f4f6f5', 'zone': '#e9edeb', 'park': '#dce8de', 'water': '#cfdfe8', 'r0': '#ffffff', 'case': '#c9d2cd',
     'bld': '#d9e0dd', 'own': '#16325c', 'rail': '#4c5f66', 'ink': '#131e24'}


# ── 자료 ────────────────────────────────────────────────────────────────────
def ask(q, tries=10):
    """Overpass 에 한 번 묻는다 — 바쁘면 쉬었다 다음 거울에. 물은 뒤에는 늘 쉰다."""
    wait = 4
    for i in range(tries):
        u = MIRRORS[i % len(MIRRORS)]
        try:
            req = urllib.request.Request(u, data=urllib.parse.urlencode({'data': q}).encode(), headers={'User-Agent': 'place-map/1.0'})
            r = json.load(urllib.request.urlopen(req, timeout=70))
            time.sleep(2)
            if 'elements' in r and 'runtime error' not in (r.get('remark') or ''):
                return r['elements']
        except Exception as e:             # noqa: BLE001 — 거울이 죽어 있거나 시간이 지나면 다음 거울
            print('  다시(%s %s)' % (u.split('/')[2], type(e).__name__), flush=True)
        time.sleep(wait)
        wait = min(wait * 1.7, 40)
    raise SystemExit('지도 자료 서버가 답하지 않는다 — 나중에 다시 돌린다')


def query(lat, lon):
    d, e = 0.0090, 0.0115
    b = '(%.4f,%.4f,%.4f,%.4f)' % (lat - d, lon - e, lat + d, lon + e)
    s = '(%.4f,%.4f,%.4f,%.4f)' % (lat - 0.0050, lon - 0.0062, lat + 0.0050, lon + 0.0062)
    return ('[out:json][timeout:60];('
            'way["highway"~"^(motorway|trunk|primary|secondary|tertiary|motorway_link|trunk_link|primary_link|residential|unclassified|living_street|pedestrian)$"]%s;'
            'way["railway"~"^(subway|light_rail|rail|construction)$"]%s;node["railway"~"^(station|halt)$"]%s;node["railway"="subway_entrance"]%s;'
            'nwr["natural"="water"]%s;way["waterway"~"^(river|stream|canal)$"]%s;way["leisure"~"^(park|garden|golf_course)$"]%s;'
            'nwr["amenity"="school"]["name"]%s;nwr["landuse"="residential"]["name"]%s;way["building"]%s;);out geom tags;'
            % (b, b, b, b, b, b, b, b, b, s))


def load(slug, spec):
    os.makedirs(CACHE, exist_ok=True)
    f = os.path.join(CACHE, slug + '.json')
    if not os.path.exists(f):
        els = ask(query(*spec['at']))
        with io.open(f, 'w', encoding='utf-8') as h:
            json.dump(els, h, ensure_ascii=False)
    return json.load(io.open(f, encoding='utf-8'))


# ── 기하 ────────────────────────────────────────────────────────────────────
def rings(e):
    """경로(점 목록)들 — way 는 하나, 관계는 바깥 고리들을 이어 붙인다."""
    if e['type'] == 'way':
        return [[(p['lon'], p['lat']) for p in e.get('geometry') or [] if p]]
    segs = [[(p['lon'], p['lat']) for p in m.get('geometry') or [] if p] for m in e.get('members', [])
            if m.get('type') == 'way' and m.get('role') in ('outer', '', None)]
    segs, out = [s for s in segs if len(s) > 1], []
    while segs:
        cur = segs.pop(0)
        grown = True
        while grown and cur[0] != cur[-1]:
            grown = False
            for i, s in enumerate(segs):
                if s[0] == cur[-1] or s[-1] == cur[-1]:
                    cur = cur + (s[1:] if s[0] == cur[-1] else s[::-1][1:])
                    segs.pop(i)
                    grown = True
                    break
        out.append(cur)
    return out


def area(r):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1]))) / 2


def centroid(r):
    """넓이 중심(넓이가 없으면 평균)."""
    s = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1]))
    if abs(s) < 1e-15:
        return sum(p[0] for p in r) / len(r), sum(p[1] for p in r) / len(r)
    return (sum((a[0] + b[0]) * (a[0] * b[1] - b[0] * a[1]) for a, b in zip(r, r[1:] + r[:1])) / (3 * s),
            sum((a[1] + b[1]) * (a[0] * b[1] - b[0] * a[1]) for a, b in zip(r, r[1:] + r[:1])) / (3 * s))


def inside(pt, ring):
    x, y, c, j = pt[0], pt[1], False, len(ring) - 1
    for i in range(len(ring)):
        (xi, yi), (xj, yj) = ring[i], ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def thin(ps, tol=0.8):
    """점을 줄인다(Douglas–Peucker) — 화면에서 보이지 않는 굴곡을 빼 파일을 줄인다."""
    if len(ps) < 3:
        return ps
    (x1, y1), (x2, y2) = ps[0], ps[-1]
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    far, k = 0, 0
    for i in range(1, len(ps) - 1):
        x, y = ps[i]
        d = math.hypot(x - x1, y - y1) if L == 0 else abs(dx * (y1 - y) - dy * (x1 - x)) / L
        if d > far:
            far, k = d, i
    if far <= tol:
        return [ps[0], ps[-1]]
    return thin(ps[:k + 1], tol)[:-1] + thin(ps[k:], tol)


def crosses(a, b, m):
    """두 점이 모두 칸 밖이어도 그 사이가 칸을 지나는가(긴 철길·강 토막)."""
    t0, t1 = 0.0, 1.0
    for d, lo, hi, p in ((b[0] - a[0], -m, W + m, a[0]), (b[1] - a[1], -m, H + m, a[1])):
        if d == 0:
            if not lo <= p <= hi:
                return False
            continue
        u, v = sorted(((lo - p) / d, (hi - p) / d))
        t0, t1 = max(t0, u), min(t1, v)
    return t0 < t1


def clip_line(ps, m=12):
    """칸(둘레 m px) 밖의 토막을 뺀 선들."""
    out, cur = [], []
    ins = [-m <= x <= W + m and -m <= y <= H + m for x, y in ps]
    for i, p in enumerate(ps):
        if ins[i] or (i and ins[i - 1]) or (i + 1 < len(ps) and ins[i + 1]) or (i + 1 < len(ps) and crosses(p, ps[i + 1], m)) \
                or (i and crosses(ps[i - 1], p, m)):
            cur.append(p)
        elif cur:
            out.append(cur)
            cur = []
    return [c for c in out + [cur] if len(c) > 1]


def clip_poly(ps, m=12):
    """칸(둘레 m px)으로 자른 고리(Sutherland–Hodgman)."""
    edges = ((lambda p: p[0] >= -m, lambda a, b: (-m, a[1] + (b[1] - a[1]) * (-m - a[0]) / (b[0] - a[0]))),
             (lambda p: p[0] <= W + m, lambda a, b: (W + m, a[1] + (b[1] - a[1]) * (W + m - a[0]) / (b[0] - a[0]))),
             (lambda p: p[1] >= -m, lambda a, b: (a[0] + (b[0] - a[0]) * (-m - a[1]) / (b[1] - a[1]), -m)),
             (lambda p: p[1] <= H + m, lambda a, b: (a[0] + (b[0] - a[0]) * (H + m - a[1]) / (b[1] - a[1]), H + m)))
    for ok, cut in edges:
        out = []
        for a, b in zip(ps, ps[1:] + ps[:1]):
            if ok(a):
                out.append(a)
                if not ok(b):
                    out.append(cut(a, b))
            elif ok(b):
                out.append(cut(a, b))
        ps = out
        if not ps:
            return []
    return ps


def _num(half):
    """반 픽셀 단위 정수 → 짧은 글자('0.5' → '.5')."""
    t = '%g' % (half / 2.0)
    return t.replace('0.', '.', 1) if t.startswith(('0.', '-0.')) else t


def d_of(ps, close=False):
    """점들 → path d. 0.5px 로 맞추고 상대 좌표로 적어 짧게 한다. 한 점으로 뭉개지면 빈 글자."""
    q = [(round(x * 2), round(y * 2)) for x, y in ps]
    q = [p for i, p in enumerate(q) if not i or p != q[i - 1]]
    if len(q) < (3 if close else 2):
        return ''
    s = 'M%s %s' % (_num(q[0][0]), _num(q[0][1]))
    for a, b in zip(q, q[1:]):
        dx, dy = _num(b[0] - a[0]), _num(b[1] - a[1])
        s += 'l' + dx + ('' if dy.startswith('-') else ' ') + dy
    return s + ('z' if close else '')


# ── 그림 ────────────────────────────────────────────────────────────────────
def find(els, names, key, val=None):
    return [e for e in els if (e.get('tags') or {}).get(key) and (val is None or e['tags'][key] == val) and e['tags'].get('name') in names]


def center_of(e):
    if e['type'] == 'node':
        return e['lon'], e['lat']
    rs = [r for r in rings(e) if len(r) > 2]
    return centroid(max(rs, key=area)) if rs else None


def draw(slug, spec, els):
    """자료 → SVG 글자."""
    own = [r for e in find(els, spec['own'], 'landuse', 'residential') for r in rings(e) if len(r) > 3]
    if not own:
        raise SystemExit('%s: 단지 경계를 자료에서 찾지 못했다(%s)' % (slug, ', '.join(spec['own'])))
    st = []
    for s in spec.get('stations', ()):
        e = next((x for x in els if x['type'] == 'node' and (x.get('tags') or {}).get('railway') in ('station', 'halt') and x['tags'].get('name') in (s['osm'], s['osm'] + '역')), None)
        at = (e['lon'], e['lat']) if e else tuple(s['at'][::-1]) if s.get('at') else None
        if not at:
            raise SystemExit('%s: 역 %s 을 자료에서 찾지 못했다 — at 을 적을 것' % (slug, s['osm']))
        st.append((s, at))
    sc = []
    for s in spec.get('schools', ()):
        e = next((x for k in ('amenity', 'building') for x in els      # 교지가 안 그려진 학교는 건물만 이름이 있다
                  if (x.get('tags') or {}).get(k) == 'school' and x['tags'].get('name') == s['osm']), None)
        if not e:
            raise SystemExit('%s: 학교 %s 를 자료에서 찾지 못했다' % (slug, s['osm']))
        sc.append((s, center_of(e)))
    lat0 = sum(p[1] for r in own for p in r) / sum(len(r) for r in own)
    kx, ky = 111320.0 * math.cos(math.radians(lat0)), 110574.0            # m/도

    def xy(p):
        return p[0] * kx, p[1] * ky
    pts = [xy(p) for r in own for p in r]
    box = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]

    def width(b):
        return max((b[2] - b[0]) * (1 + 2 * PAD), (b[3] - b[1]) * (1 + 2 * PAD) * W / H)

    def grow(b, p):
        return [min(b[0], p[0]), min(b[1], p[1]), max(b[2], p[0]), max(b[3], p[1])]
    for s, at in sc + sorted(st, key=lambda t: math.dist(xy(t[1]), ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))):
        g = grow(box, xy(at))
        if width(g) <= MAX_M:                                              # 담으면 너무 넓어지는 역은 칸 끝의 화살표로
            box = g
    m = min(max(width(box), MIN_M), MAX_M)
    cx, cy, s = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, W / m        # s: px/m

    def P(p):
        x, y = xy(p)
        return W / 2 + (x - cx) * s, H / 2 - (y - cy) * s
    lay = {k: [] for k in ('zone', 'park', 'water', 'bld', 'ownb', 'r3', 'r2', 'r1', 'r0', 'rail', 'sub', 'stream')}

    def poly(k, e):
        for r in rings(e):
            q = clip_poly([P(p) for p in r]) if len(r) > 2 else []
            if len(q) > 2 and area(q) > 30:
                lay[k].append(d_of(thin(q + q[:1])[:-1], True))

    def line(k, e):
        for r in rings(e):
            for q in clip_line([P(p) for p in r]):
                lay[k].append(d_of(thin(q)))
    for e in els:
        t = e.get('tags') or {}
        hw, rw = t.get('highway'), t.get('railway')
        if t.get('natural') == 'water':
            poly('water', e)
        elif t.get('leisure'):
            poly('park', e)
        elif t.get('landuse') == 'residential' and t.get('name') not in spec['own']:
            poly('zone', e)
        elif 'building' in t and e['type'] == 'way' and e.get('geometry'):
            c = centroid(rings(e)[0])
            if any(inside(c, r) for r in own):
                poly('ownb', e)
        elif rw and t.get('service'):                                      # 차량기지·측선은 그리지 않는다(구일역 옆이 까맣게 뒤덮였다)
            continue
        elif rw in ('subway', 'light_rail'):
            line('sub', e)
        elif rw == 'rail':
            line('rail', e)
        elif t.get('waterway') in ('river', 'stream', 'canal'):
            line('stream', e)
        elif hw in ('motorway', 'trunk', 'primary'):
            line('r3', e)
        elif hw in ('secondary', 'motorway_link', 'trunk_link', 'primary_link'):
            line('r2', e)
        elif hw == 'tertiary':
            line('r1', e)
        elif hw:
            line('r0', e)
    out = []

    def add(k, style):
        d = ''.join(x for x in lay[k] if x)
        if d:
            out.append('<path d="%s" %s/>' % (d, style))
    stroke = 'fill="none" stroke="%s" stroke-width="%g" stroke-linecap="round" stroke-linejoin="round"'
    add('zone', 'fill="%s"' % C['zone'])
    add('park', 'fill="%s"' % C['park'])
    add('water', 'fill="%s"' % C['water'])
    add('stream', stroke % (C['water'], 4))
    add('r0', stroke % (C['r0'], 4))
    for k, a in (('r1', 8), ('r2', 11), ('r3', 16)):
        add(k, stroke % (C['case'], a))
    for k, a in (('r1', 6), ('r2', 9), ('r3', 13)):
        add(k, stroke % (C['r0'], a))
    ownd = ''.join(d_of(thin([P(p) for p in r]), True) for r in own)
    out.append('<path d="%s" fill="%s" fill-opacity=".12" stroke="%s" stroke-width="3" stroke-linejoin="round"/>' % (ownd, C['own'], C['own']))
    add('ownb', 'fill="%s" fill-opacity=".5"' % C['own'])
    add('rail', stroke % (C['rail'], 2.5) + ' stroke-dasharray="9 5"')
    add('sub', stroke % (C['rail'], 3.5) + ' stroke-dasharray="9 5"')
    bar = next(b for b in (500, 200, 100) if b * s <= W * 0.3)
    stp, scp = [(s_, P(at)) for s_, at in st], [(s_, P(at)) for s_, at in sc]
    # 축척 막대는 오른쪽 아래 — 그 자리에 역·학교 표지가 서면 왼쪽 아래
    side = 'l' if any(x > W - bar * s - 60 and y > H - 80 for _s, (x, y) in stp + scp) else 'r'
    labels = place_labels(spec, [[P(p) for p in r] for r in own], stp, scp, bar * s, side, post_text(spec['sec'], slug))
    meta = {'labels': labels, 'bar': [round(bar * s / W, 4), bar, side]}
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d"><metadata>%s</metadata><desc>지도 자료 © OpenStreetMap 기여자(ODbL)</desc>'
            '<rect width="%d" height="%d" fill="%s"/>%s</svg>\n'
            % (W, H, W, H, json.dumps(meta, ensure_ascii=False, separators=(',', ':')).replace('&', '&amp;').replace('<', '&lt;'), W, H, C['bg'], ''.join(out)))


# ── 이름표 자리 ─────────────────────────────────────────────────────────────
def text_w(t, size=13):
    """글자 너비 어림(px) — 한글은 글자 크기, 숫자·영문은 0.6."""
    return sum(size if re.match(r'[가-힣]', ch) else size * 0.6 for ch in t)


def gap(s):
    """표지 가운데에서 이름표까지(px) — 호선이 둘이면 표지가 넓다('4·7')."""
    return 20 if len(s.get('no') or '') > 1 else 13


def post_text(sec, slug):
    """그 글의 원고 글자(없으면 빈 글자) — 이름표에 '도보 N분' 줄이 붙는지 알아야 자리를 정한다."""
    try:
        return io.open(os.path.join(ROOT, 'content', sec, slug + '.md'), encoding='utf-8').read()
    except OSError:
        return ''


def place_labels(spec, own, st, sc, bar_px, bar_side, text=''):
    """이름표마다 {'k','x','y','t',…} — x·y 는 칸에 대한 비율, side 는 점에서 글자가 서는 쪽(r·l·t·b). 좁은 폭(PHONE)에서 서로 안 겹치는 쪽을 고른다."""
    z = PHONE / W
    big = max(own, key=area)
    xs = [p[0] for r in own for p in r]
    ys = [p[1] for r in own for p in r]
    o = centroid(big) if len(own) == 1 else ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    bx = PHONE - 12 - bar_px * z if bar_side == 'r' else 0
    out, taken = [], [(bx, H * z - 30, bx + 12 + bar_px * z, H * z)]      # 축척 막대 자리
    w = text_w(spec['name'], 15)
    taken.append((o[0] * z - w / 2, o[1] * z - 11, o[0] * z + w / 2, o[1] * z + 11))
    out.append({'k': 'own', 'x': round(o[0] / W, 4), 'y': round(o[1] / H, 4), 't': spec['name']})

    def hit(a, b):
        return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))

    def over(b, n=6):
        """이름표가 단지를 덮는 넓이 어림(px²) — 되도록 단지 밖에 세운다."""
        got = sum(1 for i in range(n) for j in range(n)
                  if any(inside(((b[0] + (b[2] - b[0]) * (i + .5) / n) / z, (b[1] + (b[3] - b[1]) * (j + .5) / n) / z), r) for r in own))
        return (b[2] - b[0]) * (b[3] - b[1]) * got / (n * n)
    marks = []
    for k, items in (('st', st), ('sc', sc)):
        for s, (x, y) in items:
            near = EDGE <= x <= W - EDGE and EDGE <= y <= H - EDGE      # 칸 끝에 걸치면 동그라미가 잘린다 — 화살표로
            marks.append((k if near else 'out', s, x, y))
    for k, s, x, y in marks:
        if k != 'out':
            taken.append((x * z - 11, y * z - 11, x * z + 11, y * z + 11))
    for k, s, x, y in marks:
        rec = {'k': k, 't': s['t']}
        if s.get('no'):
            rec['no'] = s['no']
        small = CB.walk_min(text, s['t']) if k in ('st', 'out') else ''
        w, h = max(text_w(s['t']), text_w(small)) + 4, 36 if small else 19
        if k == 'out':                                # 칸 밖의 역 — 그 방향의 칸 끝에 화살표
            ang = math.atan2(y - H / 2, x - W / 2)
            tx = min(abs((W / 2 - 22) / math.cos(ang)) if math.cos(ang) else 1e9, abs((H / 2 - 38) / math.sin(ang)) if math.sin(ang) else 1e9)
            x, y = W / 2 + tx * math.cos(ang), H / 2 + tx * math.sin(ang)      # 위아래는 두 줄 이름표의 반 높이만큼 안쪽
            rec['deg'] = int(round(math.degrees(ang)))
            taken.append((x * z - 10, y * z - 10, x * z + 10, y * z + 10))
        px, py, g = x * z, y * z, gap(s)
        opts = {'r': (px + g, py - h / 2, px + g + w, py + h / 2), 'l': (px - g - w, py - h / 2, px - g, py + h / 2),
                't': (px - w / 2, py - 13 - h, px + w / 2, py - 13), 'b': (px - w / 2, py + 13, px + w / 2, py + 13 + h)}

        def cost(b):
            off = max(0, 2 - b[0]) + max(0, b[2] - PHONE + 2) + max(0, 2 - b[1]) + max(0, b[3] - H * z + 2)
            return off * 60 + 3 * sum(hit(b, t) for t in taken) + 0.25 * over(b)
        side = min('rlbt', key=lambda q: cost(opts[q]))
        taken.append(opts[side])
        rec.update({'x': round(x / W, 4), 'y': round(y / H, 4), 'side': side})
        out.append(rec)
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    specs = json.load(io.open(SPECS, encoding='utf-8'))['places']
    for slug, spec in specs.items():
        if argv and slug not in argv:
            continue
        svg = draw(slug, spec, load(slug, spec))
        f = os.path.join(ROOT, 'content', spec['sec'], 'img', slug + '-place.svg')
        with io.open(f, 'w', encoding='utf-8', newline='\n') as h:
            h.write(svg)
        print('%s %.1fKB' % (slug, len(svg.encode('utf-8')) / 1024), flush=True)
    return 0


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    sys.exit(main())
