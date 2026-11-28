"""한 결제를 사람별 몫으로 나눈다. (순수 로직)"""
from dataclasses import dataclass, field


@dataclass
class Item:
    name: str
    price: int
    consumers: list[str] = field(default_factory=list)


def split_bill(items: list[Item], members: list[str], payer: str) -> dict[str, int]:
    raise NotImplementedError
