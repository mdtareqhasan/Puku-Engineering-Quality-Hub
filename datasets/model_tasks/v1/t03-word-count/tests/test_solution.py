from solution import count_words


def test_basic_counts():
    assert count_words("the cat the dog") == {"the": 2, "cat": 1, "dog": 1}


def test_case_and_punctuation():
    assert count_words("Hello, hello! HELLO.") == {"hello": 3}


def test_empty():
    assert count_words("") == {}
    assert count_words("  ...  ") == {}
