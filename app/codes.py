"""정산방 초대 코드. (순수 로직)"""
import random

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_code(rng: random.Random) -> str:
    raise NotImplementedError


def normalize_code(text: str) -> str | None:
    raise NotImplementedError
