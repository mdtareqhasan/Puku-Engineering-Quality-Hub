from solution import parse_ints


def test_basic():
    assert parse_ints("a1 b22 c333") == [1, 22, 333]


def test_negative():
    assert parse_ints("temp -42 and +7 degrees") == [-42, 7]


def test_none():
    assert parse_ints("no numbers here") == []
