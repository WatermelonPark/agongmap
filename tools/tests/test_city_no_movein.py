# -*- coding: utf-8 -*-
"""입주 예정이 없는 도시의 자리표 — '새 아파트 없는 도시' 글 틀(2026-11-29 대표 지시).

도시 글 2차(11-29)는 익산·목포·당진처럼 입주 예정 목록이 빈 도시에서 멈췄다. 원고 검사가 그림('연도별 입주물량이 없다')과
단지 표('단지 목록이 비었다')에서 막혔고, 연도별 표는 오류 없이 빈 표로 나갔다. 목록이 2026년 12월 한 건뿐인 도시는 그림이
2026년 막대 하나만 그려, 제목이 말하는 2027년이 화면에서 사라졌다. 여기서 지키는 것:
  ① 공개 목록이 덮는 해(covered_years)는 단지가 없어도 표·그림에 '입주 예정 없음'으로 자리를 둔다.
  ② 그림의 카드도 그 해를 '입주 예정 없음'으로 적는다(0 으로 꾸미지 않는다).
  ③ 막대가 하나도 없는 그림은 막고, 연도별 표를 쓰라고 이끈다.
  ④ 덮는 해의 단지 표는 막되, 문장으로 쓰라고 이끈다. 덮지 않는 해는 예전 오류 그대로다.
  ⑤ 값 자리표는 그 해를 0세대·0% 로 낸다(예전 그대로).

무엇을 깨뜨리면 빨개지나(실제로 확인): 연도별 표의 year_span 에서 covered 를 빼면 ①이, 카드의 elif 를 지우면 ②가,
막대 없는 그림 검사를 지우면 ③이, 단지 표의 덮는 해 갈래를 지우면 ④가 빨개진다.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import content_tables as CT  # noqa: E402


def _city(by, occ_max='2028-06', rows=None):
    return {'sido': '전남광주', 'start': '2026-11', 'occ_max': occ_max, 'as_of': '2026-11-29',
            'pop': 200000, 'pop_prd': '202609', 'need': 1590, 'need_note': '인구 ÷ 2.5 × 2%',
            'by_year': by, 'by_year_gu': {}, 'rows': rows or []}


def _data(**cities):
    return {'cities': {'start': '2026-11', 'cities': cities}, 'from_year': 2027,
            'weekly': {}, 'sgg': {}, 'sido': {}, 'sgg_names': {}}


MOKPO = _city({'2026': 70}, rows=[{'ym': '2026-12', 'name': '목포 단지', 'gu': '', 'n': 70, 'kind': '분양', 'src': '청약홈'}])
EMPTY = _city({})


def test_covered_years_follow_the_end_of_the_public_list():
    assert CT.covered_years(_data(), _city({}, occ_max='2028-06')) == ['2027']
    assert CT.covered_years(_data(), _city({}, occ_max='2029-03')) == ['2027', '2028']
    assert CT.covered_years(_data(), _city({}, occ_max='2027-06')) == []


def test_yearly_table_keeps_a_covered_year_with_no_movein():
    head, rows, _ = CT.table(_data(목포=MOKPO), 'moveins', ['목포'])
    assert rows == [['2026', '70', '4%'], ['2027', CT.NO_MOVEIN, '—']]
    head, rows, _ = CT.table(_data(나주=EMPTY), 'moveins', ['나주'])
    assert rows == [['2027', CT.NO_MOVEIN, '—']]


def test_chart_shows_the_empty_year_and_says_so_on_the_card():
    spec = CT.chart(_data(목포=MOKPO), 'moveins', ['목포'])
    assert spec['series'][0]['points'] == [('2026', 70), ('2027', None)]
    assert ('목포 2027년 입주', CT.NO_MOVEIN) in spec['cards']


def test_chart_with_no_bars_at_all_points_to_the_table():
    with pytest.raises(CT.TableError) as e:
        CT.chart(_data(나주=EMPTY), 'moveins', ['나주'])
    assert '{{table:moveins:나주}}' in str(e.value)


def test_complexes_of_a_covered_empty_year_point_to_prose():
    with pytest.raises(CT.TableError) as e:
        CT.table(_data(목포=MOKPO), 'complexes', ['목포', '2027'])
    assert '문장' in str(e.value) and '{{v:moveins:도시:2027}}' in str(e.value)
    with pytest.raises(CT.TableError) as e:            # 목록이 덮지 않는 해는 '아직 모른다'라 예전 오류 그대로다
        CT.table(_data(목포=MOKPO), 'complexes', ['목포', '2029'])
    assert '단지 목록이 비었다' in str(e.value)
    with pytest.raises(CT.TableError) as e:            # 그 해를 구·분기로 쪼개는 표도 같은 안내다
        CT.table(_data(목포=MOKPO), 'moveins', ['목포', '2027'])
    assert '입주 예정 단지가 없다' in str(e.value) and '문장' in str(e.value)


def test_values_of_a_covered_empty_year_are_zero():
    assert CT.value(_data(나주=EMPTY), 'moveins', ['나주', '2027']) == '0세대'
    assert CT.value(_data(나주=EMPTY), 'share', ['나주', '2027']) == '0%'
