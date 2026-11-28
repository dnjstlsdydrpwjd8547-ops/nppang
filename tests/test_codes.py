import random

from app.codes import ALPHABET, new_code, normalize_code


def test_code_has_8_characters_without_look_alikes():
    # R11
    rng = random.Random(1)
    for _ in range(500):
        code = new_code(rng)
        assert len(code) == 8
        assert not set(code) & set("0O1IL")
        assert set(code) <= set(ALPHABET)


def test_typed_code_is_normalized():
    # R11: 소문자, 공백, 하이픈을 섞어 입력해도 같은 코드로 찾는다
    assert normalize_code(" abcd-efgh ") == "ABCDEFGH"
    assert normalize_code("ab cd ef gh") == "ABCDEFGH"


def test_normalize_rejects_impossible_codes():
    assert normalize_code("ABC") is None
    assert normalize_code("ABCDEFG0") is None  # 0은 쓰지 않는 글자
    assert normalize_code("") is None
