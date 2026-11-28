"""사람별 잔액을 송금 목록으로 바꾼다. (순수 로직)

잔액 = 낸 돈 - 자기 몫.  양수면 받을 사람, 음수면 보낼 사람.
규칙
- R4 송금을 모두 하면 모든 잔액이 0
- R5 n명이면 송금은 최대 n-1번, 보내는 사람은 받지 않는다
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Transfer:
    sender: str
    receiver: str
    amount: int


def balances_from(paid: dict[str, int], owed: dict[str, int]) -> dict[str, int]:
    names = list(dict.fromkeys([*paid, *owed]))
    return {n: paid.get(n, 0) - owed.get(n, 0) for n in names}


def min_transfers(balances: dict[str, int]) -> list[Transfer]:
    if sum(balances.values()) != 0:
        raise ValueError("balances must sum to zero")

    # 큰 금액끼리 먼저 맞춘다. 한 번 맞출 때마다 최소 한 명이 0이 되므로 n-1번 이내로 끝난다.
    debtors = sorted(((-v, n) for n, v in balances.items() if v < 0), reverse=True)
    creditors = sorted(((v, n) for n, v in balances.items() if v > 0), reverse=True)
    debtors = [[a, n] for a, n in debtors]
    creditors = [[a, n] for a, n in creditors]

    transfers: list[Transfer] = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        amount = min(debtors[i][0], creditors[j][0])
        transfers.append(Transfer(debtors[i][1], creditors[j][1], amount))
        debtors[i][0] -= amount
        creditors[j][0] -= amount
        if debtors[i][0] == 0:
            i += 1
        if creditors[j][0] == 0:
            j += 1
    return transfers
