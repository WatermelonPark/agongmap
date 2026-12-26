# -*- coding: utf-8 -*-
"""콘텐츠 글의 공유 카드(og:image) — `share/post-<섹션>-<slug>.png` (백로그 50, 대표 결정 ② 2026-10-26).

왜 생성기와 따로 도나. 카드는 pillow 로 그리는데 배치의 생성기 단계는 pip 앞에서 돌아 표준 라이브러리만
쓴다. 그래서 주간 공유 카드(make_weekly_share)처럼 **시험을 통과한 뒤** 이 도구가 따로 굽는다. 카드가 없는
글은 섹션 공통 카드로 떨어지고, 그것도 없으면 브랜드 카드로 떨어진다 — 미리보기가 비는 일은 없다.

목록 썸네일(`share/thumb-*.jpg`)은 2026-11-13 대표 결정으로 그리지 않는다 — 2026-11-05 개편 뒤 어느 페이지도 쓰지 않았다
(목록 카드는 칩·제목·핵심 숫자 글자로 선다). 

카드에는 **숫자를 넣지 않는다.** 제목·분류·지역만 그린다. 그래야 카드가 원고가 바뀔 때만 달라지고,
페이지는 카드 파일을 읽지 않고도 `?v=<updated>` 로 판을 붙일 수 있다(카드와 페이지의 생성 순서가 서로
묶이지 않는다). 숫자를 담으면 데이터가 바뀐 날마다 카드와 페이지를 같은 순서로 다시 구워야 한다.

사용:
    python tools/make_content_cards.py          원고 전부(바뀐 것만 다시 그린다)
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

from PIL import PngImagePlugin  # noqa: E402

import card_kit as CK              # noqa: E402  (카드 글꼴·색·크기·칩·푸터의 정본 — 지역·브랜드 카드와 한 계열로 보이게, 백로그 61-C)
import content_md as CM            # noqa: E402  (원고 읽기)
import make_content_pages as MC    # noqa: E402  (섹션 이름표 SECTION_META)

W, H = CK.W, CK.H
OUT_DIR = os.path.join(ROOT, 'share')
CMAP_JSON = os.path.join(CK.TOOLS, 'data', 'card_font_cmap.json')   # fontTools 없이 글자 검사(백로그 59)
MX = CK.MX                         # 좌우 여백(지역 카드와 같다)


def card_rel(section, slug):
    """카드의 저장소 상대 경로. 페이지 생성기도 이 함수로 같은 이름을 만든다."""
    return 'share/post-%s-%s.png' % (section, slug)


def section_rel(section):
    """섹션 공통 카드 — 글별 카드가 없을 때 떨어지는 자리."""
    return 'share/section-%s.png' % section


def _bold_cmap():
    """카드 Bold 글꼴이 실제로 가진 글자 코드 집합. fontTools 가 없으면 fontTools 로 구운 표(CMAP_JSON)를 읽는다.

    표까지 못 읽으면 None — 그때만 검사를 건너뛴다(카드 전체를 못 그리는 손해가 더 크다).
    """
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        try:
            with io.open(CMAP_JSON, encoding='utf-8') as f:
                return set(json.load(f)[CK.FONT_FILES['Bold']])
        except (OSError, ValueError, KeyError):
            sys.stderr.write('⚠️ fontTools 가 없고 글꼴 표(data/card_font_cmap.json)도 못 읽어 글자 검사를 건너뛴다(카드는 그린다)\n')
            return None
    return set(TTFont(os.path.join(CK.FONT_DIR, CK.FONT_FILES['Bold'])).getBestCmap())


def card_text(title):
    """카드에 그릴 글자 — 카드 글꼴에 없는 '㎡' 는 'm²' 로 그린다. 예전엔 그 글자 하나로 카드를 통째로 건너뛰어 단지 글 178편의
    공유 미리보기가 제목 없는 섹션 공통 카드로 나갔다(2026-12-25 전체 리뷰). PNG 글 칸의 title 은 원고 제목 그대로다."""
    return title.replace('㎡', 'm²')


def _font_misses(text):
    """카드 글꼴에 없는 글자. 두부(□)가 박힌 카드를 퍼뜨리지 않으려고 먼저 본다.

    ⚠️ 배치(update-cloud)에는 fontTools 가 없다. 예전엔 그때 검사를 통째로 건너뛰어 두부 카드가 그대로 커밋될 수 있었다
    (2026-11-13 전수 리뷰 잠복 결함, 백로그 59). 지금은 fontTools 가 없으면 번들 글꼴에서 구운 표(CMAP_JSON,
    `tools/make_card_font_cmap.py`)를 읽어 검사한다. 글꼴을 바꾸면 표를 다시 굽는다.
    """
    cmap = _bold_cmap()
    if cmap is None:
        return []
    return sorted({c for c in text if ord(c) > 0x20 and ord(c) not in cmap})


def wrap(draw, text, fnt, width, max_lines):
    """어절 단위로 줄을 나눈다. 한 어절이 폭을 넘으면 글자 단위로 자른다(긴 괄호 묶음·주소가 그렇다).

    max_lines 를 넘으면 마지막 줄 끝에 '…' 를 붙인다 — 제목이 잘렸다는 것을 읽는 사람이 알게.
    """
    def w(s):
        bb = draw.textbbox((0, 0), s, font=fnt)
        return bb[2] - bb[0]
    lines, cur = [], ''
    for word in text.split(' '):
        while w(word) > width:                 # 한 어절이 한 줄보다 길다
            cut = len(word)
            while cut > 1 and w(word[:cut]) > width:
                cut -= 1
            if cur:
                lines.append(cur)
                cur = ''
            lines.append(word[:cut])
            word = word[cut:]
        trial = (cur + ' ' + word).strip()
        if cur and w(trial) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and w(last + '…') > width:
            last = last[:-1]
        lines[-1] = last + '…'
    return lines


def draw_card(title, chip, foot_left):
    """제목 카드 한 장. 제목 크기는 줄 수에 맞춰 줄인다(긴 제목도 세 줄 안에 들어오게)."""
    img, d = CK.canvas()
    top = CK.chip(d, chip)          # 왼쪽 위 분류 칩(지역 카드와 같은 모양)
    avail = W - MX * 2
    for size, max_lines in ((64, 3), (56, 3), (50, 4), (44, 4)):
        fnt = CK.font(size, 'Bold')
        lines = wrap(d, title, fnt, avail, max_lines)
        if len(lines) <= max_lines - (1 if size > 50 else 0) or size == 44:
            break
    # 제목 블록을 칩과 바닥 선 사이 가운데에 둔다. 위에 붙이면 두 줄짜리 제목에서 아래가 휑하다.
    step = int(size * 1.42)
    block = step * len(lines)
    y = max(top + 40, top + 40 + ((548 - 40) - (top + 40) - block) // 2)
    for ln in lines:
        bb = d.textbbox((0, 0), ln, font=fnt)
        d.text((MX - bb[0], y - bb[1]), ln, font=fnt, fill=CK.INK)
        y += step
    CK.footer(d, foot_left)
    return img, lines


def save(img, rel, texts):
    """PNG 글 칸에 그린 글자를 함께 싣는다 — 시험이 커밋된 카드와 지금 원고를 맞댄다(그림은 못 읽는다)."""
    out = os.path.join(ROOT, rel)
    meta = PngImagePlugin.PngInfo()
    for k, v in texts.items():
        meta.add_text(k, v)
    body = io.BytesIO()
    img.convert('RGB').save(body, 'PNG', optimize=True, pnginfo=meta)
    data = body.getvalue()
    if os.path.exists(out) and io.open(out, 'rb').read() == data:
        return False
    if not os.path.isdir(os.path.dirname(out)):
        os.makedirs(os.path.dirname(out))
    io.open(out, 'wb').write(data)
    return True


LOCAL_WARN = ('⚠️ 이 카드는 커밋하지 않는다 — share/ 는 CI(발행 워크플로)만 그린다.\n'
              '   같은 데이터·같은 코드라도 환경에 따라 그림이 달라져, 로컬 커밋과 CI 커밋이 서로를 되돌린다\n'
              '   (CLAUDE.md 데이터 원칙, 2026-10-30). 되돌리려면: git checkout -- share/')


def warn_local_cards(wrote):
    """로컬에서 카드를 그렸을 때의 안내. CI 에서는 부르지 않는다(거기서는 커밋하는 것이 맞다)."""
    sys.stderr.write(LOCAL_WARN + '\n')
    return LOCAL_WARN


def main(argv=None):
    posts = CM.posts(ROOT)
    if not posts:
        print('content cards: 원고가 없다 — 아무것도 바꾸지 않는다')
        return 0
    import content_tables as CT
    data = CT.load()          # 제목 자리표를 채우는 자료 — 글마다 다시 읽지 않는다
    wrote, skipped, secs = 0, [], set()
    for sec, slug, path in posts:
        try:
            meta, body = CM.read(path, sec, slug)
        except CM.ContentError as e:
            skipped.append(str(e))
            continue
        try:
            title = CT.fill_inline(meta['title'], CT.for_post(data, meta))      # 3년 창은 글이 정한다 — 페이지 제목과 같은 수
        except Exception:
            title = meta['title']
        miss = _font_misses(card_text(title))
        if miss:
            # 두부가 박힌 카드를 퍼뜨리지 않는다. 그 글은 섹션 공통 카드로 떨어진다.
            skipped.append('%s/%s: 카드 글꼴에 없는 글자 %s' % (sec, slug, ''.join(miss)))
            continue
        chip = MC.SECTION_META[sec][0]
        img, lines = draw_card(card_text(title), chip, (meta.get('region') or '').strip())
        if save(img, card_rel(sec, slug), {'title': title, 'chip': chip, 'lines': '\n'.join(lines)}):
            wrote += 1
        secs.add(sec)
    for sec in sorted(secs):
        name, desc = MC.SECTION_META[sec][0], MC.SECTION_META[sec][1]
        img, lines = draw_card(desc, name, '')
        if save(img, section_rel(sec), {'title': desc, 'chip': name, 'lines': '\n'.join(lines)}):
            wrote += 1
    for why in skipped:
        sys.stderr.write('⚠️ 카드를 건너뛴다 — %s\n' % why)
    print('content cards: %d장 새로 그림 · 글 %d편 · 섹션 %d개%s'
          % (wrote, len(posts) - len(skipped), len(secs),
             (' · 건너뜀 %d' % len(skipped)) if skipped else ''))
    if wrote and not os.environ.get('GITHUB_ACTIONS'):
        warn_local_cards(wrote)
    return 0


if __name__ == '__main__':
    sys.exit(main())
