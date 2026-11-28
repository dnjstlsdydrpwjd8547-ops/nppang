"""정산방 초대 코드. (순수 로직)

R11 헷갈리는 글자(0 O 1 I L)를 쓰지 않고, 입력은 대소문자·공백·하이픈을 무시한다.
"""
import random

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LENGTH = 8


def new_code(rng: random.Random) -> str:
    return "".join(rng.choice(ALPHABET) for _ in range(LENGTH))


def normalize_code(text: str) -> str | None:
    code = "".join(ch for ch in text.upper() if ch not in " -\t")
    if len(code) != LENGTH or any(ch not in ALPHABET for ch in code):
        return None
    return code
