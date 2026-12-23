"""Regression tests for Tehseen offer rows accepted by the Android capture bridge."""

from app import generate_text_output, process_htm_content


def parse_row(cells):
    row = '<tr class="item">' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr>'
    html = '<html><table><tbody id="myTable">' + row + '</tbody></table></html>'
    return process_htm_content(html, decrease_value=0, discount_end_mark='keep')


def test_four_cell_basic_tehseen_row_is_accepted():
    result = parse_row(['0007', 'Calpol Syp', '1', '12%.'])
    assert len(result) == 1
    assert result[0] == {
        'name': 'Calpol Syp',
        'discount': '12.00%.',
        'code': '0007',
        'tp': '',
        'bonus': '',
        'tax': '0.00',
    }


def test_five_cell_tehseen_row_preserves_bonus_without_tp():
    result = parse_row(['0008', 'Augmentin Tab', '1', '10%', '10+1'])
    assert len(result) == 1
    assert result[0]['bonus'] == '10+1'
    assert result[0]['tp'] == ''
    assert result[0]['tax'] == '0.00'


def test_six_cell_tehseen_row_preserves_bonus_and_tp():
    result = parse_row(['0009', 'Panadol Tab', '1', '8%', '5+1', '345.50'])
    assert len(result) == 1
    assert result[0]['bonus'] == '5+1'
    assert result[0]['tp'] == '345.50'
    assert result[0]['tax'] == '0.00'


def test_seven_cell_tehseen_row_round_trips_tp_bonus_and_tax():
    result = parse_row(['0010', 'Brufen Tab', '1', '7%,', '10+2', '220.00', '2'])
    assert len(result) == 1
    assert result[0]['discount'] == '7.00%,'
    assert result[0]['bonus'] == '10+2'
    assert result[0]['tp'] == '220.00'
    assert result[0]['tax'] == '2.00'
    output = generate_text_output(result, separator='', extended=True)
    assert output == 'Brufen Tab----- 7.00%,|220.00|10+2|2.00'
