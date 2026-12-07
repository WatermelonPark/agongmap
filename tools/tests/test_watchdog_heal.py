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
    # 마지막 판정만 본다 — recheck 가 시간 초과로 빨개진 뒤 recheck2 가 통과하면 다시 시작하지 않는다(2026-12-07 코드 리뷰 20차).
    # 변이(실제로 확인): 옛 'needs.recheck.result == 'failure' || …' 로 되돌리면 빨개진다.
    assert "(needs.recheck2.result == 'skipped' && (needs.recheck.result == 'failure' || (needs.recheck.result == 'cancelled' && needs.recheck.outputs.verdict != 'ok')))" in cond, cond
    # 시간 상한에 걸린 recheck2 는 'cancelled' 다 — 그것도 빨간 판정(23차). 변이(실제로 확인): 이 조건을 지우면 빨개진다.
    assert "(needs.recheck2.result == 'cancelled' && needs.recheck2.outputs.verdict != 'ok')" in cond, cond
    # 대조가 ok 를 남긴 뒤 저장 단계에서 시간 상한에 걸린 'cancelled' 는 빨간 판정이 아니다(31차) — recheck2 도 판정을 남긴다.
    # 변이(실제로 확인): recheck2 의 'echo "verdict=ok"' 줄이나 outputs 를 지우면 빨개진다.
    r2 = _job(w, 'recheck2')
    assert re.search(r'    outputs:\n      verdict: \$\{\{ steps\.check\.outputs\.verdict \}\}', r2), r2[:400]
    assert 'id: check' in r2 and 'python tools/check_freshness.py\n          echo "verdict=ok" >> "$GITHUB_OUTPUT"' in r2
    assert "'schedule' && (needs.recheck.result" not in cond, cond     # 옛 꼴: recheck 빨강만으로 알리던 머리
    # recheck 가 fail 을 쓴 뒤 시간 상한에 걸려 'cancelled' 면 recheck2 는 건너뛴다 — 그것도 빨간 판정(29차).
    # 변이(실제로 확인): 'cancelled' 를 빼면 빨개진다.
    assert re.search(r'    permissions:\n      actions: write', heal), 'actions: write 가 없으면 던지지 못한다'
    assert 'gh workflow run update-cloud.yml --ref main' in heal


def test_heal_does_not_throw_on_top_of_a_running_batch():
    """이미 도는 갱신이 있으면 던지지 않는다 — 대기 런은 그룹당 하나라 뒤에 던진 것이 앞 회차를 취소한다.

    세는 조회 자체가 실패해도(API 오류) 던지지 않는다 — 예전엔 '|| echo 0' 이라 실패가 '도는 것 없음'이 됐다(2026-12-06 코드 리뷰).
    한 번 더 물어보고도 못 세면 잡을 빨갛게 끝낸다 — 초록으로 끝나면 재시작을 못 한 것이 보이지 않았다(코드 리뷰 2차).
    변이(실제로 확인): BUSY 검사 블록을 지우면 빨강, 조회 실패 갈래를 옛 '|| echo 0' 으로 되돌리면 빨강, 못 세는 갈래를 exit 0 으로 바꾸면 빨강.
    """
    heal = _job(_code('watchdog.yml'), 'heal')
    busy = heal.find('count_busy() { gh run list --workflow update-cloud.yml')
    run = heal.find('gh workflow run update-cloud.yml')
    assert 0 <= busy < run, '도는 갱신을 세는 검사가 던지기 앞에 없다'
    seg = heal[busy:run]
    assert "BUSY=$(count_busy) || { sleep 20; BUSY=$(count_busy); } || BUSY=''" in seg, '조회가 실패하면 한 번 더 묻고, 그래도 실패면 빈 값'
    assert '|| echo 0' not in heal
    # 35분 잠든 뒤 갱신을 던지는 재시도 런도 센다 — 안 세면 그 위에 하나 더 던졌다(2026-12-07 코드 리뷰 22차).
    # 변이(실제로 확인): update-cloud-retry.yml 세기를 지우면 빨개진다.
    assert 'gh run list --workflow update-cloud-retry.yml' in seg
    assert re.search(r"''\|\*\[!0-9\]\*\)[^\n]*exit 1;", seg), '못 세거나 숫자가 아니면 빨갛게 그만둬야 한다'
    assert re.search(r'if \[ "\$BUSY" -gt 0 \]; then\n(?:.*\n)*?\s+exit 0', seg), '도는 갱신이 있을 때 그만두지 않는다'


def test_batch_still_accepts_a_plain_dispatch():
    """heal 은 입력 없이 던진다 — update-cloud 가 workflow_dispatch 를 받고 attempt 에 기본값이 있어야 한다.

    변이(실제로 확인): update-cloud.yml 의 attempt 에서 default: '1' 줄을 지우면 빨갛다(입력 없는 dispatch 가 거부된다).
    """
    u = _code('update-cloud.yml')
    assert re.search(r"  workflow_dispatch:\n    inputs:\n      attempt:\n(?:        .*\n)*?        default: '1'", u)
