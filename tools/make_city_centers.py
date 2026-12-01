# -*- coding: utf-8 -*-
"""시·군 중심 좌표(tools/data/city_centers.json) — 도시 글 '가까운 도시'가 실제 거리로 이웃을 고른다. 사람이 돌린다(네트워크).

왜 따로 있나(2026-12-01): 전국 시군구 지도(NATION_TILE)는 칸을 격자에 맞춘 그림이라 칸 거리가 실제 거리가 아니다 — 거제의 이웃이 무안,
시흥의 이웃이 평택으로 나왔다. 좌표는 바뀌지 않으므로 한 번 받아 저장소에 두고, 생성기는 이 파일만 읽는다(네트워크를 쓰지 않는다).

원천: OpenStreetMap(© OpenStreetMap 기여자, ODbL)의 행정구역 중심점. 이름은 홈 시군구 이름표(SGG_QNAME)에서 읽는다 — 구를 가진 시는 시
하나('성남 분당구' → '성남'), 광역시·도 하나짜리(시도 키)는 뺀다. 이미 받은 이름은 다시 묻지 않는다(--all 이면 전부). 1초에 한 번만 묻는다.

사용: python tools/make_city_centers.py
"""
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

import make_weekly_page as MW   # noqa: E402  (시군구 이름표)
import sido_zones as SZ         # noqa: E402
import weekly_moves as WM       # noqa: E402

OUT = os.path.join(ROOT, 'tools', 'data', 'city_centers.json')
API = 'https://nominatim.openstreetmap.org/search'
# 시도 키 → 주소에 쓰는 이름(둘 이상이면 차례로 묻는다 — 2026년 7월 통합 뒤 원천은 '전남광주통합특별시'로 적는다).
OSM_SIDO = {'경기': ('경기도',), '강원': ('강원특별자치도', '강원도'), '충북': ('충청북도',), '충남': ('충청남도',),
            '전북': ('전북특별자치도', '전라북도'), '전남광주': ('전남광주통합특별시', '전라남도'), '경북': ('경상북도',), '경남': ('경상남도',)}


def wanted():
    """[(시도 키, 시·군 이름)] — 이름표에서. 시도 키와 같은 이름(서울·부산…)과 광역시의 구는 뺀다."""
    out = set()
    for code, name in MW.sgg_names().items():
        z = WM.sgg_zone(code)
        if z not in OSM_SIDO:
            continue
        head, sido = name.split(' ')[0], WM.sgg_sido(code)
        if head == sido and ' ' in name:       # 시도 이름이 앞에 붙은 시('경기 ○○')는 이름 그대로, 광역시의 구는 뺀다
            if z != sido:
                continue
            head = name
        if head not in SZ.ORDER:
            out.add((z, head))
    return sorted(out)


def ask(q, tries=4):
    """한 번 묻는다 — 서버가 바쁘면(5xx) 쉬었다 다시 묻는다. 물은 뒤에는 늘 1초 넘게 쉰다(원천의 사용 규칙)."""
    req = urllib.request.Request('%s?%s' % (API, q), headers={'User-Agent': 'city-center-lookup/1.0'})
    for i in range(tries):
        try:
            return json.load(urllib.request.urlopen(req, timeout=30))
        except (urllib.error.URLError, TimeoutError):
            if i == tries - 1:
                raise
            time.sleep(8 * (i + 1))
        finally:
            time.sleep(1.1)


def lookup(z, name):
    """(위도, 경도) — 시·군 순서로 묻고, 답의 이름이 정확히 '○○시'·'○○군'인 것만 받는다."""
    short = name.split(' ')[-1]
    for sido in OSM_SIDO[z]:
        for suf in ('시', '군'):
            q = urllib.parse.urlencode({'format': 'jsonv2', 'countrycodes': 'kr', 'accept-language': 'ko', 'limit': 5,
                                        'q': '%s %s%s' % (sido, short, suf)})
            for r in ask(q):
                if r.get('category') == 'boundary' and r.get('name') == short + suf:
                    return round(float(r['lat']), 3), round(float(r['lon']), 3)
    return None


def write(out):
    body = {'source': 'OpenStreetMap 행정구역 중심점(© OpenStreetMap 기여자, ODbL)', 'centers': {k: out[k] for k in sorted(out)}}
    with io.open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write('{"source": %s,\n"centers": {\n%s\n}}\n' % (
            json.dumps(body['source'], ensure_ascii=False),
            ',\n'.join('%s: %s' % (json.dumps(k, ensure_ascii=False), json.dumps(list(v))) for k, v in body['centers'].items())))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    old = json.load(io.open(OUT, encoding='utf-8')) if os.path.exists(OUT) else {'centers': {}}
    out = {} if '--all' in argv else dict(old.get('centers') or {})
    miss = []
    try:
        for z, name in wanted():
            if name in out:
                continue
            got = lookup(z, name)
            if not got:
                miss.append(name)
                continue
            out[name] = got
            print('%s %s' % (name, got), flush=True)
    finally:                      # 중간에 끊겨도 받은 데까지 적는다 — 다시 돌리면 남은 이름만 묻는다
        write(out)
    print('시·군 %d곳%s' % (len(out), (' · 못 찾은 이름: ' + ', '.join(miss)) if miss else ''))
    return 1 if miss else 0


if __name__ == '__main__':
    sys.exit(main())
