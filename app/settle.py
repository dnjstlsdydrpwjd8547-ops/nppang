"""사람별 잔액을 송금 목록으로 바꾼다. (순수 로직)"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Transfer:
    sender: str
    receiver: str
    amount: int


def balances_from(paid: dict[str, int], owed: dict[str, int]) -> dict[str, int]:
    raise NotImplementedError


def min_transfers(balances: dict[str, int]) -> list[Transfer]:
    raise NotImplementedError
