"""한 결제를 사람별 몫으로 나눈다. (순수 로직)

규칙
- R1 몫의 합 == 결제 총액
- R2 결제자가 아닌 사람은 10원 단위 내림, 끝전은 결제자 부담
- R3 먹은 사람이 비어 있으면 전원이 나눈다
"""
from dataclasses import dataclass, field
from fractions import Fraction

UNIT = 10


@dataclass
class Item:
    name: str
    price: int
    consumers: list[str] = field(default_factory=list)


def split_bill(items: list[Item], members: list[str], payer: str) -> dict[str, int]:
    if not items:
        raise ValueError("no items")
    if payer not in members:
        raise ValueError(f"unknown payer: {payer}")

    exact: dict[str, Fraction] = {m: Fraction(0) for m in members}
    for item in items:
        if isinstance(item.price, bool) or not isinstance(item.price, int) or item.price <= 0:
            raise ValueError(f"bad price for {item.name}: {item.price}")
        eaters = list(dict.fromkeys(item.consumers)) or members
        for person in eaters:
            if person not in exact:
                raise ValueError(f"unknown consumer: {person}")
        part = Fraction(item.price, len(eaters))
        for person in eaters:
            exact[person] += part

    total = sum(item.price for item in items)
    shares = {m: (int(exact[m]) // UNIT) * UNIT for m in members if m != payer}
    shares[payer] = total - sum(shares.values())
    return {m: shares[m] for m in members}
