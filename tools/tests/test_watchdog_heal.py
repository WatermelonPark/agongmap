# -*- coding: utf-8 -*-
"""감시가 빨개지면 데이터 갱신을 한 번 다시 시작한다 (2026-12-03 대표 요청).

2026-12-03(목) GitHub 예약 지연이 24시간 가까이로 늘어 목요일 오후 회차가 하나도 뜨지 않았다. 감시는 뒤처짐을 잡았지만
메일만 보내고 끝나, 사람이 볼 때까지 홈이 지난주 숫자였다. 워크플로는 실행해 볼 수 없어 원문의 구조를 본다.
"""
import io
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), '..', '..')


def _code(name):
    t = io.open(os.path.join(ROOT, '.github', 'workflows', name), encoding='utf-8').read()
    return '\n'.join(l for l in t.splitlines() if not l.lstrip().startswith('#'))


def _job(w, name):
    m = re.search(r'^  %s:\n((?:    .*\n|\n)*)' % name, w + '\n', re.M)
    assert m, 'watchdog 에 %s 잡이 없다' % name
    return m.group(1)


def test_heal_restarts_the_batch_on_the_same_condition_as_the_mail():
    """다시 시작은 메일과 같은 조건(판정 잡이 빨개진 예약 회차)에서만 돈다.

    변이(실제로 확인): heal 의 if 에서 schedule 조건을 지우면 빨강(손으로 돌린 감시가 갱신을 던진다),
          gh workflow run 줄을 지우면 빨강, permissions 의 actions: write 를 지우면 빨강(던지는 호출이 403).
    """
    w = _code('watchdog.yml')
    heal, notify = _job(w, 'heal'), _job(w, 'notify')
    cond = re.search(r'    if: (.*)', heal).group(1)
    assert cond == re.search(r'    if: (.*)', notify).group(1), cond
    assert "github.event_name == 'schedule'" in cond and 'failure()' not in cond, cond
    assert re.search(r'    permissions:\n      actions: write', heal), 'actions: write 가 없으면 던지지 못한다'
    assert 'gh workflow run update-cloud.yml --ref main' in heal


def test_heal_does_not_throw_on_top_of_a_running_batch():
    """이미 도는 갱신이 있으면 던지지 않는다 — 대기 런은 그룹당 하나라 뒤에 던진 것이 앞 회차를 취소한다.

    변이(실제로 확인): BUSY 검사 블록을 지우면 빨강.
    """
    heal = _job(_code('watchdog.yml'), 'heal')
    busy = heal.find('BUSY=$(gh run list --workflow update-cloud.yml')
    run = heal.find('gh workflow run update-cloud.yml')
    assert 0 <= busy < run, '도는 갱신을 세는 검사가 던지기 앞에 없다'
    assert re.search(r'if \[ "\$\{BUSY:-0\}" -gt 0 \]; then\n(?:.*\n)*?\s+exit 0', heal[busy:run]), '도는 갱신이 있을 때 그만두지 않는다'


def test_batch_still_accepts_a_plain_dispatch():
    """heal 은 입력 없이 던진다 — update-cloud 가 workflow_dispatch 를 받고 attempt 에 기본값이 있어야 한다."""
    u = _code('update-cloud.yml')
    assert re.search(r"  workflow_dispatch:\n    inputs:\n      attempt:\n(?:        .*\n)*?        default: '1'", u)
