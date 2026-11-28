import itertools
import random

import pytest

from app.settle import Transfer, balances_from, min_transfers


def apply(balances, transfers):
    left = dict(balances)
    for t in transfers:
        left[t.sender] += t.amount
        left[t.receiver] -= t.amount
    return left


def test_everyone_is_even_after_all_transfers():
    # R4
    balances = {"민수": 20_000, "지영": -5_000, "현우": -15_000}
    left = apply(balances, min_transfers(balances))
    assert all(v == 0 for v in left.values())


def test_chain_is_collapsed_into_direct_transfers():
    # A가 B에게, B가 C에게 같은 금액을 주는 상황은 A→C 한 번으로 끝나야 한다
    balances = {"A": -10_000, "B": 0, "C": 10_000}
    assert min_transfers(balances) == [Transfer("A", "C", 10_000)]


def test_at_most_n_minus_1_transfers_and_nobody_both_sends_and_receives():
    # R5 (무작위 100가지 경우)
    rng = random.Random(42)
    for _ in range(100):
        names = [f"p{i}" for i in range(rng.randint(2, 8))]
        values = [rng.randint(-50, 50) * 10 for _ in names[:-1]]
        balances = dict(zip(names, values + [-sum(values)]))
        transfers = min_transfers(balances)
        assert len(transfers) <= len(names) - 1
        senders = {t.sender for t in transfers}
        receivers = {t.receiver for t in transfers}
        assert not senders & receivers
        assert all(t.amount > 0 for t in transfers)
        assert all(v == 0 for v in apply(balances, transfers).values())


def test_nobody_owes_anything_means_no_transfers():
    assert min_transfers({"A": 0, "B": 0}) == []


def test_balances_that_do_not_sum_to_zero_are_rejected():
    with pytest.raises(ValueError):
        min_transfers({"A": 100, "B": -90})


def test_balances_from_paid_and_owed():
    paid = {"민수": 30_000, "지영": 0}
    owed = {"민수": 15_000, "지영": 15_000}
    assert balances_from(paid, owed) == {"민수": 15_000, "지영": -15_000}
