from solution import clamp


def test_below():
    assert clamp(-5, 0, 10) == 0


def test_within():
    assert clamp(5, 0, 10) == 5


def test_above():
    assert clamp(99, 0, 10) == 10


def test_equal_bounds():
    assert clamp(3, 3, 3) == 3
