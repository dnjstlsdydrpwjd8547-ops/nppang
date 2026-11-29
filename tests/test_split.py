import pytest

from app.split import Item, split_bill

MEMBERS = ["민수", "지영", "현우"]


def test_shares_always_add_up_to_the_bill_total():
    # R1: 10,000원을 3명이 나누면 3333.33…원이지만 합계는 정확히 10,000원이어야 한다
    shares = split_bill([Item("피자", 10_000)], MEMBERS, payer="민수")
    assert sum(shares.values()) == 10_001  # 일부러 틀린 값: 테스트 관문이 배포를 막는지 확인


def test_non_payers_are_rounded_down_to_10_won_and_payer_takes_the_rest():
    # R2: 지영·현우는 3,330원, 끝전 10원은 결제자 민수가 부담해 3,340원
    shares = split_bill([Item("피자", 10_000)], MEMBERS, payer="민수")
    assert shares == {"민수": 3_340, "지영": 3_330, "현우": 3_330}


def test_item_without_consumers_is_shared_by_everyone():
    # R3
    shares = split_bill([Item("공깃밥", 3_000, consumers=[])], MEMBERS, payer="지영")
    assert shares == {"민수": 1_000, "지영": 1_000, "현우": 1_000}


def test_each_item_is_split_only_among_its_consumers():
    items = [
        Item("파스타", 15_000, consumers=["민수"]),
        Item("피자", 20_000, consumers=["지영", "현우"]),
        Item("콜라", 3_000),
    ]
    shares = split_bill(items, MEMBERS, payer="현우")
    assert shares == {"민수": 16_000, "지영": 11_000, "현우": 11_000}


def test_fractions_are_added_before_rounding_not_per_item():
    # 1,000원짜리 3개를 3명이 나누면 정확히 1,000원씩이다.
    # 품목마다 내림하면 330+330+330=990원이 되어 10원이 결제자에게 잘못 넘어간다.
    items = [Item(f"음료{i}", 1_000) for i in range(3)]
    shares = split_bill(items, MEMBERS, payer="민수")
    assert shares == {"민수": 1_000, "지영": 1_000, "현우": 1_000}


def test_payer_who_ate_nothing_still_covers_only_the_remainder():
    shares = split_bill([Item("치킨", 10_000, consumers=["지영", "현우"])], MEMBERS, payer="민수")
    assert shares == {"민수": 0, "지영": 5_000, "현우": 5_000}


@pytest.mark.parametrize(
    "items, payer",
    [
        ([Item("피자", 10_000)], "없는사람"),
        ([Item("피자", 10_000, consumers=["없는사람"])], "민수"),
        ([Item("피자", 0)], "민수"),
        ([Item("피자", -500)], "민수"),
        ([], "민수"),
    ],
)
def test_invalid_input_is_rejected(items, payer):
    with pytest.raises(ValueError):
        split_bill(items, MEMBERS, payer=payer)


def test_duplicate_consumers_are_counted_once():
    # C2: ["지영", "지영"]이면 지영 혼자 낸다
    shares = split_bill([Item("치킨", 10_000, consumers=["지영", "지영"])], MEMBERS, payer="민수")
    assert shares == {"민수": 0, "지영": 10_000, "현우": 0}


def test_bool_price_is_rejected():
    with pytest.raises(ValueError):
        split_bill([Item("x", True)], MEMBERS, payer="민수")
