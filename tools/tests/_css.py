# -*- coding: utf-8 -*-
"""시험이 스타일시트를 읽을 때 쓰는 공용 도우미(표준 라이브러리만). 규칙이 어느 @media 안에 있는지는 글자 거리로 볼 수 없다 —
'앞 1,400자 안에 @media 가 있다'로 보던 시험은 규칙을 블록 밖으로 옮겨도 초록이었다(2026-12-01 리뷰)."""
import re


def rules(css):
    """[(감싼 조건 줄들의 튜플, 선택자, 본문)] — 주석을 걷고 중괄호 짝으로 읽는다. @font-face·@keyframes 는 뺀다."""
    s = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    out, stack, i, start = [], [], 0, 0
    while i < len(s):
        c = s[i]
        if c == '{':
            head = ' '.join(s[start:i].split())
            if head.startswith(('@media', '@supports')):
                stack.append(head)
                i += 1
                start = i
                continue
            depth, j = 1, i + 1
            while depth:
                depth += {'{': 1, '}': -1}.get(s[j], 0)
                j += 1
            if not head.startswith('@'):
                out.append((tuple(stack), head, s[i + 1:j - 1].strip()))
            i = start = j
            continue
        if c == '}':
            stack.pop()
            start = i + 1
        i += 1
    return out


def find(css, selector):
    """선택자 목록에 selector 가 (쉼표로 나눈 하나로) 든 규칙들."""
    return [(m, sel, body) for m, sel, body in rules(css) if selector in [x.strip() for x in _split(sel)]]


def _split(sel):
    """쉼표로 나누되 :is(…)·:not(…) 안의 쉼표는 두지 않는다."""
    out, depth, cur = [], 0, ''
    for c in sel:
        depth += {'(': 1, ')': -1}.get(c, 0)
        if c == ',' and not depth:
            out.append(cur)
            cur = ''
        else:
            cur += c
    return out + [cur]
