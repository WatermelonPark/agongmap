# -*- coding: utf-8 -*-
"""경보 이슈가 없거나 닫혀도 멈춤 시계가 이어지게 캐시에 표식을 남긴다(백로그 59).

`tools/post_alert.sh find`는 **열린** 경보 이슈만 본다. 이슈가 없거나 닫히면 `format_batch_report`가 읽는 표식이 비어,
'데이터 갱신이 하루 넘게 멈춤' 메일의 시계가 매 회차 처음으로 돌아간다(그래서 같은 멈춤에 메일이 늦거나 반복된다).
이제 `update-cloud` 커밋 잡은 표식을 `actions/cache`에도 남기고, 이슈 본문이 비면 그 표식으로 잇는다.
"""
import io
import os
import re
import subprocess
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import format_batch_report as F  # noqa: E402
YML = os.path.join(ROOT, '.github', 'workflows', 'update-cloud.yml')


def _t():
    return io.open(YML, encoding='utf-8').read()


def test_workflow_restores_and_saves_the_state_cache():
    """커밋 잡이 표식 캐시를 복원·저장하고, 복원은 결과 보고 앞, 저장은 뒤에 온다.

    변이(실제로 확인): 저장 스텝을 지우면 이 시험이 빨개진다.
    픽스처: 저장소의 update-cloud.yml — 글자로 읽는다(러너에서만 도는 셸이라 여기서 실행할 수 없다).
    """
    t = _t()
    assert 'actions/cache/restore@v4' in t and 'actions/cache/save@v4' in t
    assert 'path: .stall_state' in t
    assert 'stall-state-' in t and 'restore-keys:' in t
    assert t.index('actions/cache/restore@v4') < t.index('python3 tools/format_batch_report.py') < t.index('actions/cache/save@v4')


def test_state_in_falls_back_to_the_cache_when_the_issue_is_missing(tmp_path):
    """이슈 본문에 표식이 없으면(본문이 비었거나, 감시가 새로 연 이슈거나) 캐시 표식을 덧붙인다 — 형식기 호출 앞이어야 한다.

    워크플로의 그 셸 조각을 임시 폴더에서 실제로 돌린다. 변이(확인): 조건을 예전 `[ ! -s _state_in.txt ]` 로 되돌리면 '새 이슈'가 빨개진다.
    """
    t = _t()
    m = re.search(r"^ +if ! grep -q '<!-- stall ' _state_in\.txt.*?^ +fi\n", t, re.S | re.M)
    assert m, '이슈에 표식이 없을 때 캐시 표식으로 잇는 줄이 없다'
    assert m.start() < t.index('python3 tools/format_batch_report.py'), '캐시 폴백이 형식기 앞이어야 한다'
    mark, new = '<!-- stall first=100 mailed=2030-01-01 -->', '<!-- stall first=900 mailed= -->'
    (tmp_path / '.stall_state').mkdir()
    for body, cache, want in (('', '옛 본문\n\n%s\n' % mark, (100, '2030-01-01')), ('새 이슈 본문\n', mark + '\n', (100, '2030-01-01')),
                              ('본문\n\n%s\n' % new, mark + '\n', (900, '')), ('본문\n', '표식 없음\n', None)):
        (tmp_path / '_state_in.txt').write_text(body, encoding='utf-8', newline='\n')
        (tmp_path / '.stall_state' / 'state.txt').write_text(cache, encoding='utf-8', newline='\n')
        r = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', m.group(0)], cwd=str(tmp_path), capture_output=True)
        assert r.returncode == 0, r.stderr
        got = (tmp_path / '_state_in.txt').read_text(encoding='utf-8')
        assert F.stall_read(got) == want and got.startswith(body.strip()), (body, got)


def test_state_is_written_to_the_cache_after_the_report():
    """형식기가 표식을 바꿨을 때(_state_out.txt) 캐시에도 같은 표식을 남긴다.

    변이(실제로 확인): `cp _state_out.txt ...` 줄을 지우면 이 시험이 빨개진다.
    """
    t = _t()
    w = 'cp _state_out.txt .stall_state/state.txt'
    assert w in t
    assert t.index('python3 tools/format_batch_report.py') < t.index(w) < t.index('actions/cache/save@v4')


def test_an_empty_cache_state_does_not_wipe_a_restored_marker():
    """표식이 안 바뀐 회차에 빈 파일로 덮지 않는다 — 복원해 둔 표식을 그대로 둔다.

    변이(실제로 확인): `[ -f .stall_state/state.txt ] || : > …` 줄을 `: > .stall_state/state.txt`로 되돌리면 빨개진다.
    """
    t = _t()
    assert '[ -f .stall_state/state.txt ] || : > .stall_state/state.txt' in t
